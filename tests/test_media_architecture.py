"""Regression coverage for bounded discovery, catalog binding and shared views."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from as400_discovery import identify, selection_warnings
from as400_guest_catalog import GuestCatalog, capture_frames, capture_object
from as400_semantics import Interpreter
from test_type_capabilities import Image, obj


class MediaArchitectureTests(unittest.TestCase):
    def test_matching_disk_tables_give_inventory_evidence_without_assigning_capture(self):
        with TemporaryDirectory() as root:
            root = Path(root)
            disk = bytearray(112 * 520)
            dct = 33 * 520 + 8
            disk[dct:dct + 2] = b"\x00\x02"
            disk[dct + 24:dct + 32] = "DCT 0300".encode("cp037")
            for index, unit in enumerate((1, 5), 1):
                start = dct + index * 32
                disk[start + 4] = unit
                disk[start + 7:start + 11] = bytes.fromhex("00123456")
                disk[start + 16:start + 19] = "030".encode("cp037")
            a, b = root / "a.raw", root / "b.raw"
            a.write_bytes(disk)
            disk[8:12] = "IMD1".encode("cp037")
            b.write_bytes(disk)

            secondary, load_source = identify(a), identify(b)
            self.assertFalse(secondary.load_source_evidence)
            self.assertTrue(load_source.load_source_evidence)
            self.assertEqual(secondary.dct_hash, load_source.dct_hash)
            self.assertEqual([unit.number for unit in load_source.dct_units], [1, 5])
            self.assertEqual(load_source.dct_units[0].serial, "0123456")
            warnings = " ".join(selection_warnings([secondary, load_source]))
            self.assertIn("share a disk table listing 2 units", warnings)
            self.assertIn("cannot identify a secondary capture", warnings)
            self.assertIn("1 listed disk units are missing", " ".join(selection_warnings([load_source])))
            self.assertFalse(Path(f"{a}.lock").exists())

    def test_catalog_binds_unique_attributes_and_refuses_changed_capture(self):
        console = ("[  12 s] sent ENTER with a discarded input\n"
                   "[  13 s] frame 2 display\n"
                   "  | Display Job Description\n"
                   "  | System: private\n"
                   "  | Job description:   ZJOBD       Library:   ZLAB\n"
                   "  | Job priority (on job queue)  . . . . :   7\n"
                   "  | Job queue . . . . :   QBATCH\n"
                   "  | Library . . . . :   QGPL\n")
        item = capture_object(list(capture_frames(console)), "ZLAB", "ZJOBD", "*JOBD")
        self.assertEqual({"job_priority": 7, "job_queue": "QGPL/QBATCH"}, item["fields"])
        digest = "a" * 64
        disks = SimpleNamespace(fingerprints=lambda: {"1": digest})
        index = SimpleNamespace(library_name="ZLAB", name="ZJOBD", external_type_hint="*JOBD")
        browser = SimpleNamespace(by_library={"ZLAB": [index]})
        with TemporaryDirectory() as root:
            path = Path(root) / "observations.json"
            path.write_text(json.dumps(dict(version=1, release="V2R3", units={"1": digest}, objects=[item])))
            catalog = GuestCatalog.load(path, disks, "V2R3M0")
            self.assertEqual([value.value for value in catalog.properties_for(index, browser)], [7, "QGPL/QBATCH"])
            browser.by_library["ZLAB"].append(object())
            browser.by_library["ZLAB"][-1] = SimpleNamespace(**vars(index))
            self.assertEqual(catalog.properties_for(index, browser), ())
            with self.assertRaisesRegex(ValueError, "release differs"):
                GuestCatalog.load(path, disks, "V3R1")
            disks.fingerprints = lambda: {"1": "b" * 64}
            with self.assertRaisesRegex(ValueError, "different disk capture"):
                GuestCatalog.load(path, disks)

    def test_unsupported_data_type_cannot_be_displayed_as_empty(self):
        data_area = obj("ZDATA", (0x19, 0x0A))
        data_area.external_type_hint = "*DTAARA"
        data = bytearray(1024)
        data[0x100] = 4
        data[0x101:0x103] = b"\x00\x03"
        data[0x103:0x106] = "ABC".encode("cp037")
        image = Image([(data_area, data)])
        image.assert_unchanged = lambda: None
        interpreter = Interpreter(SimpleNamespace(disks=image), "V2R3")
        view = interpreter.view(data_area)
        self.assertEqual(view.state, "ready")
        self.assertEqual(next(prop.value for prop in view.properties if prop.name == "value"), "ABC")
        page = bytearray(image.pages[data_area.segment.start_lba])
        page[0x100] = 3
        image.pages[data_area.segment.start_lba] = bytes(page)
        self.assertEqual(interpreter.view(data_area).state, "unsupported")
