"""Read-only browser catalog, content and export over the storage API."""

from contextlib import contextmanager
from collections import defaultdict
import csv
import errno
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
import io
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

from as400_dasd import (RecoveredObject, SourceRecord, decode_standard_source_stream,
                        SOURCE_ENTRY_LENGTH, SOURCE_RECORD_DATA_LENGTH)
from as400_documents import (_dlo_export_pair, _load_qaosss14_anchor_records, _qaosss14_key_index,
                             _qaosss14_link_index, _qaosss14_object_info)
from as400_records import RecordReader, StorageCatalog, WINDOW_ENTRIES, field_value


@dataclass(frozen=True)
class SourceContent:
    records: tuple[SourceRecord, ...]
    warning: str


@dataclass(frozen=True)
class DocumentLink:
    object: RecoveredObject
    path: str
    complete: bool
    evidence: str


class Browser:
    """Build lookup tables once. Content methods use the open DiskSet session."""

    def __init__(self, disks):
        self.disks = disks
        self.inventory = disks.inventory
        self.segments = disks.segments
        self.by_library = defaultdict(list)
        self.by_file = defaultdict(list)
        self.by_address = defaultdict(list)
        self.libraries_by_name = defaultdict(list)
        self.libraries_by_address = {}
        for library in self.inventory.libraries:
            self.libraries_by_name[library.name].append(library)
            self.libraries_by_address[library.segment.virtual_address] = library
        self.catalog = StorageCatalog(self.inventory, self.segments)
        self._member_info = {}
        self._formats = {}
        self._links = None
        for obj in self.inventory.objects:
            self.by_library[obj.library_name].append(obj)
            self.by_address[obj.object_address.key].append(obj)
            if obj.type_code == "19/01":
                self.by_file[obj.epa.context.key, obj.name].append(obj)
        self._members = defaultdict(list)
        for member in self.inventory.members():
            self._members[member.epa.context.key, member.member_file_name].append(member)

    def library_objects(self, library):
        objects = self.by_library.get(library.name, ())
        if len(self.libraries_by_name[library.name]) == 1:
            return objects
        # A name shared by multiple contexts is ambiguous. Preserve targets
        # whose complete EPA context pointer identifies this exact library.
        return [obj for obj in objects if obj.epa.context.key == library.object_address.key]

    def members(self, file):
        if self.by_file[file.epa.context.key, file.name] != [file]:
            return ()
        return tuple(self._members.get((file.epa.context.key, file.name), ()))

    def member_info(self, member):
        if member.object_address.key not in self._member_info:
            self._member_info[member.object_address.key] = self.disks.read_member_info(member)
        return self._member_info[member.object_address.key]

    def formats(self, obj):
        if obj.is_member_cursor:
            matches = self.by_file[obj.epa.context.key, obj.member_file_name]
            if len(matches) != 1:
                return ()
            obj = matches[0]
        if obj.object_address.key not in self._formats:
            self._formats[obj.object_address.key] = tuple(
                self.disks.file_format_references(obj, self.inventory))
        return self._formats[obj.object_address.key]

    def reader(self, member):
        self.disks.assert_unchanged()
        return RecordReader(self.disks, self.inventory, self.segments, member, self.catalog)

    def source(self, member, reader=None, *, max_entries=None):
        reader = reader or self.reader(member)
        if (reader.layout.record_length != SOURCE_RECORD_DATA_LENGTH
                or reader.layout.entry_length != SOURCE_ENTRY_LENGTH):
            return None
        initial = reader.window()
        if not initial.records:
            return None
        first = initial.records[0]
        default = bytes([first.status]) + first.data
        records = []
        warning = initial.warning
        count = 0
        stop = reader.readable_entries if max_entries is None else min(reader.readable_entries, max_entries)
        for start in range(0, stop, WINDOW_ENTRIES):
            self.disks._checkpoint()
            window = initial if start == 0 else reader.window(start)
            warning = window.warning or warning
            entries = window.records[:stop - start]
            if start == 0:
                entries = entries[1:]
            count += len(entries)
            raw = b"".join(bytes([record.status]) + record.data for record in entries)
            parsed = decode_standard_source_stream(default + raw)
            if parsed:
                records.extend(replace(record, ordinal=start + record.ordinal - (start != 0))
                               for record in parsed.records)
        self.disks.assert_unchanged()
        if not records:
            return None
        if stop < reader.readable_entries:
            warning = f"{warning} Source preview covers the first {stop:,} saved entries.".strip()
        if len(records) != count:
            warning = f"{warning} {count - len(records):,} entries failed source validation or were default entries.".strip()
        return SourceContent(tuple(records), warning)

    def search(self, query, *, source=False, limit=1000):
        """Yield (object, match reason), optionally looking inside safe source records."""
        needle = query.strip().casefold()
        if not needle:
            return
        matches = 0
        qualified_query = "/" in needle or "(" in needle
        generic = "*" in needle or "?" in needle
        for obj in self.inventory.objects:
            self.disks._checkpoint()
            values = [obj.name, obj.library_name or "", obj.external_type_hint or "", obj.type_code]
            if obj.is_member_cursor:
                qualified = f"{obj.member_file_name}({obj.member_name})"
                values.extend([obj.member_file_name, obj.member_name, qualified])
            else:
                qualified = obj.name
            if obj.library_name:
                values.append(f"{obj.library_name}/{qualified}")
            def match(value):
                folded = value.casefold()
                return folded == needle or (fnmatchcase(folded, needle) if generic else needle in folded)
            if qualified_query:
                values = [qualified, f"{obj.library_name}/{qualified}" if obj.library_name else ""]
                if obj.is_member_cursor and "(" not in needle:
                    continue
            if obj.is_member_cursor and not qualified_query and not any(match(value) for value in values):
                try:
                    info = self.member_info(obj)
                except (ValueError, OSError):
                    info = None
                if info:
                    values.append(info.text)
            if any(match(value) for value in values):
                reason = "Name, type, library or description"
            elif source and obj.is_member_cursor:
                try:
                    data = self.source(obj)
                except (ValueError, OSError):
                    continue
                found = next((record for record in data.records if needle in record.text.casefold()), None) if data else None
                if found is None:
                    continue
                reason = f"Source sequence {found.sequence_display}"
            else:
                continue
            yield obj, reason
            matches += 1
            if matches == limit:
                break
        self.disks.assert_unchanged()

    def find_record(self, reader, fields, query, *, start=0, live_only=False):
        """Find the next saved ordinal using decoded values or raw hex."""
        wanted = query.strip().casefold()
        if not wanted:
            return None
        compact = wanted.replace(" ", "")
        for offset in range(max(0, start), reader.readable_entries, WINDOW_ENTRIES):
            self.disks._checkpoint()
            for entry in reader.window(offset).records:
                if live_only and (entry.ordinal == 0 or entry.status != 0x80):
                    continue
                if compact in entry.data.hex() or any(
                    wanted in str(field_value(field, entry.data)).casefold() for field in fields
                ):
                    return entry.ordinal
        return None

    def journal_links(self, obj):
        from as400_journals import (
            READ_LIMIT, RECEIVER_PARENT_AT, RECEIVER_READ_LIMIT,
            decode_journal_receiver_addresses, decode_receiver_saved_journal_address,
        )
        from as400_records import read_range

        if obj.type_code == "09/01":
            prefix = read_range(self.disks, obj.segment, 0, READ_LIMIT)
            slots = [(slot.offset, slot.address, "07/01") for slot in
                     decode_journal_receiver_addresses(prefix, type_code=obj.type_code)]
        elif obj.type_code == "07/01":
            prefix = read_range(self.disks, obj.segment, 0, RECEIVER_READ_LIMIT)
            address = decode_receiver_saved_journal_address(prefix, type_code=obj.type_code)
            slots = [(RECEIVER_PARENT_AT, address, "09/01")]
        else:
            raise ValueError("A recovered journal or receiver is required")
        return tuple((offset, address, tuple(candidate for candidate in self.by_address.get(address.key, ())
                                            if candidate.type_code == expected and not address.is_null))
                     for offset, address, expected in slots)

    def documents(self):
        if self._links is not None:
            return self._links
        _, _, records = _load_qaosss14_anchor_records(self.disks, self.inventory, self.segments)
        keys, parents = _qaosss14_key_index(records), _qaosss14_link_index(records)
        links = []
        for obj in self.by_library["QDOC"]:
            self.disks._checkpoint()
            if obj.type_code not in ("19/0E", "19/12"):
                continue
            info = _qaosss14_object_info(self.disks, obj, records, key_index=keys, link_index=parents)
            links.append(DocumentLink(obj, info["anchor_path"], info["path_complete"],
                                      info["error"] or "Saved QAOSSS14 binary anchor keys"))
        self.disks.assert_unchanged()
        self._links = tuple(links)
        return self._links

    def document(self, obj):
        self.disks.assert_unchanged()
        doc, companion, error = _dlo_export_pair(self.inventory, obj)
        if error or doc is None or companion is None:
            raise ValueError(error or "Document companion unavailable")
        matches = [candidate for candidate in self.by_library["QDOC"]
                   if candidate.type_code == "19/0E" and candidate.name == doc.name]
        if len(matches) != 1:
            raise ValueError("QDOC identity is ambiguous")
        info, payload = self.disks.read_document_byte_string(companion, self.segments)
        self.disks.assert_unchanged()
        return info, payload

    def export(self, obj, kind, destination, *, format_obj=None, source_set="", target_release=None,
               source_members=None):
        """Create a new, private directory containing extracted content and its manifest."""
        destination = Path(destination).absolute()
        parent = destination.parent.resolve(strict=True)
        if parent != destination.parent:
            raise ValueError("Choose an export directory with a canonical parent path")
        if any(unit.spec.path and destination == Path(unit.spec.path).absolute()
               for unit in self.disks.units):
            raise ValueError("The export target is an image path")
        fingerprints = self.disks.fingerprints()
        exported = []
        bulk = kind == "sources"
        candidates = (self.members(obj) if obj.type_code == "19/01"
                      else [member for member in self.library_objects(obj) if member.is_member_cursor]) if bulk else [obj]
        if source_members is not None:
            if not bulk or any(member not in candidates for member in source_members):
                raise ValueError("The selected members must belong to the exported file or library")
            candidates = tuple(member for member in candidates if member in source_members)
        with private_export(destination) as directory:
            for member in candidates:
                self.disks._checkpoint()
                try:
                    payloads, details = self._export_content(member, "source" if bulk else kind, format_obj)
                except (OSError, ValueError) as exc:
                    if not bulk:
                        raise
                    exported.append(dict(object=member.name, issue=str(exc)))
                    continue
                stem = re.sub(r"[^A-Za-z0-9_.-]", "_", member.name).strip(".") or "object"
                for suffix, payload in payloads.items():
                    name = f"{stem}-{member.segment.virtual_address:012X}.{suffix}"
                    path = directory / name
                    if callable(payload):
                        with path.open("xb") as output:
                            payload(output)
                    else:
                        with path.open("xb") as output:
                            output.write(payload)
                exported.append(dict(library=member.library_name, object=member.name,
                                     file=member.member_file_name or None, member=member.member_name or None,
                                     primary_extents=self.disks.provenance(member.segment), **details))
            self.disks.assert_unchanged()
            if not any("encoding" in row for row in exported):
                raise ValueError("No selected member contained validated source records")
            images = [dict(unit=unit.spec.unit, name=Path(unit.spec.path).name if unit.spec.path else None,
                           container=unit.container or None, sectors=unit.sector_count,
                           sha256=fingerprints[unit.spec.unit]) for unit in self.disks.units]
            manifest = dict(source=source_set, release=self.disks.release, target_release=target_release,
                            disks=images, disk_set_issues=self.disks.issues,
                            completeness="Recovered content only; system-wide completeness is unverified",
                            extraction_kind=kind, entries=exported)
            (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        return destination

    def _export_content(self, obj, kind, format_obj):
        if kind == "source":
            source = self.source(obj)
            if source is None:
                raise ValueError("No validated standard source records")
            rows = [dict(ordinal=r.ordinal, status=r.status, sequence=r.sequence, date=r.source_date,
                         original_hex=(r.sequence_raw + r.date_raw + r.text_raw).hex()) for r in source.records]
            text = "".join(r.text_raw.decode("cp037") + "\n" for r in source.records)
            return {"txt": text.encode(), "records.json": json.dumps(rows, indent=2).encode()}, dict(
                encoding="CP037 decoded to UTF-8, with 80 columns and trailing spaces preserved",
                record_length=SOURCE_RECORD_DATA_LENGTH,
                limitation="Default and unvalidated entries excluded. " + source.warning)
        if kind == "document":
            _, data = self.document(obj)
            return {"bin": data}, dict(encoding="Original DOCBSS bytes", limitation="Observed companion naming")
        if kind not in ("csv", "json", "bin"):
            raise ValueError("Unknown extraction format")
        reader = self.reader(obj)
        valid = [ref.format_object for ref in self.formats(obj)]
        if format_obj is not None and format_obj not in valid:
            raise ValueError("Selected record format has no recovered FCB evidence")
        fields = (self.disks.read_format_fields(format_obj, record_length=reader.layout.record_length)
                  if format_obj else ())
        if kind == "csv" and not fields:
            raise ValueError("Choose an available record format for CSV export")
        if format_obj and not fields:
            raise ValueError("Selected format did not yield a compatible field layout")
        details = dict(encoding="Raw bytes and CP037 character interpretation",
                       format=format_obj.name if format_obj else None,
                       record_length=reader.layout.record_length,
                       limitation="All readable saved entries include ordinal 0 and deleted hints. " + reader.warning)
        return {kind: lambda output: self._write_records(output, reader, fields, kind)}, details

    def _write_records(self, output, reader, fields, kind):
        if kind == "csv":
            row_buffer = io.StringIO()
            writer = csv.writer(row_buffer)
            writer.writerow(["Ordinal", "Status", *(field.name for field in fields), "Raw record"])
            output.write(row_buffer.getvalue().encode())
        elif kind == "json":
            output.write(b"[\n")
        first = True
        for start in range(0, reader.readable_entries, WINDOW_ENTRIES):
            self.disks._checkpoint()
            page = reader.window(start)
            if len(page.records) != page.stop - page.start:
                raise ValueError(page.warning or "Could not read the complete requested record window")
            for record in page.records:
                raw = record.data.hex()
                values = [field_value(field, record.data) for field in fields]
                if kind == "bin":
                    output.write(bytes([record.status]) + record.data + record.extra_raw)
                elif kind == "json":
                    if not first:
                        output.write(b",\n")
                    output.write(json.dumps(dict(ordinal=record.ordinal, status=record.status, raw_hex=raw,
                                                 extra_hex=record.extra_raw.hex(), fields=list(zip((field.name for field in fields), values)))).encode())
                else:
                    row_buffer.seek(0)
                    row_buffer.truncate()
                    writer.writerow([record.ordinal, f"{record.status:02X}", *values, raw])
                    output.write(row_buffer.getvalue().encode())
                first = False
        if kind == "json":
            output.write(b"\n]\n")


@contextmanager
def private_export(destination):
    """Stage privately and reserve the result name with an exclusive mkdir."""
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"Export destination already exists: {destination}")
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".as400-export-") as work:
        staged = Path(work)
        yield staged
        destination.mkdir(mode=0o700)
        placed = []
        try:
            for item in staged.iterdir():
                output = destination / item.name
                try:
                    output.hardlink_to(item)
                except OSError as exc:
                    if exc.errno not in (errno.EPERM, errno.EOPNOTSUPP, errno.EXDEV):
                        raise
                    with item.open("rb") as source, output.open("xb") as target:
                        placed.append((output, os.fstat(target.fileno())))
                        shutil.copyfileobj(source, target)
                else:
                    placed.append((output, item.stat()))
        except BaseException:
            for output, original in placed:
                try:
                    current = output.lstat()
                except FileNotFoundError:
                    continue
                if os.path.samestat(original, current):
                    output.unlink()
            try:
                destination.rmdir()
            except OSError:
                pass
            raise
