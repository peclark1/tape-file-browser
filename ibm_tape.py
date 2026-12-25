"""Read-only catalog of IBM CP037 standard-labeled tape sections.

The raw TapeImage remains the authority for records, marks and offsets.
Recognition is intentionally limited to standalone 80-byte label records.
No save-stream content, split-record reconstruction or label editing.
"""
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from functools import cached_property
import re

from tape_formats import TapeImage, TapeFile


def _number(text):
    return int(text) if text and text.isascii() and text.isdecimal() else None


@dataclass(frozen=True)
class IBMLabel:
    kind: str
    raw_hex: str
    text: str
    raw_section: int
    record: int
    image_offset: int
    error: bool


@dataclass
class IBMFile:
    ordinal: int
    name: str
    volume: str
    volume_set: str
    section: int | None
    sequence: int | None
    creation_raw: str
    expiration_raw: str
    block_format: str | None
    block_length: int | None
    record_length: int | None
    header_index: int
    data_index: int | None = None
    trailer_index: int | None = None
    trailer_kind: str | None = None
    declared_blocks: int | None = None
    observed_records: int = 0
    data_bytes: int = 0
    error_records: int = 0
    label_errors: int = 0
    issues: list[str] = field(default_factory=list)
    labels: list[IBMLabel] = field(default_factory=list)

    @property
    def status(self):
        if self.trailer_index is None or self.data_index is None:
            return "incomplete"
        if self.issues:
            return "structural warning"
        if self.trailer_kind == "EOV1":
            return "continuation"
        return "complete section"

    @property
    def capture_status(self):
        return "suspect" if self.error_records or self.label_errors else "no flagged records"

    def summary(self):
        seq = "?" if self.sequence is None else str(self.sequence)
        sec = "?" if self.section is None else str(self.section)
        count = "?" if self.declared_blocks is None else str(self.declared_blocks)
        return (f"{self.ordinal}: {self.name or '(unnamed)'}  seq {seq} sec {sec}"
                f" | {self.observed_records}/{count} records | {self.data_bytes:,} B"
                f" | {self.status} | {self.capture_status}")

    def to_dict(self):
        return dict(asdict(self), status=self.status, capture_status=self.capture_status)


@dataclass
class IBMCatalog:
    files: list[IBMFile] = field(default_factory=list)
    volumes: list[IBMLabel] = field(default_factory=list)
    unassigned_sections: list[int] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @cached_property
    def section_map(self):
        result = {}
        for item in self.files:
            for role, index in (("header", item.header_index), ("data", item.data_index),
                                ("trailer", item.trailer_index)):
                if index is not None:
                    result[index] = (item, role)
        return result

    def section_description(self, raw_index):
        match = self.section_map.get(raw_index)
        if not match:
            return ""
        item, role = match
        return f"{item.name or '(unnamed)'} [{role}] seq {item.sequence if item.sequence is not None else '?'}"

    def lines(self):
        lines = [f"IBM labeled sections: {len(self.files)}",
                 "Counts are observed physical records / trailer-declared blocks.",
                 "Capture status is not proof of valid or restorable saved contents.", ""]
        if not self.files:
            lines.append("No supported IBM labeled files detected; use raw tape sections.")
        for item in self.files:
            lines.append(item.summary())
            lines.append(f"    Raw sections H={item.header_index} D={item.data_index} T={item.trailer_index}")
            lines.extend(f"    Warning: {issue}" for issue in item.issues)
        if self.unassigned_sections:
            lines.append("Unassigned raw sections: " + ", ".join(map(str, self.unassigned_sections)))
        lines.extend("Warning: " + w for w in self.warnings)
        return lines

    def to_dict(self):
        return {"schema_version": 1, "files": [f.to_dict() for f in self.files],
                "volumes": [asdict(v) for v in self.volumes],
                "unassigned_sections": self.unassigned_sections, "warnings": self.warnings}


def _labels(image: TapeImage, section: TapeFile):
    # A section is label-like only if every record is a full 80-byte label.
    # Do not scan all data records or search arbitrary payload text for HDR1.
    if not section.records or any(r.length != 80 for r in section.records):
        return []
    result = []
    for r in section.records:
        data = image.read_record(r)
        text = data.decode("cp037")
        if not re.fullmatch(r"(VOL[0-9]|HDR[0-9]|EOF[0-9]|EOV[0-9]|UHL[0-9]|UTL[0-9])", text[:4]):
            return []
        if not all(c.isprintable() for c in text):
            return []
        result.append(IBMLabel(text[:4], data.hex(), text, section.number,
                               r.number, r.image_offset, r.error))
    return result


def _classify(labels):
    kinds = [l.kind for l in labels]
    if kinds and kinds[0] == "VOL1":
        kinds = kinds[1:]
    if kinds and kinds[0] == "HDR1" and all(k.startswith(("HDR", "UHL")) for k in kinds):
        return "header"
    if kinds and kinds[0] in ("EOF1", "EOV1") and all(
        k.startswith((kinds[0][:3], "UTL")) for k in kinds
    ):
        return "trailer"
    return "other"


def _one(labels, kind):
    found = [l for l in labels if l.kind == kind]
    return found[0] if len(found) == 1 else None


def catalog_ibm(image: TapeImage) -> IBMCatalog:
    """Build an evidence-labeled catalog; never modify the image."""
    catalog = IBMCatalog()
    # Cache label-only section probes; raw files stay intact.
    labels = [_labels(image, section) for section in image.files]
    roles = [_classify(ls) for ls in labels]
    volume = ""
    used = set()
    i = 0
    while i < len(labels):
        ls = labels[i]
        for v in ls:
            if v.kind == "VOL1":
                catalog.volumes.append(v)
                volume = v.text[4:10].strip()
                if v.error:
                    catalog.warnings.append(f"Volume label in raw section {i} has an error flag")
        if roles[i] != "header":
            if roles[i] == "trailer":
                catalog.warnings.append(f"Orphan trailer in raw section {i}")
            i += 1
            continue
        hdr = _one(ls, "HDR1")
        if hdr is None:
            catalog.warnings.append(f"Ambiguous HDR1 in raw section {i}")
            i += 1
            continue
        h = hdr.text
        h2 = _one(ls, "HDR2")
        item = IBMFile(len(catalog.files)+1, h[4:21].strip(), volume,
                       h[21:27].strip(), _number(h[27:31]), _number(h[31:35]),
                       h[41:47], h[47:53], h2.text[4] if h2 else None,
                       _number(h2.text[5:10]) if h2 else None,
                       _number(h2.text[10:15]) if h2 else None, i, labels=list(ls))
        catalog.files.append(item)
        used.add(i)
        if not item.name or item.sequence is None or item.section is None or not item.sequence or not item.section:
            item.issues.append("Invalid HDR1 name, section or sequence")
        if h2 is None:
            item.issues.append("Missing or ambiguous HDR2")
        if i >= image.tape_mark_count:
            item.issues.append("Missing header tape mark")
        if i+1 < len(labels) and roles[i+1] == "other" and not labels[i+1]:
            d = image.files[i+1]
            item.data_index = i+1
            used.add(i+1)
            item.observed_records = len(d.records)
            item.data_bytes = d.total_bytes
            item.error_records = d.errors
            if i+1 >= image.tape_mark_count:
                item.issues.append("Missing data tape mark")
            if i+2 < len(labels) and roles[i+2] == "trailer":
                t = labels[i+2]
                kind = t[0].kind
                tr = _one(t, kind)
                item.trailer_index = i+2
                item.trailer_kind = kind
                used.add(i+2)
                item.labels.extend(t)
                if tr is None:
                    item.issues.append("Ambiguous trailer")
                else:
                    tail = tr.text
                    item.declared_blocks = _number(tail[54:60])
                    if h[4:54] != tail[4:54]:
                        item.issues.append("HDR1/trailer identity or attributes differ")
                    if item.declared_blocks is None or item.declared_blocks != item.observed_records:
                        item.issues.append("Trailer block count differs from observed records or is invalid")
                trailer2 = _one(t, kind[:3]+"2")
                if trailer2 is None:
                    item.issues.append("Missing or ambiguous trailer label 2")
                elif h2 and h2.text[4:] != trailer2.text[4:]:
                    item.issues.append("HDR2/trailer label 2 attributes differ")
                if i+2 >= image.tape_mark_count:
                    item.issues.append("Missing trailer tape mark")
                i += 2
            else:
                item.issues.append("Missing recognized trailer")
                i += 1
        else:
            item.issues.append("Missing or ambiguous data section")
        item.label_errors = sum(label.error for label in item.labels)
        i += 1
    catalog.unassigned_sections = [f.number for f in image.files if f.number not in used]
    if image.gaps:
        catalog.warnings.append(f"{len(image.gaps)} SIMH gap markers; inspect raw image")
    return catalog


def browse_catalog(image: TapeImage) -> IBMCatalog:
    """Keep raw navigation available if a catalog probe fails after opening."""
    try:
        return catalog_ibm(image)
    except (OSError, ValueError) as exc:
        return IBMCatalog(unassigned_sections=[f.number for f in image.files],
                          warnings=[f"Catalog probe failed: {exc}"])


def extraction_block_reason(image: TapeImage, catalog: IBMCatalog, item: IBMFile) -> str | None:
    """UI and writer share the same conservative label/structure preflight."""
    if item.status != "complete section" or item.section != 1:
        return "Extraction requires an unambiguous complete section 1 with EOF"
    if item.error_records or item.label_errors or image.gaps:
        return "Extraction refuses flagged records or images with gap markers"
    if len(catalog.volumes) != 1 or catalog.volumes[0].error:
        return "Extraction requires exactly one unflagged VOL1 label"
    if catalog.volumes[0].raw_section > item.header_index:
        return "Volume label does not precede selected header"
    return None


def extract_ibm_file(image: TapeImage, ordinal: int, output_path: str) -> dict:
    """Write a verified standalone SIMH derivative retaining original labels.

    Only structurally complete, unflagged EOF sections on a single-volume
    image are eligible. No sequence renumbering, continuation reconstruction,
    or assertions of restore compatibility. Reject all SIMH gaps.
    """
    import hashlib
    import os
    from pathlib import Path
    import struct
    import tempfile

    from tape_formats import EOM, TMK, SIMH_MAX_RECORD, open_tape_image

    def digest(path):
        with open(path, "rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()

    source_hash = digest(image.path)
    # Re-index after hashing; avoid using a potentially stale UI index.
    image = open_tape_image(image.path)
    catalog = catalog_ibm(image)
    matches = [f for f in catalog.files if f.ordinal == ordinal]
    if len(matches) != 1:
        raise ValueError(f"No IBM catalog entry {ordinal}")
    item = matches[0]
    reason = extraction_block_reason(image, catalog, item)
    if reason:
        raise ValueError(reason)
    volume = catalog.volumes[0]
    dest = Path(output_path).expanduser().absolute()
    if dest.suffix.lower() != ".tap":
        raise ValueError("Extraction output must end in .tap")
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(f"Output already exists: {dest}")
    # Copy original labels, including VOL1, with unchanged block boundaries.
    # If VOL1 is in a different section, prepend its exact 80 bytes.
    sections = [image.files[n].records for n in
                (item.header_index, item.data_index, item.trailer_index)]
    if volume.raw_section != item.header_index:
        vr = image.files[volume.raw_section].records[volume.record-1]
        sections[0] = [vr, *sections[0]]
    hashes = []
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=dest.parent, prefix=f".{dest.name}.",
                                         suffix=".tap", delete=False) as handle:
            temp_path = handle.name
            for section in sections:
                section_hashes = []
                for record in section:
                    data = image.read_record(record)
                    if record.error or not 0 < len(data) <= SIMH_MAX_RECORD:
                        raise ValueError("Record cannot be copied losslessly into SIMH")
                    word = struct.pack("<I", len(data))
                    handle.write(word)
                    handle.write(data)
                    if len(data) & 1:
                        handle.write(b"\x00")
                    handle.write(word)
                    section_hashes.append(hashlib.sha256(data).hexdigest())
                handle.write(struct.pack("<I", TMK))
                hashes.append(section_hashes)
            # Explicit terminal double tape mark and EOM for the derivative.
            handle.write(struct.pack("<II", TMK, EOM))
            handle.flush()
            os.fsync(handle.fileno())
        derived = open_tape_image(temp_path)
        observed = catalog_ibm(derived)
        if (len(observed.files) != 1 or observed.files[0].status != "complete section"
                or observed.files[0].sequence != item.sequence or derived.tape_mark_count != 4
                or not derived.eom_found or derived.total_errors or derived.gaps
                or len(derived.files) != 4 or derived.files[3].records):
            raise ValueError("Derived tape failed structural validation")
        actual = [[hashlib.sha256(derived.read_record(r)).hexdigest() for r in f.records]
                  for f in derived.files[:3]]
        if hashes != actual or digest(image.path) != source_hash:
            raise ValueError("Derived payload mismatch or source changed during extraction")
        output_hash = digest(temp_path)
        # Atomic no-clobber publication. Existing file, hardlink or symlink fails.
        os.link(temp_path, dest)
    finally:
        if temp_path is not None:
            os.unlink(temp_path)
    return {"schema_version": 1, "source": image.path, "source_sha256": source_hash,
            "output": str(dest), "output_sha256": output_hash,
            "entry": item.to_dict(), "record_sha256_by_section": hashes,
            "verified": True, "warnings": [
                "Standalone derivative with original labels and a new terminal mark/EOM.",
                "Original IBM sequence is preserved; restore compatibility is not verified.",
                "Original archive framing/padding is not reproduced."]}


def compare_ibm_files(left_image: TapeImage, left_ordinal: int,
                      right_image: TapeImage, right_ordinal: int) -> dict:
    """Compare explicitly selected data streams, not guessed name matches."""
    import hashlib
    def select(image, ordinal):
        matches = [f for f in catalog_ibm(image).files if f.ordinal == ordinal]
        if len(matches) != 1 or matches[0].data_index is None:
            raise ValueError(f"No IBM catalog entry {ordinal} with a data section")
        return matches[0]
    a, b = select(left_image, left_ordinal), select(right_image, right_ordinal)
    ar, br = left_image.files[a.data_index].records, right_image.files[b.data_index].records
    different = []
    for idx, (x, y) in enumerate(zip(ar, br), 1):
        if (x.length != y.length or x.error != y.error or
            hashlib.sha256(left_image.read_record(x)).digest() !=
            hashlib.sha256(right_image.read_record(y)).digest()):
            different.append(idx)
    return {"left_path": left_image.path, "right_path": right_image.path,
            "left": a.to_dict(), "right": b.to_dict(), "different_record_positions": different,
            "left_extra_records": max(0, len(ar)-len(br)),
            "right_extra_records": max(0, len(br)-len(ar)),
            "data_equivalent": not different and len(ar)==len(br),
            "warning": "Positional data-record comparison only; labels, provenance, structural validity and restore compatibility are separate."}


@dataclass(frozen=True)
class IBMRecordRef:
    """Raw record coordinate for one selectable IBM-file record."""
    role: str
    section: int
    record: int


def ibm_record_refs(image: TapeImage, item: IBMFile) -> list[IBMRecordRef]:
    """Expose header, data and trailer in physical order without reading payloads."""
    return [IBMRecordRef(role, index, record.number)
            for role, index in (("Header", item.header_index),
                                ("Data", item.data_index),
                                ("Trailer", item.trailer_index))
            if index is not None
            for record in image.files[index].records]


def ibm_file_columns(item: IBMFile) -> tuple[str, ...]:
    """Separate display columns; ordinals and sequence numbers are distinct."""
    return (str(item.sequence) if item.sequence is not None else "?",
            item.name or "(unnamed)", f"{item.observed_records:,}",
            f"{item.data_bytes:,}", item.capture_status,
            item.status, str(item.section) if item.section is not None else "?")


def legacy_label_date(raw: str) -> str | None:
    """Interpret only the historical blank-century YYDDD form as 19YY.

    Preserve raw bytes; do not guess other century indicators or special dates.
    """
    if not re.fullmatch(r" [0-9]{5}", raw):
        return None
    year, day = 1900 + int(raw[1:3]), int(raw[3:])
    if not 1 <= day <= 366:
        return None
    value = date(year, 1, 1) + timedelta(days=day - 1)
    return value.isoformat() if value.year == year else None


def ibm_file_details(item: IBMFile) -> str:
    """Detailed metadata with raw fields and explicit capture limitations."""
    lines = [f"File:              {item.name or '(unnamed)'}",
             f"Catalog entry:     {item.ordinal}",
             f"IBM sequence:      {item.sequence}",
             f"IBM section:       {item.section}",
             f"Volume ID:         {item.volume or '(unknown)'}",
             f"Volume set:        {item.volume_set or '(unknown)'}",
             f"Created (raw):     {item.creation_raw!r}" + (
                 f"  ({legacy_label_date(item.creation_raw)}, legacy 19YY)"
                 if legacy_label_date(item.creation_raw) else ""),
             f"Expires (raw):     {item.expiration_raw!r}",
             f"Block format:      {item.block_format}",
             f"Block length:      {item.block_length}",
             f"Record length:     {item.record_length}",
             f"Observed records:  {item.observed_records:,}",
             f"Declared blocks:   {item.declared_blocks}",
             f"Data bytes:        {item.data_bytes:,}",
             f"Flagged records:   {item.error_records} data, {item.label_errors} label",
             f"Structure:         {item.status}",
             f"Capture:           {item.capture_status}",
             f"Raw sections:      H={item.header_index} D={item.data_index} T={item.trailer_index}",
             f"Trailer type:      {item.trailer_kind or '(missing)'}"]
    if item.section is not None and item.section > 1:
        lines.append("Later-volume section: preceding-volume dependencies have not been resolved.")
    lines.extend(f"Warning: {issue}" for issue in item.issues)
    lines.extend(["", "Original label records (CP037):"])
    lines.extend(f"  {label.kind} section {label.raw_section}, record {label.record}: {label.text}"
                 for label in item.labels)
    lines.extend(["", "Open Browse Records to inspect individual record contents.",
                  "Capture status is not proof of saved-content integrity or restore compatibility."])
    return "\n".join(lines)


def matching_ibm_files(name: str, catalogs: list[IBMCatalog]) -> list[tuple[int, IBMFile]]:
    """Return all exact named candidates, including duplicates and suspect sections."""
    if not name:
        return []
    return [(index, item) for index, catalog in enumerate(catalogs)
            for item in catalog.files if item.name == name]


def extract_ibm_file_with_report(image: TapeImage, ordinal: int, output_path: str) -> dict:
    """GUI convenience: keep the verified report next to the new image, no clobber."""
    import json
    import os
    from pathlib import Path
    import tempfile

    report_path = Path(str(Path(output_path).expanduser().absolute()) + ".extraction.json")
    if report_path.exists() or report_path.is_symlink():
        raise FileExistsError(f"Provenance report already exists: {report_path}")
    report = extract_ibm_file(image, ordinal, output_path)
    temp_path = None
    try:
        report["report_path"] = str(report_path)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=report_path.parent,
                                         prefix=f".{report_path.name}.", delete=False) as handle:
            temp_path = handle.name
            json.dump(report, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temp_path, report_path)
    except OSError as exc:
        # The tape is already independently verified and published. Report that
        # success separately from the failed sidecar; keep JSON in the UI.
        report.pop("report_path", None)
        report["report_write_error"] = str(exc)
    finally:
        if temp_path is not None:
            os.unlink(temp_path)
    return report


@dataclass(frozen=True)
class TapeMapSegment:
    """One selectable extent; coordinates refer to the original raw sections."""
    name: str
    sections: tuple[int, ...]
    ibm_index: int | None
    payload_bytes: int
    records: int
    status: str
    details: str = ""

    @property
    def tooltip(self):
        return (f"{self.name} — {self.payload_bytes:,} captured bytes, {self.records:,} records\n"
                f"Raw sections: {', '.join(map(str, self.sections))}\n{self.details or self.status}")


def tape_map_segments(image: TapeImage, catalog: IBMCatalog, named: bool) -> list[TapeMapSegment]:
    """Represent every raw section once, including unassigned and empty sections.

    Named mode groups only contiguous catalog sections, never separate volumes.
    Counts include captured label bytes; framing, tape marks and gaps have no
    payload width. Capture flags take precedence over structural classification.
    """
    result = []
    i = 0
    while i < len(image.files):
        match = catalog.section_map.get(i)
        item = match[0] if match else None
        indexes = (i,)
        if named and item and item.header_index == i:
            candidate = tuple(n for n in (item.header_index, item.data_index,
                                          item.trailer_index) if n is not None)
            if candidate == tuple(range(i, i + len(candidate))):
                indexes = candidate
        raw = [image.files[n] for n in indexes]
        if any(f.errors for f in raw) or (item and (item.error_records or item.label_errors or item.issues
                                                   or item.status == "incomplete")):
            status = "warning"
        elif item and item.trailer_kind == "EOV1":
            status = "continuation"
        elif item:
            status = "complete"
        else:
            status = "unclassified"
        name = (item.name or "(unnamed)") if named and item else f"Section {i}"
        if not named and match:
            name += f" · {item.name} [{match[1]}]"
        result.append(TapeMapSegment(name, indexes, item.ordinal - 1 if named and item else None,
                                     sum(f.total_bytes for f in raw),
                                     sum(len(f.records) for f in raw), status,
                                     (f"IBM sequence {item.sequence}, section {item.section} · "
                                      f"{item.status} · {item.capture_status}" if item else
                                      "Flagged raw records" if status == "warning" else "Unclassified raw section")))
        i += len(indexes)
    return result


def tape_map_widths(segments: list[TapeMapSegment], available: int, equal: bool,
                    minimum: int = 28, spacing: int = 2) -> list[int]:
    """Pixel apportionment with a selectable minimum and scrolling on overflow."""
    n = len(segments)
    if not n:
        return []
    budget = max(n * minimum, available - spacing * (n - 1))
    weights = [1 if equal else max(0, seg.payload_bytes) for seg in segments]
    if not any(weights):
        weights = [1] * n
    widths = [0] * n
    pending = list(range(n))
    remaining = budget
    # Clamp tiny extents first and distribute the remaining space by weight.
    while pending:
        total = sum(weights[i] for i in pending)
        if not total:
            for i in pending:
                widths[i] = remaining // len(pending)
            break
        small = [i for i in pending if remaining * weights[i] < minimum * total]
        if not small:
            for i in pending:
                widths[i] = remaining * weights[i] // total
            break
        for i in small:
            widths[i] = minimum
            remaining -= minimum
        pending = [i for i in pending if not widths[i]]
    for i in range(budget - sum(widths)):
        widths[i % n] += 1
    return widths


@dataclass(frozen=True)
class VolumeFilePart:
    """An IBM catalog entry in a user-ordered input image."""
    volume_index: int
    item: IBMFile


@dataclass
class VolumeFile:
    parts: list[VolumeFilePart] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def status(self):
        if self.warnings or any(p.item.issues or p.item.status == "incomplete"
                                for p in self.parts):
            return "unresolved structure"
        if self.parts[-1].item.trailer_kind != "EOF1":
            return "missing continuation"
        return "complete chain" if len(self.parts) > 1 else "complete section"

    @property
    def capture_status(self):
        return ("suspect" if any(p.item.capture_status == "suspect" for p in self.parts)
                else "no flagged records")

    def to_dict(self):
        first = self.parts[0].item
        return dict(name=first.name, sequence=first.sequence, status=self.status,
                    capture_status=self.capture_status,
                    records=sum(p.item.observed_records for p in self.parts),
                    data_bytes=sum(p.item.data_bytes for p in self.parts),
                    warnings=self.warnings, notes=self.notes,
                    parts=[dict(input_volume=p.volume_index+1, **p.item.to_dict()) for p in self.parts])


@dataclass
class VolumeSetCatalog:
    paths: list[str]
    files: list[VolumeFile] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self):
        return dict(paths=self.paths, warnings=self.warnings,
                    files=[f.to_dict() for f in self.files],
                    caveat="Explicit input order; label-chain evidence is not saved-content or restore verification.")

    def lines(self):
        lines = [f"Ordered volume set: {len(self.paths)} images; {len(self.files)} file entries",
                 "Label-chain evidence only; not saved-content or restore verification."]
        lines += [f"  Volume {i}: {path}" for i, path in enumerate(self.paths, 1)]
        lines.extend(f"Warning: {w}" for w in self.warnings)
        for i, file in enumerate(self.files, 1):
            d = file.to_dict()
            parts = ", ".join(f"V{p.volume_index+1}/sec {p.item.section}" for p in file.parts)
            lines.append(f"{i}: {d['name']} seq {d['sequence']} | {parts} | "
                         f"{d['records']:,} records | {d['data_bytes']:,} B | "
                         f"{d['status']} | {d['capture_status']}")
            lines.extend(f"    Warning: {w}" for w in file.warnings)
            lines.extend(f"    Note: {n}" for n in file.notes)
        return lines


def _volume_boundary_reason(left_image, left_catalog, right_image, right_catalog):
    """Validate only adjacent boundary sections, with intact label evidence.

    The section-number field changes at a new volume on the observed SAVSYS
    media. HDR2 ancillary bytes can also differ across the boundary; compare
    the recognized format/length fields and preserve every original label.
    """
    if not left_catalog.files or not right_catalog.files:
        return "No recognized boundary file on one or both volumes"
    left, right = left_catalog.files[-1], right_catalog.files[0]
    if left.trailer_kind != "EOV1":
        return "Left boundary does not end in EOV1"
    if (left.status != "continuation" or right.status not in ("continuation", "complete section")
            or left.label_errors or right.label_errors):
        return "Boundary label structure is incomplete, inconsistent, or flagged"
    for image, catalog in ((left_image, left_catalog), (right_image, right_catalog)):
        if image.gaps:
            return "Gap markers prevent conservative boundary validation"
        if len(catalog.volumes) != 1 or catalog.volumes[0].error or not catalog.files[0].volume:
            return "Each image must have exactly one unflagged, identified VOL1"
        if catalog.volumes[0].raw_section > catalog.files[0].header_index:
            return "Volume label does not precede first file"
    if any(f.records for f in left_image.files[left.trailer_index+1:]):
        return "Data follows the left boundary trailer"
    # Allow only a separate exact VOL1 label ahead of the next HDR1, never
    # skip unidentified nonempty raw sections or intervening empty tape marks.
    preceding = right_image.files[:right.header_index]
    if preceding and not (len(preceding) == 1 and right_catalog.volumes[0].raw_section == 0
                          and len(preceding[0].records) == 1):
        return "Unexpected sections precede the right boundary header"
    if (left.name != right.name or left.sequence != right.sequence
            or not left.volume_set or left.volume_set != right.volume_set
            or left.section is None or right.section != left.section + 1):
        return "Name, file sequence, volume set, or consecutive section identity differs"
    lh, rh = _one(left.labels, "HDR1"), _one(right.labels, "HDR1")
    if not lh or not rh or (lh.text[4:27], lh.text[31:54], lh.text[60:]) != (
            rh.text[4:27], rh.text[31:54], rh.text[60:]):
        return "HDR1 non-section identity/attributes differ"
    if (not left.block_format or left.block_format.isspace() or left.block_length is None
            or left.record_length is None):
        return "HDR2 format/length fields are not recognized"
    if ((left.block_format, left.block_length, left.record_length) !=
            (right.block_format, right.block_length, right.record_length)):
        return "HDR2 recognized block/record attributes differ"
    return None


def catalog_volume_set(images: list[TapeImage], catalogs=None) -> VolumeSetCatalog:
    """Read-only explicit ordered set; merge only structurally matched EOV chains.

    Never sort or guess which capture is a donor. Identical names elsewhere,
    an EOF followed by another file, and section numbers alone do not join.
    """
    import os
    if not images:
        raise ValueError("At least one volume is required")
    paths = [image.path for image in images]
    if len({os.path.realpath(p) for p in paths}) != len(paths):
        raise ValueError("A volume image was supplied more than once")
    result = VolumeSetCatalog(paths)
    if catalogs is None:
        catalogs = [catalog_ibm(image) for image in images]
    if len(catalogs) != len(images):
        raise ValueError("Each volume requires one catalog")
    previous_group = None
    for v, (image, catalog) in enumerate(zip(images, catalogs)):
        result.warnings.extend(f"Volume {v+1}: {w}" for w in catalog.warnings)
        if catalog.unassigned_sections:
            result.warnings.append(f"Volume {v+1}: {len(catalog.unassigned_sections)} unassigned raw sections remain outside the named catalog")
        if not catalog.files:
            result.warnings.append(f"Volume {v+1}: no recognized IBM files")
            previous_group = None
            continue
        join = False
        unresolved = None
        if v and catalogs[v-1].files:
            left = catalogs[v-1].files[-1]
            if left.trailer_kind == "EOV1":
                unresolved = _volume_boundary_reason(images[v-1], catalogs[v-1], image, catalog)
                join = unresolved is None and previous_group is not None
            elif left.volume_set != catalog.files[0].volume_set:
                unresolved = "Volume set identifier differs across EOF boundary"
            elif left.sequence is not None and catalog.files[0].sequence is not None and catalog.files[0].sequence != left.sequence + 1:
                unresolved = "First sequence is not consecutive after the preceding EOF sequence"
            if unresolved:
                result.warnings.append(f"V{v} → V{v+1}: {unresolved}")
        for index, item in enumerate(catalog.files):
            part = VolumeFilePart(v, item)
            if index == 0 and join:
                lh2 = _one(previous_group.parts[-1].item.labels, "HDR2")
                rh2 = _one(item.labels, "HDR2")
                if lh2 and rh2 and lh2.text[15:] != rh2.text[15:]:
                    previous_group.notes.append(f"V{v} → V{v+1}: ancillary HDR2 bytes differ; preserved, not interpreted")
                previous_group.parts.append(part)
            else:
                previous_group = VolumeFile([part])
                if index == 0 and unresolved:
                    previous_group.warnings.append(f"Incoming boundary unresolved: {unresolved}")
                elif index == 0 and (not v or not catalogs[v-1].files) and (item.section or 0) > 1:
                    previous_group.warnings.append("Earlier volume context not supplied; beginning of file unconfirmed")
                result.files.append(previous_group)
    return result


def combined_browser_files(images, catalogs, join=True):
    """Build display rows, preserving independent files unless an EOV chain matches.

    Single-image and unrelated rows retain their original per-section status;
    volume-set warnings are returned separately, not invented as damage.
    """
    if not images:
        return [], []
    if len(images) > 1 and join:
        report = catalog_volume_set(images, catalogs)
        return report.files, report.warnings
    return [VolumeFile([VolumeFilePart(i, item)]) for i, cat in enumerate(catalogs)
            for item in cat.files], []


def wrapped_map_rows(count: int, available: int, minimum=120, spacing=2):
    """Consecutive index groups with a readable minimum width, no lost extents."""
    per_row = max(1, (max(0, available) + spacing) // (minimum + spacing))
    return [range(start, min(start + per_row, count))
            for start in range(0, count, per_row)]
