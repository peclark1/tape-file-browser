import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ibm_tape import catalog_ibm
from tape_formats import open_tape_image
from tape_library import TapeLibrary, SearchRoot
from tape_repair import assess_base, search_repair, preview_repair, build_repair
from test_ibm_tape import labeled, write


class GuidedRepairTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.base = self.root/"base.tap"
        self.collection = self.root/"donors"
        self.collection.mkdir()
        self.donor = self.collection/"donor.tap"
        self.output = self.root/"repaired.tap"
        self.lib = TapeLibrary(self.root/"library.sqlite3")
        write(self.base,labeled("COBOL",data=(b"aaa",b"bad"))
              + labeled("OFFICE",seq=2,count=9,volume=False,data=(b"old",))
              + labeled("SPAN",seq=3,end="EOV",volume=False),error=(1,1))
        write(self.donor,labeled("COBOL",data=(b"aaa",b"bbb"))
              + labeled("OFFICE",seq=2,volume=False,data=(b"new",)))
        self.lib.refresh([SearchRoot(str(self.collection))])

    def search(self, entries=(1,2,3)):
        return search_repair(self.base,entries,[self.base],self.lib,[SearchRoot(str(self.collection))])

    def test_detect_and_batch_cached_donors(self):
        image=open_tape_image(str(self.base))
        items=assess_base(image,catalog_ibm(image))
        self.assertEqual([i["suspect"] for i in items],[True,True,False])
        self.assertIsNotNone(items[2]["blocked"])
        with patch("tape_repair.open_tape_image",wraps=open_tape_image) as opened, patch.object(self.lib,"refresh",side_effect=AssertionError("must not rescan")):
            report=self.search()
        self.assertEqual(opened.call_count,2)
        a,b,c=report["groups"]
        self.assertTrue(a["candidates"][0]["strong"])
        self.assertFalse(b["candidates"][0]["strong"])
        self.assertIsNone(b["candidates"][0]["blocked"])
        self.assertFalse(c["candidates"])
        self.assertIsNotNone(c["target"]["blocked"])

    def test_guided_build_keeps_unresolved_with_provenance(self):
        original=self.base.read_bytes()
        report=self.search()
        with self.assertRaisesRegex(ValueError,"Review-only"):
            preview_repair(report,{1:(str(self.donor),1),2:(str(self.donor),2)})
        review=preview_repair(report,{1:(str(self.donor),1),2:(str(self.donor),2)},True)
        self.assertEqual(review["repair"]["predicted_remaining_flagged_records"],0)
        self.assertEqual(review["repair"]["selected_retained"][0]["name"],"SPAN")
        with self.assertRaisesRegex(ValueError,"Acknowledge"):
            build_repair(review,self.output)
        result=build_repair(review,self.output,True)
        self.assertEqual(result["output"]["flagged_records"],0)
        self.assertTrue(result["repair"]["decisions"][1]["review_acknowledged"])
        self.assertTrue(result["repair"]["unresolved_acknowledged"])
        self.assertEqual(json.loads(Path(str(self.output)+".json").read_text()),result)
        self.assertEqual(self.base.read_bytes(),original)
        image=open_tape_image(str(self.output))
        self.assertEqual([image.read_record(r) for r in image.files[1].records],[b"aaa",b"bbb"])
        self.assertEqual(catalog_ibm(image).files[-1].trailer_kind,"EOV1")
        with self.assertRaises(FileExistsError):
            build_repair(review,self.output,True)

    def test_stale_and_ineligible_donor_rejected(self):
        blocked=self.collection/"blocked.tap"
        write(blocked,labeled("COBOL",data=(b"aaa",b"bbb")),error=(1,0))
        self.lib.refresh([SearchRoot(str(self.collection))])
        report=self.search((1,))
        self.assertTrue(next(c for c in report["groups"][0]["candidates"] if c["path"]==str(blocked))["blocked"])
        with self.assertRaisesRegex(ValueError,"not writer-eligible"):
            preview_repair(report,{1:(str(blocked),1)},True)
        write(self.donor,labeled("COBOL",data=(b"aaa",b"zzz")))
        with self.assertRaisesRegex(ValueError,"changed since search"):
            preview_repair(report,{1:(str(self.donor),1)})
        self.assertFalse(self.output.exists())

    def test_manual_suspect_and_scope_constraints(self):
        write(self.base,labeled("COBOL"))
        write(self.donor,labeled("COBOL"))
        self.lib.refresh([SearchRoot(str(self.collection))])
        report=search_repair(self.base,[1],[self.base],self.lib,[SearchRoot(str(self.root/"other"))])
        self.assertFalse(report["groups"][0]["target"]["suspect"])
        self.assertFalse(report["groups"][0]["candidates"])
        report=self.search((1,))
        self.assertTrue(report["groups"][0]["candidates"][0]["strong"])

    def test_remaining_flags_and_changed_after_preview(self):
        report=self.search((2,))
        review=preview_repair(report,{2:(str(self.donor),2)},True)
        self.assertEqual(review["repair"]["predicted_remaining_flagged_records"],1)
        self.assertEqual(review["repair"]["unselected_suspect"][0]["name"],"COBOL")
        write(self.donor,labeled("COBOL"))
        with self.assertRaises(ValueError):
            build_repair(review,self.output,True)
        self.assertFalse(self.output.exists())

    def test_progressive_whole_file_replacement_preserves_flags_and_readable_records(self):
        from tape_builder import plan_tape
        import shutil
        data=(b"aaa",b"bbb",b"ccc",b"ddd",b"eee")
        write(self.base,labeled("COBOL",data=data),error={(1,1),(1,2),(1,3)})
        write(self.donor,labeled("COBOL",data=data),error={(1,2)})
        copy=self.collection/"copy.tap"
        shutil.copyfile(self.donor,copy)
        complementary=self.collection/"complementary.tap"
        write(complementary,labeled("COBOL",data=data),error={(1,0),(1,2)})
        mismatch=self.collection/"mismatch.tap"
        write(mismatch,labeled("COBOL",data=(b"xxx",)+data[1:]),error={(1,2)})
        bad_length=self.collection/"bad_length.tap"
        write(bad_length,labeled("COBOL",data=data[:1]+(b"longer",)+data[2:]),error={(1,2)})
        self.lib.refresh([SearchRoot(str(self.collection))])
        report=self.search((1,))
        candidates={Path(c["path"]).name:c for c in report["groups"][0]["candidates"]}
        good=candidates["donor.tap"]
        self.assertEqual(good["strategy"],"improved replacement")
        self.assertFalse(good["strong"])
        self.assertIsNone(good["blocked"])
        self.assertEqual(good["recoverable_positions"],[2,4])
        self.assertEqual(good["equivalent_observations"],2)
        self.assertEqual(candidates["complementary.tap"]["lost_readable_positions"],[1])
        self.assertTrue(candidates["complementary.tap"]["blocked"])
        self.assertTrue(candidates["mismatch.tap"]["blocked"])
        self.assertTrue(candidates["bad_length.tap"]["blocked"])
        # Existing general builder stays clean-only by default.
        with self.assertRaises(ValueError):
            plan_tape(self.base,[(1,self.donor,1)])
        with self.assertRaisesRegex(ValueError,"Review-only"):
            preview_repair(report,{1:(str(self.donor),1)})
        review=preview_repair(report,{1:(str(self.donor),1)},True)
        self.assertEqual(review["repair"]["predicted_remaining_flagged_records"],1)
        self.assertEqual(review["builder_plan"]["replacements"][0]["strategy"],"improved replacement")
        with self.assertRaisesRegex(ValueError,"Acknowledge"):
            build_repair(review,self.output)
        original=self.base.read_bytes()
        result=build_repair(review,self.output,True)
        self.assertEqual(result["output"]["flagged_records"],1)
        out=open_tape_image(str(self.output))
        self.assertEqual([r.error for r in out.files[1].records],[False,False,True,False,False])
        self.assertEqual([out.read_record(r) for r in out.files[1].records],list(data))
        self.assertEqual(original,self.base.read_bytes())
        self.assertEqual(result["repair"]["decisions"][0]["evidence"]["recoverable_positions"],[2,4])
