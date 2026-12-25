import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tape_preferences import FileDialogPreferences, FileNameMappings
from tape_tool import main
from test_ibm_tape import labeled, write


class PreferencesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_last_directory_shared_and_persisted(self):
        config = self.root / "config"
        old, new = self.root / "old", self.root / "new"
        old.mkdir()
        new.mkdir()
        p = FileDialogPreferences(config)
        self.assertEqual(p.folder(old), old)
        p.remember(new / "tape.tap")
        self.assertEqual(FileDialogPreferences(config).folder(old), new)
        new.rmdir()
        self.assertEqual(FileDialogPreferences(config).folder(old), old)

    def test_malformed_or_unwritable_settings_do_not_block_file_operations(self):
        config = self.root / "config"
        config.mkdir()
        (config / "file-dialogs.json").write_text('{"last_directory": 123}')
        self.assertIsNone(FileDialogPreferences(config).folder())
        (config / "file-dialogs.json").write_text("{broken")
        self.assertIsNone(FileDialogPreferences(config).folder())
        bad = self.root / "not-a-directory"
        bad.write_text("test")
        prefs = FileDialogPreferences(bad)
        prefs.remember(self.root / "new.tap")
        self.assertEqual(prefs.folder(), self.root)

    def test_builtin_documented_and_inferred(self):
        mappings = FileNameMappings(self.root)
        self.assertFalse(mappings.warnings)
        self.assertEqual(mappings.lookup("QFILEMCD").confidence, "documented")
        self.assertIn("#COBLIB", mappings.lookup("Q5728CB1.B00").description)
        self.assertEqual(mappings.lookup("QCB1.L2924.B01").confidence, "inferred")
        self.assertIn("folder/profile", mappings.lookup("QWP1.L2924.A02").description)
        self.assertIsNone(mappings.lookup("Q5728CB1.B99"))
        self.assertIsNone(mappings.lookup("UNRELATED"))

    def test_user_exact_and_glob_override_and_malformed_fallback(self):
        path = self.root / "ibm-file-mappings.json"
        def rule(pattern, description):
            return dict(pattern=pattern, description=description, confidence="user", source="local notes")
        path.write_text(json.dumps([rule("Q5728CB1.*", "user glob"), rule("Q5728CB1.B00", "exact")]))
        mappings = FileNameMappings(self.root)
        self.assertEqual(mappings.lookup("q5728cb1.b00").description, "exact")
        self.assertEqual(mappings.lookup("Q5728CB1.B01").description, "user glob")
        self.assertEqual(mappings.lookup("QFILEIPL").confidence, "documented")
        path.write_text(json.dumps([rule("QFILEIPL", "bad\tcolumn")]))
        mappings = FileNameMappings(self.root)
        self.assertTrue(mappings.warnings)
        self.assertEqual(mappings.lookup("QFILEIPL").confidence, "documented")

    def test_cli_opt_in_preserves_raw_catalog_schema(self):
        image = self.root / "fixture.tap"
        write(image, labeled("QFILEMCD"))
        with patch.dict("os.environ", {"XDG_CONFIG_HOME": str(self.root)}):
            for extra in ([], ["--descriptions"]):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    self.assertEqual(main(["catalog", str(image), "--json"]+extra), 0)
                item = json.loads(output.getvalue())["files"][0]
                self.assertEqual("interpretation" in item, bool(extra))
                if extra:
                    self.assertEqual(item["interpretation"]["confidence"], "documented")
