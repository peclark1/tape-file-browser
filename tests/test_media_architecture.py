"""Regression coverage for bounded discovery, catalog binding and shared views."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from as400_discovery import identify, selection_warnings
from as400_dasd import FormatField
from as400_guest_catalog import GuestCatalog, capture_disk_configuration, capture_frames, capture_object
from as400_media import DiskSet, DiskSpec
from as400_semantics import Interpreter
from test_message_workflows import fixture as message_index, record as message_record
from test_type_capabilities import Image, obj


class MediaArchitectureTests(unittest.TestCase):
    def test_saved_object_descriptions_require_complete_rows_and_release_specific_units(self):
        fields, row = [], bytearray()
        for name, width, value in (("ODLBNM", 10, "ZLAB"), ("ODOBNM", 10, "ZDATA"),
                                   ("ODOBTP", 8, "*DTAARA"), ("ODOBAT", 10, "CHAR"),
                                   ("ODOBTX", 50, "Saved description"), ("ODCCEN", 1, "0"),
                                   ("ODCDAT", 6, "022968"), ("ODCTIM", 6, "123456"),
                                   ("ODLCEN", 1, "0"), ("ODLDAT", 6, "023068"), ("ODLTIM", 6, "")):
            fields.append(FormatField(0, name, "", 4, 0, len(row), width, width, 0))
            row.extend(value.ljust(width).encode("cp037"))
        fields.append(FormatField(0, "ODOBSZ", "", 3, 0, len(row), 6, 11, 0))
        row.extend(bytes.fromhex("00000004096c"))
        record = SimpleNamespace(ordinal=1, status=0x80, data=bytes(row))
        window = SimpleNamespace(warning="", records=(record,))
        reader = SimpleNamespace(warning="", readable_entries=2, window=lambda start: window,
                                 layout=SimpleNamespace(record_length=len(row)))
        disks = SimpleNamespace(assert_unchanged=lambda: None, _checkpoint=lambda: None,
                                read_format_fields=lambda obj, **kwargs: fields)
        obj = SimpleNamespace(library_name="ZLAB", name="ZDATA", external_type_hint="*DTAARA")
        ref = SimpleNamespace(format_object=SimpleNamespace(name="QLIDOBJD"))
        browser = SimpleNamespace(disks=disks, by_library={"ZLAB": [obj]},
                                  reader=lambda member: reader, formats=lambda member: (ref,))

        catalog = GuestCatalog.from_object_descriptions(browser, object(), "V1R1")
        interpreter = Interpreter(browser, "V1R1")
        interpreter.outfile_catalog = catalog
        values = {value.name: value.value for value in interpreter.metadata(obj)}
        self.assertEqual(values["description"], "Saved description")
        self.assertEqual(values["created"], "1968-02-29 12:34:56")
        self.assertEqual(values["object_size"], 4096)
        self.assertNotIn("changed", values)
        archive = GuestCatalog.from_object_descriptions(browser, object())
        self.assertEqual({value.name for value in archive.properties_for(obj, browser)},
                         {"description", "object_attribute"})

        browser.by_library["ZLAB"].append(SimpleNamespace(**vars(obj)))
        self.assertEqual(catalog.properties_for(obj, browser), ())
        record.data = record.data[:-1]
        with self.assertRaisesRegex(ValueError, "truncated"):
            GuestCatalog.from_object_descriptions(browser, object(), "V1R1")
        reader.warning = "missing sector"
        with self.assertRaisesRegex(ValueError, "incomplete storage"):
            GuestCatalog.from_object_descriptions(browser, object(), "V1R1")

    def test_native_storage_observations_follow_exact_images(self):
        screen = [
            "Display Disk Configuration",
            "     Serial                         Amount              Checksum",
            "ASP  Number      Unit  Type  Model   Used   Address    Protection",
            "  1   00-1234567   1   6100   015   44.75%  0010-0100      No",
            "      00-2345678   2   6100   015   37.80%  0010-0200",
        ]
        assignments = capture_disk_configuration([screen])
        self.assertEqual(assignments["2"], {"asp": 1, "serial": "00-2345678", "type": "6100", "model": "015"})
        a, b = "a" * 64, "b" * 64
        disks = SimpleNamespace(fingerprints=lambda: {"1": b, "2": a})
        with TemporaryDirectory() as root:
            path = Path(root) / "storage.json"
            path.write_text(json.dumps(dict(version=1, release="V1R1", units={"1": a, "2": b},
                                             objects=[], storage=assignments)))
            catalog = GuestCatalog.load(path, disks)
            self.assertEqual(catalog.storage["1"]["unit"], "2")
            self.assertEqual(catalog.storage["2"]["unit"], "1")
            with self.assertRaisesRegex(ValueError, "unit assignments differ"):
                GuestCatalog.load(path, disks, "V1R1")

    @unittest.skipUnless(os.environ.get("SOLSTICE_DASD_READER") and shutil.which("qemu-img"),
                         "native reader and qemu-img required")
    def test_native_range_reads_only_requested_bytes(self):
        with TemporaryDirectory() as root:
            raw, qcow = Path(root) / "sample.raw", Path(root) / "sample.qcow2"
            data = bytearray(128 * 520)
            data[8:12] = "IMD1".encode("cp037")
            raw.write_bytes(data)
            subprocess.run(["qemu-img", "convert", "-f", "raw", "-O", "qcow2", raw, qcow], check=True)
            reader = Path(os.environ["SOLSTICE_DASD_READER"]).resolve()
            with qcow.open("rb") as handle:
                fd = handle.fileno()
                command = [reader, str(fd), "--range"]
                exact = subprocess.run([*command, "8", "4"], pass_fds=(fd,), capture_output=True, check=True)
                self.assertEqual(exact.stdout, bytes(data[8:12]))
                outside = subprocess.run([*command, str(len(data) - 1), "2"], pass_fds=(fd,), capture_output=True)
                self.assertNotEqual(outside.returncode, 0)
                self.assertFalse(outside.stdout)
            self.assertTrue(identify(qcow, native_reader=reader).load_source_evidence)
            with DiskSet([DiskSpec("1", raw), DiskSpec("2", qcow)], native_reader=reader) as disks:
                self.assertEqual(disks.duplicate_captures({raw, qcow}), (("1", "2"),))
                self.assertNotEqual(disks.fingerprints()["1"], disks.fingerprints()["2"])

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

    def test_message_family_uses_the_same_structured_table(self):
        message_file = obj("ZMSG", (0x0E, 3))
        message_file.external_type_hint = "*MSGF"
        data = message_index()
        message_file.segment.virtual_address = 0x100000
        message_file.segment.owner_key = (1, 0x100000)
        message_file.segment.extents = (SimpleNamespace(start_lba=10, virtual_address=0x100000,
                                                         pages=len(data) // 512),)
        storage_extent = SimpleNamespace(start_lba=40, virtual_address=0x200000, pages=1)
        storage = SimpleNamespace(header=SimpleNamespace(segment_type=0x0280), owner_key=(1, 0x100000),
                                  pages=1, virtual_address=0x200000, extents=(storage_extent,))
        image = Image([(message_file, data)])
        image.assert_unchanged = lambda: None
        image._checkpoint = lambda: None
        content = bytearray(512)
        record = message_record()
        content[96:96 + len(record)] = record
        image.pages[40] = content
        interpreter = Interpreter(SimpleNamespace(disks=image, segments=SimpleNamespace(segments=[storage])), "V2R3")
        view = interpreter.view(message_file)
        self.assertEqual(view.state, "ready")
        self.assertEqual(view.table.rows, (("TST0001", "Synthetic message &1."),))
        image.pages[40][100] = 0x81
        view = interpreter.view(message_file)
        self.assertEqual(view.state, "partial")
        self.assertEqual(view.table.rows, (("TST0001", "Compressed text"),))
