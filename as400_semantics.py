"""Presentation-independent views over offline and guest-observed values."""

from dataclasses import dataclass, replace
from typing import Literal

from as400_capabilities import decode_character_data_area, read_prefix
from as400_cmd import command_exploration
from as400_config import device_identity_candidates
from as400_dasd import decode_format_fields, SOURCE_ENTRY_LENGTH, SOURCE_RECORD_DATA_LENGTH
from as400_jobs import job_description_names
from as400_messages import MAX_PRIMARY, WINDOW, decode_message_index, read_message_record
from as400_records import RecordUnavailable, field_value

Scalar = str | int | bool
State = Literal["ready", "partial", "empty", "missing", "unsupported", "ambiguous", "error"]


@dataclass(frozen=True)
class Evidence:
    source: str
    release: str | None
    confidence: Literal["verified", "inferred", "unavailable"]


@dataclass(frozen=True)
class Property:
    name: str
    label: str
    value: Scalar | None
    evidence: Evidence
    kind: str = "text"


@dataclass(frozen=True)
class Table:
    columns: tuple[str, ...]
    rows: tuple[tuple[Scalar, ...], ...]
    evidence: Evidence


@dataclass(frozen=True)
class ObjectView:
    state: State = "ready"
    message: str = ""
    properties: tuple[Property, ...] = ()
    text: str | None = None
    table: Table | None = None
    evidence: Evidence | None = None
    export_kinds: tuple[str, ...] = ()
    format_choices: tuple[str, ...] = ()
    next_record: int | None = None
    format_index: int | None = None


class Interpreter:
    def __init__(self, browser, release=None, guest_catalog=None):
        self.browser = browser
        self.image = browser.disks
        self.release = release
        self.guest_catalog = guest_catalog
        self._message_indexes = {}

    def evidence(self, source, confidence="verified"):
        return Evidence(source, self.release, confidence)

    def properties(self, evidence, *items):
        return tuple(Property(name, label, value, evidence, kind)
                     for name, label, value, kind in items)

    def view(self, obj, *, start=0, format_index=None):
        self.image.assert_unchanged()
        identity = self.properties(
            self.evidence("Saved object identity"), ("name", "Name", obj.name, "text"),
            ("type", "Object type", obj.external_type_hint or "Unknown object type", "text"))
        if obj.library_name:
            identity += self.properties(self.evidence("Recovered library relationship"),
                                        ("library", "Library", obj.library_name, "reference"))
        try:
            view = self._content(obj, start, format_index)
        except RecordUnavailable as error:
            view = ObjectView(error.reason, str(error))
        except (ValueError, OSError) as error:
            view = ObjectView("error", f"Could not interpret this object. {error}")
        self.image.assert_unchanged()
        guest = self.guest_catalog.properties_for(obj, self.browser) if self.guest_catalog else ()
        observed = {value.name: value for value in guest}
        saved = tuple(replace(value, label=f"{value.label} (saved)") if value.name in observed else value
                      for value in view.properties
                      if value.name not in observed or value.value != observed[value.name].value)
        properties = identity + saved + guest
        if guest and view.state in {"unsupported", "missing", "partial"}:
            return replace(view, state="partial", properties=properties,
                           message="Includes attributes observed in OS/400. " + view.message)
        return replace(view, properties=properties)

    def prefix(self, obj, limit):
        return read_prefix(self.image, obj.segment, limit)

    def _content(self, obj, start, format_index):
        if obj.is_member_cursor:
            return self.member(obj, start, format_index)
        if obj.type_code == "19/01":
            members = self.browser.members(obj)
            formats = self.browser.formats(obj)
            evidence = self.evidence("Recovered file and member relationships")
            properties = self.properties(evidence, ("member_count", "Members recovered", len(members), "integer"))
            table = (Table(("Record format",),
                           tuple((ref.format_object.name,) for ref in formats), evidence) if formats else None)
            return ObjectView(properties=properties, table=table)
        if obj.type_code == "19/0A":
            data = self.prefix(obj, 0x103 + 2000)
            if len(data) < 0x103:
                return ObjectView("missing", "The data area header could not be read.")
            if data[0x100] != 0x04:
                return ObjectView("unsupported", "This data area’s saved value format is unsupported.")
            value = decode_character_data_area(data, type_pair=(0x19, 0x0A))
            evidence = self.evidence("Saved character data area")
            return ObjectView(properties=self.properties(
                evidence, ("value", "Value", value.decode("cp037"), "text"),
                ("length", "Length", len(value), "integer"),
                ("data_type", "Data type", "*CHAR", "enumeration")))
        if obj.type_code == "19/03":
            try:
                user, queue, library = job_description_names(self.prefix(obj, 512))
            except ValueError:
                return ObjectView("unsupported", "This job description’s saved layout is unsupported.")
            evidence = self.evidence("Saved qualified names in a supported job description prefix", "inferred")
            return ObjectView("partial", "Additional job settings are unavailable offline.",
                              self.properties(evidence, ("user", "User profile", user, "reference"),
                                              ("job_queue", "Job queue", f"{library}/{queue}", "reference")))
        if obj.type_code == "10/01":
            candidates = device_identity_candidates(self.prefix(obj, 512))
            if not candidates:
                return ObjectView("unsupported", "This device description’s saved layout is unsupported.")
            evidence = self.evidence("Corroborated saved device-code positions", "inferred")
            properties = tuple(Property(name, label, item[1].strip(), evidence, "enumeration")
                               for (name, label), item in zip(
                                   (("category", "Category code"), ("device_type", "Device type"),
                                    ("device_model", "Device model")), candidates))
            return ObjectView("partial", "Some device settings are unavailable offline.", properties)
        if obj.type_code == "19/05":
            command = command_exploration(obj, self.prefix(obj, 8192))
            if not command.recovery.parameters:
                return ObjectView("unsupported", "The saved parameter list is unavailable for this command.")
            linked = {item.keyword.ordinal: item for item in command.definition.parameters}
            evidence = self.evidence("Saved command definition", "inferred")
            rows = []
            for item in command.recovery.parameters:
                definition = linked.get(item.ordinal)
                prompt = definition.prompt.text if definition and definition.prompt else ""
                rows.append((item.ordinal, item.keyword, prompt))
            return ObjectView("partial", "Shows recovered command parameters. Some prompt text and validation rules are unavailable.",
                              table=Table(("Position", "Parameter", "Prompt"), tuple(rows), evidence))
        if obj.type_code == "0E/03":
            return self.messages(obj, start)
        if obj.type_code == "19/0E":
            _, payload = self.browser.document(obj)
            evidence = self.evidence("Saved document byte stream")
            return ObjectView(properties=self.properties(evidence, ("size", "Size (bytes)", len(payload), "integer")),
                              message="The document is available for export in its original format.",
                              export_kinds=("document",))
        return ObjectView("unsupported", "Detailed attributes are unavailable for this object type.")

    def messages(self, obj, start):
        address = obj.segment.virtual_address
        if address not in self._message_indexes:
            self._message_indexes[address] = decode_message_index(self.prefix(obj, MAX_PRIMARY), address)
        entries, warnings = self._message_indexes[address]
        storage = [segment for segment in self.browser.segments.segments
                   if segment.header.segment_type == 0x0280 and segment.owner_key == obj.segment.owner_key]
        rows = []
        incomplete = bool(warnings)
        if not entries:
            empty = warnings == ("Stored count is zero; no message index traversed.",)
            return ObjectView("empty" if empty else "partial", "No saved messages." if empty else "The message index is incomplete.")
        for entry in entries[start:start + WINDOW]:
            self.image._checkpoint()
            value = "Unavailable"
            if len(storage) == 1 and entry.offsets[0]:
                try:
                    _, payload, literal = read_message_record(self.image, storage[0], entry.identifier,
                                                              "first", entry.offsets[0])
                    value = "".join(c if c.isprintable() else "\ufffd" for c in payload.decode("cp037")) if literal else "Compressed text"
                    incomplete |= not literal
                except (ValueError, OSError):
                    incomplete = True
            else:
                incomplete = True
            rows.append((entry.identifier, value))
        return ObjectView("partial" if incomplete else "ready",
                          "Some message entries or text are unavailable." if incomplete else "",
                          table=Table(("Message ID", "Stored message text"), tuple(rows),
                                      self.evidence("Saved message index and verified literal records")),
                          next_record=start + WINDOW if start + WINDOW < len(entries) else None)

    def member(self, obj, start, format_index):
        info = self.browser.member_info(obj)
        evidence = self.evidence("Saved member header")
        properties = self.properties(evidence, ("member", "Member", obj.member_name, "text"),
                                     ("file", "File", obj.member_file_name, "reference"))
        if info:
            properties += self.properties(
                evidence, ("member_type", "Source type", info.member_type, "text"),
                ("description", "Description", info.text, "text"),
                ("created", "Created", info.created, "text"),
                ("source_change", "Source changed", info.source_change, "text"))
        try:
            reader = self.browser.reader(obj)
        except RecordUnavailable as error:
            return ObjectView(error.reason, str(error), properties)
        except ValueError as error:
            return ObjectView("unsupported", str(error), properties)
        evidence = self.evidence("Saved member data space")
        if reader.layout.expected_entries_with_default == 1 and not reader.warning:
            return ObjectView("empty", "This member contains no saved records.", properties)
        source_layout = (reader.layout.record_length == SOURCE_RECORD_DATA_LENGTH
                         and reader.layout.entry_length == SOURCE_ENTRY_LENGTH)
        if start == 0 and source_layout:
            source = self.browser.source(obj, reader, max_entries=2000)
            if source:
                text = "\n".join(f"{record.sequence_display}  {record.source_date}  "
                                 f"{record.text_raw.decode('cp037')}" for record in source.records)
                return ObjectView("partial" if source.warning else "ready", source.warning,
                                  properties, text=text, evidence=evidence, export_kinds=("source",))
            if info and info.member_type:
                return ObjectView("unsupported", "Saved rows could not be validated as source lines.",
                                  properties, evidence=evidence)

        refs = self.browser.formats(obj)
        names = tuple(ref.format_object.name if sum(other.format_object.name == ref.format_object.name
                                                     for other in refs) == 1 else
                      f"{ref.format_object.name} (copy {index + 1})" for index, ref in enumerate(refs))
        if format_index is None and len(refs) == 1:
            format_index = 0
        if format_index is None:
            corroborated = [index for index, ref in enumerate(refs) if ref.address_offsets]
            if len(corroborated) == 1:
                format_index = corroborated[0]
        if format_index is None or not 0 <= format_index < len(refs):
            message = ("Choose the record format for this member." if refs else
                       "Records are present, but their saved field definitions are unavailable.")
            return ObjectView("partial", message, properties, evidence=evidence,
                              export_kinds=("records-json", "records-binary"), format_choices=names)
        fields = decode_format_fields(self.prefix(refs[format_index].format_object, 65536),
                                      record_length=reader.layout.record_length)
        if not fields:
            return ObjectView("unsupported", "This saved record format has no supported fields.",
                              properties, evidence=evidence, format_choices=names)
        window = reader.window(start)
        table = Table(("Record", *(field.name for field in fields)),
                      tuple((rec.ordinal, *(field_value(field, rec.data) for field in fields))
                            for rec in window.records if rec.ordinal != 0),
                      self.evidence("Saved records interpreted with their recovered field format"))
        return ObjectView("partial" if window.warning else "ready", window.warning, properties,
                          table=table, evidence=evidence,
                          export_kinds=("records-csv", "records-json", "records-binary"),
                          format_choices=names, format_index=format_index,
                          next_record=window.stop if window.stop < window.readable_entries and window.stop > start else None)
