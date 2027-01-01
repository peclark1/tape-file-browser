"""GTK guided repair workflow. Original image objects are read-only."""
import json
import os
from pathlib import Path

from gi.repository import Gtk, GLib, Pango
from tape_repair import assess_base, search_repair, preview_repair, build_repair


class RepairWizard:
    def __init__(self, window, preferred=None, focused_entry=None):
        self.window = window
        self.bases = [s for s in window.open_images if s.image.format_name == "SIMH" and s.catalog.files]
        self.base_index = self.bases.index(preferred) if preferred in self.bases else 0
        self.focused_entry = focused_entry
        self.target_selections = {}
        self.refresh = False
        self.choices = {}
        self.review_ack = False
        self.search = None
        self.review = None
        self.dialog = None

    @staticmethod
    def _label(text):
        return Gtk.Label(label=text,xalign=0,wrap=True)

    def _page(self, title, next_label, back=False):
        dialog = Gtk.Dialog(title=title, transient_for=self.window, modal=True)
        dialog.set_default_size(1000,640)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        if back:
            dialog.add_button("Back", Gtk.ResponseType.APPLY)
        next_button = dialog.add_button(next_label,Gtk.ResponseType.ACCEPT)
        content = dialog.get_content_area()
        content.set_spacing(8)
        for edge in ("top","bottom","start","end"):
            getattr(content,f"set_margin_{edge}")(12)
        self.dialog = dialog
        return dialog,content,next_button

    @staticmethod
    def _scroll(content):
        scroll=Gtk.ScrolledWindow(vexpand=True,hexpand=True)
        box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=6)
        scroll.set_child(box)
        content.append(scroll)
        return box

    @staticmethod
    def _close(dialog):
        dialog.destroy()

    def _work(self,message,work,complete,retry):
        # Existing background/modal operation; retain selections if a source
        # or plan fails instead of leaving the user stranded.
        def wrapped():
            try:
                return True,work()
            except Exception as exc:
                return False,str(exc)
        def finished(result):
            ok,value=result
            if ok:
                complete(value)
            else:
                retry()
                self.window._show_error("Repair wizard could not continue",value)
        self.window._run_ibm_operation(message,wrapped,finished)

    def start(self):
        if not self.bases:
            self.window._show_info("Repair Tape","Open a SIMH tape with IBM-labeled files first.")
            return
        if self.focused_entry is not None:
            self._search_targets({self.focused_entry})
        else:
            self.select_targets()

    def select_targets(self):
        dialog,content,next_button=self._page("Repair Tape — 1 of 3 · Base and suspect files","Search donors")
        content.append(self._label("Select a physical base volume. Detected capture/structure issues are checked by default; check additional files if OS/400 reported damage during restore."))
        self.base_picker=Gtk.DropDown.new_from_strings([s.image.path for s in self.bases])
        self.base_picker.set_selected(self.base_index)
        content.append(self.base_picker)
        refresh_check=Gtk.CheckButton(label="Refresh configured tape library before searching (may take several minutes)")
        refresh_check.set_active(self.refresh)
        refresh_check.set_sensitive(bool(self.window.library_settings.roots))
        content.append(refresh_check)
        content.append(self._label("Otherwise use the existing index and all open images. Originals remain read-only."))
        controls=Gtk.Box(spacing=8)
        automatic=Gtk.Button(label="Select detected issues")
        clear=Gtk.Button(label="Clear selection")
        controls.append(automatic); controls.append(clear); content.append(controls)
        rows=self._scroll(content)
        self.target_checks={}
        self.inventory=[]
        def changed(*_):
            next_button.set_sensitive(any(c.get_active() for c in self.target_checks.values()))
        def stash():
            if self.target_checks:
                self.target_selections[self.base_index]={i for i,c in self.target_checks.items() if c.get_active()}
        def populate(*_):
            stash()
            self.base_index=self.base_picker.get_selected()
            self.target_checks={}
            while rows.get_first_child():
                rows.remove(rows.get_first_child())
            next_button.set_sensitive(False)
            state=self.bases[self.base_index]
            try:
                self.inventory=assess_base(state.image,state.catalog)
            except (OSError,ValueError) as exc:
                self.inventory=[]
                rows.append(self._label("This physical image cannot be repaired by the current writer: "+str(exc)))
                return
            defaults=self.target_selections.get(self.base_index,{i["entry"] for i in self.inventory if i["suspect"]})
            for item in self.inventory:
                descr=self.window.filename_mappings.display(item["name"])
                label=item["summary"]+(" — "+descr if descr else "")
                if item["blocked"]:
                    label+="\nWriter cannot replace: "+item["blocked"]
                checkbox=Gtk.CheckButton()
                checkbox.set_child(self._label(label))
                checkbox.set_active(item["entry"] in defaults)
                checkbox.connect("toggled",changed)
                rows.append(checkbox)
                self.target_checks[item["entry"]]=checkbox
            changed()
        def select_detected(*_):
            for item in self.inventory:
                self.target_checks[item["entry"]].set_active(item["suspect"])
        automatic.connect("clicked",select_detected)
        clear.connect("clicked",lambda *_: [c.set_active(False) for c in self.target_checks.values()])
        self.base_picker.connect("notify::selected",populate)
        populate()
        def response(dlg,choice):
            stash()
            self.refresh=refresh_check.get_active()
            self._close(dlg)
            if choice!=Gtk.ResponseType.ACCEPT:
                return
            selected=self.target_selections.get(self.base_index,set())
            if not selected:
                self.select_targets()
                return
            self._search_targets(selected)
        dialog.connect("response",response)
        dialog.present()

    def _search_targets(self, selected):
        state=self.bases[self.base_index]
        paths=[s.image.path for s in self.window.open_images]
        settings=self.window.library_settings
        self.choices={}
        self.review_ack=False
        def work():
            notes=[]
            if self.refresh and settings.roots:
                report=self.window._refresh_library(settings)
                notes=report["errors"]
            def progress(i,n,path):
                if i==1 or i==n or i%10==0:
                    GLib.idle_add(self.window._update_busy_dialog,
                                  f"Comparing donor images {i}/{n}…\n{os.path.basename(path)}")
            report=search_repair(state.image.path,selected,paths,self.window.tape_library,
                                 settings.roots,[f.to_dict() for f in state.catalog.files],progress)
            report["errors"]=notes+report["errors"]
            return report
        def done(report):
            self.search=report
            self.select_donors()
        self._work("Searching repair donors…",work,done,
                   self.select_targets if self.focused_entry is None else lambda:None)

    def select_donors(self):
        focused=self.focused_entry is not None
        title="Repair selected file — 1 of 2 · Choose donor" if focused else "Repair Tape — 2 of 3 · Review donors"
        dialog,content,next_button=self._page(title,"Preview repair",not focused)
        instruction=("Only writer-eligible donors for the selected file are shown. Choose a replacement."
                     if focused else "Choose a replacement or retain each selected base file. Blocked candidates cannot be selected.")
        content.append(self._label(f"{self.search['base']}\n{self.search['candidate_images']} candidate image(s) evaluated. {instruction}"))
        content.append(self._label(self.search["warning"]))
        unique=Gtk.Button(label="Select unique strong matches")
        content.append(unique)
        self.review_check=Gtk.CheckButton(label="I accept review-only choices, including improved replacements with remaining damage")
        self.review_check.set_active(self.review_ack)
        content.append(self.review_check)
        rows=self._scroll(content)
        self.donor_pickers={}
        self.donor_details={}
        def current():
            result={}
            weaker=False
            for ordinal,(picker,eligible) in self.donor_pickers.items():
                index=picker.get_selected()
                if 0<index<=len(eligible):
                    c=eligible[index-1]
                    result[ordinal]=(c["path"],c["entry"])
                    weaker|=not c["strong"]
            return result,weaker
        def changed(*_):
            choices,weaker=current()
            next_button.set_sensitive(bool(choices) and (not weaker or self.review_check.get_active()))
        for group in self.search["groups"]:
            target=group["target"]
            ordinal=target["entry"]
            rows.append(Gtk.Separator())
            rows.append(self._label(target["summary"]))
            eligible=[c for c in group["candidates"] if not c["blocked"]]
            placeholder="Choose a donor…" if focused else "Retain base file (not repaired)"
            picker=Gtk.DropDown.new_from_strings([placeholder]+
                [f"{c['rank']} · {c['donor_flagged']} flagged — {os.path.basename(c['path'])}, entry {c['entry']}" for c in eligible])
            picker.set_enable_search(True)
            for i,candidate in enumerate(eligible,1):
                if self.choices.get(ordinal)==(candidate["path"],candidate["entry"]):
                    picker.set_selected(i)
            rows.append(picker)
            self.donor_pickers[ordinal]=(picker,eligible)
            details=self._label("")
            self.donor_details[ordinal]=details
            rows.append(details)
            def detail(*_,p=picker,e=eligible,d=details,g=group):
                i=p.get_selected()
                if 0<i<=len(e):
                    c=e[i-1]
                    d.set_text(f"{c['path']}\n{c['summary']}\n"
                        f"Readable target agreement: {c['matched']}/{c['target_readable']}; "
                        f"disagree: {c['mismatched']}; equal record count: {c['same_count']}; "
                        f"matching HDR2: {c['matching_hdr2']}; flagged positions with same-length donor: "
                        f"{c['flagged_positions_with_readable_same_length_donor']}\n"
                        f"Flagged data records: {c['target_flagged']} → {c['donor_flagged']}; "
                        f"readable base positions lost: {len(c['lost_readable_positions'])}; "
                        f"equal lengths: {c['same_lengths']}; "
                        f"equivalent readable observations: {c['equivalent_observations']}")
                else:
                    if focused:
                        message=(f"{len(e)} writer-eligible candidate(s). Select a donor to continue."
                                 if e else "No writer-eligible donors found. Open additional tapes or refresh Tape Library, then try again.")
                    else:
                        message=f"{len(e)} writer-eligible candidate(s); base will remain unchanged."
                    d.set_text(g["target"]["blocked"] or message)
                changed()
            picker.connect("notify::selected",detail)
            detail()
            blocked=[c for c in group["candidates"] if c["blocked"]]
            if blocked and focused:
                rows.append(self._label(f"{len(blocked)} candidate(s) excluded by writer eligibility checks."))
            if group["candidates"]:
                self._comparison(rows,group)
        if self.search["errors"]:
            exp=Gtk.Expander(label=f"{len(self.search['errors'])} search issue(s)")
            exp.set_child(self._label("\n".join(self.search["errors"])))
            rows.append(exp)
        def select_unique(*_):
            for picker,eligible in self.donor_pickers.values():
                strong=[i for i,c in enumerate(eligible,1) if c["strong"]]
                if len(strong)==1 and picker.get_selected()==0:
                    picker.set_selected(strong[0])
        unique.connect("clicked",select_unique)
        self.review_check.connect("toggled",changed)
        if focused and not any(eligible for _,eligible in self.donor_pickers.values()):
            unique.set_sensitive(False)
            self.review_check.set_sensitive(False)
            dialog.get_widget_for_response(Gtk.ResponseType.CANCEL).set_label("Close")
        changed()
        def response(dlg,choice):
            self.choices,weaker=current()
            self.review_ack=self.review_check.get_active()
            self._close(dlg)
            if choice==Gtk.ResponseType.APPLY:
                self.select_targets()
            elif choice==Gtk.ResponseType.ACCEPT:
                def done(review):
                    self.review=review
                    self.preview()
                self._work("Validating selected repair plan…",
                           lambda:preview_repair(self.search,self.choices,self.review_ack),
                           done,self.select_donors)
        dialog.connect("response",response)
        dialog.present()

    def _comparison(self, rows, group):
        candidates=group["candidates"]
        blocked=sum(bool(c["blocked"]) for c in candidates)
        exp=Gtk.Expander(label=f"Compare {len(candidates)} candidate(s) · {blocked} excluded (diagnostic)")
        box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=6)
        box.append(self._label("Positional counts only; recoverable positions are not proven alignment. "
                               "Equivalent readable observations are not independent evidence. "
                               "Excluded rows cannot be selected."))
        sort=Gtk.DropDown.new_from_strings(["Recommended order","Fewest flagged records",
                                             "Most recoverable positions","Most matching readable records"])
        box.append(sort)
        view=self.window._make_text_view("")
        scroller=Gtk.ScrolledWindow(min_content_height=180,max_content_height=300,
                                    propagate_natural_height=True)
        scroller.set_child(view)
        box.append(scroller)
        def update(*_):
            keys=(None,lambda c:(c["donor_flagged"],-c["matched"]),
                  lambda c:(-len(c["recoverable_positions"]),c["mismatched"]),
                  lambda c:(-c["matched"],c["mismatched"]))
            key=keys[sort.get_selected()]
            ordered=sorted(candidates,key=key) if key else candidates
            lines=["Flags  Match / readable  Diff  Fill  Lose  Same layout  Obs.  Assessment / source"]
            for c in ordered:
                lines.append(f"{c['donor_flagged']:5}  {c['matched']:6}/{c['target_readable']:<8} "
                             f"{c['mismatched']:5} {len(c['recoverable_positions']):5} "
                             f"{len(c['lost_readable_positions']):5} "
                             f"{str(c['same_lengths'] and c['matching_hdr2']):>11} "
                             f"{c['equivalent_observations']:5}  "
                             f"{c['blocked'] or c['rank']} — {c['path']} (entry {c['entry']})")
            view.get_buffer().set_text("\n".join(lines))
        sort.connect("notify::selected",update)
        update()
        exp.set_child(box)
        rows.append(exp)

    def preview(self):
        title=("Repair selected file — 2 of 2 · Review and save" if self.focused_entry is not None
               else "Repair Tape — 3 of 3 · Review and save")
        dialog,content,next_button=self._page(title,"Save repaired tape…",True)
        plan=self.review["builder_plan"]
        repair=self.review["repair"]
        remaining=repair["predicted_remaining_flagged_records"]
        unresolved=len(repair["selected_retained"])+len(repair["unselected_suspect"])
        content.append(self._label(f"{len(repair['decisions'])} replacement(s) · {unresolved} retained selected/suspect file(s) · "
                                   f"{remaining} flagged record(s) expected to remain. All other observed records, labels and marks are retained."))
        content.append(self._label(plan["warning"]))
        content.append(self._label("Proposed IBM file map (equal-width; unclassified raw sections are retained)"))
        flow=Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE,homogeneous=True,
                         min_children_per_line=2,max_children_per_line=5,column_spacing=3,row_spacing=3)
        map_scroll=Gtk.ScrolledWindow(min_content_height=120,max_content_height=195,
                                      propagate_natural_height=True)
        map_scroll.set_child(flow)
        content.append(map_scroll)
        info=self._label("Select a segment to inspect its planned action.")
        content.append(info)
        actions={c["target"]["entry"]:c for c in repair["decisions"]}
        retained={i["entry"] for i in repair["selected_retained"]+repair["unselected_suspect"]}
        for item in self.search["inventory"]:
            ordinal=item["entry"]
            if ordinal in actions:
                action=actions[ordinal]
                evidence=action["evidence"]
                status=("improved; flagged" if evidence["donor_flagged"] else "replacement")
                detail=f"Replace {item['name']} from {action['donor_path']} — entry {action['donor_entry']} ({evidence['rank']}); {evidence['target_flagged']} → {evidence['donor_flagged']} flagged data records"
                cls="tape-map-warning" if evidence["donor_flagged"] else "tape-map-replacement"
            elif ordinal in retained:
                status="unresolved"
                detail=item["summary"]+" — retained; issue not resolved"
                cls="tape-map-warning"
            else:
                status="keep"
                detail=item["summary"]+" — retain original records"
                cls="tape-map-complete"
            button=Gtk.Button(label=f"{ordinal} {item['name']}\n{status}")
            button.add_css_class("tape-map-segment")
            button.add_css_class(cls)
            button.set_tooltip_text(detail)
            button.connect("clicked",lambda _button,d=detail:info.set_text(d))
            flow.append(button)
        scroll=Gtk.ScrolledWindow(vexpand=True,hexpand=True)
        scroll.set_child(self.window._make_text_view(json.dumps(self.review,indent=2)))
        self.unresolved_check=Gtk.CheckButton(label="I understand unresolved damage remains and wish to write an experimental derivative")
        needed=bool(remaining or unresolved)
        self.unresolved_check.set_visible(needed)
        content.append(self.unresolved_check)
        content.append(scroll)
        next_button.set_sensitive(not needed)
        self.unresolved_check.connect("toggled",lambda c:next_button.set_sensitive(not needed or c.get_active()))
        def response(dlg,choice):
            consent=self.unresolved_check.get_active()
            self._close(dlg)
            if choice==Gtk.ResponseType.APPLY:
                self.select_donors()
            elif choice==Gtk.ResponseType.ACCEPT:
                if needed and not consent:
                    self.preview()
                    return
                self.save(consent)
        dialog.connect("response",response)
        dialog.present()

    def save(self,consent):
        base=Path(self.review["builder_plan"]["base"]["path"])
        chooser=Gtk.FileChooserNative.new("Save repaired experimental tape",self.window,
            Gtk.FileChooserAction.SAVE,"Build and verify","Cancel")
        self.window._restore_dialog_folder(chooser,base.parent)
        chooser.set_current_name(base.stem+"-repaired.tap")
        self.save_chooser=chooser
        def respond(native,choice):
            file=native.get_file() if choice==Gtk.ResponseType.ACCEPT else None
            path=file.get_path() if file else None
            native.destroy()
            self.save_chooser=None
            if not path:
                self.preview()
                return
            if Path(path).suffix.lower()!=".tap":
                path+=".tap"
            self.window.file_preferences.remember(path)
            self._work("Building and independently verifying repaired tape…",
                       lambda:build_repair(self.review,path,consent),
                       self.window._tape_builder_result,self.preview)
        chooser.connect("response",respond)
        chooser.show()
