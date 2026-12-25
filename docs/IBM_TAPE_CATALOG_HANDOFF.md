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
