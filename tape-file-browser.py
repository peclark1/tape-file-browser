#!/usr/bin/env python3

import argparse
import json
import os
import sys
import threading
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from functools import cached_property

from ibm_tape import (browse_catalog, compare_ibm_files,
                      extraction_block_reason, extract_ibm_file_with_report, ibm_file_columns, ibm_file_details,
                      ibm_record_refs, matching_ibm_files, tape_map_segments, tape_map_widths,
                      combined_browser_files, wrapped_map_rows)

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk, Pango

from tape_formats import (
    ConversionReport,
    TapeImage,
    convert_tape,
    logical_sha256,
    open_tape_image,
    verify_logical_tapes,
)
from tape_text import format_ebcdic, ebcdic_text, size_summary
from tape_builder import plan_tape, build_tape
from tape_preferences import FileDialogPreferences, FileNameMappings
from tape_library import LibrarySettings, SearchRoot, TapeLibrary, evaluate_donors, signature
from tape_repair_gui import RepairWizard
from tape_revisions import RevisionNotes
from tape_revisions_gui import RevisionBrowser
from tape_payload import PayloadStream, prepare_viewer_copy, viewer_argv, search_bytes

APP_ID = "com.peclark.TapeFileBrowser"


@dataclass
class OpenImageState:
    image: TapeImage
    file_index: int = 0
    record_index: int = 0
    compare_selected: bool = False
    ibm_index: int | None = None
    ibm_record_index: int | None = None

    def __post_init__(self):
        self.source_stamp = PayloadStream._stat(self.image.path)

    @cached_property
    def catalog(self):
        return browse_catalog(self.image)


class TapeBrowserWindow(Gtk.ApplicationWindow):
    def __init__(self, app, initial_paths=None):
        super().__init__(application=app)
        self.set_title("Tape File Browser")
        self.set_default_size(1280, 800)

        self.open_images: list[OpenImageState] = []
        self.active_image_index: int | None = None
        self.tap: TapeImage | None = None
        self.initial_paths = list(initial_paths or [])
        self.file_preferences = FileDialogPreferences()
        self.filename_mappings = FileNameMappings()
        self.tape_library = TapeLibrary()
        self.revision_notes = RevisionNotes()
        self.library_config_error = None
        try:
            self.library_settings = LibrarySettings.load()
        except (ValueError, OSError) as exc:
            self.library_settings = LibrarySettings()
            self.library_config_error = str(exc)
        self._file_dialog = None
        self._convert_dialog = None
        self._busy_window = None
        self._busy_label = None
        self._busy_spinner = None
        self._rebuilding_navigation = False
        self._record_rows = []
        self._ibm_operation = False
        self._extract_dialog = None
        self._compare_file_dialog = None
        self._map_segments = []
        self._map_buttons = []
        self._map_sources = []
        self._browse_states = []
        self._ibm_rows = []
        self._ibm_row_lookup = {}
        self._combined_record_positions = {}
        self._combined_selection = None
        self._volume_warnings = []
        self._map_width = 0
        self._map_resize_pending = False

        self._build_ui()

        if self.initial_paths:
            GLib.idle_add(self.load_tapes, self.initial_paths)

    def _build_ui(self):
        header = Gtk.HeaderBar()
        self.set_titlebar(header)

        self.open_button = Gtk.Button(label="Open…")
        self.open_button.set_icon_name("document-open-symbolic")
        self.open_button.connect("clicked", self.on_open_clicked)
        header.pack_start(self.open_button)

        self.close_button = Gtk.Button(label="Close")
        self.close_button.set_icon_name("window-close-symbolic")
        self.close_button.set_sensitive(False)
        self.close_button.connect("clicked", self.on_close_clicked)
        header.pack_start(self.close_button)

        self.convert_button = Gtk.Button(label="Convert…")
        self.convert_button.set_icon_name("document-save-as-symbolic")
        self.convert_button.set_sensitive(False)
        self.convert_button.connect("clicked", self.on_convert_clicked)
        header.pack_start(self.convert_button)

        self.compare_button = Gtk.Button(label="Compare")
        self.compare_button.set_icon_name("view-compare-symbolic")
        self.compare_button.set_sensitive(False)
        self.compare_button.connect("clicked", self.on_compare_clicked)
        header.pack_start(self.compare_button)
        self.library_button = Gtk.Button(label="Tape Library…")
        self.library_button.set_tooltip_text("Configure donor search directories and refresh the local index")
        self.library_button.connect("clicked", self.on_tape_library)
        header.pack_start(self.library_button)
        self.revisions_button = Gtk.Button(label="Revisions…")
        self.revisions_button.set_tooltip_text("Compare recovered tape versions and track restore-test notes")
        self.revisions_button.connect("clicked", self.on_revisions)
        header.pack_start(self.revisions_button)
        self.repair_button = Gtk.Button(label="Repair…")
        self.repair_button.set_tooltip_text("Guided repair wizard — create a new tape using donors")
        self.repair_button.connect("clicked", self.on_repair_tape)
        header.pack_start(self.repair_button)

        modes = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        modes.add_css_class("linked")
        self.raw_button = Gtk.ToggleButton(label="Raw Sections")
        self.catalog_button = Gtk.ToggleButton(label="IBM Files")
        self.catalog_button.set_group(self.raw_button)
        self.raw_button.set_active(True)
        self.raw_button.set_tooltip_text("Browse physical tape-mark-delimited sections")
        self.catalog_button.set_tooltip_text("Browse named IBM files and their records")
        self.catalog_button.connect("toggled", self.on_catalog_clicked)
        modes.append(self.raw_button)
        modes.append(self.catalog_button)
        header.pack_start(modes)

        self.spinner = Gtk.Spinner()
        header.pack_end(self.spinner)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_child(outer)

        # Like the TUI, navigation lives across the top and wide content uses
        # the full-width lower pane.
        self.main_pane = Gtk.Paned.new(Gtk.Orientation.VERTICAL)
        self.main_pane.set_position(330)
        self.main_pane.set_wide_handle(True)
        self.main_pane.set_vexpand(True)
        outer.append(self.main_pane)

        top_pane = Gtk.Paned.new(Gtk.Orientation.HORIZONTAL)
        top_pane.set_position(270)
        top_pane.set_wide_handle(True)
        self.main_pane.set_start_child(top_pane)
        self.main_pane.set_resize_start_child(True)
        self.main_pane.set_shrink_start_child(False)

        image_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        image_box.set_margin_top(8)
        image_box.set_margin_bottom(8)
        image_box.set_margin_start(8)
        image_box.set_margin_end(4)

        image_heading = Gtk.Label(label="Images", xalign=0)
        image_heading.add_css_class("heading")
        image_box.append(image_heading)

        self.image_list = Gtk.ListBox()
        self.image_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.image_list.connect("row-selected", self.on_image_selected)

        image_scroll = Gtk.ScrolledWindow()
        image_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        image_scroll.set_vexpand(True)
        image_scroll.set_child(self.image_list)
        image_box.append(image_scroll)

        compare_hint = Gtk.Label(
            label="Check images to browse or compare", xalign=0
        )
        compare_hint.add_css_class("dim-label")
        image_box.append(compare_hint)

        top_pane.set_start_child(image_box)
        top_pane.set_resize_start_child(False)
        top_pane.set_shrink_start_child(False)

        nav_pane = Gtk.Paned.new(Gtk.Orientation.HORIZONTAL)
        nav_pane.set_position(390)
        self.nav_pane = nav_pane
        nav_pane.set_wide_handle(True)
        top_pane.set_end_child(nav_pane)

        file_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        file_box.set_margin_top(8)
        file_box.set_margin_bottom(8)
        file_box.set_margin_start(4)
        file_box.set_margin_end(4)

        file_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.file_heading = Gtk.Label(label="Tape sections", xalign=0)
        self.file_heading.add_css_class("heading")
        self.file_heading.set_hexpand(True)
        file_header.append(self.file_heading)
        self.join_button = Gtk.CheckButton(label="Join ordered volumes")
        self.join_button.set_active(True)
        self.join_button.set_visible(False)
        self.join_button.set_tooltip_text("Validate continuations in the Images list order (top to bottom). Unrelated files remain separate.")
        self.join_button.connect("toggled", lambda *_: self._populate_navigation())
        file_header.append(self.join_button)
        self.inspector_button = Gtk.ToggleButton(label="Browse Records")
        self.inspector_button.set_visible(False)
        self.inspector_button.connect("toggled", self.on_inspector_toggled)
        file_header.append(self.inspector_button)
        self.file_menu = Gtk.MenuButton(label="File actions")
        self.file_menu.set_visible(False)
        self.file_menu.set_menu_model(self._make_file_menu())
        file_header.append(self.file_menu)
        file_box.append(file_header)

        self.file_strings = Gtk.StringList.new([])
        self.file_selection = Gtk.SingleSelection.new(self.file_strings)
        self.file_selection.set_autoselect(False)
        self.file_selection.set_can_unselect(True)
        self.file_factory = self._make_string_factory()
        self.file_view = Gtk.ListView(
            model=self.file_selection, factory=self.file_factory
        )
        self.file_view.set_single_click_activate(False)
        self.file_selection.connect("notify::selected", self.on_file_selected)

        file_scroll = Gtk.ScrolledWindow()
        file_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        file_scroll.set_vexpand(True)
        file_scroll.set_child(self.file_view)
        self.file_stack = Gtk.Stack()
        self.file_stack.set_vexpand(True)
        self.file_stack.add_named(file_scroll, "raw")

        self.ibm_strings = Gtk.StringList.new([])
        self.ibm_selection = Gtk.SingleSelection.new(self.ibm_strings)
        self.ibm_selection.set_autoselect(False)
        self.ibm_selection.set_can_unselect(True)
        self.ibm_view = Gtk.ColumnView(model=self.ibm_selection)
        self.ibm_view.set_single_click_activate(False)
        self.ibm_view.set_show_row_separators(True)
        for i, (title, width) in enumerate((
            ("Seq", 52), ("File name", 155), ("Records", 80),
            ("Bytes", 105), ("Capture", 145), ("Structure", 155), ("Sec", 70), ("Source", 155), ("Description", 300),
        )):
            column = Gtk.ColumnViewColumn.new(title, self._make_ibm_column_factory(i))
            column.set_fixed_width(width)
            column.set_resizable(True)
            column.set_expand(i == 1)
            if i == 8:
                self.ibm_view.insert_column(2, column)
            else:
                self.ibm_view.append_column(column)
        self.ibm_selection.connect("notify::selected", self.on_ibm_selected)
        self.ibm_view.connect("activate", self.on_ibm_activated)
        ibm_scroll = Gtk.ScrolledWindow()
        ibm_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        ibm_scroll.set_vexpand(True)
        ibm_scroll.set_child(self.ibm_view)
        self.file_stack.add_named(ibm_scroll, "ibm")
        self.file_stack.set_visible_child_name("raw")
        file_box.append(self.file_stack)

        nav_pane.set_start_child(file_box)
        nav_pane.set_resize_start_child(True)
        nav_pane.set_shrink_start_child(False)

        record_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.record_box = record_box
        record_box.set_margin_top(8)
        record_box.set_margin_bottom(8)
        record_box.set_margin_start(4)
        record_box.set_margin_end(8)

        self.record_heading = Gtk.Label(label="Records", xalign=0)
        self.record_heading.add_css_class("heading")
        record_box.append(self.record_heading)

        self.record_strings = Gtk.StringList.new([])
        self.record_selection = Gtk.SingleSelection.new(self.record_strings)
        self.record_selection.set_autoselect(False)
        self.record_selection.set_can_unselect(True)
        self.record_factory = self._make_string_factory()
        self.record_view = Gtk.ListView(
            model=self.record_selection, factory=self.record_factory
        )
        self.record_selection.connect(
            "notify::selected", self.on_record_selected
        )

        record_scroll = Gtk.ScrolledWindow()
        record_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        record_scroll.set_vexpand(True)
        record_scroll.set_child(self.record_view)
        record_box.append(record_scroll)
        nav_pane.set_end_child(record_box)
        nav_pane.set_resize_end_child(True)
        nav_pane.set_shrink_end_child(False)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        text_box.set_margin_top(6)
        text_box.set_margin_bottom(8)
        text_box.set_margin_start(8)
        text_box.set_margin_end(8)

        self.record_title = Gtk.Label(label="Record view", xalign=0)
        self.record_title.add_css_class("heading")
        text_box.append(self.record_title)

        self.text_view = self._make_text_view(
            "Open one or more SIMH .tap or AWS .aws images. "
            "Select an image, tape file, and record to browse its contents."
        )
        self.text_buffer = self.text_view.get_buffer()

        self.text_scroll = Gtk.ScrolledWindow()
        self.text_scroll.set_policy(
            Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC
        )
        self.text_scroll.set_hexpand(True)
        self.text_scroll.set_vexpand(True)
        self.text_scroll.set_child(self.text_view)
        text_box.append(self.text_scroll)

        self.main_pane.set_end_child(text_box)
        self.main_pane.set_resize_end_child(True)
        self.main_pane.set_shrink_end_child(False)

        separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        outer.append(separator)
        self._build_tape_map(outer)

        self.status = Gtk.Label(label="No tape images loaded", xalign=0)
        self.status.set_margin_top(5)
        self.status.set_margin_bottom(5)
        self.status.set_margin_start(8)
        self.status.set_margin_end(8)
        self.status.set_ellipsize(Pango.EllipsizeMode.END)
        outer.append(self.status)

    def _build_tape_map(self, outer):
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        panel.set_margin_start(8)
        panel.set_margin_end(8)
        panel.set_margin_top(5)
        panel.set_margin_bottom(5)
        heading = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.map_heading = Gtk.Label(label="Tape map", xalign=0)
        self.map_heading.add_css_class("heading")
        self.map_heading.set_hexpand(True)
        heading.append(self.map_heading)
        self.map_scale = Gtk.DropDown.new_from_strings(["Auto wrap", "Equal width", "By captured size"])
        self.map_scale.set_tooltip_text("Captured payload bytes, not physical tape distance. Tiny sections have a minimum width.")
        self.map_scale.connect("notify::selected", lambda *_: self._resize_tape_map())
        heading.append(self.map_scale)
        panel.append(heading)

        endpoints = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        start = Gtk.Label(label="BOT", xalign=0, hexpand=True)
        end = Gtk.Label(label="End of image", xalign=1)
        endpoints.append(start)
        endpoints.append(end)
        panel.append(endpoints)

        # A size-only base widget drives native, keyboard-accessible segment
        # buttons. No cairo dependency or per-frame polling is necessary.
        overlay = Gtk.Overlay()
        self.map_sizer = Gtk.DrawingArea()
        self.map_sizer.set_content_height(66)
        self.map_sizer.connect("resize", self._on_map_resize)
        overlay.set_child(self.map_sizer)
        self.map_scroll = Gtk.ScrolledWindow()
        self.map_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.map_scroll.set_propagate_natural_width(False)
        self.map_strip = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self.map_strip.set_valign(Gtk.Align.START)
        self.map_scroll.set_child(self.map_strip)
        overlay.add_overlay(self.map_scroll)
        overlay.set_measure_overlay(self.map_scroll, False)
        panel.append(overlay)

        legend = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        for status, label in (
            ("complete", "Complete section"),
            ("continuation", "EOV / continues"),
            ("warning", "Flagged / structural warning"),
            ("unclassified", "Unclassified"),
        ):
            pair = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            swatch = Gtk.Label(label=" ")
            swatch.set_size_request(12, 12)
            swatch.add_css_class("tape-map-" + status)
            pair.append(swatch)
            pair.append(Gtk.Label(label=label))
            legend.append(pair)
        panel.append(legend)
        self.map_detail = Gtk.Label(label="No tape image selected", xalign=0)
        self.map_detail.set_ellipsize(Pango.EllipsizeMode.END)
        self.map_detail.add_css_class("dim-label")
        panel.append(self.map_detail)

        provider = Gtk.CssProvider()
        provider.load_from_data(b"""
            button.tape-map-segment { min-width: 0; min-height: 42px;
                padding: 2px; border-radius: 3px; border: 2px solid transparent;
                color: white; background-image: none; box-shadow: none; }
            .tape-map-complete { background-color: #416e80; color: white; }
            .tape-map-continuation { background-color: #8a681d; color: white; }
            .tape-map-replacement { background-color: #417c5a; color: white; }
            .tape-map-warning { background-color: #a33d3d; color: white; }
            .tape-map-unclassified { background-color: #60656a; color: white; }
            button.tape-map-segment.tape-map-selected { border-color: #ffad69;
                box-shadow: inset 0 0 0 1px #ffad69; }
            button.tape-map-segment:hover { border-color: #e9e9e9; }
        """)
        Gtk.StyleContext.add_provider_for_display(
            self.get_display(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        outer.append(panel)

    def _on_map_resize(self, _area, width, _height):
        self._map_width = width
        if not self._map_resize_pending:
            self._map_resize_pending = True
            GLib.idle_add(self._resize_tape_map)

    def _resize_tape_map(self):
        self._map_resize_pending = False
        width = max(100, (self._map_width or 800) - 18)
        # Reparent existing buttons, preserving click handlers and selection.
        for button in self._map_buttons:
            parent = button.get_parent()
            if parent is not None:
                parent.remove(button)
        while self.map_strip.get_first_child() is not None:
            self.map_strip.remove(self.map_strip.get_first_child())
        mode = self.map_scale.get_selected()
        count_rows = 0
        for source in dict.fromkeys(self._map_sources):
            indexes = [i for i, v in enumerate(self._map_sources) if v == source]
            if len(set(self._map_sources)) > 1:
                label = Gtk.Label(label=f"{self._source_name(source)} — BOT → end of image", xalign=0)
                label.set_ellipsize(Pango.EllipsizeMode.END)
                self.map_strip.append(label)
            groups = wrapped_map_rows(len(indexes), width) if mode == 0 else [range(len(indexes))]
            for group in groups:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
                ids = [indexes[i] for i in group]
                segs = [self._map_segments[i] for i in ids]
                widths = tape_map_widths(segs, width, mode == 1 or (mode == 0 and len(groups)>1),
                                         minimum=120 if mode == 0 else 28)
                for i, w in zip(ids, widths):
                    self._map_buttons[i].set_size_request(w, 48)
                    row.append(self._map_buttons[i])
                self.map_strip.append(row)
                count_rows += 1
        headers = len(set(self._map_sources)) if len(set(self._map_sources)) > 1 else 0
        self.map_sizer.set_content_height(min(235, max(66, count_rows * 54 + headers * 23 + 8)))
        return False

    def _source_name(self, source):
        state = self._browse_states[source]
        return f"{source+1}: {os.path.basename(state.image.path)}"

    def _clear_tape_map(self):
        self._map_segments = []
        self._map_buttons = []
        self._map_sources = []
        while self.map_strip.get_first_child() is not None:
            self.map_strip.remove(self.map_strip.get_first_child())
        self.map_sizer.set_content_height(66)
        self.map_heading.set_text("Tape map")
        self.map_detail.set_text("No tape image selected")
        self.map_detail.set_tooltip_text(None)

    def _rebuild_tape_map(self):
        self._clear_tape_map()
        if not self._browse_states:
            return
        for source, state in enumerate(self._browse_states):
            for segment in tape_map_segments(state.image, state.catalog, self._ibm_mode()):
                self._map_sources.append(source)
                self._map_segments.append(segment)
                button = Gtk.Button()
                button.add_css_class("tape-map-segment")
                button.add_css_class("tape-map-" + segment.status)
                label = Gtk.Label(label=segment.name)
                label.set_ellipsize(Pango.EllipsizeMode.END)
                label.set_max_width_chars(1)
                label.set_hexpand(True)
                button.set_child(label)
                interpretation = self.filename_mappings.display(segment.name) if segment.ibm_index is not None else ""
                button.set_tooltip_text(self._source_name(source) + "\n" + segment.tooltip + ("\n" + interpretation if interpretation else ""))
                button.connect("clicked", self._on_map_clicked, source, segment)
                if segment.ibm_index is not None:
                    gesture = Gtk.GestureClick.new()
                    gesture.set_button(3)
                    gesture.connect("pressed", self._on_map_context, source, segment, button)
                    button.add_controller(gesture)
                self._map_buttons.append(button)
        total = sum(s.image.total_bytes for s in self._browse_states)
        self.map_heading.set_text(f"Tape map — {len(self._map_segments):,} extents · {total:,} captured bytes")
        self._resize_tape_map()
        self._sync_map_selection()

    def _on_map_context(self, gesture, _count, _x, _y, source, segment, button):
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self._on_map_clicked(button, source, segment)
        self._popup_file_menu(button)

    def _on_map_clicked(self, _button, source, segment):
        if source >= len(self._browse_states):
            return
        state = self._browse_states[source]
        if self._ibm_mode() and segment.ibm_index is not None:
            index = self._ibm_row_lookup.get((source, segment.ibm_index))
            if index is None:
                return
            selection, view = self.ibm_selection, self.ibm_view
        else:
            if self._ibm_mode():
                # Raw mode deliberately targets the physical image, not the set.
                index = next(i for i, s in enumerate(self.open_images) if s is state)
                self.image_list.select_row(self.image_list.get_row_at_index(index))
                self.raw_button.set_active(True)
            selection, view, index = self.file_selection, self.file_view, segment.sections[0]
        selection.set_selected(index)
        if hasattr(view, "scroll_to") and hasattr(Gtk, "ListScrollFlags"):
            if view is self.ibm_view:
                view.scroll_to(index, None, Gtk.ListScrollFlags(0), None)
            else:
                view.scroll_to(index, Gtk.ListScrollFlags(0), None)
        self._sync_map_selection()

    def _sync_map_selection(self):
        index = (self.ibm_selection if self._ibm_mode() else self.file_selection).get_selected()
        selected = []
        for source, segment, button in zip(self._map_sources, self._map_segments, self._map_buttons):
            active = (self._ibm_row_lookup.get((source, segment.ibm_index)) == index
                      if self._ibm_mode() else index in segment.sections)
            if active:
                button.add_css_class("tape-map-selected")
                selected.append((source, segment))
            else:
                button.remove_css_class("tape-map-selected")
        detail = " | ".join(f"{self._source_name(v)}: {seg.tooltip.replace(chr(10), ' · ')}"
                            for v, seg in selected) if selected else "Select an extent to inspect it"
        gaps = sum(len(state.image.gaps) for state in self._browse_states)
        if gaps:
            detail += f" · {gaps} gap markers (not drawn)"
        self.map_detail.set_text(detail)
        self.map_detail.set_tooltip_text(detail)
        if selected:
            GLib.idle_add(self._reveal_map_selection)

    def _reveal_map_selection(self):
        for button in self._map_buttons:
            if not button.has_css_class("tape-map-selected") or not button.get_mapped():
                continue
            ok, bounds = button.compute_bounds(self.map_strip)
            if ok:
                for adjustment, start, size in ((self.map_scroll.get_hadjustment(), bounds.get_x(), bounds.get_width()),
                                                (self.map_scroll.get_vadjustment(), bounds.get_y(), bounds.get_height())):
                    value, page = adjustment.get_value(), adjustment.get_page_size()
                    if start < value:
                        adjustment.set_value(start)
                    elif start + size > value + page:
                        adjustment.set_value(min(start, start + size - page))
            break
        return False

    @staticmethod
    def _make_text_view(text):
        view = Gtk.TextView()
        view.set_editable(False)
        view.set_cursor_visible(False)
        view.set_monospace(True)
        view.set_wrap_mode(Gtk.WrapMode.NONE)
        view.get_buffer().set_text(text)
        return view

    def _show_busy_dialog(self, message):
        if self._busy_window is not None:
            self._update_busy_dialog(message)
            return

        window = Gtk.Window(
            title="Please wait…",
            transient_for=self,
            modal=True,
        )
        window.set_resizable(False)
        window.set_deletable(False)
        window.set_default_size(420, 130)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(20)
        box.set_margin_bottom(20)
        box.set_margin_start(24)
        box.set_margin_end(24)

        spinner = Gtk.Spinner()
        spinner.set_halign(Gtk.Align.CENTER)
        spinner.start()
        box.append(spinner)

        label = Gtk.Label(label=message, xalign=0.5)
        label.set_justify(Gtk.Justification.CENTER)
        label.set_wrap(True)
        box.append(label)

        window.set_child(box)
        self._busy_window = window
        self._busy_label = label
        self._busy_spinner = spinner
        window.present()

    def _update_busy_dialog(self, message):
        if self._busy_label is not None:
            self._busy_label.set_text(message)
        return False

    def _hide_busy_dialog(self):
        if self._busy_spinner is not None:
            self._busy_spinner.stop()
        if self._busy_window is not None:
            self._busy_window.close()
        self._busy_window = None
        self._busy_label = None
        self._busy_spinner = None
        return False

    def _set_view_text(self, text, title=None):
        """Replace the lower TextView instead of reusing its rendered snapshot.

        On some GTK4/Mesa combinations, replacing a large TextBuffer with much
        shorter content can leave stale glyph fragments in the viewport until
        the window is externally redrawn.  Replacing the TextView widget gives
        GTK a fresh render node and avoids reusing the stale snapshot.
        """
        if title is not None:
            self.record_title.set_text(title)

        new_view = self._make_text_view(text)
        self.text_scroll.set_child(new_view)
        self.text_view = new_view
        self.text_buffer = new_view.get_buffer()

        GLib.idle_add(self._refresh_text_view)

    def _refresh_text_view(self):
        if not self.get_mapped():
            return False

        vadjustment = self.text_scroll.get_vadjustment()
        hadjustment = self.text_scroll.get_hadjustment()
        if vadjustment is not None:
            vadjustment.set_value(vadjustment.get_lower())
        if hadjustment is not None:
            hadjustment.set_value(hadjustment.get_lower())

        self.text_scroll.queue_draw()
        self.main_pane.queue_draw()
        return False

    @staticmethod
    def _make_string_factory():
        factory = Gtk.SignalListItemFactory()

        def setup(_factory, list_item):
            label = Gtk.Label(xalign=0)
            label.set_margin_top(5)
            label.set_margin_bottom(5)
            label.set_margin_start(6)
            label.set_margin_end(6)
            label.set_ellipsize(Pango.EllipsizeMode.END)
            list_item.set_child(label)

        def bind(_factory, list_item):
            item = list_item.get_item()
            label = list_item.get_child()
            label.set_text(item.get_string() if item else "")

        factory.connect("setup", setup)
        factory.connect("bind", bind)
        return factory

    def _make_file_menu(self):
        menu = Gio.Menu()
        self._file_action_specs = (
            ("ibm-properties", "Properties", self.on_ibm_properties),
            ("ibm-records", "Browse Records", self.on_ibm_records),
            ("ibm-view", "View File Contents…", self.on_ibm_view),
            ("ibm-external", "Open With…", self.on_ibm_external),
            ("ibm-extract", "Extract File…", self.on_ibm_extract),
            ("ibm-compare", "Compare With…", self.on_ibm_compare),
            ("ibm-donors", "Find Donors", self.on_ibm_donors),
            ("ibm-builder", "Build Tape from This Image…", self.on_ibm_builder),
            ("ibm-repair", "Guided Repair…", self.on_repair_selected),
        )
        for name, label, handler in self._file_action_specs:
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", handler)
            action.set_enabled(False)
            self.add_action(action)
            menu.append(label, "win." + name)
        return menu

    def _make_ibm_column_factory(self, column):
        factory = Gtk.SignalListItemFactory()

        def setup(_factory, list_item):
            label = Gtk.Label(xalign=1 if column in (0, 2, 3, 6) else 0)
            label.set_margin_start(5)
            label.set_margin_end(5)
            label.set_margin_top(4)
            label.set_margin_bottom(4)
            label.set_ellipsize(Pango.EllipsizeMode.END)
            gesture = Gtk.GestureClick.new()
            gesture.set_button(3)
            gesture.connect("pressed", self._show_ibm_context_menu, list_item, label)
            label.add_controller(gesture)
            list_item.set_child(label)

        def bind(_factory, list_item):
            item = list_item.get_item()
            label = list_item.get_child()
            if item:
                fields = item.get_string().split("\t")
                label.set_text(fields[column])
                label.set_tooltip_text(" | ".join(fields))
            else:
                label.set_text("")
                label.set_tooltip_text(None)

        factory.connect("setup", setup)
        factory.connect("bind", bind)
        return factory

    def _show_ibm_context_menu(self, gesture, _count, _x, _y, list_item, label):
        position = list_item.get_position()
        if position == Gtk.INVALID_LIST_POSITION:
            return
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self.ibm_selection.set_selected(position)
        self._popup_file_menu(label)

    def _popup_file_menu(self, anchor):
        row = self._selected_row()
        if row is None:
            return
        key = self._row_key(row)
        previous = getattr(self, "_context_popover", None)
        if previous is not None:
            previous.popdown()

        # ColumnView cells and map buttons are transient widgets. Dispatch directly
        # to the window actions instead of depending on their action-group ancestry.
        popover = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        popover.set_child(box)
        popover.set_parent(anchor)
        self._context_popover = popover

        def activate(_button, name):
            action = self.lookup_action(name)
            selected = self._selected_row()
            popover.popdown()
            if selected is not None and self._row_key(selected) == key and action.get_enabled():
                action.activate(None)

        for name, label, _handler in self._file_action_specs:
            button = Gtk.Button()
            button.add_css_class("flat")
            button.set_child(Gtk.Label(label=label, xalign=0))
            button.set_sensitive(self.lookup_action(name).get_enabled())
            button.connect("clicked", activate, name)
            box.append(button)

        def closed(widget):
            # Let GTK finish dispatching the menu press before removing its surface.
            def detach():
                if self._context_popover is widget:
                    self._context_popover = None
                if widget.get_parent() is not None:
                    widget.unparent()
                return False
            GLib.idle_add(detach)

        popover.connect("closed", closed)
        popover.popup()

    @staticmethod
    def _add_tape_filters(dialog):
        tape_filter = Gtk.FileFilter()
        tape_filter.set_name("Tape images (*.tap, *.aws)")
        for pattern in (
            "*.tap",
            "*.TAP",
            "*.aws",
            "*.AWS",
            "*.awstape",
            "*.AWSTAPE",
        ):
            tape_filter.add_pattern(pattern)
        dialog.add_filter(tape_filter)

        all_filter = Gtk.FileFilter()
        all_filter.set_name("All files")
        all_filter.add_pattern("*")
        dialog.add_filter(all_filter)

    def _active_state(self):
        if (
            self.active_image_index is None
            or self.active_image_index >= len(self.open_images)
        ):
            return None
        return self.open_images[self.active_image_index]

    def _image_status_text(self, image):
        eom_text = " • EOM marker" if image.eom_found else ""
        gap_text = f" • {len(image.gaps)} gap marker(s)" if image.gaps else ""
        state = self._active_state()
        catalog_count = f"{len(state.catalog.files):,} IBM files  •  " if state and state.image is image else ""
        return (
            f"{catalog_count}{len(image.files):,} tape sections  •  "
            f"{image.tape_mark_count:,} tape marks  •  "
            f"{image.total_records:,} records  •  "
            f"{image.total_errors:,} error records"
            f"{eom_text}{gap_text}  •  {len(self.open_images):,} image(s) open"
            f"  •  {image.format_name}  •  {image.path}"
        )

    def _rebuild_image_rows(self):
        while True:
            child = self.image_list.get_first_child()
            if child is None:
                break
            self.image_list.remove(child)

        for index, state in enumerate(self.open_images):
            row = Gtk.ListBoxRow()
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            box.set_margin_top(4)
            box.set_margin_bottom(4)
            box.set_margin_start(4)
            box.set_margin_end(4)

            check = Gtk.CheckButton()
            check.set_active(state.compare_selected)
            check.set_tooltip_text("Include in IBM Files view and Compare")
            check.connect("toggled", self.on_image_compare_toggled, index)
            box.append(check)

            label = Gtk.Label(
                label=f"{os.path.basename(state.image.path)}  •  {state.image.format_name}",
                xalign=0,
            )
            label.set_hexpand(True)
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.set_tooltip_text(state.image.path)
            box.append(label)

            row.set_child(box)
            row.set_activatable(True)
            row.set_selectable(True)
            self.image_list.append(row)

        self._update_compare_button()

    def _update_compare_button(self):
        count = sum(1 for state in self.open_images if state.compare_selected)
        self.compare_button.set_sensitive(count >= 2)
        if count:
            self.compare_button.set_label(f"Compare ({count})")
        else:
            self.compare_button.set_label("Compare")

    def on_image_compare_toggled(self, check, index):
        if index >= len(self.open_images):
            return
        self.open_images[index].compare_selected = check.get_active()
        self._update_compare_button()
        if self._ibm_mode():
            self._populate_navigation()

    def _restore_dialog_folder(self, dialog, fallback=None):
        folder = self.file_preferences.folder(fallback)
        if folder is not None:
            try:
                dialog.set_current_folder(Gio.File.new_for_path(str(folder)))
            except GLib.Error:
                pass

    def on_open_clicked(self, _button):
        dialog = Gtk.FileChooserNative.new(
            "Open Tape Images",
            self,
            Gtk.FileChooserAction.OPEN,
            "Open",
            "Cancel",
        )
        self._restore_dialog_folder(dialog, Path(self.tap.path).parent if self.tap else None)
        dialog.set_select_multiple(True)
        self._add_tape_filters(dialog)
        dialog.connect("response", self.on_file_dialog_response)
        self._file_dialog = dialog
        dialog.show()

    def on_file_dialog_response(self, dialog, response):
        try:
            if response != Gtk.ResponseType.ACCEPT:
                return

            paths = []
            files = dialog.get_files()
            for index in range(files.get_n_items()):
                gio_file = files.get_item(index)
                if gio_file:
                    path = gio_file.get_path()
                    if path:
                        paths.append(path)

            if paths:
                self.file_preferences.remember(paths[0])
                self.load_tapes(paths)
        finally:
            self._file_dialog = None
            dialog.destroy()

    def load_tapes(self, paths, keep_selection=False):
        previous = self.active_image_index if keep_selection else None
        existing = {os.path.realpath(state.image.path) for state in self.open_images}
        pending = []
        for path in paths:
            normalized = os.path.realpath(str(Path(path).expanduser()))
            if normalized not in existing and normalized not in pending:
                pending.append(normalized)

        if not pending:
            return False

        self.open_button.set_sensitive(False)
        self.close_button.set_sensitive(False)
        self.convert_button.set_sensitive(False)
        self.spinner.start()
        loading_text = (
            f"Opening {len(pending):,} tape images…\nPlease wait while they are scanned."
            if len(pending) > 1
            else f"Opening {os.path.basename(pending[0])}…\nPlease wait while it is scanned."
        )
        self.status.set_text(loading_text.replace("\n", " "))
        self._show_busy_dialog(loading_text)

        def worker():
            images = []
            errors = []
            for index, path in enumerate(pending, start=1):
                GLib.idle_add(
                    self._update_busy_dialog,
                    (
                        f"Opening tape image {index} of {len(pending)}…\n"
                        f"{os.path.basename(path)}"
                        if len(pending) > 1
                        else f"Opening {os.path.basename(path)}…\nPlease wait."
                    ),
                )
                try:
                    images.append(open_tape_image(path))
                except Exception as exc:
                    errors.append((path, str(exc)))
            GLib.idle_add(self._load_finished, images, errors, previous)

        threading.Thread(target=worker, daemon=True).start()
        return False

    def _load_finished(self, images, errors, previous=None):
        first_new_index = len(self.open_images)
        self.open_images.extend(OpenImageState(image=image) for image in images)

        self.spinner.stop()
        self._hide_busy_dialog()
        self.open_button.set_sensitive(True)
        self._rebuild_image_rows()

        if images:
            row = self.image_list.get_row_at_index(previous if previous is not None else first_new_index)
            if row:
                self.image_list.select_row(row)

        if errors:
            message = "\n\n".join(f"{path}\n{error}" for path, error in errors)
            self._show_error(
                "Some tape images could not be opened"
                if images
                else "Could not open tape image",
                message,
            )

        if not self.open_images:
            self.status.set_text("No tape images loaded")
            self._set_view_text("No tape images loaded.", "Record view")
        return False

    def on_close_clicked(self, _button):
        if self.active_image_index is None or not self.open_images:
            return

        closing_index = self.active_image_index
        del self.open_images[closing_index]
        self.active_image_index = None
        self.tap = None
        self._rebuild_image_rows()
        self._clear_navigation_models()

        if self.open_images:
            next_index = min(closing_index, len(self.open_images) - 1)
            row = self.image_list.get_row_at_index(next_index)
            if row:
                self.image_list.select_row(row)
        else:
            self.close_button.set_sensitive(False)
            self.convert_button.set_sensitive(False)
            self.set_title("Tape File Browser")
            self.status.set_text("No tape images loaded")
            self.status.set_tooltip_text(None)
            self.file_heading.set_text("IBM files" if self._ibm_mode() else "Tape sections")
            self._update_ibm_actions()
            self._set_view_text(
                "No tape images are open. Click Open… to select one or more images.",
                "Record view",
            )

    def on_image_selected(self, _listbox, row):
        self._clear_navigation_models()
        if row is None:
            self.active_image_index = None
            self.tap = None
            self.close_button.set_sensitive(False)
            self.convert_button.set_sensitive(False)
            self._update_ibm_actions()
            return

        index = row.get_index()
        if index < 0 or index >= len(self.open_images):
            return
        self.active_image_index = index
        state = self.open_images[index]
        self.tap = state.image
        self.close_button.set_sensitive(True)
        self.convert_button.set_sensitive(True)
        self.set_title(f"Tape File Browser — {os.path.basename(state.image.path)}")
        self._populate_navigation()

    def _ibm_mode(self):
        return self.catalog_button.get_active()

    def _selected_row(self):
        index = self.ibm_selection.get_selected()
        return self._ibm_rows[index] if self._ibm_mode() and index < len(self._ibm_rows) else None

    def _selected_ibm(self):
        row = self._selected_row()
        return row.parts[0].item if row and len(row.parts) == 1 else None

    def _selected_ibm_state(self):
        row = self._selected_row()
        return self._browse_states[row.parts[0].volume_index] if row else None

    def _row_key(self, row):
        return tuple((self._browse_states[p.volume_index].image.path, p.item.ordinal) for p in row.parts)

    def _update_ibm_actions(self):
        row, item, state = self._selected_row(), self._selected_ibm(), self._selected_ibm_state()
        ready = row is not None and not self._ibm_operation
        single = ready and item is not None
        rules = {
            "ibm-properties": ready,
            "ibm-records": ready,
            "ibm-view": ready and any(p.item.data_index is not None for p in row.parts),
            "ibm-external": ready and any(p.item.data_index is not None for p in row.parts),
            "ibm-extract": single and not extraction_block_reason(state.image, state.catalog, item),
            "ibm-compare": single and item.data_index is not None and any(
                other is not state and any(f.data_index is not None for f in other.catalog.files)
                for other in self.open_images),
            "ibm-donors": ready,
            "ibm-builder": single and state.image.format_name == "SIMH" and len(self.open_images) > 1,
            "ibm-repair": single and state.image.format_name == "SIMH",
        }
        for name, enabled in rules.items():
            self.lookup_action(name).set_enabled(bool(enabled))
        self.file_menu.set_sensitive(bool(ready))
        self.inspector_button.set_sensitive(bool(ready))

    def _clear_navigation_models(self):
        self._rebuilding_navigation = True
        try:
            for selection in (self.file_selection, self.ibm_selection, self.record_selection):
                selection.set_selected(Gtk.INVALID_LIST_POSITION)
            for model in (self.file_strings, self.ibm_strings, self.record_strings):
                model.splice(0, model.get_n_items(), [])
            self._record_rows = []
            self._browse_states = []
            self._ibm_rows = []
            self._ibm_row_lookup = {}
            self.record_heading.set_text("Records")
            self._clear_tape_map()
        finally:
            self._rebuilding_navigation = False

    def on_catalog_clicked(self, _button):
        self._populate_navigation()
        self.nav_pane.set_position(640 if self._ibm_mode() else 390)

    def _populate_navigation(self):
        self._clear_navigation_models()
        state = self._active_state()
        ibm = self._ibm_mode()
        self.file_stack.set_visible_child_name("ibm" if ibm else "raw")
        self.file_menu.set_visible(ibm)
        self.inspector_button.set_visible(ibm)
        self.record_box.set_visible(not ibm or self.inspector_button.get_active())
        self.file_heading.set_text("IBM files" if ibm else "Tape sections")
        self.join_button.set_visible(False)
        if state is None:
            self._update_ibm_actions()
            return

        checked = [s for s in self.open_images if s.compare_selected]
        self._browse_states = (checked or [state]) if ibm else [state]
        self.join_button.set_visible(ibm and len(self._browse_states) > 1)
        image = self._browse_states[0].image
        self.status.set_text(self._image_status_text(image))
        self.status.set_tooltip_text(image.path)
        self._rebuilding_navigation = True
        try:
            if ibm:
                states = self._browse_states
                self._ibm_rows, self._volume_warnings = combined_browser_files(
                    [s.image for s in states], [s.catalog for s in states], self.join_button.get_active())
                multi = len(states) > 1
                self.file_heading.set_text(f"IBM files ({len(self._ibm_rows):,})" +
                                           (f" — {len(states)} images" if multi else ""))
                if multi:
                    self.status.set_text(f"{len(states)} checked images · {len(self._ibm_rows)} file entries · "
                                         f"{sum(s.image.total_records for s in states):,} captured records · order: Images list")
                    self.status.set_tooltip_text("\n".join(s.image.path for s in states))
                values = []
                for i, row in enumerate(self._ibm_rows):
                    for p in row.parts:
                        self._ibm_row_lookup[(p.volume_index, p.item.ordinal-1)] = i
                    item = row.parts[0].item
                    cols = list(ibm_file_columns(item))
                    if len(row.parts) > 1:
                        cols[2:7] = [f"{sum(p.item.observed_records for p in row.parts):,}",
                                     f"{sum(p.item.data_bytes for p in row.parts):,}",
                                     row.capture_status, row.status, "–".join(str(p.item.section) for p in row.parts)]
                    sources = " / ".join(self._source_name(p.volume_index) for p in row.parts)
                    values.append("\t".join(cols + [sources, self.filename_mappings.display(item.name)]))
                self.ibm_strings.splice(0, 0, values)
                if self._ibm_rows:
                    first = states[0]
                    if first.ibm_index is None:
                        match = first.catalog.section_map.get(first.file_index)
                        first.ibm_index = match[0].ordinal - 1 if match else 0
                    select = self._ibm_row_lookup.get((0, first.ibm_index), 0)
                    if multi and self._combined_selection:
                        select = next((i for i,r in enumerate(self._ibm_rows)
                                       if self._row_key(r) == self._combined_selection), select)
                    self.ibm_selection.set_selected(select)
            else:
                self.file_heading.set_text(f"Tape sections ({len(image.files):,})")
                summaries = []
                for tape_file in image.files:
                    description = state.catalog.section_description(tape_file.number)
                    prefix = f"  {description}" if description else ""
                    errors = f"  •  {tape_file.errors} error(s)" if tape_file.errors else ""
                    summaries.append(
                        f"File {tape_file.number}{prefix}  •  {len(tape_file.records):,} records"
                        f"  •  {tape_file.total_bytes:,} bytes{errors}")
                self.file_strings.splice(0, 0, summaries)
                if image.files:
                    state.file_index = min(state.file_index, len(image.files)-1)
                    self.file_selection.set_selected(state.file_index)
        finally:
            self._rebuilding_navigation = False

        if ibm:
            if self._ibm_rows:
                self._show_ibm_file(restore=True)
            else:
                self._set_view_text("\n".join(line for s in self._browse_states for line in s.catalog.lines()), "IBM files — no recognized labels")
        elif image.files:
            self._show_raw_file(state, restore=True)
        else:
            self._set_view_text(f"{image.format_name} tape contains no raw sections.", "Record view")
        self._update_ibm_actions()
        self._rebuild_tape_map()

    def _set_records(self, rows, summaries, restore_index=None):
        self._rebuilding_navigation = True
        try:
            self.record_selection.set_selected(Gtk.INVALID_LIST_POSITION)
            self._record_rows = rows
            self.record_strings.splice(0, self.record_strings.get_n_items(), summaries)
            if rows and restore_index is not None:
                self.record_selection.set_selected(min(restore_index, len(rows)-1))
        finally:
            self._rebuilding_navigation = False
        if rows and restore_index is not None:
            self.on_record_selected(self.record_selection, None)

    def on_file_selected(self, selection, _pspec):
        if self._rebuilding_navigation or self._ibm_mode():
            return
        state = self._active_state()
        index = selection.get_selected()
        if not state or index == Gtk.INVALID_LIST_POSITION or index >= len(state.image.files):
            self._set_records([], [])
            self._sync_map_selection()
            self._set_view_text("Select a raw section.", "Record view")
            return
        state.file_index = index
        state.record_index = 0
        self._show_raw_file(state, restore=True)
        self._sync_map_selection()

    def _show_raw_file(self, state, restore=False):
        tape_file = state.image.files[state.file_index]
        description = state.catalog.section_description(tape_file.number)
        self.record_heading.set_text(f"Records — File {tape_file.number} {description}")
        self._set_view_text(
            f"Raw tape section {tape_file.number}\n"
            f"Records: {len(tape_file.records):,}\n"
            f"Data bytes: {tape_file.total_bytes:,}\n"
            f"Error records: {tape_file.errors:,}\n"
            f"Record sizes: {size_summary(tape_file.sizes)}\n\n"
            "Select a record above to display its EBCDIC contents.",
            f"Record view — File {tape_file.number}")
        rows = [(state, tape_file.number, record, "") for record in tape_file.records]
        summaries = [f"Record {record.number:,}  •  {record.length:,} bytes"
                     f"  •  0x{record.image_offset:08X}" + ("  •  ERROR" if record.error else "")
                     for record in tape_file.records]
        self._set_records(rows, summaries, state.record_index if restore else None)

    def on_ibm_selected(self, selection, _pspec):
        if self._rebuilding_navigation or not self._ibm_mode():
            return
        row = self._selected_row()
        if row is None:
            self._set_records([], [])
            self._update_ibm_actions()
            self._sync_map_selection()
            self._set_view_text("Select an IBM file to view its properties.", "IBM file properties")
            return
        state = self._selected_ibm_state()
        if len(self._browse_states) == 1:
            state.ibm_index = row.parts[0].item.ordinal - 1
            state.ibm_record_index = None
        else:
            self._combined_selection = self._row_key(row)
            self._combined_record_positions.pop(self._combined_selection, None)
        self._show_ibm_file()
        self._update_ibm_actions()
        self._sync_map_selection()

    def _show_ibm_file(self, restore=False):
        row = self._selected_row()
        if not row:
            return
        item = row.parts[0].item
        state = self._selected_ibm_state()
        self.record_heading.set_text(f"Records — {item.name} (seq {item.sequence})")
        if len(row.parts) == 1:
            self._show_properties(item, state)
        else:
            details = [f"{item.name} — {row.status}; {row.capture_status}",
                       f"{sum(p.item.observed_records for p in row.parts):,} data records",
                       f"{sum(p.item.data_bytes for p in row.parts):,} data bytes",
                       "Label-chain evidence, not restore verification.",
                       "Extract/Compare are not yet available for a joined chain."]
            details.extend(row.warnings + row.notes)
            for p in row.parts:
                details.extend(["", self._source_name(p.volume_index), self.filename_mappings.details(p.item.name) + ibm_file_details(p.item)])
            self._set_view_text("\n".join(details), f"IBM file properties — {item.name}")
        if self._volume_warnings and len(self._browse_states) > 1:
            self.text_buffer.insert(self.text_buffer.get_end_iter(), "\n\nVolume-set review:\n" + "\n".join(self._volume_warnings))
        if not self.inspector_button.get_active():
            self._set_records([], [])
            return
        rows, summaries = [], []
        for p in row.parts:
            source, item = self._browse_states[p.volume_index], p.item
            labels = {(label.raw_section, label.record): label.kind for label in item.labels}
            for ref in ibm_record_refs(source.image, item):
                record = source.image.files[ref.section].records[ref.record-1]
                rows.append((source, ref.section, record, ref.role))
                label = labels.get((ref.section, ref.record))
                kind = f" ({label})" if label else ""
                prefix = f"V{p.volume_index+1} · " if len(self._browse_states)>1 else ""
                summaries.append(f"{prefix}{ref.role}{kind} {record.number:,}  •  {record.length:,} bytes"
                                 f"  •  0x{record.image_offset:08X}" + ("  •  ERROR" if record.error else ""))
        pos = (state.ibm_record_index if len(self._browse_states)==1 else self._combined_record_positions.get(self._row_key(row)))
        self._set_records(rows, summaries, pos if restore else None)

    def _show_properties(self, item, state):
        reason = extraction_block_reason(state.image, state.catalog, item)
        details = self.filename_mappings.details(item.name) + ibm_file_details(item)
        if self.filename_mappings.warnings:
            details += "\n\nMapping configuration warnings:\n" + "\n".join(self.filename_mappings.warnings)
        if reason:
            details += f"\n\nExtract File unavailable: {reason}."
        if state.catalog.warnings:
            details += "\n\nCatalog warnings:\n" + "\n".join(state.catalog.warnings)
        self._set_view_text(details, f"IBM file properties — {item.name}")

    def on_ibm_activated(self, _view, position):
        self.ibm_selection.set_selected(position)
        self.on_ibm_records(None, None)

    def on_ibm_records(self, _action, _parameter):
        if self._selected_row() is None:
            return
        if not self.inspector_button.get_active():
            self.inspector_button.set_active(True)
        self.record_view.grab_focus()

    def on_inspector_toggled(self, button):
        if not self._ibm_mode():
            return
        self.record_box.set_visible(button.get_active())
        if self._selected_row() is not None:
            self._show_ibm_file(restore=button.get_active())
        if button.get_active():
            self.nav_pane.set_position(max(420, self.nav_pane.get_width() - 360))

    def on_ibm_properties(self, _action, _parameter):
        row, state = self._selected_row(), self._selected_ibm_state()
        if not row:
            return
        state.ibm_record_index = None
        self._combined_record_positions.pop(self._row_key(row), None)
        self._show_ibm_file()

    def on_record_selected(self, selection, _pspec):
        if self._rebuilding_navigation:
            return
        state = self._active_state()
        index = selection.get_selected()
        if not state or index == Gtk.INVALID_LIST_POSITION or index >= len(self._record_rows):
            return
        state, section, record, role = self._record_rows[index]
        if self._ibm_mode():
            if len(self._browse_states)==1:
                state.ibm_record_index = index
            else:
                self._combined_record_positions[self._row_key(self._selected_row())] = index
        else:
            state.record_index = index
        try:
            data = state.image.read_record(record)
        except Exception as exc:
            self._show_error("Could not read record", str(exc))
            return
        row = self._selected_row()
        item = row.parts[0].item if row else None
        prefix = f"IBM file:      {item.name} (sequence {item.sequence})\nRole:          {role}\n" if item else ""
        status = "ERROR FLAG SET" if record.error else "No error flag"
        header = (
            f"{prefix}Source:        {state.image.path}\nFormat:        {state.image.format_name}\n"
            f"Raw section:   {section}\n"
            f"Record:        {record.number}\n"
            f"Length:        {record.length:,} bytes\n"
            f"Image offset:  {record.image_offset:,} (0x{record.image_offset:X})\n"
            f"Data offset:   {record.data_offset:,} (0x{record.data_offset:X})\n"
            f"Status:        {status}\n"
            "Encoding:      IBM EBCDIC CP037\n\n")
        self._set_view_text(header + format_ebcdic(data),
                            f"Record view — raw section {section}, record {record.number}")

    def _payload_stream(self):
        row = self._selected_row()
        if not row:
            return None
        parts = [(self._browse_states[p.volume_index], p.item) for p in row.parts]
        for source, _ in parts:
            if PayloadStream._stat(source.image.path) != source.source_stamp:
                raise ValueError(f"Source changed since opening: {source.image.path}; reopen the tape")
        return PayloadStream([(source.image, item) for source,item in parts])

    def on_ibm_view(self, _action, _parameter):
        row = self._selected_row()
        if not row:
            return
        try:
            stream = self._payload_stream()
            hints = stream.summary()
        except Exception as exc:
            self._show_error("Could not open file contents", str(exc))
            return
        dlg = Gtk.Window(title=f"File contents — {row.parts[0].item.name}",
                         transient_for=self, modal=True, default_width=1040, default_height=650)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for edge in ("top", "bottom", "start", "end"):
            getattr(outer, f"set_margin_{edge}")(10)
        dlg.set_child(outer)
        label = Gtk.Label(label=f"{stream.size:,} observed payload bytes · {len(stream.records):,} records · "
                                f"{stream.errors:,} flagged records. Labels/marks excluded.", xalign=0)
        outer.append(label)
        if hints:
            outer.append(Gtk.Label(label="Recognized signatures (not decoded objects): " + "; ".join(hints), xalign=0, wrap=True))
        bar = Gtk.Box(spacing=6)
        previous = Gtk.Button(label="Previous")
        following = Gtk.Button(label="Next")
        offset = Gtk.Entry(placeholder_text="Byte offset (decimal or 0xhex)", width_chars=18)
        goto = Gtk.Button(label="Go")
        mode = Gtk.DropDown.new_from_strings(["Hex + EBCDIC", "EBCDIC", "ASCII"])
        for control in (previous, following, offset, goto, mode):
            bar.append(control)
        outer.append(bar)
        searchbar = Gtk.Box(spacing=6)
        query = Gtk.Entry(placeholder_text="Find bytes or text", hexpand=True)
        searchmode = Gtk.DropDown.new_from_strings(["EBCDIC", "ASCII", "Hex"])
        find = Gtk.Button(label="Find next")
        for control in (query, searchmode, find):
            searchbar.append(control)
        outer.append(searchbar)
        status = Gtk.Label(xalign=0, wrap=True)
        outer.append(status)
        text_view = self._make_text_view("")
        scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        scroll.set_child(text_view)
        outer.append(scroll)
        page_size = 4096
        current = 0
        searching = False
        closed = False

        def render(start):
            nonlocal current
            try:
                current = min(max(0,start), max(0,stream.size-1))
                data = stream.read(current,page_size)
                if mode.get_selected()==0:
                    lines = [f"{current+i:010X}  " + " ".join(f"{b:02X}" for b in data[i:i+16]).ljust(47)
                             + "  |" + ebcdic_text(data[i:i+16]) + "|" for i in range(0,len(data),16)]
                else:
                    decode = ebcdic_text if mode.get_selected()==1 else lambda b: "".join(chr(x) if 32<=x<127 else "." for x in b)
                    lines = [f"{current+i:010X}: {decode(data[i:i+64])}" for i in range(0,len(data),64)]
                text_view.get_buffer().set_text("\n".join(lines))
                scroll.get_vadjustment().set_value(0)
                offset.set_text(f"0x{current:X}")
                loc = stream.location(current)
                status.set_text((f"Bytes {current:,}–{current+len(data)-1:,}  ·  {loc[0]} · raw section {loc[1]} · "
                                 f"record {loc[2]}, byte {loc[3]}" + (" · FLAGGED" if loc[4] else "")) if loc else "No captured bytes")
                previous.set_sensitive(current>0)
                following.set_sensitive(current+page_size<stream.size)
            except Exception as exc:
                status.set_text(str(exc))

        def jump(*_):
            try:
                value = offset.get_text().strip()
                n = int(value, 16 if value.lower().startswith("0x") else 10)
                if not 0 <= n < stream.size:
                    raise ValueError("Offset outside observed payload")
                render(n)
            except ValueError as exc:
                status.set_text(str(exc))

        def search(*_):
            nonlocal searching
            if searching or closed:
                return
            try:
                needle = search_bytes(query.get_text(), ["EBCDIC","ASCII","Hex"][searchmode.get_selected()])
                if not needle:
                    raise ValueError("Enter a search value")
            except (ValueError, UnicodeError) as exc:
                status.set_text(str(exc))
                return
            searching = True
            find.set_sensitive(False)
            start = current+1 if getattr(find,"last_hit",None)==current else current
            status.set_text("Searching observed payload…")

            def complete(result, error):
                nonlocal searching
                searching = False
                if not closed:
                    find.set_sensitive(True)
                    if error or result is None:
                        status.set_text(error or "No further match")
                    else:
                        find.last_hit = result
                        render(result)
                return False

            def worker():
                try:
                    result = stream.find(needle,min(start,stream.size))
                    GLib.idle_add(complete,result,None)
                except Exception as exc:
                    GLib.idle_add(complete,None,str(exc))
            threading.Thread(target=worker,daemon=True).start()

        def close(*_):
            nonlocal closed
            closed = True
            return False

        self._payload_window = dlg
        dlg.connect("close-request", close)
        previous.connect("clicked",lambda *_: render(max(0,current-page_size)))
        following.connect("clicked",lambda *_: render(current+page_size))
        goto.connect("clicked",jump)
        offset.connect("activate",jump)
        mode.connect("notify::selected",lambda *_: render(current))
        find.connect("clicked",search)
        query.connect("activate",search)
        render(0)
        dlg.present()

    def on_ibm_external(self, _action, _parameter):
        row = self._selected_row()
        if not row:
            return
        try:
            stream = self._payload_stream()
        except Exception as exc:
            self._show_error("Could not prepare viewer", str(exc))
            return
        name = row.parts[0].item.name
        dlg = Gtk.Dialog(title=f"Open {name} with…", transient_for=self, modal=True)
        dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dlg.add_button("Create copy and open", Gtk.ResponseType.ACCEPT)
        dlg.set_default_size(660, 200)
        content = dlg.get_content_area()
        content.set_spacing(8)
        for edge in ("top","bottom","start","end"):
            getattr(content,f"set_margin_{edge}")(12)
        content.append(Gtk.Label(label="Create an isolated working copy. Text is a CP037 rendering, not decoded source. "
                                      "The copy and provenance remain in a private temporary directory.", xalign=0, wrap=True))
        output = Gtk.DropDown.new_from_strings(["Raw binary payload (.bin)", "EBCDIC text rendering (.txt)"])
        presets = Gtk.DropDown.new_from_strings(["System default", "Sublime Text", "hexedit in terminal", "Custom command"])
        command = Gtk.Entry(placeholder_text="Executable and arguments, e.g. ghex {file}")
        config = Path(GLib.get_user_config_dir())/"tape-file-browser"/"viewer-command.txt"
        try:
            saved = config.read_text(encoding="utf-8").strip()
        except OSError:
            saved = ""
        command.set_text(saved)
        command.set_sensitive(False)
        def preset_changed(*_):
            choice = presets.get_selected()
            command.set_sensitive(choice==3)
            if choice in (1,2):
                output.set_selected(1 if choice==1 else 0)
        presets.connect("notify::selected",preset_changed)
        for widget in (output,presets,command):
            content.append(widget)
        def respond(dialog,response):
            if response != Gtk.ResponseType.ACCEPT:
                dialog.destroy()
                return
            choice = presets.get_selected()
            custom = command.get_text()
            cmd = {0:None,1:"subl {file}",2:"x-terminal-emulator -e hexedit {file}",3:custom}[choice]
            if cmd is not None:
                try:
                    viewer_argv(cmd,"placeholder")
                    if choice==3:
                        config.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
                        with tempfile.NamedTemporaryFile(mode="w",dir=config.parent,delete=False,encoding="utf-8") as handle:
                            handle.write(custom+"\n")
                            temp = handle.name
                        os.replace(temp,config)
                except (OSError,ValueError) as exc:
                    self._show_error("Invalid viewer command", str(exc))
                    return
            representation = "binary" if output.get_selected()==0 else "text"
            dialog.destroy()
            def launch(report):
                path = report["output_path"]
                self._set_view_text(json.dumps(report,indent=2), "External viewer working copy")
                try:
                    if cmd is None:
                        Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(path).get_uri(),None)
                    else:
                        subprocess.Popen(viewer_argv(cmd,path),shell=False)
                except Exception as exc:
                    self._show_error("Viewer could not be started",f"{exc}\nWorking copy: {path}")
            self._run_ibm_operation("Preparing private viewer copy…",
                                    lambda: prepare_viewer_copy(stream,name,representation),launch)
        dlg.connect("response",respond)
        dlg.present()

    def on_revisions(self, _button):
        self._revision_browser=RevisionBrowser(self)
        self._revision_browser.start()

    def on_tape_library(self, _button):
        dialog = Gtk.Dialog(title="Tape Library — donor search directories", transient_for=self, modal=True)
        dialog.set_default_size(780, 420)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Save directories", Gtk.ResponseType.APPLY)
        dialog.add_button("Save and refresh index", Gtk.ResponseType.ACCEPT)
        content = dialog.get_content_area()
        content.set_spacing(8)
        for edge in ("top", "bottom", "start", "end"):
            getattr(content, f"set_margin_{edge}")(12)
        content.append(Gtk.Label(label="Only these directories are searched. Tape images are opened read-only.", xalign=0, wrap=True))
        if self.library_config_error:
            content.append(Gtk.Label(label="Settings could not be loaded: " + self.library_config_error, xalign=0, wrap=True))
        scroll = Gtk.ScrolledWindow(vexpand=True)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        scroll.set_child(rows)
        content.append(scroll)
        entries = []
        auto = Gtk.CheckButton(label="Automatically open a unique strong donor match (read-only)")
        auto.set_active(self.library_settings.auto_open)
        add_button = Gtk.Button(label="Add directory…")
        content.append(add_button)
        content.append(auto)

        def add_row(path, recursive):
            row = Gtk.Box(spacing=8)
            title = Gtk.Label(label=path, xalign=0, hexpand=True, wrap=True)
            title.set_tooltip_text(path)
            checkbox = Gtk.CheckButton(label="Include subdirectories")
            checkbox.set_active(recursive)
            remove = Gtk.Button(label="Remove")
            row.append(title)
            row.append(checkbox)
            row.append(remove)
            rows.append(row)
            entry = (path, checkbox, row)
            entries.append(entry)
            def delete(*_):
                entries.remove(entry)
                rows.remove(row)
            remove.connect("clicked", delete)

        for root in self.library_settings.roots:
            add_row(root.path, root.recursive)

        def choose(*_):
            native = Gtk.FileChooserNative.new("Add tape search directory", dialog,
                Gtk.FileChooserAction.SELECT_FOLDER, "Add", "Cancel")
            self._library_folder_chooser = native
            self._restore_dialog_folder(native)
            def picked(chooser, response):
                file = chooser.get_file() if response == Gtk.ResponseType.ACCEPT else None
                path = file.get_path() if file else None
                self._library_folder_chooser = None
                chooser.destroy()
                if path:
                    path = os.path.realpath(path)
                    if not any(e[0] == path for e in entries):
                        add_row(path, True)
            native.connect("response", picked)
            native.show()
        add_button.connect("clicked", choose)

        def respond(dlg, response):
            if response in (Gtk.ResponseType.APPLY, Gtk.ResponseType.ACCEPT):
                settings = LibrarySettings(tuple(SearchRoot(p, check.get_active()) for p,check,_ in entries),
                                           auto.get_active())
                try:
                    settings.save()
                except (OSError, ValueError) as exc:
                    self._show_error("Could not save search directories", str(exc))
                    return
                self.library_settings = settings
                self.library_config_error = None
                dlg.destroy()
                if response == Gtk.ResponseType.ACCEPT:
                    self._run_ibm_operation("Refreshing tape library…",
                        lambda: self._refresh_library(settings), self._library_refresh_result)
            else:
                dlg.destroy()
        dialog.connect("response", respond)
        self._library_dialog = dialog
        dialog.present()

    def _refresh_library(self, settings):
        def progress(index,total,path):
            if index == 1 or index == total or index % 20 == 0:
                GLib.idle_add(self._update_busy_dialog,
                    f"Cataloging tape images {index:,}/{total:,}…\n{os.path.basename(path)}")
        return self.tape_library.refresh(settings.roots, progress)

    def _library_refresh_result(self, report):
        lines = [f"New or updated images: {report['indexed']:,}",
                 f"Unchanged images: {report['reused']:,}",
                 f"Indexed IBM file entries: {report['files']:,}"]
        lines.extend(report["errors"])
        self._set_view_text("\n".join(lines), "Tape library index")
        self._show_info("Tape library refreshed", "\n".join(lines[:3]) +
                        (f"\n{len(report['errors'])} issue(s); see the report." if report["errors"] else ""))

    def on_ibm_donors(self, _action, _parameter):
        row = self._selected_row()
        if not row:
            return
        item = row.parts[0].item
        paths = [s.image.path for s in self.open_images]
        excluded = [self._browse_states[p.volume_index].image.path for p in row.parts]
        settings = self.library_settings
        expected = item.to_dict() if len(row.parts) == 1 else None

        def work():
            library = None
            notes = []
            if settings.roots:
                try:
                    refresh = self._refresh_library(settings)
                    notes = refresh["errors"]
                    library = self.tape_library
                except (OSError, ValueError, RuntimeError) as exc:
                    notes = [f"Library unavailable: {exc}"]
                except Exception as exc:
                    notes = [f"Library index error: {exc}"]
            report = evaluate_donors(excluded[0], item.ordinal if expected else None,
                                     item.name, paths, library, excluded, expected)
            report["errors"] = notes + report["errors"]
            strong = [c for c in report["candidates"] if c["strong"]]
            auto_image = None
            if settings.auto_open and len(strong) == 1 and not strong[0]["loaded"]:
                try:
                    path = strong[0]["path"]
                    if signature(path) != strong[0]["signature"]:
                        raise ValueError("Donor changed since comparison")
                    auto_image = open_tape_image(path)
                    if signature(path) != strong[0]["signature"]:
                        auto_image = None
                        raise ValueError("Donor changed while opening")
                except (OSError, ValueError) as exc:
                    report["errors"].append(f"Automatic read-only open failed: {exc}")
            return report, auto_image

        self._run_ibm_operation("Finding and comparing donor candidates…", work, self._donor_result)

    def _donor_result(self, result):
        report, auto_image = result
        if auto_image is not None and all(os.path.realpath(s.image.path) != os.path.realpath(auto_image.path)
                                          for s in self.open_images):
            self._load_finished([auto_image], [], self.active_image_index)
            for candidate in report["candidates"]:
                if candidate["path"] == os.path.realpath(auto_image.path):
                    candidate["loaded"] = True
            report["auto_opened"] = auto_image.path
        candidates = report["candidates"]
        lines = [f"Exact-name candidates for {report['name']}", "", report["warning"], ""]
        if report.get("auto_opened"):
            lines.append("Automatically opened read-only: " + report["auto_opened"])
        for c in candidates:
            lines += [f"{c['rank'].upper()} — {c['path']}", "  " + c["summary"]]
            if "matched" in c:
                lines.append(f"  {c['matched']}/{c['target_readable']} readable target positions agree; "
                             f"{c['mismatched']} disagree; {c['flagged_positions_with_readable_same_length_donor']} "
                             "flagged target positions have a readable same-length donor")
                lines.append(f"  Equal record counts: {c['same_count']}; matching HDR2: {c['matching_hdr2']}")
            lines.append("")
        if not candidates:
            lines.append("No exact-name candidates. Use Tape Library… to configure search directories.")
        if report["errors"]:
            lines += ["", "Search issues:", *report["errors"]]
        text = "\n".join(lines)
        self._set_view_text(text, f"Donor candidates — {report['name']}")
        if not candidates:
            return
        dialog = Gtk.Dialog(title=f"Find Donors — {report['name']}", transient_for=self, modal=True)
        dialog.set_default_size(900, 550)
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        open_button = dialog.add_button("Open selected donor", Gtk.ResponseType.ACCEPT)
        content = dialog.get_content_area()
        content.set_spacing(8)
        picker = Gtk.DropDown.new_from_strings([f"{c['rank']} — {os.path.basename(c['path'])} — entry {c['ordinal']}"
                                                 + (" (open)" if c["loaded"] else "") for c in candidates])
        picker.set_enable_search(True)
        content.append(picker)
        scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        scroll.set_child(self._make_text_view(text))
        content.append(scroll)
        def changed(*_):
            index = picker.get_selected()
            open_button.set_sensitive(index < len(candidates) and not candidates[index]["loaded"])
        changed()
        picker.connect("notify::selected",changed)
        self._donor_dialog = dialog
        def respond(dlg, response):
            index = picker.get_selected()
            dlg.destroy()
            self._donor_dialog = None
            if response == Gtk.ResponseType.ACCEPT and index < len(candidates):
                self.load_tapes([candidates[index]["path"]], keep_selection=True)
        dialog.connect("response",respond)
        dialog.present()

    def on_repair_tape(self, _action, _parameter=None):
        self._repair_wizard = RepairWizard(self, self._selected_ibm_state() or self._active_state())
        self._repair_wizard.start()

    def on_repair_selected(self, _action, _parameter=None):
        state, item = self._selected_ibm_state(), self._selected_ibm()
        if not state or item is None or state.image.format_name != "SIMH":
            return
        self._repair_wizard = RepairWizard(self, state, focused_entry=item.ordinal)
        self._repair_wizard.start()

    def on_ibm_builder(self, _action, _parameter):
        state = self._selected_ibm_state()
        if not state or self._selected_ibm() is None or state.image.format_name != "SIMH":
            return
        dialog = Gtk.Dialog(title="Tape Builder — choose replacements", transient_for=self, modal=True)
        dialog.set_default_size(900, 550)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        preview_button = dialog.add_button("Preview plan", Gtk.ResponseType.ACCEPT)
        preview_button.set_sensitive(False)
        content = dialog.get_content_area()
        content.set_spacing(8)
        for edge in ("top", "bottom", "start", "end"):
            getattr(content, f"set_margin_{edge}")(12)
        content.append(Gtk.Label(label="Base: " + state.image.path, wrap=True, xalign=0))
        content.append(Gtk.Label(label="Keep every base entry except explicit replacements. "
                                      "Only same-name files from other open images are listed. "
                                      "Preflight checks label structure and capture flags, not saved-object compatibility.",
                                      wrap=True, xalign=0))
        scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        scroll.set_child(rows)
        content.append(scroll)
        selections = []

        def changed(*_):
            preview_button.set_sensitive(any(0 < picker.get_selected() <= len(matches)
                                              for _, picker, matches in selections))

        for item in state.catalog.files:
            matches = [(other.image.path, candidate) for other in self.open_images
                       if other is not state for candidate in other.catalog.files
                       if candidate.name == item.name]
            if not matches:
                continue
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            row.append(Gtk.Label(label=item.summary() + (" — " + self.filename_mappings.display(item.name) if self.filename_mappings.lookup(item.name) else ""), xalign=0, wrap=True))
            picker = Gtk.DropDown.new_from_strings(["Keep base file"] + [
                f"{os.path.basename(path)} — {candidate.summary()}" for path, candidate in matches])
            picker.set_enable_search(True)
            picker.set_tooltip_text("\n".join(path for path, _ in matches))
            row.append(picker)
            rows.append(row)
            selections.append((item.ordinal, picker, matches))
            picker.connect("notify::selected", changed)
        if not selections:
            rows.append(Gtk.Label(label="No exact-name donor entries in other open images.", xalign=0))
        self._builder_dialog = dialog

        def respond(dlg, response):
            requests = []
            if response == Gtk.ResponseType.ACCEPT:
                for ordinal, picker, matches in selections:
                    index = picker.get_selected()
                    if 0 < index <= len(matches):
                        path, donor = matches[index - 1]
                        requests.append((ordinal, path, donor.ordinal))
            self._builder_dialog = None
            dlg.destroy()
            if requests:
                self._run_ibm_operation("Checking tape builder sources…",
                    lambda: plan_tape(state.image.path, requests), self._preview_tape_builder)

        dialog.connect("response", respond)
        dialog.present()

    def _preview_tape_builder(self, plan):
        dialog = Gtk.Dialog(title="Tape Builder — review plan", transient_for=self, modal=True)
        dialog.set_default_size(900, 600)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Save verified derivative…", Gtk.ResponseType.ACCEPT)
        content = dialog.get_content_area()
        content.set_spacing(8)
        for edge in ("top", "bottom", "start", "end"):
            getattr(content, f"set_margin_{edge}")(12)
        content.append(Gtk.Label(label=plan["warning"], xalign=0, wrap=True))
        content.append(Gtk.Label(label=f"{len(plan['replacements'])} replacement(s). "
                                      "All other observed records, flags, and tape marks are retained. "
                                      "Original images are never overwritten.", xalign=0, wrap=True))
        scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        text = self._make_text_view(json.dumps(plan, indent=2))
        scroll.set_child(text)
        content.append(scroll)
        self._builder_preview_dialog = dialog

        def respond(dlg, response):
            self._builder_preview_dialog = None
            dlg.destroy()
            if response != Gtk.ResponseType.ACCEPT:
                return
            chooser = Gtk.FileChooserNative.new("Save new experimental tape", self,
                Gtk.FileChooserAction.SAVE, "Build", "Cancel")
            self._restore_dialog_folder(chooser, Path(plan["base"]["path"]).parent)
            chooser.set_current_name(Path(plan["base"]["path"]).stem + "-derivative.tap")
            self._builder_save_dialog = chooser

            def save(native, choice):
                file = native.get_file() if choice == Gtk.ResponseType.ACCEPT else None
                path = file.get_path() if file else None
                self._builder_save_dialog = None
                native.destroy()
                if not path:
                    return
                self.file_preferences.remember(path)
                if Path(path).suffix.lower() != ".tap":
                    path += ".tap"
                self._run_ibm_operation("Building and verifying new tape…",
                    lambda: build_tape(plan, path), self._tape_builder_result)

            chooser.connect("response", save)
            chooser.show()

        dialog.connect("response", respond)
        dialog.present()

    def _tape_builder_result(self, report):
        self._set_view_text(json.dumps(report, indent=2), "Verified tape builder report")
        path = report["output"]["path"]
        self._show_info("Verified derivative created",
                        f"{path}\nProvenance: {path}.json\n\n" + report["warning"])

    def on_ibm_compare(self, _action, _parameter):
        state, item = self._selected_ibm_state(), self._selected_ibm()
        if not state or item is None or item.data_index is None:
            return
        candidates = [(other, f) for other in self.open_images if other is not state
                      for f in other.catalog.files if f.data_index is not None]
        candidates.sort(key=lambda pair: pair[1].name != item.name)
        if not candidates:
            return
        dialog = Gtk.Dialog(title=f"Compare {item.name} with…", transient_for=self, modal=True)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Compare", Gtk.ResponseType.ACCEPT)
        dialog.set_default_size(760, 150)
        content = dialog.get_content_area()
        content.set_spacing(8)
        for edge in ("top", "bottom", "start", "end"):
            getattr(content, f"set_margin_{edge}")(12)
        content.append(Gtk.Label(label="Select an exact entry (same-name candidates listed first).", xalign=0))
        picker = Gtk.DropDown.new_from_strings([
            f"{os.path.basename(other.image.path)} — {f.summary()}" for other, f in candidates])
        picker.set_enable_search(True)
        content.append(picker)
        self._compare_file_dialog = dialog

        def respond(dlg, response):
            try:
                index = picker.get_selected()
                if response != Gtk.ResponseType.ACCEPT or index >= len(candidates):
                    return
                other, target = candidates[index]
                self._run_ibm_operation("Comparing IBM files…",
                    lambda: compare_ibm_files(state.image, item.ordinal, other.image, target.ordinal),
                    self._ibm_comparison_result)
            finally:
                self._compare_file_dialog = None
                dlg.destroy()
        dialog.connect("response", respond)
        dialog.present()

    def _ibm_comparison_result(self, report):
        left, right = report["left"], report["right"]
        positions = report["different_record_positions"]
        lines = [f"Left image: {report['left_path']}",
                 f"Left: {left['name']} — entry {left['ordinal']}, sequence {left['sequence']}",
                 f"Right image: {report['right_path']}",
                 f"Right: {right['name']} — entry {right['ordinal']}, sequence {right['sequence']}",
                 f"Left structure/capture: {left['status']} / {left['capture_status']}",
                 f"Right structure/capture: {right['status']} / {right['capture_status']}",
                 "", f"Observed data equivalent: {'YES' if report['data_equivalent'] else 'NO'}",
                 f"Different record positions: {len(positions):,}",
                 f"Extra left records: {report['left_extra_records']:,}",
                 f"Extra right records: {report['right_extra_records']:,}",
                 "", report["warning"]]
        if positions:
            lines.extend(["", "Differing positions (1-based):", ", ".join(map(str, positions))])
        self._set_view_text("\n".join(lines), "IBM file comparison")

    def on_ibm_extract(self, _action, _parameter):
        state, item = self._selected_ibm_state(), self._selected_ibm()
        if not state or item is None:
            return
        reason = extraction_block_reason(state.image, state.catalog, item)
        if reason:
            self._show_error("Cannot extract IBM file", reason)
            return
        dialog = Gtk.FileChooserNative.new("Extract IBM file (preserve original labels)", self,
                                           Gtk.FileChooserAction.SAVE, "Extract", "Cancel")
        safe_name = "".join(c if c.isascii() and (c.isalnum() or c in "._-") else "_" for c in item.name)
        self._restore_dialog_folder(dialog, Path(state.image.path).parent)
        dialog.set_current_name(f"{safe_name or 'IBM-file'}-entry-{item.ordinal}.tap")
        self._extract_dialog = dialog

        def respond(dlg, response):
            try:
                if response != Gtk.ResponseType.ACCEPT:
                    return
                gio_file = dlg.get_file()
                path = gio_file.get_path() if gio_file else None
                if not path:
                    return
                self.file_preferences.remember(path)
                if Path(path).suffix.lower() != ".tap":
                    path += ".tap"
                self._run_ibm_operation("Extracting and verifying IBM file…",
                    lambda: extract_ibm_file_with_report(state.image, item.ordinal, path),
                    self._ibm_extraction_result)
            finally:
                self._extract_dialog = None
                dlg.destroy()
        dialog.connect("response", respond)
        dialog.show()

    def _ibm_extraction_result(self, report):
        self._set_view_text(json.dumps(report, indent=2), "Verified IBM extraction report (JSON)")
        provenance = (f"Provenance: {report['report_path']}" if "report_path" in report
                      else f"Could not save provenance: {report['report_write_error']}. Copy the report below.")
        self._show_info("Verified extraction complete",
            f"Output: {report['output']}\n{provenance}\n\nOriginal sequence and labels retained. "
            "Restore compatibility is not verified.")

    def _run_ibm_operation(self, message, work, completed):
        if self._ibm_operation:
            return
        self._ibm_operation = True
        self._update_ibm_actions()
        self._show_busy_dialog(message)
        self.spinner.start()

        def finish(result, error):
            self.spinner.stop()
            self._hide_busy_dialog()
            self._ibm_operation = False
            self._update_ibm_actions()
            if error:
                self._show_error("IBM file operation failed", error)
            else:
                completed(result)
            return False

        def worker():
            try:
                result = work()
            except Exception as exc:
                GLib.idle_add(finish, None, str(exc))
            else:
                GLib.idle_add(finish, result, None)
        threading.Thread(target=worker, daemon=True).start()

    def on_compare_clicked(self, _button):
        selected = [
            state.image for state in self.open_images if state.compare_selected
        ]
        if len(selected) < 2:
            return

        self.open_button.set_sensitive(False)
        self.compare_button.set_sensitive(False)
        self.spinner.start()
        self.status.set_text(f"Comparing {len(selected):,} tape images…")

        def worker():
            reference = selected[0]
            reference_hash = logical_sha256(reference)
            lines = [
                f"Reference: {reference.path} ({reference.format_name})",
                f"Logical SHA-256: {reference_hash}",
                "",
            ]
            all_match = True

            for candidate in selected[1:]:
                try:
                    verify_logical_tapes(reference, candidate)
                    candidate_hash = logical_sha256(candidate)
                    if candidate_hash == reference_hash:
                        lines.append(
                            f"IDENTICAL  {candidate.path} ({candidate.format_name})"
                        )
                    else:
                        all_match = False
                        lines.append(
                            f"DIFFERENT  {candidate.path} — logical SHA-256 differs"
                        )
                except Exception as exc:
                    all_match = False
                    lines.append(f"DIFFERENT  {candidate.path}")
                    lines.append(f"           {exc}")

            lines.extend(
                [
                    "",
                    (
                        "All selected tape images are logically identical."
                        if all_match
                        else "One or more selected tape images differ from the reference."
                    ),
                ]
            )
            GLib.idle_add(self._compare_finished, lines, all_match, len(selected))

        threading.Thread(target=worker, daemon=True).start()

    def _compare_finished(self, lines, all_match, count):
        self.spinner.stop()
        self.open_button.set_sensitive(True)
        self._update_compare_button()
        self._set_view_text(
            "\n".join(lines), f"Compare results — {count} images"
        )
        self.status.set_text(
            "All selected tape images are logically identical."
            if all_match
            else "Comparison complete — differences found."
        )
        return False

    def on_convert_clicked(self, _button):
        if not self.tap:
            return

        default_extension = ".aws" if self.tap.format_name == "SIMH" else ".tap"
        default_name = Path(self.tap.path).stem + default_extension

        dialog = Gtk.FileChooserNative.new(
            f"Convert {self.tap.format_name} Tape Image",
            self,
            Gtk.FileChooserAction.SAVE,
            "Convert",
            "Cancel",
        )
        self._restore_dialog_folder(dialog, Path(self.tap.path).parent)
        dialog.set_current_name(default_name)
        self._add_tape_filters(dialog)
        dialog.connect("response", self.on_convert_dialog_response)
        self._convert_dialog = dialog
        dialog.show()

    def on_convert_dialog_response(self, dialog, response):
        try:
            if response != Gtk.ResponseType.ACCEPT or not self.tap:
                return

            gio_file = dialog.get_file()
            if not gio_file:
                return
            path = gio_file.get_path()
            if not path:
                return

            self.file_preferences.remember(path)
            suffix = Path(path).suffix.lower()
            if suffix not in {".tap", ".aws", ".awstape"}:
                default_extension = (
                    ".aws" if self.tap.format_name == "SIMH" else ".tap"
                )
                path += default_extension

            self._start_conversion(path)
        finally:
            self._convert_dialog = None
            dialog.destroy()

    def _start_conversion(self, output_path):
        if not self.tap:
            return

        source_path = self.tap.path
        self.open_button.set_sensitive(False)
        self.close_button.set_sensitive(False)
        self.convert_button.set_sensitive(False)
        self.spinner.start()
        self.status.set_text(f"Converting to {output_path} …")

        def worker():
            try:
                report = convert_tape(source_path, output_path)
            except Exception as exc:
                GLib.idle_add(self._conversion_failed, str(exc))
                return
            GLib.idle_add(self._conversion_finished, report)

        threading.Thread(target=worker, daemon=True).start()

    def _conversion_finished(self, report: ConversionReport):
        self.spinner.stop()
        self.open_button.set_sensitive(True)
        self.close_button.set_sensitive(self.tap is not None)
        self.convert_button.set_sensitive(self.tap is not None)
        self._update_compare_button()
        self.status.set_text(
            f"Converted and verified {report.records:,} records → {report.output_path}"
        )
        self._show_info(
            "Tape conversion complete",
            report.summary() + f"\n\nOutput: {report.output_path}",
        )
        return False

    def _conversion_failed(self, message):
        self.spinner.stop()
        self.open_button.set_sensitive(True)
        self.close_button.set_sensitive(self.tap is not None)
        self.convert_button.set_sensitive(self.tap is not None)
        self._update_compare_button()
        self.status.set_text("Tape conversion failed")
        self._show_error("Could not convert tape image", message)
        return False

    def _show_error(self, title, message):
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.CLOSE,
            text=title,
        )
        dialog.format_secondary_text(message)
        dialog.connect("response", lambda dlg, _response: dlg.destroy())
        dialog.show()

    def _show_info(self, title, message):
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.CLOSE,
            text=title,
        )
        dialog.format_secondary_text(message)
        dialog.connect("response", lambda dlg, _response: dlg.destroy())
        dialog.show()


class TapeBrowserApplication(Gtk.Application):
    def __init__(self, initial_paths=None):
        super().__init__(application_id=APP_ID)
        self.initial_paths = list(initial_paths or [])
        self.window = None

    def do_activate(self):
        if not self.window:
            self.window = TapeBrowserWindow(self, self.initial_paths)
        self.window.present()


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Browse SIMH/AWS tape images or convert between the formats."
    )
    parser.add_argument(
        "images",
        nargs="*",
        help="SIMH .tap or AWS .aws image(s) to open",
    )
    parser.add_argument(
        "--convert",
        metavar="OUTPUT",
        help="convert a single input IMAGE to OUTPUT (.tap or .aws), then verify",
    )
    return parser.parse_args(argv)


def main():
    args = parse_args(sys.argv[1:])

    if args.convert:
        if len(args.images) != 1:
            print(
                "tape-file-browser: --convert requires exactly one input IMAGE",
                file=sys.stderr,
            )
            return 2
        try:
            report = convert_tape(
                str(Path(args.images[0]).expanduser()),
                str(Path(args.convert).expanduser()),
            )
        except Exception as exc:
            print(f"Conversion failed: {exc}", file=sys.stderr)
            return 1
        print(report.summary())
        print(f"Output: {report.output_path}")
        return 0

    initial_paths = [str(Path(path).expanduser()) for path in args.images]
    app = TapeBrowserApplication(initial_paths=initial_paths)
    return app.run([sys.argv[0]])


if __name__ == "__main__":
    raise SystemExit(main())
