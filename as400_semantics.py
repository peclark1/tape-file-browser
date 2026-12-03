"""Presentation-independent views over offline and guest-observed values."""

from dataclasses import dataclass, replace
from datetime import datetime
from fnmatch import fnmatchcase
from typing import Literal

from as400_capabilities import decode_character_data_area, read_prefix
from as400_cmd import command_exploration
from as400_config import device_identity_candidates
from as400_dasd import decode_format_fields, SOURCE_ENTRY_LENGTH, SOURCE_RECORD_DATA_LENGTH
from as400_jobs import job_description_names
from as400_messages import MAX_PRIMARY, WINDOW, decode_message_index, read_message_record
from as400_records import WINDOW_ENTRIES, RecordUnavailable, field_value, status_label

Scalar = str | int | bool
State = Literal["ready", "partial", "empty", "missing", "unsupported", "ambiguous", "error"]
COMMON_OBJECT_FIELDS = frozenset({"object_attribute", "description", "created", "changed", "object_size", "object_asp"})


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
    column_details: tuple[str, ...] = ()


@dataclass(frozen=True)
class SourceLine:
    sequence: str
    date: str | None
    text: str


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
    source_lines: tuple[SourceLine, ...] = ()
    advanced_table: Table | None = None
    previous_record: int | None = None


class Interpreter:
    def __init__(self, browser, release=None, guest_catalog=None):
        self.browser = browser
        self.image = browser.disks
        self.release = release
        self.guest_catalog = guest_catalog
        self.outfile_catalog = None
        self._message_indexes = {}

    def evidence(self, source, confidence="verified"):
        return Evidence(source, self.release, confidence)

    def properties(self, evidence, *items):
        return tuple(Property(name, label, value, evidence, kind)
                     for name, label, value, kind in items)

    def metadata(self, obj):
        """Shared identity and storage-backed facts for lists and details."""
        values = list(self.properties(
            self.evidence("Saved object identity"), ("name", "Name", obj.name, "text"),
            ("type", "Object type", obj.external_type_hint or "Unknown object type", "text")))
        if obj.library_name:
            values.extend(self.properties(self.evidence("Recovered library relationship"),
                                          ("library", "Library", obj.library_name, "reference")))
        segment = getattr(obj, "segment", None)
        if segment:
            mapped_bytes = sum(extent.pages for extent in segment.extents) * 512
            values.extend(self.properties(self.evidence("Recovered primary extents"),
                                          ("mapped_bytes", "Primary bytes", mapped_bytes, "integer")))
        common = set(COMMON_OBJECT_FIELDS)
        for catalog in (self.guest_catalog, self.outfile_catalog):
            if catalog:
                for item in catalog.properties_for(obj, self.browser):
                    if item.name in common:
                        values.append(item)
                        common.remove(item.name)
        return tuple(values)

    def member_inventory_status(self, obj, recovered_count):
        """Report only evidence-backed counts; equality is not proof of identity."""
        observed = None
        if self.guest_catalog:
            observed = next((item.value for item in
                             self.guest_catalog.properties_for(obj, self.browser)
                             if item.name == "observed_member_count"), None)
        if observed is None:
            if recovered_count == 0:
                return "No members recovered. Actual member count unknown."
            return f"Members recovered: {recovered_count:,}. Actual member count unknown."
        if observed == recovered_count == 0:
            return "No members in file (OS/400 reported 0 on this capture)."
        if observed == recovered_count:
            return f"{recovered_count:,} of {observed:,} members recovered (count matches OS/400)."
        if recovered_count < observed:
            return f"{recovered_count:,} of {observed:,} members recovered — incomplete inventory."
        return (f"{recovered_count:,} members recovered; OS/400 reported {observed:,}. "
                "Inventory discrepancy.")

    def member_metadata(self, member, *, include_records=False):
        values = {"name": member.member_name}
        try:
            info = self.browser.member_info(member)
        except (ValueError, OSError):
            info = None
        if info:
            values.update(source_type=info.member_type or None, description=info.text or None,
                          created=self.timestamp(info.created), changed=self.timestamp(info.source_change))
        if include_records:
            try:
                reader = self.browser.reader(member)
                values.update(saved_entries=max(0, reader.readable_entries - 1),
                              record_length=reader.layout.record_length)
                names = {ref.format_object.name for ref in self.browser.formats(member)}
                if len(names) == 1:
                    values["record_format"] = next(iter(names))
            except (ValueError, OSError):
                pass
        return values

    @staticmethod
    def timestamp(value):
        try:
            return datetime.fromisoformat(value).isoformat(sep=" ")
        except (ValueError, TypeError):
            return None

    def view(self, obj, *, start=0, format_index=None):
        self.image.assert_unchanged()
        identity = self.metadata(obj)
        try:
            view = self._content(obj, start, format_index)
        except RecordUnavailable as error:
            view = ObjectView(error.reason, str(error))
        except (ValueError, OSError) as error:
            view = ObjectView("error", f"Could not interpret this object. {error}")
        self.image.assert_unchanged()
        identity_names = {value.name for value in identity}
        guest = tuple(item for item in self.guest_catalog.properties_for(obj, self.browser)
                      if item.name not in identity_names) if self.guest_catalog else ()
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

    def search(self, query, include_source=False):
        if query.casefold().startswith("doc:"):
            pattern = query[4:].strip().casefold()
            if not pattern:
                return
            for link in self.browser.documents():
                path = link.path.casefold()
                if link.complete and (pattern in path or fnmatchcase(path, pattern)):
                    yield link.object, "Document path " + link.path
            return
        seen = set()
        for obj, reason in self.browser.search(query, source=include_source):
            seen.add(id(obj))
            yield obj, reason
        if "/" not in query and "(" not in query:
            needle = query.casefold()
            identities = dict.fromkeys(identity for catalog in (self.guest_catalog, self.outfile_catalog)
                                       if catalog for identity in catalog.entries)
            for library, name, family in identities:
                self.image._checkpoint()
                matches = (self.browser.libraries_by_name[name] if family == "*LIB" else
                           [obj for obj in self.browser.by_library[library]
                            if obj.name == name and obj.external_type_hint == family])
                if len(matches) != 1 or id(matches[0]) in seen:
                    continue
                obj = matches[0]
                if any(item.name in {"description", "object_attribute"}
                       and needle in str(item.value).casefold() for item in self.metadata(obj)):
                    yield obj, "OS/400 description or attribute"

    def _content(self, obj, start, format_index):
        if obj.is_member_cursor:
            return self.member(obj, start, format_index)
        if obj.type_code == "19/01":
            members = self.browser.members(obj)
            formats = self.browser.formats(obj)
            evidence = self.evidence("Recovered file and member relationships")
            properties = self.properties(evidence, ("member_count", "Members recovered", len(members), "integer"))
            rows, incomplete = [], False
            for index, ref in enumerate(formats, 1):
                self.image._checkpoint()
                fmt = ref.format_object
                try:
                    fields = self.image.read_format_fields(fmt)
                except (ValueError, OSError):
                    fields = ()
                title = fmt.name if sum(other.format_object.name == fmt.name for other in formats) == 1 else (
                    f"{fmt.name} (copy {index})")
                rows.extend((title, field.name, field.type_name, field.storage_length, field.decimal_positions)
                            for field in fields)
                if not fields:
                    incomplete = True
                    rows.append((title, "Unavailable", "", "", ""))
            table = (Table(("Record format", "Field", "Type", "Bytes", "Scale"), tuple(rows),
                           self.evidence("Saved record-format descriptors")) if rows else None)
            if table is None:
                return ObjectView("partial", "Saved field definitions could not be recovered.", properties)
            if incomplete:
                return ObjectView("partial", "Some saved field definitions could not be recovered.", properties, table=table)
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
                ("created", "Created", self.timestamp(info.created), "date"),
                ("source_change", "Source changed", self.timestamp(info.source_change), "date"))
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
                lines = tuple(SourceLine(record.sequence_display,
                                         record.source_date if record.source_date.isdecimal()
                                         and record.source_date != "000000" else None,
                                         record.text_raw.decode("cp037")) for record in source.records)
                return ObjectView("partial" if source.warning else "ready", source.warning,
                                  properties, text=text, evidence=evidence, export_kinds=("source",),
                                  source_lines=lines)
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
        fields = self.record_fields(reader, refs[format_index])
        if not fields:
            return ObjectView("unsupported", "This saved record format has no supported fields.",
                              properties, evidence=evidence, format_choices=names)
        window = reader.window(start)
        table = Table(("Record", *(field.name for field in fields)),
                      tuple((rec.ordinal, *(field_value(field, rec.data) for field in fields))
                            for rec in window.records if rec.ordinal and rec.status == 0x80),
                      self.evidence("Saved records interpreted with their recovered field format"),
                      ("Saved record ordinal", *(f"{field.type_name} · {field.storage_length} bytes"
                                                f" · scale {field.decimal_positions}" for field in fields)))
        notice = window.warning
        if window.records and not table.rows:
            notice = (notice + " No live entries on this page. Saved entries are available under Advanced records.").strip()
        advanced = Table(("Ordinal", "Saved status", "Original bytes"),
                         tuple((rec.ordinal, status_label(rec), rec.data.hex(" ")) for rec in window.records),
                         evidence)
        return ObjectView("partial" if notice else "ready", notice, properties,
                          table=table, evidence=evidence,
                          export_kinds=("records-csv", "records-json", "records-binary"),
                          format_choices=names, format_index=format_index,
                          next_record=window.stop if window.stop < window.readable_entries and window.stop > start else None,
                          advanced_table=advanced, previous_record=max(0, start - WINDOW_ENTRIES) if start else None)

    def record_fields(self, reader, reference):
        return decode_format_fields(self.prefix(reference.format_object, 65536),
                                    record_length=reader.layout.record_length)

    def find_record_page(self, obj, format_index, query, start):
        reader = self.browser.reader(obj)
        fields = self.record_fields(reader, self.browser.formats(obj)[format_index])
        match = self.browser.find_record(reader, fields, query, start=start, live_only=True)
        if match is not None:
            return match // WINDOW_ENTRIES * WINDOW_ENTRIES, match
