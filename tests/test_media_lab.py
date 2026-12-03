"""Verify checkpoint admissibility and background-noise comparison."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

from tools.media_lab import compare, verify_checkpoint


@unittest.skipUnless(sys.platform.startswith("linux"), "Solstice locks require Linux")
class LabTests(unittest.TestCase):
    def test_control_sector_changes_are_separated_from_treatment_candidates(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            baseline, control, treated = [root / name for name in ("baseline", "control", "treated")]
            for run, changes in ((baseline, {}), (control, {0: 1}), (treated, {0: 1, 2: 2})):
                run.mkdir()
                (run / "chassis.toml").write_text('[disk_unit.1]\nimage = "unit.raw"\n')
                sectors = bytes(changes.get(i, 0) for i in range(3))
                (run / "unit.raw").write_bytes(b"".join(bytes([byte]) + bytes(519) for byte in sectors))
            report = compare(baseline, control, treated, None)["1"]
            self.assertEqual(report["treatment_only_candidates"], [2])
            self.assertEqual(report["control_only_candidates"], [])
            self.assertEqual(report["header_changes"], [1, 2, 1])

    def test_require_final_guest_power_off_not_generic_guest_exit(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            checkpoint = run / "kept" / "control"
            checkpoint.mkdir(parents=True)
            (run / "summary.json").write_text(json.dumps(dict(verdict="PASS")))
            phase = run / "phase-1"
            phase.mkdir()
            events = phase / "events.jsonl"
            events.write_text(json.dumps(dict(kind="STOP", **{"class": "GUEST"}, text="Machine check")) + "\n")
            with self.assertRaisesRegex(ValueError, "power-off"):
                verify_checkpoint(checkpoint)
            events.write_text(json.dumps(dict(kind="STOP", **{"class": "GUEST"},
                                              text="GUEST POWERED OFF THE MACHINE")) + "\n")
            verify_checkpoint(checkpoint)
