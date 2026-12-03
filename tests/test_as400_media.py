"""Synthetic storage and safety regressions for the explorer API."""

from contextlib import ExitStack
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from as400_browser import Browser, SourceContent, private_export
from as400_dasd import FREE_SPACE_DELIMITER, PAGE_SIZE, SourceRecord
from as400_disk_container import reserve_disk, reserve_vm
from as400_media import Cancelled, DiskSet, DiskSpec
from test_as400_dasd import make_header, make_segment_page


BASE = 0x100000
SECOND = BASE + PAGE_SIZE
SENTINEL = b"test extent from another disk"
HAS_LINUX = sys.platform.startswith("linux")


@unittest.skipUnless(HAS_LINUX, "Solstice disk reservations use Unix facilities")
class MediaTests(unittest.TestCase):
    def setUp(self):
        self.resources = ExitStack()
        self.addCleanup(self.resources.close)
        self.root = Path(self.resources.enter_context(tempfile.TemporaryDirectory()))
        self.disk1 = self.root / "primary.raw"
        self.disk2 = self.root / "continuation.raw"
        first = bytearray(make_segment_page(BASE, segment_type=0x0190, object_type=4,
                                            object_subtype=1, name="ZQATEST",
                                            context_extender=0, context_address=0))
        first[2:4] = (2).to_bytes(2, "big")
        self.make_disk(self.disk1, BASE, first)
        self.make_disk(self.disk2, SECOND, SENTINEL)

    @staticmethod
    def make_disk(path, address, payload):
        # Origin zero is independently supplied by the aligned free delimiter.
        with path.open("wb") as out:
            out.write(FREE_SPACE_DELIMITER + bytes(PAGE_SIZE))
            out.seek(4096 * 520)
            out.write(make_header(address) + payload.ljust(PAGE_SIZE, b"\0"))
            out.truncate(8192 * 520)

    def test_multidisk_segments_and_provenance(self):
        chosen = [DiskSpec("1", self.disk1), DiskSpec("4", self.disk2)]
        before = {spec.unit: hashlib.sha256(spec.path.read_bytes()).hexdigest() for spec in chosen}
        with DiskSet(chosen) as disks:
            library, = disks.index().libraries
            origins = disks.provenance(library.segment)
            self.assertEqual(origins, (("1", 4096, 1, BASE), ("4", 4096, 1, SECOND)))
            self.assertEqual(disks.read_segment_bytes(library.segment)[512:512 + len(SENTINEL)], SENTINEL)
            self.assertEqual(disks.fingerprints(), before)
        self.assertEqual(before, {spec.unit: hashlib.sha256(spec.path.read_bytes()).hexdigest() for spec in chosen})
        self.assertFalse(Path(f"{self.disk1}.lock").exists())

    def test_duplicate_library_names_preserve_distinct_primary_contexts(self):
        for disk, va, name in ((self.disk1, BASE, "FIRST"), (self.disk2, BASE + 0x10000, "SECOND")):
            library = make_segment_page(va, segment_type=0x0190, object_type=4,
                                        object_subtype=1, name="ZQATEST",
                                        context_extender=0, context_address=0)
            item = make_segment_page(va + PAGE_SIZE, segment_type=0x0180, object_type=0x19,
                                     object_subtype=1, name=name,
                                     context_extender=1, context_address=va)
            self.make_disk(disk, va, library)
            with disk.open("r+b") as image:
                image.seek(4097 * 520)
                image.write(make_header(va + PAGE_SIZE) + item)
        with DiskSet([DiskSpec("1", self.disk1), DiskSpec("2", self.disk2)]) as disks:
            first, second = disks.index().libraries
            browser = Browser(disks)
            self.assertEqual([obj.name for obj in browser.library_objects(first)], ["FIRST"])
            self.assertEqual([obj.name for obj in browser.library_objects(second)], ["SECOND"])

    def test_missing_unit_and_duplicate_candidates(self):
        with DiskSet([DiskSpec("1", self.disk1), DiskSpec("4", self.root / "missing.img")]) as disks:
            self.assertFalse(disks.index().libraries)
            self.assertIn("missing", " ".join(disks.issues))
            self.assertEqual(len(disks.segments.unrecovered_candidates), 1)
        duplicate = self.root / "duplicate.raw"
        shutil.copyfile(self.disk2, duplicate)
        with DiskSet([DiskSpec("1", self.disk1), DiskSpec("4", self.disk2),
                      DiskSpec("7", duplicate)]) as disks:
            self.assertFalse(disks.index().libraries)
            self.assertEqual(len(disks.ambiguous), 2)

    def test_rejects_active_disk_unsettled_overlay_and_change(self):
        with reserve_disk(self.disk1):
            with self.assertRaisesRegex(ValueError, "active"):
                with DiskSet([DiskSpec("1", self.disk1)]):
                    self.fail("Active disk opened")
        marker = Path(f"{self.disk1}.fold")
        marker.touch()
        with self.assertRaisesRegex(ValueError, "unsettled"):
            with DiskSet([DiskSpec("1", self.disk1)]):
                self.fail("Unsettled disk opened")
        marker.unlink()
        with DiskSet([DiskSpec("1", self.disk1)]) as disks:
            with self.disk1.open("ab") as source:
                source.write(b"\0")
            with self.assertRaisesRegex(ValueError, "changed"):
                disks.assert_unchanged()

    def test_cancel_releases_reserved_disks(self):
        cancelled = False
        with self.assertRaises(Cancelled):
            with DiskSet([DiskSpec("1", self.disk1)], cancelled=lambda: cancelled) as disks:
                cancelled = True
                disks.index()
        self.assertFalse(Path(f"{self.disk1}.lock").exists())

    def test_stale_sidecar_is_preserved(self):
        sidecar = Path(f"{self.disk1}.lock")
        process = subprocess.Popen([sys.executable, "-c", "pass"])
        process.wait()
        data = f"solstice pid {process.pid} holds {self.disk1}\n"
        sidecar.write_text(data)
        with reserve_disk(self.disk1):
            self.assertTrue(Path(f"{sidecar}.takeover").is_file())
            self.assertEqual(sidecar.read_text(), data)
        self.assertEqual(sidecar.read_text(), data)
        self.assertFalse(Path(f"{sidecar}.takeover").exists())

    @unittest.skipUnless(shutil.which("qemu-img") and os.environ.get("SOLSTICE_DASD_READER"),
                         "native helper and qemu-img required")
    def test_native_qcow_preserves_non_512_aligned_final_sector(self):
        raw = self.root / "unaligned.raw"
        size = 3 * 520
        sentinel = b"LASTBYTE"
        raw.write_bytes(bytes(size - len(sentinel)) + sentinel + bytes(2048 - size))
        qcow = self.root / "unaligned.qcow2"
        subprocess.run(["qemu-img", "convert", "-f", "raw", "-O", "qcow2", raw, qcow], check=True)
        with qcow.open("r+b") as handle:
            handle.seek(24)
            handle.write(size.to_bytes(8, "big"))
        before = qcow.read_bytes()
        with DiskSet([DiskSpec("1", qcow)], native_reader=os.environ["SOLSTICE_DASD_READER"]) as disks:
            self.assertEqual(disks.sector_count, 3)
            self.assertEqual(disks.read_sector(2).data[-8:], sentinel)
        self.assertEqual(qcow.read_bytes(), before)

    def test_source_export_retains_fixed_columns_and_original_entry(self):
        browser = Browser.__new__(Browser)
        text = "      *LAB SYNTHETIC SOURCE".ljust(80).encode("cp037")
        record = SourceRecord(3, 0xC0, "000100".encode("cp037"), "261202".encode("cp037"), text)
        browser.source = lambda _member: SourceContent((record,), "")
        content, description = browser._export_content(None, "source", None)
        self.assertEqual(content["txt"], text.decode("cp037").encode("utf-8") + b"\n")
        original, = json.loads(content["records.json"])
        self.assertEqual(original["ordinal"], 3)
        self.assertEqual(original["status"], 0xC0)
        self.assertEqual(bytes.fromhex(original["original_hex"]), record.sequence_raw + record.date_raw + text)
        self.assertEqual(description["record_length"], 92)

    def test_export_stages_privately_and_refuses_an_existing_destination(self):
        target = self.root / "export"
        with self.assertRaises(ValueError):
            with private_export(target) as stage:
                (stage / "content").write_bytes(b"partial")
                raise ValueError("cancelled extraction")
        self.assertFalse(target.exists())
        with private_export(target) as stage:
            (stage / "content").write_bytes(b"original export")
        with self.assertRaises(FileExistsError):
            with private_export(target):
                self.fail("An existing export was opened for writing")
        self.assertEqual((target / "content").read_bytes(), b"original export")

    def test_export_works_when_destination_disallows_hardlinks(self):
        target = self.root / "export"
        unsupported = OSError(errno.EOPNOTSUPP, "hard links unavailable")
        with patch.object(Path, "hardlink_to", side_effect=unsupported):
            with private_export(target) as stage:
                (stage / "content").write_bytes(b"retained export")
        self.assertEqual((target / "content").read_bytes(), b"retained export")

    def test_metadata_only_mode_preserves_geometry(self):
        with DiskSet([DiskSpec("1", self.disk1)], semantic=False) as disks:
            self.assertEqual(disks.units[0].sector_count, 8192)
            self.assertEqual(disks.index().objects, [])
            self.assertIn("unavailable", " ".join(disks.issues))
            with self.assertRaisesRegex(ValueError, "semantic"):
                disks.read_sector(0)

    def test_vm_flock_blocks_ipl_until_release(self):
        import fcntl

        lock = self.root / ".lock"
        with reserve_vm(self.root), lock.open("rb+") as handle:
            with self.assertRaises(BlockingIOError):
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with lock.open("rb+") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(ValueError, "active"):
                with reserve_vm(self.root):
                    self.fail("Active VM opened")

    @unittest.skipUnless(shutil.which("qemu-img"), "qemu-img needed for fixture creation")
    def test_qcow_logical_bytes_and_dirty_refusal(self):
        qcow = self.root / "drive.qcow2"
        subprocess.run(["qemu-img", "convert", "-f", "raw", "-O", "qcow2", self.disk1, qcow], check=True)
        before = qcow.read_bytes()
        with DiskSet([DiskSpec("0", qcow), DiskSpec("4", self.disk2)]) as disks:
            self.assertEqual(disks.units[0].container, "QCOW2")
            self.assertEqual(disks.units[0].sector_count, 8192)
            self.assertEqual(len(disks.index().libraries), 1)
        self.assertEqual(qcow.read_bytes(), before)
        qcow.write_bytes(before[:79] + b"\x01" + before[80:])
        with self.assertRaisesRegex(ValueError, "dirty"):
            with DiskSet([DiskSpec("0", qcow)]):
                self.fail("Dirty QCOW2 opened")
