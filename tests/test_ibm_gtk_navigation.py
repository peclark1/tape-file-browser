"""Optional GTK smoke test: run on a desktop with GTK4, or under Xvfb."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest

from tape_formats import open_tape_image
from test_ibm_tape import labeled, write


class GTKNavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            raise unittest.SkipTest("No graphical display for GTK4 smoke test")
        try:
            import gi
            gi.require_version("Gtk", "4.0")
            from gi.repository import Gtk, Gio
        except (ImportError, ValueError):
            raise unittest.SkipTest("GTK4 bindings unavailable")
        if not Gtk.init_check():
            raise unittest.SkipTest("GTK4 display initialization failed")
        spec = importlib.util.spec_from_file_location(
            "tape_browser_gtk_test", Path(__file__).resolve().parents[1]/"tape-file-browser.py")
        cls.module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = cls.module
        spec.loader.exec_module(cls.module)
        cls.Gtk = Gtk
        cls.app = Gtk.Application(application_id="com.peclark.TapeFileBrowser.Test",
                                  flags=Gio.ApplicationFlags.NON_UNIQUE)
        cls.app.register(None)

    def test_named_raw_selection_records_and_unlabeled_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first, second, third = [root/name for name in ("a.tap","b.tap","raw.tap")]
            write(first,labeled(seq=8)+labeled("NEXT",seq=12,volume=False))
            write(second,labeled(seq=1))
            write(third,[[b"raw data"]])
            win = self.module.TapeBrowserWindow(self.app)
            self.addCleanup(win.destroy)
            win.open_images = [self.module.OpenImageState(open_tape_image(str(p)))
                               for p in (first,second,third)]
            win._rebuild_image_rows()
            win.image_list.select_row(win.image_list.get_row_at_index(0))
            self.assertEqual(win.file_strings.get_n_items(),6)
            win.file_selection.set_selected(4)
            win.record_selection.set_selected(1)
            win.catalog_button.set_active(True)
            self.assertEqual(win.ibm_strings.get_n_items(),2)
            self.assertEqual(win.ibm_selection.get_selected(),1)
            self.assertEqual(win.record_strings.get_n_items(),6)
            self.assertIn("NEXT",win.record_title.get_text())
            win.ibm_selection.set_selected(0)
            win.record_selection.set_selected(3)
            self.assertIn("raw section 1",win.record_title.get_text())
            win.image_list.select_row(win.image_list.get_row_at_index(1))
            self.assertEqual(win.ibm_strings.get_n_items(),1)
            win.image_list.select_row(win.image_list.get_row_at_index(0))
            self.assertEqual(win.ibm_selection.get_selected(),0)
            self.assertEqual(win.record_selection.get_selected(),3)
            win.on_ibm_properties(None,None)
            self.assertIn("properties",win.record_title.get_text())
            win.on_ibm_donors(None,None)
            self.assertIn("Donor candidates",win.record_title.get_text())
            win.raw_button.set_active(True)
            self.assertEqual(win.file_selection.get_selected(),4)
            self.assertEqual(win.record_selection.get_selected(),1)
            win.catalog_button.set_active(True)
            win.image_list.select_row(win.image_list.get_row_at_index(2))
            self.assertEqual(win.ibm_strings.get_n_items(),0)
            self.assertFalse(win.lookup_action("ibm-extract").get_enabled())
            win.raw_button.set_active(True)
            self.assertEqual(win.file_strings.get_n_items(),1)


if __name__ == "__main__":
    unittest.main()
