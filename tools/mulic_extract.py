#!/usr/bin/env python3
"""Read-only CISC AS/400 MULIC recovery (experimental). Python 3.10+."""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import mmap
import os
import re
import struct
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

SECTOR, PAGE = 520, 512
INSTALL, CONTROL, DIRECTORY = 0x8A00, 0x8800, 0x0900
BLOCK = 0x6000
VERSION = "0.1.3"


class RecoveryError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise RecoveryError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def be(data):
    return int.from_bytes(data, "big")


def read_page(image, lba, sid=None):
    require(0 <= lba < len(image) // SECTOR, f"LBA {lba} outside image")
    p = lba * SECTOR
    if sid is not None:
        require(be(image[p:p + 4]) == sid,
                f"LBA {lba} does not have SID {sid:04X}")
    return image[p + 8:p + SECTOR]


def find_sid_runs(image, sid):
    marker = sid.to_bytes(4, "big")
    pos, runs = 0, []
    while (pos := image.find(marker, pos)) != -1:
        if pos % SECTOR == 0:
            lba = pos // SECTOR
            if runs and lba == runs[-1][0] + runs[-1][1]:
                runs[-1] = (runs[-1][0], runs[-1][1] + 1)
            else:
                runs.append((lba, 1))
        pos += 1
    return runs


@dataclass(frozen=True)
class Candidate:
    feature: str
    model: str
    load_id: str
    header_lba: int
    body_lba: int
    directory_lba: int
    install_lba: int
    header: bytes
    body: bytes
    physical_sectors: int
    declared_end: int
    control_allocated_sectors: int

    @property
    def file_id(self):
        return f"QFILEMCD.{self.feature}.{self.model}"

    def report(self):
        return {
            "model": self.model, "feature": self.feature,
            "physical_sectors": self.physical_sectors,
            "declared_end_lba_exclusive": self.declared_end,
            "zero_padding_sectors": self.physical_sectors - self.declared_end,
            "load_id": self.load_id, "file_id": self.file_id,
            "directory_lba": self.directory_lba, "install_lba": self.install_lba,
            "header_lba": self.header_lba, "body_lba": self.body_lba,
            "body_last_lba": self.body_lba + len(self.body) // PAGE - 1,
            "control_store_allocated_sectors": self.control_allocated_sectors,
            "control_store_allocated_last_lba": self.body_lba + self.control_allocated_sectors - 1,
            "control_store_zero_padding_sectors": self.control_allocated_sectors - len(self.body) // PAGE,
            "header_bytes": len(self.header), "body_bytes": len(self.body),
            "header_sha256": sha(self.header), "body_sha256": sha(self.body),
            "payload_sha256": sha(self.header + self.body),
            "ff_edge_word_count": sum(self.body[i] == self.body[i + 7] == 255
                                      for i in range(0, len(self.body), 8)),
            "word_count": len(self.body) // 8,
            "verification": "directory pointers, sector tags, lengths, unique extents; not hardware tested",
        }


def recover(image):
    require(image[:4] != b"QFI\xfb", "Convert QCOW2 to raw first")
    require(len(image) >= 33 * SECTOR and len(image) % SECTOR == 0,
            "Expected an uncompressed raw image of complete 520-byte sectors")
    n = len(image) // SECTOR
    desc = read_page(image, 32)
    base, declared, rel_dir, dir_pages = struct.unpack_from(">IIII", desc)
    require(0 < base < n and declared > 0 and declared + base <= n,
            f"Unit descriptor geometry differs: base={base}, declared={declared}, actual={n}")
    declared_end = base + declared
    # Some valid captures include unused zero-filled capacity after the unit extent.
    # Accept only provably zero padding, never silently ignore sectors with data.
    for off in range(declared_end * SECTOR, len(image), 1024 * 1024):
        require(not any(image[off:off + 1024 * 1024]),
                "Nonzero data after declared unit extent; investigate geometry")
    directory = base + rel_dir
    require(rel_dir > 0 and 0 < dir_pages <= 4096 and directory + dir_pages <= declared_end,
            "Unit descriptor does not identify a supported segment directory")
    read_page(image, directory, DIRECTORY)
    pages = []
    for i in range(dir_pages):
        lba = directory + i
        raw = image[lba * SECTOR:(lba + 1) * SECTOR]
        require(be(raw[:4]) == DIRECTORY or not any(raw),
                f"Unexpected sector in segment directory at LBA {lba}")
        pages.append(raw[8:])
    data = b"".join(pages)

    def pointer(sid):
        # Observed 16-byte directory entries: SID at +0, 24-bit relative page at +10.
        found = [base + be(data[i+10:i+13]) for i in range(0, len(data), 16)
                 if be(data[i:i+4]) == sid]
        require(len(found) == 1, f"Expected one directory entry for SID {sid:04X}, found {len(found)}")
        return found[0]

    install, control = pointer(INSTALL), pointer(CONTROL)
    iruns = find_sid_runs(image, INSTALL)
    cruns = find_sid_runs(image, CONTROL)
    require(len(iruns) == 1 and iruns[0][0] == install,
            f"Missing or ambiguous install extent: {iruns}, directory LBA {install}")
    require(len(cruns) == 1 and cruns[0][0] == control,
            f"Missing or ambiguous control-store extent: {cruns}, directory LBA {control}")
    require(iruns[0][1] <= 4096, "Unexpectedly large install extent")
    headers = []
    for lba in range(install, install + iruns[0][1]):
        h = read_page(image, lba, INSTALL)
        if h[0x19:0x1c] == b"\xe5\xd7\xc4":
            headers.append((lba, h))
    require(len(headers) == 1, f"Expected one VPD header, found {len(headers)}")
    header_lba, header = headers[0]
    total, body_len = struct.unpack_from(">II", header)
    require(total == PAGE + body_len, "VPD lengths disagree")
    require(body_len in (0x8000, 0x10000),
            f"Unsupported control-store size {body_len}; research required (not exported)")
    allocated_sectors = cruns[0][1]
    body_sectors = body_len // PAGE
    require(allocated_sectors >= body_sectors,
            f"Control-store extent shorter than VPD: {allocated_sectors * PAGE} < {body_len} bytes")
    # The P03-sourced image has a 128 KiB tagged allocation with a 64 KiB
    # VPD-declared payload. Accept extra pages ONLY when every data byte is zero.
    # Do not discard nonzero data or infer payload length from trailing zeros.
    for lba in range(control + body_sectors, control + allocated_sectors):
        require(not any(read_page(image, lba, CONTROL)),
                f"Nonzero control-store allocation beyond VPD-declared payload at LBA {lba}")
    feature = header[0xd8:0xdc].decode("cp037")
    model = header[0xdd:0xe0].decode("cp037")
    require(re.fullmatch(r"[0-9A-F]{4}", feature) and
            (re.fullmatch(r"[A-Z][0-9]{2}", model) or model == "00E") and header[0xdc] == 0,
            "Unrecognized embedded feature/model layout")
    load_id = header[0x1c:0x20].hex().upper()
    require(load_id not in ("00000000", "FFFFFFFF"), "Invalid control-store load ID")
    body = b"".join(read_page(image, control + i, CONTROL) for i in range(body_sectors))
    require(len(set(body)) > 1, "Control store is uniform; no plausible recovered code")
    require(all(any(body[i:i+PAGE]) for i in range(0, len(body), PAGE)),
            "Control store contains an all-zero sector; investigate before export")
    return Candidate(feature, model, load_id, header_lba, control, directory, install, header, body, n, declared_end, allocated_sectors)


def label(s):
    require(len(s) <= 80, "Label longer than 80 bytes")
    return s.ljust(80).encode("cp037")


def make_tape(candidate, volume="MULREC", created=None):
    require(re.fullmatch(r"[A-Z0-9]{1,6}", volume), "Volume must have 1–6 ASCII letters/digits")
    created = created or datetime.date.today()
    date = created.strftime("%y%j")
    file_id = candidate.file_id
    owner = "RECOVERED"
    blocks = [candidate.header] + [candidate.body[i:i+BLOCK] for i in range(0, len(candidate.body), BLOCK)]

    def file_label(tag, count):
        return label(f"{tag}{file_id:<17}{volume:<6}00010001000100 {date} 999990{count:06}{owner:<13}")

    vol = label(f"VOL1{volume:<6}0{'':26}{owner:<14}")
    records = [vol, file_label("HDR1", 0), label("HDR2U3276000000 0"), None,
               *blocks, None, file_label("EOF1", len(blocks)),
               label("EOF2U3276000000 0"), None, None]
    result = bytearray()
    for record in records:
        if record is None:
            result.extend(b"\0" * 4)
        else:
            length = struct.pack("<I", len(record))
            result.extend(length + record + (b"\0" if len(record) % 2 else b"") + length)
    return bytes(result)


def verify_tape(tape, candidate):
    tape = bytes(tape)
    records, pos = [], 0
    while pos < len(tape):
        require(pos + 4 <= len(tape), "Truncated SIMH record length")
        length = struct.unpack_from("<I", tape, pos)[0]
        pos += 4
        if length == 0:
            records.append(None)
            continue
        end = pos + length + (length % 2)
        require(end + 4 <= len(tape), "Truncated SIMH data")
        require(struct.unpack_from("<I", tape, end)[0] == length, "SIMH framing mismatch")
        records.append(tape[pos:pos+length])
        pos = end + 4
    require(len(records) >= 10 and records[3] is None and records[-5] is None
            and records[-2:] == [None, None] and all(r is not None for r in records[4:-5]),
            "Unexpected tape mark layout")
    labels = [records[i] for i in (0, 1, 2, -4, -3)]
    require(all(isinstance(x, bytes) and len(x) == 80 for x in labels), "Invalid labels")
    vol, hdr1, hdr2, eof1, eof2 = [s.decode("cp037") for s in labels]
    require([s[:4] for s in (vol, hdr1, hdr2, eof1, eof2)] ==
            ["VOL1", "HDR1", "HDR2", "EOF1", "EOF2"], "Invalid label identifiers")
    require(hdr1[4:21].strip() == eof1[4:21].strip() == candidate.file_id, "Wrong file ID")
    require(hdr1[21:27] == eof1[21:27] == vol[4:10], "Wrong volume ID")
    require(hdr2[4] == eof2[4] == "U", "Incorrect record format")
    parts = records[4:-5]
    expected = [candidate.header] + [candidate.body[i:i+BLOCK] for i in range(0, len(candidate.body), BLOCK)]
    require(parts == expected, "Tape payload/record boundaries do not match disk")
    require(eof1[54:60] == f"{len(parts):06}", "EOF1 block count mismatch")
    return [len(p) for p in parts]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("image", type=Path, help="Raw 520-byte-sector load-source image")
    parser.add_argument("-o", "--output", type=Path, help="Create a new SIMH tape; omit for read-only inspection")
    parser.add_argument("--volume", default="MULREC", help="Generated volume identifier (default MULREC)")
    parser.add_argument("--expect-model", help="Require this embedded model before export")
    args = parser.parse_args(argv)
    try:
        require(args.image.is_file(), "Input must be a regular disk image file, not a device or directory")
        with args.image.open("rb") as f:
            require(stat.S_ISREG(os.fstat(f.fileno()).st_mode), "Input must be a regular disk image file")
            require(f.seek(0, 2) > 0, "Empty disk image")
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as image:
                candidate = recover(image)
        if args.expect_model:
            require(candidate.model == args.expect_model.upper(), f"Expected {args.expect_model}, found {candidate.model}")
        report = candidate.report()
        if args.output:
            tape = make_tape(candidate, args.volume.upper())
            verify_tape(tape, candidate)
            # Exclusive creation prevents replacing any file, including a source or symlink.
            with args.output.open("xb") as f:
                f.write(tape)
            try:
                actual = args.output.read_bytes()
                lengths = verify_tape(actual, candidate)
            except (OSError, RecoveryError):
                raise RecoveryError(f"Read-back failed; do not use {args.output}")
            report.update(tape=str(args.output), tape_bytes=len(actual),
                          tape_sha256=sha(actual), readback_record_lengths=lengths)
        print(json.dumps(report, indent=2))
        return 0
    except (OSError, RecoveryError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
