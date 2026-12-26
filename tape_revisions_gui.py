"""Revision inventory GTK workflow; images are never moved or modified."""
import os

from gi.repository import Gtk, GLib, Pango
from tape_revisions import CLASSES, TESTS, compare_revisions


class RevisionBrowser:
    def __init__(self,window):
        self.window=window
        self.paths=[]
        self.index_errors=[]
        self.report=None
        self.dialog=None

    def _dialog(self,title):
        dlg=Gtk.Dialog(title=title,transient_for=self.window,modal=True)
        dlg.set_default_size(1150,760)
        dlg.add_button("Close",Gtk.ResponseType.CLOSE)
        content=dlg.get_content_area()
        content.set_spacing(8)
        for edge in ("top","bottom","start","end"):
            getattr(content,f"set_margin_{edge}")(12)
        self.dialog=dlg
        return dlg,content

    def _label(self,text):
        return Gtk.Label(label=text,xalign=0,wrap=True)

    def start(self):
        dlg,content=self._dialog("Compare tape revisions")
        dlg.set_default_size(720,280)
        active=self.window._active_state()
        default=""
        if active and active.catalog.volumes:
            default=active.catalog.volumes[0].text[4:10].strip()
        content.append(self._label("Search existing indexed paths and open images. Enter a filename or directory substring (for example G1749). No directory rescan is performed."))
        self.query=Gtk.Entry(text=default,placeholder_text="Filename or path substring")
        content.append(self.query)
        self.use_active=Gtk.CheckButton(label="Compare IBM files against the active image")
        self.use_active.set_sensitive(active is not None)
        self.use_active.set_active(active is not None)
        content.append(self.use_active)
        content.append(self._label("A blank filter scans all indexed images; content hashing can take time. Nothing is moved or deleted."))
        dlg.add_button("Compare",Gtk.ResponseType.ACCEPT)
        def response(dialog,choice):
            query=self.query.get_text().strip()
            baseline=active.image.path if active and self.use_active.get_active() else None
            dlg.destroy()
            if choice!=Gtk.ResponseType.ACCEPT:
                return
            self._scan(query,baseline)
        dlg.connect("response",response)
        dlg.present()

    def _scan(self,query,baseline):
        def work():
            indexed,errors=self.window.tape_library.indexed_paths(self.window.library_settings.roots,query)
            opened=[s.image.path for s in self.window.open_images if query.casefold() in s.image.path.casefold()]
            paths=sorted(set(indexed+opened+([baseline] if baseline else [])))
            return self._compare(paths,baseline),paths,errors
        def done(result):
            self.report,self.paths,self.index_errors=result
            self.results()
        self.window._run_ibm_operation("Reading revision inventory…",work,done)

    def _compare(self,paths,baseline):
        def progress(i,n,path):
            GLib.idle_add(self.window._update_busy_dialog,f"Comparing tape revisions {i}/{n}…\n{os.path.basename(path)}")
        return compare_revisions(paths,baseline,self.window.revision_notes,progress)

    def results(self):
        dlg,content=self._dialog("Tape revision inventory")
        report=self.report
        baseline=report["baseline"]
        errors=self.index_errors+report["errors"]
        content.append(self._label(f"{len(report['rows'])} readable image(s) · {len({r['sha256'] for r in report['rows']})} distinct byte streams · {len(errors)} issue(s)\nBaseline: {baseline or 'None selected — select an image and compare against it'}"))
        content.append(self._label(report["warning"]))
        controls=Gtk.Box(spacing=8)
        sort=Gtk.DropDown.new_from_strings(["Volume / fewest flagged records","Volume / most IBM files",
                                            "Most complementary positions","Filename","Recorded test status"])
        controls.append(self._label("Sort:"))
        controls.append(sort)
        baseline_button=Gtk.Button(label="Compare against selected")
        open_button=Gtk.Button(label="Open selected read-only")
        controls.append(baseline_button); controls.append(open_button)
        content.append(controls)
        self.rows=list(report["rows"])
        model=Gtk.StringList.new([])
        self.selection=Gtk.SingleSelection(model=model)
        view=Gtk.ColumnView(model=self.selection)
        view.set_show_column_separators(True)
        columns=[
            ("Image",lambda r:os.path.basename(r["path"]),True),
            ("VOL1",lambda r:r["volume"],False),
            ("Files",lambda r:str(len(r["files"])),False),
            ("Records",lambda r:f"{r['records']:,}",False),
            ("Flags",lambda r:str(r["flags"]),False),
            ("Structure",lambda r:f"{r['structural']} + {len(r['warnings'])} warnings",False),
            ("Copies",lambda r:str(r["copies"]),False),
            ("Fill / lose",lambda r:f"{r['complementary']} / {r['lost']}" if r["comparable"] else "—",False),
            ("Class",lambda r:r["annotation"]["classification"],False),
            ("Test",lambda r:r["annotation"]["test"],False),
        ]
        for title,formatter,expand in columns:
            factory=Gtk.SignalListItemFactory()
            def setup(_factory,item):
                item.set_child(Gtk.Label(xalign=0,ellipsize=Pango.EllipsizeMode.END))
            def bind(_factory,item,fmt=formatter):
                index=int(item.get_item().get_string())
                row=self.rows[index]
                item.get_child().set_text(fmt(row))
                item.get_child().set_tooltip_text(row["path"])
            factory.connect("setup",setup); factory.connect("bind",bind)
            column=Gtk.ColumnViewColumn.new(title,factory)
            column.set_resizable(True); column.set_expand(expand)
            if expand:
                column.set_fixed_width(270)
            view.append_column(column)
        scroll=Gtk.ScrolledWindow(vexpand=True,hexpand=True,min_content_height=160)
        scroll.set_child(view);content.append(scroll)
        self.details=self.window._make_text_view("")
        detail_scroll=Gtk.ScrolledWindow(vexpand=True,min_content_height=160)
        detail_scroll.set_child(self.details);content.append(detail_scroll)
        editor=Gtk.Box(spacing=8)
        self.classification=Gtk.DropDown.new_from_strings(list(CLASSES))
        self.test_status=Gtk.DropDown.new_from_strings(list(TESTS))
        self.family=Gtk.Entry(placeholder_text="Family / release (user assigned)",hexpand=True)
        editor.append(self.classification);editor.append(self.test_status);editor.append(self.family)
        content.append(editor)
        notes=Gtk.Box(spacing=8)
        self.note=Gtk.Entry(placeholder_text="Recovery and restore-test notes",hexpand=True)
        self.save_note=Gtk.Button(label="Save annotation")
        notes.append(self.note);notes.append(self.save_note);content.append(notes)
        self.note_status=self._label("Annotations apply to exact SHA-256 content, including identical copies; kept outside the index.")
        content.append(self.note_status)
        def selected():
            i=self.selection.get_selected()
            return self.rows[i] if i<len(self.rows) else None
        def details(*_):
            row=selected()
            for button in (baseline_button,open_button,self.save_note):
                button.set_sensitive(row is not None)
            if not row:
                self.details.get_buffer().set_text("No matching images. Refresh the Tape Library index or change the search.\n"+"\n".join(errors))
                return
            annotation=row["annotation"]
            self.classification.set_selected(CLASSES.index(annotation["classification"]))
            self.test_status.set_selected(TESTS.index(annotation["test"]))
            self.family.set_text(annotation["family"]);self.note.set_text(annotation["note"])
            lines=[row["path"],f"SHA-256: {row['sha256']} · {row['copies']} byte-identical selected image(s)",
                   f"{row['format']} · {row['bytes']:,} data bytes · {row['marks']} marks · {row['gaps']} gaps · EOM marker: {row['eom']} · {row['unassigned']} unclassified sections",
                   f"IBM slots compared: {row['compared']}; missing baseline slots: {len(row['missing_slots'])}"]
            if row["lineage"]:
                lines.append("Matching-output-hash builder sidecar (reported lineage): "+str(row["lineage"]))
            if row["warnings"]:
                lines.extend(row["warnings"])
            lines.append("Entry  File                        Seq/Sec  Records/declared  Flags   Match / diff / fill / lose  Assessment")
            for f in row["files"]:
                ev=f["evidence"]
                info=(f"{ev['matched']}/{ev['mismatched']}/{len(ev['recoverable_positions'])}/{len(ev['lost_readable_positions'])}  "
                      + ("layout/anchors agree (positional)" if ev["aligned_review"] else "review only")) if ev else "not compared"
                lines.append(f"{f['entry']:5}  {f['name']:<26}  {str(f['sequence'])}/{str(f['section']):<5}  "
                             f"{f['records']:6}/{str(f['declared']):<8} {f['flags']:5}   {info}  {f['status']}")
            if errors:
                lines.extend(["","Index/scan issues:",*errors])
            self.details.get_buffer().set_text("\n".join(lines))
        def reorder(*_,keep=None):
            current=selected()
            keep=keep or (current["path"] if current else None)
            keys=(lambda r:(r["volume"],r["flags"],r["structural"],-len(r["files"]),r["path"]),
                  lambda r:(r["volume"],-len(r["files"]),r["flags"],r["path"]),
                  lambda r:(-r["complementary"],r["volume"],r["path"]),
                  lambda r:(os.path.basename(r["path"]).casefold(),r["path"]),
                  lambda r:(r["annotation"]["test"],r["volume"],r["path"]))
            self.rows.sort(key=keys[sort.get_selected()])
            model.splice(0,model.get_n_items(),[str(i) for i in range(len(self.rows))])
            if keep:
                for i,r in enumerate(self.rows):
                    if r["path"]==keep:
                        self.selection.set_selected(i);break
            details()
        def save(*_):
            row=selected()
            if not row:
                return
            try:
                saved=self.window.revision_notes.save(row["sha256"],CLASSES[self.classification.get_selected()],
                    TESTS[self.test_status.get_selected()],self.family.get_text(),self.note.get_text())
                for item in self.rows:
                    if item["sha256"]==row["sha256"]:
                        item["annotation"]=saved
                reorder(keep=row["path"])
                self.note_status.set_text("Annotation saved for this exact content, including identical copies.")
            except Exception as exc:
                self.window._show_error("Could not save revision annotation",str(exc))
        def recompare(*_):
            row=selected()
            if not row:
                return
            path=row["path"];dlg.destroy()
            def done(value):
                self.report=value;self.results()
            self.window._run_ibm_operation("Comparing against selected baseline…",
                lambda:self._compare(self.paths,path),done)
        def open_selected(*_):
            row=selected()
            if row:
                dlg.destroy()
                self.window.load_tapes([row["path"]],keep_selection=False)
        self.selection.connect("notify::selected",details)
        sort.connect("notify::selected",reorder)
        self.save_note.connect("clicked",save)
        baseline_button.connect("clicked",recompare)
        open_button.connect("clicked",open_selected)
        dlg.add_button("New search",Gtk.ResponseType.APPLY)
        def response(dlg,choice):
            dlg.destroy()
            if choice==Gtk.ResponseType.APPLY:
                self.start()
        dlg.connect("response",response)
        reorder()
        dlg.present()
