"""Import display observations for one exact OS/400 capture."""

from dataclasses import dataclass
import json
from pathlib import Path
import re

from as400_semantics import Evidence, Property


_NAME = r"[A-Z#@$][A-Z0-9#@$_.]{0,9}"
_RELEASE = r"(V[1-9][0-9]*R[1-9][0-9]*)(?:M[0-9]+)?"
_FORM = re.compile(r"^(.*?)\s+(?:\.\s*)+:\s*(.*?)\s*$")
_FRAME = re.compile(r"^\[[^\]]+\] frame ", re.MULTILINE)
_ALLOWED = {
    "*DTAARA": {
        "value": ("Value", "text"), "length": ("Length", "integer"), "data_type": ("Data type", "enumeration"),
    },
    "*JOBD": {
        "user": ("User profile", "reference"), "job_queue": ("Job queue", "reference"),
        "job_priority": ("Job priority", "integer"), "output_priority": ("Output priority", "integer"),
        "hold": ("Hold on job queue", "enumeration"), "end_severity": ("End severity", "integer"),
    },
    "*DEVD": {
        "device_type": ("Device type", "enumeration"), "device_model": ("Device model", "enumeration"),
        "category": ("Device category", "enumeration"),
    },
}
_DISPLAY = {"*DTAARA": "DSPDTAARA", "*JOBD": "DSPJOBD", "*DEVD": "DSPDEVD"}


@dataclass(frozen=True)
class GuestCatalog:
    release: str
    entries: dict

    @classmethod
    def load(cls, path, disks, expected_release=None):
        with Path(path).open("rb") as source:
            data = source.read(1024 * 1024 + 1)
        if len(data) > 1024 * 1024:
            raise ValueError("The guest catalog exceeds the size limit")
        document = json.loads(data)
        if not isinstance(document, dict) or document.get("version") != 1:
            raise ValueError("Unsupported guest catalog version")
        release = document.get("release")
        match = re.fullmatch(_RELEASE, release) if isinstance(release, str) else None
        if not match:
            raise ValueError("The guest catalog needs an explicit OS/400 release")
        if expected_release:
            expected = re.fullmatch(_RELEASE, str(expected_release).upper().strip())
            if expected and expected[1] != match[1]:
                raise ValueError("The guest catalog release differs from the open VM")
        fingerprints = document.get("units")
        if (not isinstance(fingerprints, dict) or not fingerprints
                or any(not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
                       for digest in fingerprints.values())):
            raise ValueError("The guest catalog requires complete source fingerprints")
        actual = disks.fingerprints()
        if (any(digest is None for digest in actual.values()) or
                sorted(fingerprints.values()) != sorted(actual.values())):
            raise ValueError("The guest catalog belongs to a different disk capture")
        # Match unit labels as well when the caller has OS-relevant configuration.
        if expected_release and fingerprints != actual:
            raise ValueError("The guest catalog unit assignments differ from the open VM")
        raw_entries = document.get("objects")
        if not isinstance(raw_entries, list):
            raise ValueError("Malformed guest catalog objects")
        entries = {}
        for row in raw_entries:
            if not isinstance(row, dict):
                raise ValueError("Malformed guest catalog entry")
            library, name, family = (row.get(key) for key in ("library", "name", "type"))
            identity = (library, name, family)
            fields, command = row.get("fields"), row.get("display")
            if (not all(isinstance(item, str) for item in identity)
                    or not re.fullmatch(_NAME, name)
                    or not (re.fullmatch(_NAME, library) or (library == "*MACHINE" and family == "*DEVD"))
                    or command != _DISPLAY.get(family) or not command
                    or not isinstance(fields, dict) or identity in entries):
                raise ValueError("Unrecognized or duplicate guest catalog entry")
            evidence = Evidence(f"OS/400 {command} on the fingerprinted capture", release, "verified")
            values = []
            for key, value in fields.items():
                if key not in _ALLOWED[family]:
                    raise ValueError("Unsupported guest catalog field")
                label, kind = _ALLOWED[family][key]
                if kind == "integer":
                    valid = type(value) is int and 0 <= value <= 2000
                else:
                    valid = isinstance(value, str) and len(value) <= 2000 and all(c.isprintable() for c in value)
                if not valid:
                    raise ValueError(f"Invalid guest catalog value for {label}")
                values.append(Property(key, label, value, evidence, kind))
            entries[identity] = tuple(values)
        return cls(release, entries)

    def properties_for(self, obj, browser):
        identity = (obj.library_name, obj.name, obj.external_type_hint)
        properties = self.entries.get(identity, ())
        if properties:
            same = [option for option in browser.by_library[identity[0]]
                    if option.name == identity[1] and option.external_type_hint == identity[2]]
            if same != [obj]:
                return ()
        return properties


def capture_frames(transcript):
    """Read display frames only; exclude operator actions and ignored screens."""
    for frame in _FRAME.split(transcript)[1:]:
        rows = []
        for line in frame.splitlines()[1:]:
            if not line.startswith("  |"):
                break
            rows.append(line[3:].rstrip())
        if rows:
            yield rows


def capture_object(frames, library, name, object_type):
    """Use known display labels and require the expected qualified identity."""
    title = {
        "*DTAARA": "Display Data Area",
        "*JOBD": "Display Job Description",
        "*DEVD": "Display Device Description",
    }[object_type]
    for rows in frames:
        header = rows[0].strip()
        if header != title and not (object_type == "*DEVD" and header.startswith(title + "  ")):
            continue
        fields = {}
        properties = {}
        for row in rows:
            match = _FORM.match(row.strip())
            if match:
                properties.setdefault(match[1].strip(), match[2])
        if object_type == "*DTAARA":
            if (properties.get("Data area"), properties.get("Library")) != (name, library):
                continue
            length = properties.get("Length", "")
            if not length.isdecimal() or "Type" not in properties:
                continue
            fields = {"data_type": properties["Type"], "length": int(length)}
            value = next((hit[1] for row in rows if (hit := re.fullmatch(r"\s*0\s+'(.*)'", row))), None)
            if (fields["data_type"] == "*CHAR" and value is not None and len(value) == fields["length"]):
                fields["value"] = value
        elif object_type == "*JOBD":
            identity = next((match for row in rows if (match := re.fullmatch(
                rf"Job description:\s+({_NAME})\s+Library:\s+({_NAME})", row.strip()))), None)
            if not identity or identity.groups() != (name, library):
                continue
            for label, key in (("User profile", "user"), ("Hold on job queue", "hold"),
                               ("End severity", "end_severity"), ("Job priority (on job queue)", "job_priority"),
                               ("Output priority (on output queue)", "output_priority")):
                if label not in properties:
                    continue
                raw = properties[label]
                if _ALLOWED[object_type][key][1] != "integer":
                    fields[key] = raw
                elif raw.isdecimal():
                    fields[key] = int(raw)
            if properties.get("Library") and properties.get("Job queue"):
                fields["job_queue"] = f"{properties['Library']}/{properties['Job queue']}"
        else:
            device = properties.get("Device description") or properties.get("Device")
            if library != "*MACHINE" or device != name:
                continue
            for label, key in (("Device type", "device_type"), ("Device model", "device_model"),
                               ("Category of device", "category")):
                if label in properties:
                    fields[key] = properties[label]
        if fields:
            return {"library": library, "name": name, "type": object_type,
                    "display": _DISPLAY[object_type], "fields": fields}
    raise ValueError(f"No matching {title} frame for {library}/{name}")
