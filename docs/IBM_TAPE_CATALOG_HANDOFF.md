# IBM tape catalog and extraction — implementation handoff

2026-12-24 • feature/ibm-tape-catalog • independent of the Guided 5250/DASD stack.
Design proposal: [PR #50](https://github.com/peclark1/tape-file-browser/pull/50).

## Delivered

- Shared `ibm_tape.py` read-only catalog for 80-byte CP037 standard labels.
  Recognizes VOL1 and whole label-only sections containing HDR1/HDR2 or
  EOF1/EOF2/EOV1/EOV2, with conservative boundary checks. The catalog points
  back to each exact raw section/record and retains original label bytes and
  offsets. Catalog ordinal, actual label sequence, section number and physical
  raw file indices are separate.
- Validates paired identity/attributes, mark presence and trailer count versus
  observed data records. Reports suspect flags separately from structural state,
  and exposes unassigned raw sections. An EOF section can be on a later volume;
  section number alone does not prove it is a continuation. EOV is identified
  explicitly. Does not reconstruct logical blocks from fragmented reads.
- CLI `catalog IMAGE [--json]`, GUI **IBM Files** button and TUI **i** catalog
  panel, plus name/role annotations on raw navigation. Unlabeled tapes remain
  browsable. Existing raw commands remain unchanged.
- CLI `compare-ibm A B --left-entry N --right-entry M` compares data record
  lengths, hashes, and error flags at positions; it reports differences and extra
  records. It does not auto-align shifted blocks or choose donors by name.
- CLI `extract-ibm SOURCE OUTPUT.tap --entry N` produces a separate SIMH
  derivative retaining original labels and data record boundaries, including
  VOL1 copied from the same source when necessary. It will not overwrite an
  existing destination and verifies before atomically publishing. Emits a JSON
  report including source/output hashes, original label identity and per-record
  hashes; redirect stdout to keep the report. Source images are not written.
  Requires a complete EOF section 1, a single unflagged VOL1, no flagged data or
  label records and no SIMH gaps. Does not re-sequence or reconstruct a
  multi-volume file. A later sequence retains its original number, so it may
  not work as a standalone OS/400 restore tape. New framing/padding and
  terminal markers are derivative, not an exact archival image.

## Validation

20 local tape tests passed (10 existing and 10 new, including AWS conversion,
duplicate names, empty sections, EOV, count mismatches, capture errors,
missing marks, raw fallback, extraction no-clobber, and explicit comparison).
Python compilation and installer/uninstaller shell syntax passed.
GTK4 runtime unavailable in the execution environment; GUI changes were
syntax-checked, not interactively tested. Full repository CI should run
on the PR; unrelated DASD tests were not run locally.

Private, read-only historical validation (aggregate results only):

| Image | IBM sections | Verified structure | Suspect sections |
|---|---:|---|---:|
| SAV88 V1 D04 | 8 | 7 EOF, 1 EOV | 4 |
| SAV88 V2 D01 | 46 | 46 EOF | 0 |
| Generated V1R1 distribution | 117 | 117 EOF | 0 |
| Standalone V1R1 QDOC restore test | 1 | 1 EOF | 0 |

Observed record counts matched all recognized trailers in these images.
The QDOC test was extracted into a separate output and compared against its
source: all 2 data records and original labels matched; extraction report
verified. No OS/400 restore was attempted. The extracted test tape and JSON are
private, not repository fixtures.

## Remaining scope and next work

This is an initial catalog and safe single-file extraction increment, not the
multi-source Tape Builder. Next, implement a plan-based non-destructive builder
that supports explicit base/donor entry identity, confirmed label changes,
sequence/order preview, retained error flags and independently verified output.
Resolve volume continuation and label rewrite rules before broad assembly.
Then add saved projects, GUI editing, donor discovery, and controlled restore
tests. V1R1M2 donor media was not present among the local test captures; locate
and catalog the approved donor before asserting any Office stream is suitable.
Keep the full SAV88 + V1R1M2 Office hybrid acceptance experiment open.


## 2026-12-25 — GTK named-file navigation increment

Successor branch `feature/ibm-tape-navigation`, stacked on PR #51; the
original catalog branch remains unchanged.

- Separate Raw Sections / IBM Files navigation modes, with a structured
  named-file list and header/data/trailer record references. Individual
  file sections remain distinct; multi-volume files are not joined.
- Per-image selections in both modes, raw fallback for unlabeled media,
  label properties, and explicit capture versus structural status.
- File actions for properties, exact-name donor discovery across other open
  images (including duplicate and suspect candidates), explicit file-to-file
  data comparison, and conservative extraction with a JSON sidecar.
  Extraction remains restricted to eligible complete section-1 files; the
  later-volume sections of SAV88 are not automatically exportable.
- Comparisons remain positional, not automatic block alignment. No donor
  is selected automatically and no original image is modified.
- The public repo contains only synthetic test fixtures; no private tape
  data or provenance reports are included.

Validation: 23 tape tests passed; the optional GTK4 navigation smoke test
was skipped because no graphical display was available. Python compilation
passed. Run the desktop smoke test from the checkout with
`python3 -m unittest discover -s tests -p test_ibm_gtk_navigation.py -v`.
The previous catalog report was confirmed working on the user's GTK desktop
with SAV88 volume 2 (46 recognized sections); the new navigation still
requires an interactive desktop test.

Next: validate this interface on the historical collections, then implement
a persistent base/donor assembly plan with explicit volume and label handling,
preflight checks, verified output and per-file provenance. Tape assembly is
not implemented in this increment.

Additional read-only regression validation for this increment used the
available historical captures: SAV88 V1 (8 catalog entries, 5,453 mapped
records), SAV88 V2 (46 entries, 4,259 mapped records), and the standalone
QDOC test tape (1 entry, 7 mapped records). All mapped data counts matched
their catalog entries and raw coordinates were in physical order. The QDOC
GUI extraction helper produced a verified derivative and JSON sidecar in a
temporary directory. These capture variants need not have identical record
counts to other passes of the same physical tapes.


## GTK tape map and file-focused navigation (2026-12-25)

Successor branch `feature/ibm-tape-map`, stacked on PR #52. Confirmed the
previous IBM Files mode on the user's Ubuntu desktop from their SAV88 V1
screenshot; previous branch remains fixed.

- Default IBM view hides the record list; select for properties, double-click
  or choose Browse Records to inspect individual records. Closing the inspector
  frees the space and restores properties; selections survive mode/image changes.
  Raw Sections retains its record-oriented layout.
- Add section number, wider capture/structure columns and a conservative
  legacy blank-century YYDDD date display (always retain raw label).
- Persistent interactive tape map for the selected image, grouped by recognized
  IBM file section or by raw section in Raw Sections mode. Map and list
  selection are linked; named extents use the same right-click menu. Unassigned
  sections are preserved; selecting one in IBM mode switches to raw navigation.
- Map widths use captured payload bytes including labels, with a selectable
  minimum and horizontal scrolling; equal-width mode is also available.
  Empty sections remain visible. Tape marks, container framing and gap
  markers are not drawn as payload. The map is **not** physical distance.
- Blue: structurally complete; amber: EOV / continues; red: flags or
  structural warnings; gray: unclassified. Later section numbers alone do
  not prove continuation and are shown in the tooltip and table.
  Selection uses an outline. No verified/restore-success color is inferred.
- No new runtime dependency beyond GTK4. GUI test is run under Xvfb in a
  dedicated CI job; headless local tests cover geometry, coverage and
  classification, and compile all Python changes.

Next: explicit ordered volume sets, validate VOL/HDR/EOF/EOV identities,
  sequence/section continuity and boundary placement without assuming that
  names or later-volume section numbers uniquely identify a continuation.
  Then compare maps, implement plan-based builder, and add record recovery.
  No original image writes, label edits, or multi-volume joining yet.


Local validation: 27 headless tests passed, GTK smoke test skipped locally
(no GTK4/display); compile and shell checks passed. Available private SAV88
V1/V2 captures mapped 8/46 named segments and 24/138 raw segments, respectively,
covering every physical section exactly once and preserving byte/record totals.
Historical map input was read-only; no capture contents committed. CI GTK smoke
test and the user's interactive Ubuntu test remain the review checkpoints.


### Volume-set foundation (successor `feature/ibm-volume-set`)

PR #53 unit and real GTK4/Xvfb jobs completed successfully; GTK test ran
rather than skipped. Keep that branch stable for interactive desktop review.

The next branch adds `tape-tool volume-set V1.tap V2.tap [--json]`. A user
explicitly supplies order; no filename-based sorting or automatic donor
choice. Only adjacent physical EOV/next-HDR boundaries with intact label
structure, consistent volume-set/name/sequence/section and common recognized
block attributes are grouped. Label flags, gaps, unrecognized boundary
sections or mismatched identity prevent a join; flagged data are retained
as suspect even for a structurally complete chain. Ancillary HDR2 bytes
are kept and differences noted, not interpreted. EOF followed by a later
section number is not evidence of a split file. No tape is written, saved
stream decoded, or restore compatibility asserted. JSON includes each
source position and original labels; unassigned sections remain reported.

Validation: 31 headless tests passed (GTK skipped locally); covers three
volumes, reversed order, EOF-vs-EOV, duplicate source, wrong identity,
missing predecessors, flagged data versus labels, gap and trailing noise.
Available SAV88 captures: 8 + 46 sections → 53 named file entries; one
label chain spans volumes (1,315 physical data records, 32,317,440 bytes).
It is structurally complete but suspect in this physical-capture variant;
the user's cleaner derivative is a different input. Reversed order does
not join. HDR2 ancillary bytes differ at the boundary; not interpreted.
No private image data or extracted labels committed.

Remaining: volume-set selection/order and grouped browsing in GTK,
then stacked comparison maps, Tape Builder and independent restore tests.


## Combined GUI navigation — 2026-12-25

Successor `feature/ibm-combined-browser` on PR #54 (CI passed). User
confirmed map UI on their desktop. Checked images drive IBM Files mode;
no checks falls back to highlighted image. Explicit visible list order and
Join ordered volumes toggle feed the existing boundary validator; unrelated
files are not merged. Source column identifies each physical input. Raw
mode, close and convert retain highlighted-image semantics. Both portions
of a joined file highlight together, with physical per-image maps and
record-level source paths. Joined extraction/comparison remain disabled
until verified multi-volume writer semantics exist. Auto wrap uses a
readable minimum width, with vertical scrolling and bounded map height;
equal-width and proportional one-line modes remain available.

Headless test coverage: combined rows, unrelated images, disabled joining,
wrapping geometry, existing catalog/extraction/volume tests. Expanded GTK
smoke test covers checked-source routing and grouped record selection;
local environment lacks GTK4/display, CI provides the graphical test.
Next: portable read-only file inspector, safe external viewer exports,
and plan-based builder. Do not publish private research or tape content.


## Read-only file inspector and external viewers — 2026-12-25

Successor `feature/ibm-file-inspector` on PR #55 (unit and GTK tests passed).
Name/label signatures only; no private Solstice source or research copied.
Payload stream maps observed bytes to exact image/section/record, supports
bounded paged reads and cross-record/validated-volume search, retains flags,
and rejects source stat changes. File actions expose hex+CP037, CP037 text,
ASCII, jump and search. External viewer action produces a separate 0700
temporary directory with observed binary or rendered CP037 text and SHA-256
provenance JSON. System default/Sublime/terminal hexedit/custom argv launch
without a shell or access to original tape paths as command arguments.
Last custom command persisted in XDG configuration. User cleans up the
temporary copy; no automatic import or shared private data. No source
member or Office decoder yet.

Validation: 35 headless tests passed; GTK smoke skipped locally, dedicated
CI job tests viewer dialog creation. Historical SAV88 validation: combined
53 rows, spanning 1,315 records / 32,317,440 bytes, read across volume
boundary and binary temporary copy verified. IMD1 on QFILEIML and L/D +
save-directory signatures on QSYS and QDOC independently observed.
Tests cover bounds, short inputs, exact payload, cross-boundary search,
source modifications and working-copy isolation, and safe argv.
Next: plan-based Tape Builder with explicit source identity/preflight,
then independent structured decoders prioritized for source and Office.

## Context menu repair — 2026-12-25

User confirmed File Actions, View File Contents, Sublime Open With, and tape
map work on Ubuntu; secondary-click menu entries did not dispatch.
Successor fix uses the same window action registry and enablement as File
Actions, with explicit activation from native popover buttons, deferred
popover removal, and a selected-source identity check against stale menus.
Both map and table invoke the same implementation. The precise original GTK
failure is not proven. GTK regression exercises menu button dispatch and
selection safety; desktop retest remains necessary.

## Experimental Tape Builder — 2026-12-25

Successor `feature/ibm-tape-builder` on context-action repair PR #57.
The user confirmed the inspector/external Sublime and tape map; context fix
passes GTK CI after correcting the stale-menu test's initial inspector state.
Builder chooses a single base SIMH volume and explicit same-name donor
catalog entries from open images. Multiple replacements are previewed together,
then written on separate Save confirmation. CLI plan-tape and build-tape
provide the same core. Original SHA-256, exact donor identity and replacement
descriptions are revalidated; writer modifies only selected data and EOF1
count, independently reparses and checks all logical records/flags/marks,
and emits a no-clobber derivative plus provenance. Unmodified record contents
are preserved, not nonsemantic SIMH odd-byte padding. No public or private
source image contents included in this work. Synthetic tests exercise
section-2 localized replacements, wrong names, EOV, potential continuation,
flagged donor, gaps, malformed counts, no-clobber, changed source and plan.
Saved-object integrity and cross-release compatibility remain unknown.
Next: user test on known donor files in a disposable Solstice VM, followed by
multi-volume plan support and structured source/Office decoders; don't promote
an experimental derivative to archival evidence. No merge.

PR #58: automated unit and GTK/Xvfb jobs passed. 40 headless test cases
passed (graphical suite skipped locally; three GTK test cases exercised in
CI). A temporary local diagnostic run against a historical second-volume
capture demonstrated a section-2 EOF replacement with a count mismatch:
138 tape marks and all 21 unrelated flagged records were retained and 3,947
output logical records verified. The test donor was a diagnostic label
derivative, NOT evidence of matching saved contents. Neither a new tape
nor any captured data was retained or published. Desktop right-click and
actual restore compatibility require user validation on disposable copies.

## Persistent file dialogs and descriptive IBM label mapping — 2026-12-25

Successor `feature/ibm-filename-mappings` on PR #58. Shared last directory
persisted atomically in XDG config (accepted Open, Convert, Extract and Builder
Save); missing/invalid preference files cannot block the operation. External
bundled and user-override JSON mappings describe, never rename, IBM files.
GUI table, properties, map tooltip, builder rows and opt-in CLI catalog
descriptions use the same mapping. User override precedence, confidence,
malformed input and default JSON compatibility tested.

Read-only catalog of the available V1R1 distribution image found 117 entries,
all with matching recorded block counts, no flagged records, and no gaps.
All 117 labels mapped; legacy label semantics supported directly by IBM
SC41-9993-02 (V2R3 Central Site Distribution Guide), Appendix A; REDP0042
identifies the 5728 program IDs, SC41-9878-00 option families and English
language code. V1R1 component patterns and CP037 library-name signatures
corroborate inferred mapping; no binary decoder or compatibility claim.
See docs/V1R1_DISTRIBUTION_LABELS.md. No source tape or private contents
committed. Local unit tests (45 cases plus GTK class skipped locally);
GTK/Xvfb CI regression includes mapping column, properties, map tooltip,
remembered chooser location. Next: desktop test and compare actual V1R1M2
donor components with the new descriptions before any hybrid restore.

## Tape Library and donor evidence — 2026-12-25

Successor `feature/ibm-donor-library` on mapping PR #59. Explicit per-root
recursive search configuration (XDG JSON) and opt-in automatic read-only
opening; refreshable local SQLite index caches path/stat signature/IBM label
name and ordinal, not payload. No default scan, no child symlink traversal,
no writes to tape images. Changed images recataloged; removed or inaccessible
roots and malformed images unavailable as candidates, scan issues reported.
Find Donors enabled with only one image; evaluates open and indexed exact-name
matches against unflagged target record fingerprints, block counts, HDR2,
capture/structure and same-length donor records at flagged positions.
Conservative section-1 strong classification, later/joined sections only
review; no release/restore claim and no automatic substitution. Explicit
open or opt-in unique strong match opens donor without changing base selection.
Existing builder accepts explicitly loaded donors.

Local unit tests 49 passed (GTK class skipped locally), added regression for
persistent configurable roots, incremental indexing, deleted/changed files,
malformed images, symlink/hardlink safety, strong and ambiguous candidates,
and GTK configured-library/auto-open workflow. No actual archival images or
private content committed. Next guided repair wizard: user-defined suspect
files, aggregated evidence per base slot and plan selections, then licensed
program grouping and combined construction with installation-control research.

PR #60: both unit and GTK/Xvfb jobs passed. Read-only local diagnostic
indexed two available historical images (117 + 46 entries), reused both
unchanged catalogs on the second pass, and compared same-name
QSS1.L2924.A02: 2/51 readable target positions matched, 49 differed,
unequal counts with matching HDR2; correctly review-only. Temporary
image copies and cache removed after the test. User desktop configuration
and large-collection behavior remain to be tested.

## Guided repair wizard — 2026-12-25

Successor `feature/ibm-guided-repair` on donor library PR #60. User reported
real collection index works, initial scan ~10 min. Wizard explicit three
steps: choose physical SIMH base and suspect entries (auto detected + manual
restore failures), batch donor discovery/evidence and selection, and
review/save. Cached search defaults to no recursive scan; optional refresh
and configured-root filtering. Parses candidate images once per batch.
Shares exact builder structural preflight functions; blocked donors visible
but unselectable, review-only selections require explicit acknowledgment,
unique strong donors can be selected only by button. Final map labels every
IBM entry retain/replace/unresolved; raw unclassified sections retained.
Both selected-but-retained and unselected suspect files plus predicted
remaining flagged records require final acknowledgment. Uses existing
source SHA-256 plan and no-clobber verified writer; provenance includes
explicit evidence/decision context. Tests cover batch/no refresh,
scope, flagged and manual targets, blocked candidates, stale data,
weak evidence acknowledgment, unresolved flags and verified derivative.
Local 54 unit cases passed, GTK class skipped; CI tests page transitions.

Read-only temporary historical QDOC diagnostic: base 314 observed vs 313
declared blocks, one flagged target record; diagnostic donor 0/313 readable
positions matched, permitted by structural writer but review-only; correctly
required acknowledgment; preview predicted 21 remaining unrelated flags.
No real historical derivative retained or published. No restore compatibility
claim. Next user desktop validation and disposable Solstice test with a
genuinely matching donor. Further work: multi-volume repair and licensed
program group/aggregate construction workspace.

PR #61: unit and GTK/Xvfb jobs passed, including guided target selection,
manual suspect entry, weaker-donor consent, stage-three preview and back
navigation. Real historical test was preview-only; GUI desktop and actual
restore compatibility still require user testing.

## Selected-file guided repair — 2026-12-25

Successor `feature/ibm-focused-repair` on PR #61. User's G1750 test selected
QSS1.L2924.B01 (IBM sequence 39, catalog ordinal 32) but the context action
opened the whole-volume checklist, including a blocked leading continuation.
Split entry points: toolbar Repair retains whole-volume wizard; file context
Guided Repair searches the exact physical catalog entry directly, using the
existing index and open images without rescanning. Shows only writer-eligible
donors; counts excluded candidates, explains blocked target/no matches, and
requires explicit review consent for weaker eligible donors. No automatic
replacement; preview and writer safeguards unchanged, including unresolved
damage elsewhere. Joined rows are not eligible for single-file repair.
Regression exercises selected ordinal != IBM sequence, invalid donor hiding,
preview/back, blocked target, and unchanged toolbar entry. No format claims
or archival image changes. Next: desktop validation and product aggregation.

## Progressive whole-file repair — 2026-12-25

Successor `feature/ibm-progressive-repair` on PR #62. G1749 G11 user
test: 45 images compared; QFILEIML strong 180/180 readable, QFILEMCD and
QFILEIN all 44 candidates blocked (flags, HDR2, boundaries or volume/gaps).
Introduce progressive replacement in Guided Repair only, using strict equal
record layout and matching readable anchors, no readable conflicts or newly
flagged positions, complete section count/boundaries and strictly reduced
flags. Writer independently revalidates, preserves donor error flags,
predicts remaining flags, and records strategy/evidence/provenance. No change
to clean-only default builder; explicit review and unresolved consent.
Diagnostic source comparison sorted by flags, recoverable positions or
matching readable records; shows losses, HDR2/length agreement, and groups
equivalent readable observations (not independent capture count). Unit
fixture demonstrates strict improvement, complementary/wrong-length/conflicting
donors blocked, consent, preserved output flags and default writer restriction.
GTK regression checks focused workflow, partial donor consent and preview.
Real G1749/G1750 collection not locally available; desktop test needed.
Next: safe record-level reconstruction from complementary captures with
per-record provenance and alignment/conflict safeguards; multi-file UI.

PR #63 desktop G1749 G11 test identified 2 replacements (QFILEIML complete,
QFILEMCD improved), 1 retained suspect QFILEIN, and 10 predicted residual
flags versus 26 original. Preview Save disabled due to acknowledgment
checkbox being created but never attached to dialog; fixed on same branch
above plan details. GTK regression now verifies attachment and toggling
actually enables/disables Save and invokes save with consent. No writer
guard relaxed. User to retry actual output and restore test.

## Revision inventory — 2026-12-25

Successor `feature/ibm-revision-inventory` from progressive repair PR #63
(save-checkbox fix f89380d). User wants curate multiple G1749/G1750 recovery
versions and later construct V1R1 base images with selected V1R1M2 LPPs.
New Revisions header workflow filters configured cached index and open images,
reopens/hashes matched paths read-only, shows volume, counts, flags, structure,
exact image copies, comparison to user-selected baseline, file-level
readable conflicts and complementary/lost positions, and content-keyed user
classifications/test results/family/notes stored in separate config SQLite.
Matching single VOL1 and unambiguous name/seq/section slots only; fill/loss
requires matching counts/lengths/HDR2 and readable anchors without conflicts,
structural/gap warnings. Same volume is not proof of same captured data.
Builder lineage only shown from matching output digest sidecar, not verified
history. No automatic ranking of best working tape, pruning or filesystem moves.
Synthetic tests include complementary damaged copies, shorter clean file,
byte-identical copies, stale cached path, release note persistence across rename,
different volume and malformed input. GTK workflow tests search and save
annotation; installer updated. Real collection remains on user's host.
Next user test G1749 and G1750 individually; then record-level reconstruction,
multi-file selection, LPP grouping/compatibility research and hybrid tape wizard.
