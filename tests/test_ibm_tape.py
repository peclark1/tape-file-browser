import contextlib
import hashlib
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest

from ibm_tape import (catalog_ibm, compare_ibm_files, extract_ibm_file,
                      extraction_block_reason, extract_ibm_file_with_report,
                      ibm_file_columns, ibm_file_details, ibm_record_refs, matching_ibm_files)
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
                n = len(record) | (ERR if (i,j)==error or (isinstance(error,set) and (i,j) in error) else 0)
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


    def test_named_navigation_preserves_raw_coordinates(self):
        cat = self.catalog(labeled(seq=8)+labeled("NEXT",seq=12,volume=False))
        image = open_tape_image(str(self.source))
        self.assertEqual([(r.role,r.section,r.record) for r in ibm_record_refs(image,cat.files[0])],
                         [("Header",0,1),("Header",0,2),("Header",0,3),
                          ("Data",1,1),("Data",1,2),("Trailer",2,1),("Trailer",2,2)])
        self.assertEqual([(r.role,r.section,r.record) for r in ibm_record_refs(image,cat.files[1])],
                         [("Header",3,1),("Header",3,2),("Data",4,1),("Data",4,2),
                          ("Trailer",5,1),("Trailer",5,2)])
        self.assertEqual(ibm_file_columns(cat.files[1])[:4],("12","NEXT","2","6"))
        self.assertIn("IBM sequence:      12",ibm_file_details(cat.files[1]))

    def test_missing_trailer_and_empty_data_navigation(self):
        cat = self.catalog(labeled()[:2])
        image = open_tape_image(str(self.source))
        self.assertEqual([r.role for r in ibm_record_refs(image,cat.files[0])],
                         ["Header"]*3+["Data"]*2)
        self.assertIn("incomplete",ibm_file_details(cat.files[0]))
        self.assertTrue(extraction_block_reason(image,cat,cat.files[0]))
        cat = self.catalog(labeled(data=()))
        image = open_tape_image(str(self.source))
        self.assertEqual([r.role for r in ibm_record_refs(image,cat.files[0])],
                         ["Header"]*3+["Trailer"]*2)

    def test_donor_matches_include_duplicates_and_bad_candidates(self):
        cat = self.catalog(labeled(seq=1)+labeled(seq=2,volume=False,count=9))
        other = self.root/"other.tap"
        write(other,labeled("OTHER")+labeled("TEST",seq=2,volume=False))
        othercat = catalog_ibm(open_tape_image(str(other)))
        matches = matching_ibm_files("TEST",[cat,othercat])
        self.assertEqual([(i,f.ordinal) for i,f in matches],[(0,1),(0,2),(1,2)])
        self.assertEqual(matches[1][1].status,"structural warning")
        self.assertEqual(matching_ibm_files("",[cat]),[])
        self.assertEqual(matching_ibm_files("test",[cat]),[])

    def test_gui_extraction_report_and_no_clobber(self):
        self.catalog(labeled())
        image = open_tape_image(str(self.source))
        out = self.root/"output.tap"
        report = extract_ibm_file_with_report(image,1,str(out))
        report_path = Path(report["report_path"])
        self.assertEqual(json.loads(report_path.read_text()),report)
        self.assertTrue(report["verified"])
        self.assertTrue(out.exists())
        other = self.root/"other.tap"
        other_report = Path(str(other)+".extraction.json")
        other_report.write_text("existing")
        with self.assertRaises(FileExistsError):
            extract_ibm_file_with_report(image,1,str(other))
        self.assertFalse(other.exists())
        self.assertEqual(other_report.read_text(),"existing")



if __name__ == "__main__":
    unittest.main()
