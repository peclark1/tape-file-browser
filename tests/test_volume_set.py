"""Tests for conservative, explicitly ordered, read-only volume chaining."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from ibm_tape import catalog_volume_set
from tape_formats import open_tape_image
from tape_tool import main
from test_ibm_tape import labeled, label, write


class VolumeSetTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)

    def image(self, n, sections, **kwargs):
        path = self.root / f"v{n}.tap"
        write(path, sections, **kwargs)
        return open_tape_image(str(path))

    def test_eov_chain_and_later_volume_standalone(self):
        a = self.image(1, labeled(seq=8,end="EOV"))
        second = labeled(seq=8,sec=2)
        second[0][-1] = label("HDR2U3276000000 1")
        second[2][-1] = label("EOF2U3276000000 1")
        b = self.image(2, second + labeled("NEXT",seq=9,sec=2,volume=False))
        report = catalog_volume_set([a,b])
        self.assertEqual(len(report.files),2)
        chain = report.files[0].to_dict()
        self.assertEqual(chain["status"],"complete chain")
        self.assertEqual(chain["records"],4)
        self.assertEqual(chain["data_bytes"],12)
        self.assertEqual([p["input_volume"] for p in chain["parts"]],[1,2])
        self.assertIn("HDR2 bytes differ",chain["notes"][0])
        self.assertEqual(report.files[1].status,"complete section")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["volume-set",a.path,b.path,"--json"]),0)
        self.assertEqual(json.loads(out.getvalue()), report.to_dict())

    def test_does_not_join_wrong_order_identity_or_eof(self):
        a = self.image(1,labeled(seq=8,end="EOV"))
        for sections in (labeled(seq=9,sec=2),labeled(seq=8,sec=3),
                         labeled("OTHER",seq=8,sec=2),[[b"unknown"]]+labeled(seq=8,sec=2)):
            b = self.image(2,sections)
            result = catalog_volume_set([a,b])
            self.assertEqual(len(result.files),2)
            self.assertTrue(result.warnings)
            self.assertEqual(result.files[0].status,"missing continuation")
        b = self.image(2,labeled(seq=8,sec=2))
        self.assertEqual(len(catalog_volume_set([b,a]).files),2)
        a = self.image(1,labeled(seq=8))
        self.assertEqual(len(catalog_volume_set([a,b]).files),2)
        with self.assertRaises(ValueError):
            catalog_volume_set([a,a])

    def test_capture_flags_distinct_from_boundary_label_damage(self):
        a = self.image(1,labeled(end="EOV"),error=(1,0))
        b = self.image(2,labeled(sec=2))
        joined = catalog_volume_set([a,b]).files[0]
        self.assertEqual(joined.status,"complete chain")
        self.assertEqual(joined.capture_status,"suspect")
        a = self.image(1,labeled(end="EOV"),error=(2,0))
        self.assertEqual(len(catalog_volume_set([a,b]).files),2)
        a = self.image(1,labeled(end="EOV"),gap=True)
        self.assertEqual(len(catalog_volume_set([a,b]).files),2)

    def test_three_volume_missing_context_and_boundary_noise(self):
        a = self.image(1,labeled(end="EOV"))
        b = self.image(2,labeled(sec=2,end="EOV"))
        c = self.image(3,labeled(sec=3))
        self.assertEqual(len(catalog_volume_set([a,b,c]).files[0].parts),3)
        self.assertEqual(catalog_volume_set([a,b]).files[0].status,"missing continuation")
        self.assertEqual(catalog_volume_set([b,c]).files[0].status,"unresolved structure")
        a = self.image(1,labeled(end="EOV")+[[b"after"]])
        self.assertEqual(len(catalog_volume_set([a,b]).files),2)

    def test_combined_rows_and_wrapping(self):
        from ibm_tape import combined_browser_files, catalog_ibm, wrapped_map_rows
        a = self.image(1, labeled(seq=8,end="EOV"))
        b = self.image(2, labeled(seq=8,sec=2))
        c = self.image(3, labeled(seq=1))
        images = [a,b,c]
        cats = [catalog_ibm(i) for i in images]
        rows, warnings = combined_browser_files(images,cats)
        self.assertEqual([[p.volume_index for p in r.parts] for r in rows],[[0,1],[2]])
        self.assertTrue(warnings)
        rows,_ = combined_browser_files(images,cats,False)
        self.assertEqual(len(rows),3)
        groups = wrapped_map_rows(46,780)
        self.assertEqual([i for group in groups for i in group], list(range(46)))
        self.assertTrue(all(len(g)<=6 for g in groups))
        self.assertEqual([list(g) for g in wrapped_map_rows(2,1)],[[0],[1]])
