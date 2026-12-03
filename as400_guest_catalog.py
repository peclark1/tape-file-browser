"""Import display observations for one exact OS/400 capture."""

from dataclasses import dataclass, field
from datetime import datetime
import json
from pathlib import Path
import re

from as400_semantics import Evidence, Property


_NAME = r"[A-Z#@$][A-Z0-9#@$_.]{0,9}"
_RELEASE = r"(V[1-9][0-9]*R[1-9][0-9]*)(?:M[0-9]+)?"
_FORM = re.compile(r"^(.*?)\s+(?:\.\s*)+:\s*(.*?)\s*$")
_FRAME = re.compile(r"^\[[^\]]+\] frame ", re.MULTILINE)
_ALLOWED = {
    "*FILE": {
        "observed_member_count": ("OS/400 reported members", "integer"),
    },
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
_DISPLAY = {"*DTAARA": "DSPDTAARA", "*JOBD": "DSPJOBD", "*DEVD": "DSPDEVD",
            "*FILE": "DSPFD"}
COMMON = {
    "object_attribute": ("Attribute", "text"),
    "description": ("Description", "text"),
    "created": ("Created", "date"),
    "changed": ("Changed", "date"),
    "object_size": ("Object size (bytes)", "integer"),
    "object_asp": ("OS/400 object ASP", "integer"),
}
OBJECT_DESCRIPTION_FORMAT = "QLIDOBJD"
OUTFILE_EVIDENCE = "Saved OS/400 DSPOBJD outfile"


@dataclass(frozen=True)
class GuestCatalog:
    release: str | None
    entries: dict
    storage: dict = field(default_factory=dict)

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
        entries = cls.object_entries(document.get("objects"), release,
                                     "OS/400 {command} on the fingerprinted capture")
        storage = document.get("storage", {})
        if not isinstance(storage, dict) or set(storage).difference(fingerprints):
            raise ValueError("Invalid guest disk configuration observations")
        mapped = {}
        for unit, row in storage.items():
            if (not isinstance(row, dict) or type(row.get("asp")) is not int or not 1 <= row["asp"] <= 255
                    or not all(isinstance(row.get(key), str) and re.fullmatch(pattern, row[key])
                               for key, pattern in (("serial", r"\d{2}-[A-Z0-9]{7}"),
                                                    ("type", r"\d{4}"), ("model", r"\d{3}")))):
                raise ValueError("Invalid guest unit, serial, model, or ASP")
            candidates = [item for item, digest in actual.items() if digest == fingerprints[unit]]
            if len(candidates) == 1:
                mapped[candidates[0]] = {"unit": unit, **{key: row[key] for key in ("asp", "serial", "type", "model")}}
        return cls(release, entries, mapped)

    @classmethod
    def from_object_descriptions(cls, browser, member, release=None):
        """Read a saved description listing from the same open disk set."""
        rows = object_descriptions(browser, member, release)
        entries = cls.object_entries(rows, release, OUTFILE_EVIDENCE)
        if not any(entries.values()):
            raise ValueError("The outfile contains no supported object description values")
        return cls(release, entries)

    @staticmethod
    def object_entries(raw_entries, release, source):
        if not isinstance(raw_entries, list):
            raise ValueError("Malformed guest catalog objects")
        entries = {}
        for row in raw_entries:
            if not isinstance(row, dict):
                raise ValueError("Malformed guest catalog entry")
            library, name, family = (row.get(key) for key in ("library", "name", "type"))
            identity = (library, name, family)
            fields, command = row.get("fields"), row.get("display")
            common = command == "DSPOBJD" and isinstance(family, str) and re.fullmatch(r"\*[A-Z0-9]{2,9}", family)
            allowed = COMMON if common else _ALLOWED.get(family, {}) if isinstance(family, str) else {}
            if (not all(isinstance(item, str) for item in identity)
                    or not re.fullmatch(_NAME, name)
                    or not (re.fullmatch(_NAME, library) or (library == "*MACHINE" and family == "*DEVD"))
                    or (not common and command != _DISPLAY.get(family)) or not allowed
                    or not isinstance(fields, dict)):
                raise ValueError("Unrecognized or duplicate guest catalog entry")
            evidence = Evidence(source.format(command=command), release, "verified")
            values = []
            for key, value in fields.items():
                if key not in allowed:
                    raise ValueError("Unsupported guest catalog field")
                label, kind = allowed[key]
                if kind == "integer":
                    limit = 99_999_999_999 if key == "object_size" else (
                        2_147_483_647 if key == "observed_member_count" else 2000)
                    valid = type(value) is int and 0 <= value <= limit
                else:
                    valid = isinstance(value, str) and len(value) <= 2000 and all(c.isprintable() for c in value)
                if not valid:
                    raise ValueError(f"Invalid guest catalog value for {label}")
                values.append(Property(key, label, value, evidence, kind))
            previous = entries.get(identity, ())
            if {item.name for item in previous}.intersection(item.name for item in values):
                raise ValueError("Unrecognized or duplicate guest catalog entry")
            entries[identity] = (*previous, *values)
        return entries

    def properties_for(self, obj, browser):
        identity = (obj.library_name, obj.name, obj.external_type_hint)
        if obj.external_type_hint == "*LIB":
            identity = ("QSYS", obj.name, "*LIB")
            return self.entries.get(identity, ()) if browser.libraries_by_name[obj.name] == [obj] else ()
        properties = self.entries.get(identity, ())
        if properties:
            same = [option for option in browser.by_library[identity[0]]
                    if option.name == identity[1] and option.external_type_hint == identity[2]]
            if same != [obj]:
                return ()
        return properties


def object_descriptions(browser, member, release):
    """Project allowlisted fields from a recovered QLIDOBJD outfile schema."""
    from as400_records import WINDOW_ENTRIES, field_value

    browser.disks.assert_unchanged()
    reader = browser.reader(member)
    required = {"ODLBNM", "ODOBNM", "ODOBTP", "ODOBAT", "ODOBTX"}
    wanted = required | {"ODCCEN", "ODCDAT", "ODCTIM", "ODLCEN", "ODLDAT", "ODLTIM", "ODASP",
                         "ODOBSZ", "ODSIZU", "ODBPUN"}
    schemas = []
    for reference in browser.formats(member):
        obj = reference.format_object
        if obj.name != OBJECT_DESCRIPTION_FORMAT:
            continue
        fields = browser.disks.read_format_fields(obj, record_length=reader.layout.record_length)
        fields = [field for field in fields if field.name in wanted]
        names = {field.name for field in fields}
        if len(names) != len(fields) or required.difference(names):
            continue
        schema = {field.name: field for field in fields}
        if any(schema[name].type_code != 4 for name in required):
            continue
        schemas.append(schema)
    if not schemas:
        raise ValueError("A unique supported QLIDOBJD field layout is required")
    if reader.warning:
        raise ValueError("The object-description outfile has incomplete storage")

    def layout(field):
        return field.offset, field.storage_length, field.type_code, field.decimal_positions

    schema = {name: field for name, field in schemas[0].items()
              if all(name in other and layout(field) == layout(other[name]) for other in schemas[1:])}
    if required.difference(schema):
        raise ValueError("A unique supported QLIDOBJD field layout is required")
    v1r1 = bool(re.fullmatch(r"V1R1(?:M\d+)?", release or ""))
    size_field = schema.get("ODOBSZ")
    size_in_bytes = (v1r1 and size_field is not None and size_field.type_code == 3
                     and size_field.storage_length == 6 and size_field.decimal_positions == 0
                     and all(not {"ODSIZU", "ODBPUN"}.intersection(other) for other in schemas))
    entries = {}
    for start in range(0, reader.readable_entries, WINDOW_ENTRIES):
        browser.disks._checkpoint()
        window = reader.window(start)
        if window.warning:
            raise ValueError("A saved object-description row could not be read")
        for record in window.records:
            if not record.ordinal or record.status != 0x80:
                continue
            if len(record.data) != reader.layout.record_length:
                raise ValueError("A saved object-description row is truncated")
            def value(name):
                field = schema.get(name)
                if field is None:
                    return ""
                if field.type_code == 4:
                    return field.raw_value(record.data).decode("cp037").strip(" \0")
                return str(field_value(field, record.data))
            library, name, family = (value(name) for name in ("ODLBNM", "ODOBNM", "ODOBTP"))
            if not (re.fullmatch(_NAME, library) and re.fullmatch(_NAME, name)
                    and re.fullmatch(r"\*[A-Z0-9]{2,9}", family)) or family == "*USRPRF":
                continue
            fields = {key: value(name) for key, name in (("object_attribute", "ODOBAT"),
                                                         ("description", "ODOBTX"))
                      if value(name) and value(name).isprintable()}
            if v1r1:
                for key, prefix in (("created", "ODC"), ("changed", "ODL")):
                    stamp = object_date(value(prefix + "CEN"), value(prefix + "DAT"), value(prefix + "TIM"))
                    if stamp:
                        fields[key] = stamp
            if size_in_bytes:
                size = value("ODOBSZ")
                if re.fullmatch(r"[0-9]{1,11}", size):
                    fields["object_size"] = int(size)
            asp = value("ODASP")
            if asp.isdecimal() and 0 < int(asp) <= 255:
                fields["object_asp"] = int(asp)
            identity = (library, name, family)
            if identity in entries:
                raise ValueError("The object-description outfile has duplicate qualified objects")
            entries[identity] = dict(library=library, name=name, type=family, display="DSPOBJD", fields=fields)
    browser.disks.assert_unchanged()
    return list(entries.values())


def object_date(century, day, clock):
    """Interpret the V1R1 date layout reported by DSPFFD and DSPOBJD."""
    if century not in {"0", "1"} or not re.fullmatch(r"[0-9]{6}", day):
        return None
    if clock and not re.fullmatch(r"[0-9]{6}", clock):
        return None
    year = 1900 + 100 * int(century) + int(day[4:])
    try:
        date = datetime.strptime(f"{year:04d}{day[:4]}{clock or '000000'}", "%Y%m%d%H%M%S")
    except ValueError:
        return None
    return date.isoformat(sep=" ") if clock else date.date().isoformat()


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


def capture_disk_configuration(frames):
    """Parse the confirmed single-page V1R1 SST disk configuration display."""
    snapshots = []
    pattern = re.compile(r"^\s*(?:(\d+)\s+)?(\d{2}-[A-Z0-9]{7})\s+(\d+)\s+(\d{4})\s+(\d{3})\s+")
    for rows in frames:
        if rows[0].strip() != "Display Disk Configuration" or not any("Checksum" in row for row in rows):
            continue
        if any(row.strip() == "More..." for row in rows):
            raise ValueError("Paged V1R1 disk configuration requires further validation")
        asp = None
        result = {}
        for row in rows:
            match = pattern.match(row)
            if not match:
                continue
            shown, serial, unit, device, model = match.groups()
            asp = int(shown) if shown else asp
            if asp is None or unit in result:
                raise ValueError("Incomplete or duplicate SST disk assignment")
            result[unit] = dict(asp=asp, serial=serial, type=device, model=model)
        if result:
            snapshots.append(result)
    if not snapshots or any(rows != snapshots[0] for rows in snapshots[1:]):
        raise ValueError("No unique V1R1 SST disk configuration was recovered")
    return snapshots[0]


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
