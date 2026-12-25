"""Pure map geometry and catalog coverage tests (no GUI dependencies)."""
from pathlib import Path
import tempfile
import unittest

from ibm_tape import catalog_ibm, tape_map_segments, tape_map_widths, legacy_label_date
from tape_formats import open_tape_image
from test_ibm_tape import labeled, write


class TapeMapTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "synthetic.tap"

    def map(self, sections, named=True, **kwargs):
        write(self.path, sections, **kwargs)
        image = open_tape_image(str(self.path))
        segments = tape_map_segments(image, catalog_ibm(image), named)
        self.assertEqual([n for s in segments for n in s.sections], list(range(len(image.files))))
        self.assertEqual(sum(s.payload_bytes for s in segments), image.total_bytes)
        self.assertEqual(sum(s.records for s in segments), image.total_records)
        return segments

    def test_named_raw_and_unassigned(self):
        sections = labeled("DUP", seq=1) + [[b"unknown"], []] + labeled("DUP", seq=2, volume=False)
        named = self.map(sections)
        self.assertEqual([s.ibm_index for s in named], [0,None,None,1])
        self.assertEqual([s.status for s in named], ["complete","unclassified","unclassified","complete"])
        self.assertEqual(named[2].payload_bytes, 0)
        raw = self.map(sections, named=False)
        self.assertTrue(all(len(s.sections) == 1 and s.ibm_index is None for s in raw))

    def test_continuation_warning_and_orphan(self):
        sections = labeled(end="EOV") + labeled(sec=2, seq=1, volume=False)
        self.assertEqual([s.status for s in self.map(sections)], ["continuation","complete"])
        self.assertEqual(self.map(sections, error=(1,0))[0].status, "warning")
        self.assertEqual(self.map(labeled(count=8))[0].status,"warning")
        self.assertEqual(self.map(labeled()[:2])[0].status,"warning")
        self.assertEqual(self.map([labeled()[2]])[0].status,"unclassified")

    def test_equal_proportional_minimum_and_overflow(self):
        seg = self.map([[b"x"*1000], [b"a"], []])
        widths = tape_map_widths(seg, 300, False)
        self.assertEqual(sum(widths)+4,300)
        self.assertGreater(widths[0], widths[1])
        self.assertTrue(all(w >= 28 for w in widths))
        eq = tape_map_widths(seg, 300, True)
        self.assertLessEqual(max(eq)-min(eq),1)
        self.assertEqual(tape_map_widths(seg, 1, False),[28]*3)
        self.assertEqual(tape_map_widths([], 0, False), [])
        empty = self.map([[],[]])
        self.assertEqual(tape_map_widths(empty, 102, False), [50,50])

    def test_legacy_date_is_conservative(self):
        self.assertEqual(legacy_label_date(" 88297"), "1988-10-23")
        for raw in (" 89366", " 88000", " 99999", "188297", "?", " 88xxx"):
            self.assertIsNone(legacy_label_date(raw))
