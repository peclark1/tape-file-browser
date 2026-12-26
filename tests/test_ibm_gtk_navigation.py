"""Optional GTK smoke test: run on a desktop with GTK4, or under Xvfb."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import time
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
            from gi.repository import Gtk, Gio, GLib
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
        cls.GLib = GLib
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
            self.assertFalse(win.record_box.get_visible())
            self.assertEqual(win.record_strings.get_n_items(),0)
            self.assertEqual(len(win._map_segments),2)
            self.assertTrue(win._map_buttons[1].has_css_class("tape-map-selected"))
            self.assertIn("NEXT",win.record_title.get_text())
            win.present()
            deadline = time.monotonic() + 2
            while win.map_sizer.get_width() <= 0 and time.monotonic() < deadline:
                self.GLib.MainContext.default().iteration(False)
                time.sleep(.01)
            self.assertGreater(win.map_sizer.get_width(),0)
            win.map_scale.set_selected(1)
            self.assertTrue(all(b.get_size_request()[0] >= 28 for b in win._map_buttons))
            win._map_buttons[0].emit("clicked")
            self.assertEqual(win.ibm_selection.get_selected(),0)
            # Exercise a secondary-click entry point and activate actual menu
            # buttons, not just direct calls to their handlers.
            class Gesture:
                def set_state(self, state):
                    pass
            win._on_map_context(Gesture(), 1, 0, 0, 0,
                                win._map_segments[1], win._map_buttons[1])
            self.assertEqual(win.ibm_selection.get_selected(), 1)
            popover = win._context_popover
            buttons = []
            button = popover.get_child().get_first_child()
            while button is not None:
                buttons.append(button)
                button = button.get_next_sibling()
            for button, (name, _label, _handler) in zip(buttons, win._file_action_specs):
                self.assertEqual(button.get_sensitive(), win.lookup_action(name).get_enabled())
            buttons[1].emit("clicked")
            self.assertTrue(win.record_box.get_visible())
            self.assertIn("NEXT", win.record_title.get_text())
            win._popup_file_menu(win._map_buttons[1])
            win._context_popover.get_child().get_first_child().emit("clicked")
            self.assertIn("properties", win.record_title.get_text())
            # A stale popup must not perform a file action on another row.
            win.inspector_button.set_active(False)
            win._popup_file_menu(win._map_buttons[1])
            stale = win._context_popover.get_child().get_first_child().get_next_sibling()
            win.ibm_selection.set_selected(0)
            stale.emit("clicked")
            self.assertFalse(win.record_box.get_visible())
            for _ in range(20):
                self.GLib.MainContext.default().iteration(False)
            win.on_ibm_activated(None,1)
            self.assertTrue(win.record_box.get_visible())
            self.assertEqual(win.record_strings.get_n_items(),6)
            win.ibm_selection.set_selected(0)
            win.record_selection.set_selected(3)
            self.assertIn("raw section 1",win.record_title.get_text())
            win.image_list.select_row(win.image_list.get_row_at_index(1))
            self.assertEqual(win.ibm_strings.get_n_items(),1)
            win.image_list.select_row(win.image_list.get_row_at_index(0))
            self.assertEqual(win.ibm_selection.get_selected(),0)
            self.assertEqual(win.record_selection.get_selected(),3)
            win.inspector_button.set_active(False)
            self.assertEqual(win.record_strings.get_n_items(),0)
            self.assertIn("properties",win.record_title.get_text())
            win.on_ibm_records(None,None)
            self.assertEqual(win.record_selection.get_selected(),3)
            win.on_ibm_properties(None,None)
            self.assertIn("properties",win.record_title.get_text())
            original_runner = win._run_ibm_operation
            win._run_ibm_operation = lambda message, work, complete: complete(work())
            win.on_ibm_donors(None,None)
            self.assertIn("Donor candidates",win.record_title.get_text())
            if getattr(win,"_donor_dialog",None):
                win._donor_dialog.response(self.Gtk.ResponseType.CLOSE)
            win._run_ibm_operation = original_runner
            win.raw_button.set_active(True)
            self.assertEqual(win.file_selection.get_selected(),4)
            self.assertEqual(win.record_selection.get_selected(),1)
            win.catalog_button.set_active(True)
            win.image_list.select_row(win.image_list.get_row_at_index(2))
            self.assertEqual(win.ibm_strings.get_n_items(),0)
            self.assertFalse(win.lookup_action("ibm-extract").get_enabled())
            self.assertEqual(len(win._map_segments),1)
            win._map_buttons[0].emit("clicked")
            self.assertFalse(win._ibm_mode())
            self.assertTrue(win.record_box.get_visible())
            win.raw_button.set_active(True)
            self.assertEqual(win.file_strings.get_n_items(),1)


    def test_checked_volumes_and_map_source_routing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = [root/n for n in ("v1.tap","v2.tap","other.tap")]
            write(paths[0], labeled("SPAN",seq=8,end="EOV"))
            write(paths[1], labeled("SPAN",seq=8,sec=2)+labeled("SECOND",seq=9,sec=2,volume=False))
            write(paths[2], labeled("SECOND",seq=1))
            win = self.module.TapeBrowserWindow(self.app)
            self.addCleanup(win.destroy)
            win.open_images = [self.module.OpenImageState(open_tape_image(str(p))) for p in paths]
            win._rebuild_image_rows()
            win.image_list.select_row(win.image_list.get_row_at_index(2))
            win.catalog_button.set_active(True)
            for i in (0,1):
                win.image_list.get_row_at_index(i).get_child().get_first_child().set_active(True)
            self.assertEqual(win.ibm_strings.get_n_items(),2)
            self.assertEqual(len(win._map_segments),3)
            self.assertEqual(win._map_sources,[0,1,1])
            win._map_buttons[1].emit("clicked")
            self.assertEqual(win.ibm_selection.get_selected(),0)
            self.assertEqual(sum(b.has_css_class("tape-map-selected") for b in win._map_buttons),2)
            self.assertFalse(win.lookup_action("ibm-extract").get_enabled())
            self.assertTrue(win.lookup_action("ibm-view").get_enabled())
            self.assertTrue(win.lookup_action("ibm-external").get_enabled())
            self.assertEqual(win._payload_stream().read(0,12),b"abcxyzabcxyz")
            win.on_ibm_view(None,None)
            self.assertIn("SPAN",win._payload_window.get_title())
            win._payload_window.close()
            win.on_ibm_records(None,None)
            self.assertEqual(win.record_strings.get_n_items(),14)
            win.record_selection.set_selected(10)
            self.assertIn(str(paths[1]),win.text_buffer.get_text(win.text_buffer.get_start_iter(),win.text_buffer.get_end_iter(),True))
            win._map_buttons[2].emit("clicked")
            self.assertEqual(win._selected_ibm_state().image.path,str(paths[1]))
            self.assertEqual(win._selected_ibm().name,"SECOND")
            win.join_button.set_active(False)
            self.assertEqual(win.ibm_strings.get_n_items(),3)
            win._map_width=300
            win._resize_tape_map()
            self.assertTrue(all(b.get_parent() is not None for b in win._map_buttons))
            win.raw_button.set_active(True)
            self.assertEqual(win._active_state().image.path,str(paths[2]))
            self.assertEqual(len(win._map_segments),3)

    def test_builder_dialog_and_preview(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / "base.tap"
            donor = Path(directory) / "donor.tap"
            write(base, labeled("OFFICE"))
            write(donor, labeled("OFFICE", data=(b"new",)))
            win = self.module.TapeBrowserWindow(self.app)
            self.addCleanup(win.destroy)
            win.open_images = [self.module.OpenImageState(open_tape_image(str(p)))
                               for p in (base, donor)]
            win._rebuild_image_rows()
            win.image_list.select_row(win.image_list.get_row_at_index(0))
            win.catalog_button.set_active(True)
            win.present()
            self.assertTrue(win.lookup_action("ibm-builder").get_enabled())
            win.lookup_action("ibm-builder").activate(None)
            dialog = win._builder_dialog
            self.assertIsNotNone(dialog)
            def descendants(widget):
                yield widget
                child = widget.get_first_child()
                while child is not None:
                    yield from descendants(child)
                    child = child.get_next_sibling()
            picker = next(w for w in descendants(dialog) if isinstance(w, self.Gtk.DropDown))
            picker.set_selected(1)
            # Use real preflight synchronously for deterministic GTK test.
            win._run_ibm_operation = lambda message, work, complete: complete(work())
            dialog.response(self.Gtk.ResponseType.ACCEPT)
            self.assertIsNotNone(win._builder_preview_dialog)
            win._builder_preview_dialog.response(self.Gtk.ResponseType.CANCEL)
            self.assertEqual(sorted(p.name for p in Path(directory).iterdir()), ["base.tap", "donor.tap"])

    def test_filename_mapping_and_remembered_chooser_folder(self):
        from tape_preferences import FileDialogPreferences, FileNameMappings
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "mapped.tap"
            write(image, labeled("Q5728CB1.B00"))
            win = self.module.TapeBrowserWindow(self.app)
            self.addCleanup(win.destroy)
            win.file_preferences = FileDialogPreferences(root)
            win.filename_mappings = FileNameMappings(root)
            win.open_images = [self.module.OpenImageState(open_tape_image(str(image)))]
            win._rebuild_image_rows()
            win.image_list.select_row(win.image_list.get_row_at_index(0))
            win.catalog_button.set_active(True)
            self.assertIn("#COBLIB", win.ibm_strings.get_string(0))
            self.assertIn("inferred", win.ibm_strings.get_string(0))
            self.assertIn("Filename interpretation", win.text_buffer.get_text(
                win.text_buffer.get_start_iter(), win.text_buffer.get_end_iter(), True))
            columns = win.ibm_view.get_columns()
            self.assertEqual(columns.get_item(2).get_title(), "Description")
            self.assertIn("#COBLIB", win._map_buttons[0].get_tooltip_text())
            win.file_preferences.remember(image)
            class Chooser:
                def set_current_folder(self, folder):
                    self.path = folder.get_path()
            chooser = Chooser()
            win._restore_dialog_folder(chooser)
            self.assertEqual(chooser.path, str(root))

    def test_configured_library_discovers_and_opens_candidate(self):
        from tape_library import LibrarySettings, SearchRoot, TapeLibrary
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root/"target.tap"
            collection = root/"collection"
            collection.mkdir()
            donor = collection/"donor.tap"
            write(target, labeled("COBOL",data=(b"aaa",b"bad")),error=(1,1))
            write(donor, labeled("COBOL",data=(b"aaa",b"bbb")))
            win = self.module.TapeBrowserWindow(self.app)
            self.addCleanup(win.destroy)
            win.library_settings = LibrarySettings((SearchRoot(str(collection)),),True)
            win.tape_library = TapeLibrary(root/"library.sqlite3")
            win.open_images = [self.module.OpenImageState(open_tape_image(str(target)))]
            win._rebuild_image_rows()
            win.image_list.select_row(win.image_list.get_row_at_index(0))
            win.catalog_button.set_active(True)
            self.assertTrue(win.lookup_action("ibm-donors").get_enabled())
            win.on_tape_library(None)
            self.assertIsNotNone(win._library_dialog)
            win._library_dialog.response(self.Gtk.ResponseType.CANCEL)
            win._run_ibm_operation = lambda message, work, complete: complete(work())
            win.on_ibm_donors(None,None)
            self.assertEqual(len(win.open_images),2)
            self.assertEqual(win.active_image_index,0)
            self.assertIn("Automatically opened read-only",win.text_buffer.get_text(
                win.text_buffer.get_start_iter(), win.text_buffer.get_end_iter(), True))
            win._donor_dialog.response(self.Gtk.ResponseType.CLOSE)

    def test_guided_repair_search_review_back_and_preview(self):
        from tape_library import LibrarySettings, SearchRoot, TapeLibrary
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            base=root/"base.tap"
            donor=root/"donor.tap"
            write(base,labeled("COBOL",data=(b"aaa",b"bad"))+
                  labeled("OFFICE",seq=2,volume=False,data=(b"old",)),error=(1,1))
            write(donor,labeled("COBOL",data=(b"aaa",b"bbb"))+
                  labeled("OFFICE",seq=2,volume=False,data=(b"new",)))
            win=self.module.TapeBrowserWindow(self.app)
            self.addCleanup(win.destroy)
            win.library_settings=LibrarySettings()
            win.tape_library=TapeLibrary(root/"cache.sqlite3")
            win.open_images=[self.module.OpenImageState(open_tape_image(str(p))) for p in (base,donor)]
            win._rebuild_image_rows()
            win.image_list.select_row(win.image_list.get_row_at_index(0))
            win.catalog_button.set_active(True)
            win._run_ibm_operation=lambda message,work,complete:complete(work())
            win.on_repair_tape(None)
            wizard=win._repair_wizard
            self.assertTrue(wizard.target_checks[1].get_active())
            self.assertFalse(wizard.target_checks[2].get_active())
            wizard.target_checks[2].set_active(True)  # manual restore-damage selection
            wizard.dialog.response(self.Gtk.ResponseType.ACCEPT)
            self.assertEqual(len(wizard.donor_pickers),2)
            wizard.donor_pickers[1][0].set_selected(1)
            wizard.donor_pickers[2][0].set_selected(1)
            self.assertFalse(wizard.dialog.get_widget_for_response(self.Gtk.ResponseType.ACCEPT).get_sensitive())
            wizard.review_check.set_active(True)
            self.assertTrue(wizard.dialog.get_widget_for_response(self.Gtk.ResponseType.ACCEPT).get_sensitive())
            wizard.dialog.response(self.Gtk.ResponseType.ACCEPT)
            self.assertEqual(len(wizard.review["builder_plan"]["replacements"]),2)
            self.assertFalse(wizard.unresolved_check.get_visible())
            wizard.dialog.response(self.Gtk.ResponseType.APPLY)
            self.assertEqual(wizard.donor_pickers[2][0].get_selected(),1)
            wizard.dialog.response(self.Gtk.ResponseType.CANCEL)
            self.assertFalse((root/"base-repaired.tap").exists())

    def test_context_repair_targets_selected_file_and_hides_blocked_donors(self):
        from tape_library import LibrarySettings, TapeLibrary
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            base,donor,bad=[root/name for name in ("base.tap","donor.tap","bad.tap")]
            write(base,labeled("OTHER",seq=38,sec=2)+
                  labeled("OFFICE",seq=39,sec=2,volume=False,data=(b"aaa",b"bad")),error=(4,1))
            write(donor,labeled("OFFICE",data=(b"aaa",b"bbb")))
            write(bad,labeled("OFFICE",data=(b"aaa",b"bad")),error=(1,1))
            win=self.module.TapeBrowserWindow(self.app)
            self.addCleanup(win.destroy)
            win.library_settings=LibrarySettings()
            win.tape_library=TapeLibrary(root/"cache.sqlite3")
            win.open_images=[self.module.OpenImageState(open_tape_image(str(p))) for p in (base,donor,bad)]
            win._rebuild_image_rows()
            win.image_list.select_row(win.image_list.get_row_at_index(0))
            win.catalog_button.set_active(True)
            win.ibm_selection.set_selected(1)
            win._run_ibm_operation=lambda message,work,complete:complete(work())
            win.lookup_action("ibm-repair").activate(None)
            wizard=win._repair_wizard
            self.assertEqual(wizard.focused_entry,2)
            self.assertEqual(list(wizard.donor_pickers),[2])
            self.assertIn("seq 39",wizard.search["groups"][0]["target"]["summary"])
            self.assertEqual(len(wizard.search["groups"][0]["candidates"]),2)
            picker,eligible=wizard.donor_pickers[2]
            self.assertEqual([c["path"] for c in eligible],[str(donor)])
            self.assertEqual(picker.get_model().get_n_items(),2)
            self.assertIsNone(wizard.dialog.get_widget_for_response(self.Gtk.ResponseType.APPLY))
            self.assertFalse(wizard.dialog.get_widget_for_response(self.Gtk.ResponseType.ACCEPT).get_sensitive())
            picker.set_selected(1)
            wizard.review_check.set_active(True)
            wizard.dialog.response(self.Gtk.ResponseType.ACCEPT)
            self.assertEqual(len(wizard.review["builder_plan"]["replacements"]),1)
            wizard.dialog.response(self.Gtk.ResponseType.APPLY)
            self.assertEqual(wizard.donor_pickers[2][0].get_selected(),1)
            wizard.dialog.response(self.Gtk.ResponseType.CANCEL)
            # Leading section 2 has no independently bounded start.
            win.ibm_selection.set_selected(0)
            win.lookup_action("ibm-repair").activate(None)
            wizard=win._repair_wizard
            self.assertEqual(list(wizard.donor_pickers),[1])
            self.assertFalse(wizard.donor_pickers[1][1])
            self.assertIn("possible multi-volume continuation",wizard.donor_details[1].get_text())
            self.assertFalse(wizard.dialog.get_widget_for_response(self.Gtk.ResponseType.ACCEPT).get_sensitive())
            wizard.dialog.response(self.Gtk.ResponseType.CANCEL)
            # Independently bounded target, but all matching donors are blocked.
            win.open_images.pop(1)
            win._rebuild_image_rows()
            win.image_list.select_row(win.image_list.get_row_at_index(0))
            win.ibm_selection.set_selected(1)
            win.lookup_action("ibm-repair").activate(None)
            wizard=win._repair_wizard
            self.assertEqual(list(wizard.donor_pickers),[2])
            self.assertFalse(wizard.donor_pickers[2][1])
            self.assertIn("No writer-eligible donors found",wizard.donor_details[2].get_text())
            self.assertFalse(wizard.dialog.get_widget_for_response(self.Gtk.ResponseType.ACCEPT).get_sensitive())
            wizard.dialog.response(self.Gtk.ResponseType.CANCEL)
            # Existing whole-tape entry point still enumerates both files.
            win.on_repair_tape(None)
            self.assertEqual(set(win._repair_wizard.target_checks),{1,2})
            win._repair_wizard.dialog.response(self.Gtk.ResponseType.CANCEL)

    def test_progressive_repair_explicit_consent_and_remaining_flags(self):
        from tape_library import LibrarySettings, TapeLibrary
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            base,donor=root/"base.tap",root/"donor.tap"
            data=(b"aaa",b"bbb",b"ccc",b"ddd")
            write(base,labeled("COBOL",data=data),error={(1,1),(1,2)})
            write(donor,labeled("COBOL",data=data),error=(1,2))
            win=self.module.TapeBrowserWindow(self.app)
            self.addCleanup(win.destroy)
            win.library_settings=LibrarySettings()
            win.tape_library=TapeLibrary(root/"cache.sqlite3")
            win.open_images=[self.module.OpenImageState(open_tape_image(str(p))) for p in (base,donor)]
            win._rebuild_image_rows()
            win.image_list.select_row(win.image_list.get_row_at_index(0))
            win.catalog_button.set_active(True)
            win._run_ibm_operation=lambda message,work,complete:complete(work())
            win.lookup_action("ibm-repair").activate(None)
            wizard=win._repair_wizard
            picker,eligible=wizard.donor_pickers[1]
            self.assertEqual(eligible[0]["strategy"],"improved replacement")
            picker.set_selected(1)
            self.assertIn("2 → 1",wizard.donor_details[1].get_text())
            self.assertFalse(wizard.dialog.get_widget_for_response(self.Gtk.ResponseType.ACCEPT).get_sensitive())
            wizard.review_check.set_active(True)
            wizard.dialog.response(self.Gtk.ResponseType.ACCEPT)
            self.assertEqual(wizard.review["repair"]["predicted_remaining_flagged_records"],1)
            self.assertTrue(wizard.unresolved_check.get_visible())
            self.assertIs(wizard.unresolved_check.get_parent(),wizard.dialog.get_content_area())
            save_button=wizard.dialog.get_widget_for_response(self.Gtk.ResponseType.ACCEPT)
            self.assertFalse(save_button.get_sensitive())
            wizard.unresolved_check.set_active(True)
            self.assertTrue(save_button.get_sensitive())
            wizard.unresolved_check.set_active(False)
            self.assertFalse(save_button.get_sensitive())
            wizard.unresolved_check.set_active(True)
            consent=[]
            wizard.save=lambda acknowledged:consent.append(acknowledged)
            wizard.dialog.response(self.Gtk.ResponseType.ACCEPT)
            self.assertEqual(consent,[True])

    def test_revision_inventory_search_and_save_annotation(self):
        from tape_library import LibrarySettings, SearchRoot, TapeLibrary
        from tape_revisions import RevisionNotes
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            base,donor=root/"G1749-base.tap",root/"G1749-donor.tap"
            write(base,labeled("TEST"),error=(1,0))
            write(donor,labeled("TEST"))
            win=self.module.TapeBrowserWindow(self.app)
            self.addCleanup(win.destroy)
            win.library_settings=LibrarySettings((SearchRoot(str(root)),),False)
            win.tape_library=TapeLibrary(root/"cache.sqlite3")
            win.tape_library.refresh(win.library_settings.roots)
            win.revision_notes=RevisionNotes(root/"notes.sqlite3")
            win.open_images=[self.module.OpenImageState(open_tape_image(str(base)))]
            win._rebuild_image_rows()
            win.image_list.select_row(win.image_list.get_row_at_index(0))
            win._run_ibm_operation=lambda message,work,complete:complete(work())
            win.revisions_button.emit("clicked")
            browser=win._revision_browser
            browser.query.set_text("G1749")
            browser.dialog.response(self.Gtk.ResponseType.ACCEPT)
            self.assertEqual(len(browser.rows),2)
            self.assertEqual(browser.report["baseline"],str(base))
            browser.selection.set_selected(0)
            self.assertEqual(browser.rows[0]["path"],str(donor))
            browser.classification.set_selected(3)
            browser.test_status.set_selected(1)
            browser.note.set_text("Tested image")
            browser.save_note.emit("clicked")
            self.assertEqual(win.revision_notes.get(browser.rows[0]["sha256"])["test"],"IPL passed")
            browser.dialog.response(self.Gtk.ResponseType.CLOSE)


if __name__ == "__main__":
    unittest.main()
