import contextlib
import hashlib
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest

from ibm_tape import catalog_ibm, compare_ibm_files, extract_ibm_file
from tape_formats import ERR, GAP, EOM, TMK, convert_tape, open_tape_image
from tape_tool import main


def label(text):
    return text.ljust(80).encode("cp037")


def labeled(name="TEST", seq=1, sec=1, data=(b"abc", b"xyz"), count=None,
            end="EOF", volume=True):
    ident = f"{name:<17}VOL001{sec:04d}{seq:04d}000100 88297 999990"
    def l1(kind, n):
        return label(f"{kind}1{ident}{n:06d}TESTSYS")
    h = [l1("HDR", 0), label("HDR2U3276000000")]
    if volume:
        h.insert(0, label("VOL1VOL001"))
    return [h, list(data), [l1(end, len(data) if count is None else count),
                           label(end+"2U3276000000")]]


def write(path, sections, error=None, gap=False, final_mark=True):
    with path.open("wb") as f:
        for i, section in enumerate(sections):
            for j, record in enumerate(section):
                n = len(record) | (ERR if (i,j)==error else 0)
                w = struct.pack("<I", n)
                f.write(w+record+(b"\x00" if len(record)%2 else b"")+w)
                if gap and i==1 and j==0:
                    f.write(struct.pack("<I", GAP))
            if final_mark or i != len(sections)-1:
                f.write(struct.pack("<I", TMK))
        f.write(struct.pack("<I", EOM))


class IBMTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root/"source.tap"

    def catalog(self, sections, **kwargs):
        write(self.source, sections, **kwargs)
        return catalog_ibm(open_tape_image(str(self.source)))

    def test_valid_duplicate_names_and_volume_sequence(self):
        cat = self.catalog(labeled(seq=3)+labeled(seq=9, volume=False))
        self.assertEqual([x.name for x in cat.files], ["TEST","TEST"])
        self.assertEqual([x.sequence for x in cat.files], [3,9])
        self.assertEqual([x.ordinal for x in cat.files], [1,2])
        self.assertEqual([x.status for x in cat.files], ["complete section"]*2)
        self.assertEqual(cat.files[1].volume,"VOL001")
        self.assertEqual(cat.section_description(4),"TEST [data] seq 9")
        self.assertEqual(cat.files[0].declared_blocks,2)
        self.assertEqual(cat.files[0].labels[1].raw_hex,labeled(seq=3)[0][1].hex())

    def test_eov_and_section_number_distinct(self):
        c = self.catalog(labeled(end="EOV")+labeled(seq=2,sec=2,volume=False))
        self.assertEqual(c.files[0].status,"continuation")
        self.assertEqual(c.files[1].status,"complete section")
        self.assertEqual(c.files[1].section,2)

    def test_incomplete_and_orphan_trailer(self):
        c = self.catalog(labeled()[:2])
        self.assertEqual(c.files[0].status,"incomplete")
        c = self.catalog([labeled()[2]])
        self.assertFalse(c.files)
        self.assertIn("Orphan trailer",c.warnings[0])

    def test_wrong_count_or_identity(self):
        c = self.catalog(labeled(count=9))
        self.assertEqual(c.files[0].status,"structural warning")
        parts=labeled()
        parts[2]=labeled("OTHER")[2]
        c=self.catalog(parts)
        self.assertTrue(any("identity" in x for x in c.files[0].issues))

    def test_error_and_missing_mark(self):
        c=self.catalog(labeled(),error=(1,0))
        self.assertEqual(c.files[0].status,"complete section")
        self.assertEqual(c.files[0].capture_status,"suspect")
        c=self.catalog(labeled(),final_mark=False)
        self.assertIn("Missing trailer tape mark",c.files[0].issues)

    def test_raw_fallback_and_empty_section(self):
        c=self.catalog([[b"HDR1short"],[label("HDR1fake"),b"payload"]])
        self.assertFalse(c.files)
        self.assertEqual(c.unassigned_sections,[0,1])
        c=self.catalog(labeled(data=()))
        self.assertEqual(c.files[0].observed_records,0)
        self.assertEqual(c.files[0].status,"complete section")

    def test_aws_and_cli_json(self):
        self.catalog(labeled())
        aws=self.root/"source.aws"
        convert_tape(str(self.source),str(aws))
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["catalog",str(aws),"--json"]),0)
        self.assertEqual(json.loads(out.getvalue())["files"][0]["name"],"TEST")

    def test_extraction_and_no_clobber(self):
        self.catalog(labeled(seq=4)+labeled("COPY",seq=8,volume=False))
        image=open_tape_image(str(self.source))
        before=hashlib.sha256(self.source.read_bytes()).hexdigest()
        out=self.root/"out.tap"
        report=extract_ibm_file(image,2,str(out))
        self.assertTrue(report["verified"])
        derived=open_tape_image(str(out))
        self.assertEqual(catalog_ibm(derived).files[0].sequence,8)
        self.assertTrue(compare_ibm_files(image,2,derived,1)["data_equivalent"])
        with self.assertRaises(FileExistsError):
            extract_ibm_file(image,2,str(out))
        with self.assertRaises(FileExistsError):
            extract_ibm_file(image,2,str(self.source))
        hard=self.root/"hard.tap"
        hard.hardlink_to(self.source)
        with self.assertRaises(FileExistsError):
            extract_ibm_file(image,2,str(hard))
        self.assertEqual(before,hashlib.sha256(self.source.read_bytes()).hexdigest())

    def test_extract_refuses_unsafe(self):
        out=self.root/"out.tap"
        for sections,kwargs in [(labeled(end="EOV"),{}),(labeled(sec=2),{}),
            (labeled(count=9),{}),(labeled(),{"error":(1,0)}),(labeled(),{"gap":True})]:
            self.catalog(sections,**kwargs)
            with self.assertRaises(ValueError):
                extract_ibm_file(open_tape_image(str(self.source)),1,str(out))
            self.assertFalse(out.exists())

    def test_compare_differences(self):
        self.catalog(labeled(data=(b"a",b"b")))
        other=self.root/"other.tap"
        write(other,labeled(data=(b"a",b"c",b"d")))
        result=compare_ibm_files(open_tape_image(str(self.source)),1,open_tape_image(str(other)),1)
        self.assertFalse(result["data_equivalent"])
        self.assertEqual(result["different_record_positions"],[2])
        self.assertEqual(result["right_extra_records"],1)


if __name__ == "__main__":
    unittest.main()
