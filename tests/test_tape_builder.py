import copy
import json
from pathlib import Path
import tempfile
import unittest

from ibm_tape import catalog_ibm
from tape_builder import build_tape, plan_tape
from tape_formats import open_tape_image
from test_ibm_tape import labeled, write


class BuilderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.base, self.donor, self.output = [self.root / n for n in ("base.tap", "donor.tap", "result.tap")]
        # First entry is the end of an earlier volume; subsequent EOF slot
        # carries section 2 but is independently bounded by the preceding EOF.
        write(self.base, labeled("FIRST", seq=8, sec=2)
              + labeled("OFFICE", seq=9, sec=2, count=4, volume=False), error=(1,0))
        write(self.donor, labeled("OFFICE", seq=4, data=(b"donor", b"new", b"more")))

    def plan(self):
        return plan_tape(self.base, [(2, self.donor, 1)])

    def test_verified_build_retains_base_labels_and_other_error_flags(self):
        originals = [p.read_bytes() for p in (self.base, self.donor)]
        plan = self.plan()
        self.assertFalse(self.output.exists())
        result = build_tape(plan, self.output)
        self.assertEqual(result["output"]["flagged_records"], 1)
        self.assertEqual(json.loads(Path(str(self.output)+".json").read_text()), result)
        base, out = [open_tape_image(str(p)) for p in (self.base, self.output)]
        self.assertEqual(base.tape_mark_count, out.tape_mark_count)
        self.assertEqual(base.eom_found, out.eom_found)
        cat = catalog_ibm(out)
        self.assertEqual(cat.files[1].section, 2)
        self.assertEqual(cat.files[1].sequence, 9)
        self.assertEqual(cat.files[1].declared_blocks, 3)
        self.assertEqual(cat.files[1].status, "complete section")
        self.assertEqual([out.read_record(r) for r in out.files[4].records],
                         [b"donor", b"new", b"more"])
        for index in range(4):
            self.assertEqual([base.read_record(r) for r in base.files[index].records],
                             [out.read_record(r) for r in out.files[index].records])
        self.assertEqual(originals, [p.read_bytes() for p in (self.base, self.donor)])
        with self.assertRaises(FileExistsError):
            build_tape(plan, self.output)

    def test_invalid_donors_and_continuations(self):
        for sections, kwargs in [(labeled("WRONG"), {}),
                                 (labeled("OFFICE", end="EOV"), {}),
                                 (labeled("OFFICE", sec=2), {}),
                                 (labeled("OFFICE"), {"error": (1,0)}),
                                 (labeled("OFFICE"), {"gap": True}),
                                 (labeled("OFFICE"), {"final_mark": False})]:
            write(self.donor, sections, **kwargs)
            with self.subTest(kwargs=kwargs, sections=sections):
                with self.assertRaises(ValueError):
                    self.plan()
        with self.assertRaises(ValueError):
            plan_tape(self.base, [(1,self.donor,1)])

    def test_duplicate_bad_ordinal_changed_plan_and_source(self):
        with self.assertRaises(ValueError):
            plan_tape(self.base, [(2,self.donor,1),(2,self.donor,1)])
        with self.assertRaises(ValueError):
            plan_tape(self.base, [(0,self.donor,1)])
        plan = self.plan()
        bad = copy.deepcopy(plan)
        bad["replacements"][0]["target"]["name"] = "different"
        with self.assertRaises(ValueError):
            build_tape(bad,self.output)
        write(self.donor,labeled("OFFICE",data=(b"different",)))
        with self.assertRaises(ValueError):
            build_tape(plan,self.output)
        self.assertFalse(self.output.exists())
        self.assertFalse(Path(str(self.output)+".json").exists())

    def test_multiple_explicit_replacements_and_trailing_bytes(self):
        write(self.base, labeled("ONE") + labeled("TWO", seq=2, volume=False))
        another = self.root / "another.tap"
        write(self.donor, labeled("ONE", data=(b"1",)))
        write(another, labeled("TWO", data=(b"2", b"22")))
        requests = [(1,self.donor,1),(2,another,1)]
        plan = plan_tape(self.base, requests)
        result = build_tape(plan,self.output)
        out = open_tape_image(str(self.output))
        self.assertEqual([out.read_record(r) for r in out.files[1].records], [b"1"])
        self.assertEqual([out.read_record(r) for r in out.files[4].records], [b"2",b"22"])
        self.assertEqual(len(result["replacements"]),2)
        with self.base.open("ab") as handle:
            handle.write(b"trailing bytes")
        with self.assertRaisesRegex(ValueError,"outside the indexed"):
            plan_tape(self.base, requests)

    def test_no_clobber_existing_report_or_original(self):
        plan = self.plan()
        report = Path(str(self.output)+".json")
        report.write_text("existing")
        with self.assertRaises(FileExistsError):
            build_tape(plan,self.output)
        self.assertEqual(report.read_text(),"existing")
        with self.assertRaises(FileExistsError):
            build_tape(plan,self.base)
        self.assertFalse(self.output.exists())
