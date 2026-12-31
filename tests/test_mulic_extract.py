"""Synthetic fixtures only: no IBM data or firmware."""
import datetime
import io
import struct
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from tape_formats import open_tape_image
from tools.mulic_extract import (
    RecoveryError, recover, make_tape, verify_tape, main, SECTOR, PAGE,
)


def fixture(base=40, body_lba=128, size=0x10000, model="F04"):
    count = 512
    disk = bytearray(count * SECTOR)
    directory, install = base + 8, base + 20
    body = bytes((i * 29 + 3) % 251 for i in range(size))

    def page(lba, sid, data):
        start = lba * SECTOR
        disk[start:start+SECTOR] = struct.pack(">II", sid, 0) + data.ljust(PAGE, b"\0")

    page(32, 0, struct.pack(">IIII", base, count-base, directory-base, 2))
    entries = bytearray(PAGE)
    for offset, sid, address in [(0, 0x8a00, install), (16, 0x8800, body_lba)]:
        entries[offset:offset+4] = sid.to_bytes(4, "big")
        entries[offset+10:offset+13] = (address-base).to_bytes(3, "big")
    page(directory, 0x900, entries)
    header = bytearray(PAGE)
    struct.pack_into(">II", header, 0, PAGE + size, size)
    header[0x19:0x1c] = b"\xe5\xd7\xc4"
    header[0x1c:0x20] = bytes.fromhex("818000E1")
    header[0xd8:0xdc] = "2534".encode("cp037")
    header[0xdd:0xe0] = model.encode("cp037")
    page(install, 0x8a00, b"")
    page(install+1, 0x8a00, bytes(header))
    for i in range(size // PAGE):
        page(body_lba+i, 0x8800, body[i*PAGE:(i+1)*PAGE])
    return disk, bytes(header), body, install, directory


class RecoveryTests(unittest.TestCase):
    def test_relocated_64k(self):
        for base, body_lba in [(40, 128), (64, 200)]:
            disk, header, body, install, directory = fixture(base, body_lba)
            result = recover(disk)
            self.assertEqual((result.header, result.body), (header, body))
            self.assertEqual((result.header_lba, result.body_lba), (install+1, body_lba))
            tape = make_tape(result, created=datetime.date(2026, 12, 30))
            self.assertEqual(verify_tape(tape, result), [512, 24576, 24576, 16384])
            self.assertEqual(len(tape), 66536)

    def test_32k_synthetic_model(self):
        disk, header, body, *_ = fixture(size=0x8000, model="P02")
        result = recover(disk)
        self.assertEqual(result.file_id, "QFILEMCD.2534.P02")
        self.assertEqual(verify_tape(make_tape(result), result), [512, 24576, 8192])

    def test_p03_style_zero_allocation(self):
        disk, header, body, *_ = fixture(model="00E")
        for lba in range(256, 384):
            disk[lba*SECTOR:lba*SECTOR+4] = b"\0\0\x88\0"
        result = recover(disk)
        self.assertEqual(result.file_id, "QFILEMCD.2534.00E")  # synthetic feature
        self.assertEqual((result.header, result.body), (header, body))
        self.assertEqual(result.report()["control_store_allocated_sectors"], 256)
        self.assertEqual(result.report()["control_store_zero_padding_sectors"], 128)
        self.assertEqual(result.report()["body_last_lba"], 255)
        self.assertEqual(result.report()["control_store_allocated_last_lba"], 383)
        self.assertEqual(verify_tape(make_tape(result), result), [512, 24576, 24576, 16384])

    def test_nonzero_extra_control_sector_rejected(self):
        disk, *_ = fixture()
        disk[256*SECTOR:256*SECTOR+4] = b"\0\0\x88\0"
        disk[256*SECTOR+9] = 1
        with self.assertRaisesRegex(RecoveryError, "Nonzero control-store allocation"):
            recover(disk)

    def test_short_control_extent_rejected(self):
        disk, *_ = fixture()
        disk[255*SECTOR:256*SECTOR] = bytes(SECTOR)
        with self.assertRaisesRegex(RecoveryError, "shorter than VPD"):
            recover(disk)

    def test_unknown_model_identifier_rejected(self):
        disk, *_ = fixture(model="00X")
        with self.assertRaisesRegex(RecoveryError, "Unrecognized embedded feature/model"):
            recover(disk)

    def test_zero_tail_padding(self):
        disk, header, body, *_ = fixture()
        disk.extend(bytes(SECTOR * 10))
        result = recover(disk)
        self.assertEqual(result.body, body)
        self.assertEqual(result.report()["zero_padding_sectors"], 10)

    def test_nonzero_tail_rejected(self):
        disk, *_ = fixture()
        disk.extend(bytes(SECTOR))
        disk[-1] = 1
        with self.assertRaisesRegex(RecoveryError, "Nonzero data after declared"):
            recover(disk)

    def test_corrupt_length(self):
        disk, _, _, install, _ = fixture()
        disk[(install+1)*SECTOR+8] = 255
        with self.assertRaisesRegex(RecoveryError, "lengths disagree"):
            recover(disk)

    def test_duplicate_body_sid(self):
        disk, *_ = fixture()
        disk[400*SECTOR:400*SECTOR+4] = b"\0\0\x88\0"
        with self.assertRaisesRegex(RecoveryError, "ambiguous control-store"):
            recover(disk)

    def test_missing_sector(self):
        disk, *_ = fixture()
        disk[129*SECTOR:130*SECTOR] = bytes(SECTOR)
        with self.assertRaisesRegex(RecoveryError, "ambiguous control-store"):
            recover(disk)

    def test_blank_page(self):
        disk, *_ = fixture()
        disk[129*SECTOR+8:130*SECTOR] = bytes(PAGE)
        with self.assertRaisesRegex(RecoveryError, "all-zero sector"):
            recover(disk)

    def test_duplicate_header(self):
        disk, header, _, install, _ = fixture()
        disk[(install+2)*SECTOR:(install+3)*SECTOR] = disk[(install+1)*SECTOR:(install+2)*SECTOR]
        with self.assertRaisesRegex(RecoveryError, "found 2"):
            recover(disk)

    def test_wrong_directory_pointer(self):
        disk, _, _, _, directory = fixture()
        disk[directory*SECTOR+8+16+12] += 1
        with self.assertRaisesRegex(RecoveryError, "directory LBA"):
            recover(disk)

    def test_bad_framing(self):
        disk, *_ = fixture()
        result = recover(disk)
        tape = bytearray(make_tape(result))
        tape[84] = 0
        with self.assertRaisesRegex(RecoveryError, "framing mismatch"):
            verify_tape(tape, result)

    def test_payload_mismatch(self):
        disk, *_ = fixture()
        result = recover(disk)
        tape = bytearray(make_tape(result))
        tape[3*88+4+4+10] ^= 1
        with self.assertRaisesRegex(RecoveryError, "payload"):
            verify_tape(tape, result)

    def test_truncated_image(self):
        disk, *_ = fixture()
        with self.assertRaisesRegex(RecoveryError, "complete 520"):
            recover(disk[:-1])

    def test_qcow2_rejected(self):
        with self.assertRaisesRegex(RecoveryError, "Convert QCOW2 to raw"):
            recover(b"QFI\xfb" + bytes(1024))

    def test_directory_bounds(self):
        disk, *_ = fixture()
        struct.pack_into(">I", disk, 32*SECTOR+8+8, 600)
        with self.assertRaisesRegex(RecoveryError, "segment directory"):
            recover(disk)

    def test_unsupported_body_size(self):
        disk, *_ = fixture(size=0xC000)
        with self.assertRaisesRegex(RecoveryError, "Unsupported control-store size"):
            recover(disk)

    def test_browse_generated_reel_with_independent_parser(self):
        disk, header, body, *_ = fixture()
        candidate = recover(disk)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "generated.tap"
            target.write_bytes(make_tape(candidate))
            tape = open_tape_image(str(target))
            self.assertEqual(tape.tape_mark_count, 4)
            self.assertEqual(tape.total_records, 9)
            self.assertEqual(tape.total_errors, 0)
            self.assertEqual(
                [tape.read_record(r) for r in tape.files[1].records],
                [header, body[:0x6000], body[0x6000:0xC000], body[0xC000:]],
            )
            self.assertEqual(tape.read_record(tape.files[0].records[1])[4:21].decode("cp037"),
                             "QFILEMCD.2534.F04")

    def test_non_regular_input(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main([tmp]), 1)
            self.assertIn("regular disk image file", err.getvalue())

    def test_cli_no_overwrite_and_model_check(self):
        disk, *_ = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.hda"
            target = Path(tmp) / "new.tap"
            source.write_bytes(disk)
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(main([str(source), "-o", str(target), "--expect-model", "P02"]), 1)
                self.assertFalse(target.exists())
                self.assertEqual(main([str(source), "-o", str(target)]), 0)
                original = target.read_bytes()
                self.assertEqual(main([str(source), "-o", str(target)]), 1)
            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(source.read_bytes(), disk)


if __name__ == "__main__":
    unittest.main()
