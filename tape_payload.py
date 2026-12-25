"""Read-only indexed tape payload inspection and isolated external-viewer copies."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import tempfile

from tape_text import ebcdic_text


@dataclass(frozen=True)
class PayloadRecord:
    image: object
    section: int
    record: object


class PayloadStream:
    """Observed data bytes only, with physical record coordinates retained.

    No tape labels/marks, padding or simulated unreadable bytes are inserted.
    A stream spanning verified label sections still does not prove valid save
    content. Seek/read never modifies an archival image.
    """
    def __init__(self, parts):
        self.parts = list(parts)
        self.records = []
        self.starts = []
        self.size = 0
        self.sources = {}
        for image, item in self.parts:
            self.sources[image.path] = self._stat(image.path)
            if item.data_index is None:
                continue
            for record in image.files[item.data_index].records:
                if record.length:
                    self.starts.append(self.size)
                    self.records.append(PayloadRecord(image, item.data_index, record))
                    self.size += record.length
        self.errors = sum(r.record.error for r in self.records)

    @staticmethod
    def _stat(path):
        s = os.stat(path)
        return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)

    def check_sources(self):
        for path, stamp in self.sources.items():
            if self._stat(path) != stamp:
                raise ValueError(f"Source changed since file selection: {path}; reopen the tape")

    def read(self, offset, length):
        if offset < 0 or length < 0 or offset > self.size:
            raise ValueError("Payload range outside captured bytes")
        self.check_sources()
        end = min(self.size, offset + length)
        parts = []
        if offset < end:
            i = bisect_right(self.starts, offset) - 1
            while i < len(self.records) and self.starts[i] < end:
                ref = self.records[i]
                base = self.starts[i]
                data = ref.image.read_record(ref.record)
                parts.append(data[max(0, offset-base):end-base])
                i += 1
        self.check_sources()
        return b"".join(parts)

    def location(self, offset):
        if not 0 <= offset < self.size:
            return None
        i = bisect_right(self.starts, offset) - 1
        ref = self.records[i]
        return (ref.image.path, ref.section, ref.record.number, offset-self.starts[i], ref.record.error)

    def find(self, needle: bytes, start=0, chunk_size=1024*1024):
        if not needle or len(needle)>65536 or not 0 <= start <= self.size or chunk_size < 1:
            raise ValueError("Search requires 1–65536 bytes and a valid starting offset")
        tail = b""
        for offset in range(start, self.size, chunk_size):
            data = self.read(offset, chunk_size)
            combined = tail+data
            found = combined.find(needle)
            if found >= 0:
                return offset-len(tail)+found
            tail = combined[-(len(needle)-1):] if len(needle)>1 else b""
        return None

    def summary(self):
        first = self.read(0, min(self.size, 512))
        signatures = []
        if first[:4] == "IMD1".encode("cp037"):
            signatures.append("IMD1 media descriptor signature")
        if first[:4] == b"\xff"*4 and first[0x96:0xab] == "L/D OBJECT DESCRIPTOR".encode("cp037"):
            signatures.append("L/D object descriptor signature")
            if first[4:14] == "QSRDSSPC.1".encode("cp037"):
                signatures.append("QSRDSSPC.1 save-directory signature")
        return signatures


def search_bytes(text, mode):
    if mode == "Hex":
        return bytes.fromhex(text)
    return text.encode("cp037" if mode == "EBCDIC" else "ascii")


def viewer_argv(command, file_path):
    """Parse user-provided argv; no shell, expansion or interpolation of code."""
    argv = shlex.split(command)
    if not argv or not argv[0] or argv[0] == "{file}":
        raise ValueError("Enter an executable and optional arguments")
    if "{file}" in argv:
        return [str(file_path) if a == "{file}" else a for a in argv]
    return argv + [str(file_path)]


def prepare_viewer_copy(stream: PayloadStream, name: str, representation: str, root=None):
    """Write a private disposable copy and provenance; clean up on failure.

    Binary is exact observed payload; text is a CP037 rendering, not source
    member extraction. A separate directory avoids overwrite/path injection.
    """
    if representation not in ("binary", "text"):
        raise ValueError("Unknown viewer representation")
    stream.check_sources()
    dirname = Path(tempfile.mkdtemp(prefix="tape-viewer-", dir=root))
    safe = "".join(c if c.isascii() and (c.isalnum() or c in "-_") else "_" for c in name)[:80] or "file"
    path = dirname / (safe + (".bin" if representation == "binary" else ".txt"))
    digest = hashlib.sha256()
    try:
        with path.open("xb") as out:
            for ref in stream.records:
                data = ref.image.read_record(ref.record)
                if representation == "text":
                    data = ("\n".join(ebcdic_text(data[i:i+80]) for i in range(0,len(data),80))+"\n").encode("utf-8")
                out.write(data)
                digest.update(data)
        stream.check_sources()
        report = {
            "representation": representation, "output_path": str(path),
            "output_sha256": digest.hexdigest(), "observed_payload_bytes": stream.size,
            "flagged_records": stream.errors,
            "caveat": "Initial working copy; external edits may change hash. No source changes. Text is a CP037 rendering, not decoded source members.",
            "sources": [dict(path=im.path, catalog_entry=item.ordinal, name=item.name,
                             sequence=item.sequence, section=item.section,
                             raw_data_section=item.data_index, observed_records=item.observed_records,
                             capture=item.capture_status, structure=item.status, stat=stream.sources[im.path])
                        for im,item in stream.parts],
        }
        (dirname/"provenance.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
        return report
    except Exception:
        shutil.rmtree(dirname, ignore_errors=True)
        raise
