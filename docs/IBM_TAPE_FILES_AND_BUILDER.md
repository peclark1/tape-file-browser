# IBM labeled tape files and multi-source Tape Builder

**Status:** Proposed design and implementation roadmap, 2026-12-24. No new parser, editor, or restore capability is claimed by this document.

## Goal

Extend Tape File Browser from record-level forensic inspection into an IBM-aware tape recovery workbench. A central use case is constructing a new tape from complete, compatible save streams on multiple source tapes, without modifying any source. The tool must remain useful for unlabeled and non-AS/400 media, including System/36 tapes.

## Current foundation

- `tape_formats.py` indexes SIMH/AWS tape records and tape-mark-delimited sections, maintains record offsets, sizes and SIMH error flags, and reads payloads on demand.
- `tape-file-browser.py` (GTK4) and `tape_tool.py` (CLI/curses) expose multi-image workspaces, raw section/record navigation, EBCDIC/hex inspection, comparison and conversion.
- The existing "Tape files" are raw tape-mark-delimited sections, numbered from zero; they are not necessarily IBM labeled files or OS/400 SEQNBR values.
- Existing logical comparison verifies record lengths, payloads and tape marks, not full archival equivalence of error flags, gap markers, explicit EOM and original framing. Existing conversion is not a general tape editor.
- Keep this raw view, existing commands and container-specific behavior available. Do not conflate tape-file recognition with the separate DASD/Guided 5250 object research.

## Three levels of interpretation

1. Container/physical: image framing, records, marks, gaps, EOM, read errors, offsets.
2. IBM labeled tape files: volume labels, beginning/end labels, data sections, declared and observed counts, file identity, sequence and continuation status.
3. Saved contents: OS/400 save-stream internals, libraries, objects, documents, folders, licensed programs. This is later, separately validated research; recognizing an IBM label does not decode its saved objects.

## IBM file catalog and validation

Introduce a container-independent label and catalog layer above the tape parser. Detect supported label formats conservatively, with a raw fallback. A common labeled layout includes VOL1, HDR1/HDR2, a mark, data records, a mark, EOF1/EOF2 or EOV labels, and a mark. Do not assume that every tape has this exact three-section layout.

- Recognize and retain original label bytes, label encoding and source offsets. Decode supported fields only after validation: volume ID, file ID, section/sequence, dates, block/record format and trailer count where applicable.
- Associate headers, data, trailers and boundaries without losing raw records. Keep actual IBM sequence/section fields distinct from internal raw section indexes and display ordinals. Preserve unknown labels and bytes without guessing their semantics.
- Support repeated names, empty files, partial captures, missing or mismatched labels, EOF/EOV, continued files and multi-volume sets. Identify by source volume/image plus sequence/section and occurrence, not name alone.
- Show declared versus observed records or blocks, bytes, size distribution, error flags and structural warnings. Distinguish complete/continued/incomplete, structural validity, capture health and compatibility; a good capture status alone proves neither original byte authenticity nor restorability.
- Do not silently normalize split reads or overlaps; ambiguous grouping must remain visible. Canonical block reconstruction is a distinct, evidence-backed operation.
- Offer an IBM File View in GUI/TUI, analogous to DSPTAP DATA(*LABELS), with drill-down to raw labels and records. Search by name, sequence, volume and status. Export a catalog and diagnostics via CLI (including machine-readable output). Preserve existing CLI semantics.

## Tape Builder: central workflow

1. Open one or more source images.
2. Select **Create new tape from this image** to initialize an assembly workspace from a base tape, preserving its order and structure where valid. Alternatively start an empty workspace.
3. Open additional donor images and browse their named IBM files.
4. Select complete files to copy, insert, replace, remove or reorder in the *workspace*, not in the source. Extract selected files as a standalone tape where their structure permits it.
5. Inspect proposed output ordering, volume/sequence/section identities, label changes, compatibility, continuation dependencies and warnings before writing.
6. Generate a separate derivative image; reopen and validate it independently against the assembly plan, optionally test restoration in a disposable emulator or physical test environment.

A file operation must preserve all of its original payload records, boundaries and relevant labels, not concatenate payloads into a flat file. An intact file copied without alteration should retain its payload hashes and record boundaries. A deliberate sequence change, volume re-identification or other supported label change must be previewed, recorded, and consistently update correlated fields only after their semantics are validated. For unknown or invalid structures, allow raw inspection/extraction of evidence where meaningful; block creation of falsely valid labeled files. Preserve multi-volume dependencies or explicitly report them; do not silently turn a continuation into a complete file.

Writer design: prefer a format-specific event writer with explicit record, mark, gap, EOM and error metadata; verify output before publishing it. Never silently discard unrepresentable metadata (e.g., AWS error flags/gaps); block lossless claims and require explicit acceptance of a documented lossy export. Existing destination files must not be overwritten by default. Use a temporary output, independent validation, atomic publication, and source identity checks (including aliases/hard links/symlinks) so a source can never be overwritten. No modifications to archived captures.

## File comparison and donor discovery

Find matches across all open images, initially by label name with volume/sequence/section context. Report duplicated or ambiguous candidates, record length and count differences, payload hashes, structural status, and errors. Support matching and comparing named files at differing physical positions, same-source repeat captures and cross-version candidates. Never equate same name with equivalent contents or automatically select a donor solely because it lacks error flags. Where useful, show record-level differences and anchor evidence; keep uncertain regions and provenance visible.

## Saved assembly projects and provenance

Proposed extension: `.tapeproj` (versioned, portable schema). A project is a recipe rather than a duplicate of the source tapes: relative or remappable paths, source container hashes, exact file/section identity and offsets, ordered entries, original label bytes or their hashes as appropriate, explicit edits, validation warnings, and user notes. Reopen without regenerating until requested. Missing or changed sources require resolution and hash verification before export. No implicit substitution.

Each export should have a machine-readable manifest recording source hashes, selected streams and ranges, operations, before/after label bytes or hashes, per-file/record-level verification results, error/uncertainty flags, output container and hashes, format losses (if explicitly accepted), and tool/project schema version. Distinguish unchanged archival copies, uncertainty-preserving derivatives and synthetic cross-source experiments. Keep business/personal contents, original images, extracted proprietary manual pages, and private project manifests out of the public repository.

## First real-world acceptance case: SAV88 Office recovery experiment

Use a copy of the 1988 SAVSYS as the base. Preserve all non-Office file streams from the base. Inventory the V1R1M2 donor media; identify which relevant Office streams exist and have intact label/data/trailer structure and good capture evidence. Replace only explicitly selected Office streams with their donor counterparts. QOFC and QDOC are illustrative names to investigate, not a verified list of all required Office files or confirmed usable V1R1M2 donors.

- Maintain IBM file order/sequence and volume/continuation relationships where applicable; preview every necessary metadata change.
- Verify all unchanged base streams and copied donor streams byte-for-byte at record-payload level, with boundaries and status accounted for. Report any incompatibility or uncertainty.
- Label output as an experimental hybrid, not an authentic original backup or a validated recovery.
- Perform restore and Office functional tests on a disposable system; structural validation is not proof of OS/400 release or licensed-program compatibility.
- Success means the builder can express, reproduce and independently verify the experiment without bespoke image-splicing scripts; actual restoration success remains a separate result.

## Implementation stages and acceptance

| Stage | Deliverable |
|---|---|
| 1 | Shared IBM label parser, named catalog and integrity diagnostics; preserve raw navigation and existing CLI. |
| 2 | GUI/TUI IBM File View with label summaries, search and record drill-down; CLI catalog and verification. |
| 3 | Non-destructive file extraction and multi-source assembly, preview, validated output and export manifest. |
| 4 | File comparison and donor discovery, including same-name ambiguity and cross-volume candidates. |
| 5 | Versioned saved projects, source remapping, provenance and reproducible regeneration. |
| 6 | Separately validated deeper AS/400 save-stream/object interpretation. |

Keep tape code independent of GTK for testability, and use a single catalog/assembly engine across UI, CLI and TUI. Define CLI operations and JSON schemas alongside backend APIs; preserve existing raw commands. Consider pending E11/CPTP work independently, without silently changing format support or merging unrelated branches.

Tests must cover synthetic labeled/unlabeled volumes, duplicate names/sequences, malformed/short labels, bad counts, incomplete/continued files, empty sections, odd-length SIMH padding, AWS multi-chunk records, error/gap/EOM semantics and unsupported metadata, safe file paths, project reloading and stale source hashes, reproducible export, failed verification and output cleanup. Verify unchanged raw browsing/conversion behavior. For real media, use private approved sources; no archival data fixtures in public GitHub. Record end-to-end test results separately from unit tests.

## Research references

Existing private tape-recovery tools (access required) provide useful evidence and algorithms, but some are capture-specific and must be generalized rather than reused as universal parsers:

- `tools/audit_sav89_v2.py`: IBM 80-byte label recognition, name and trailer count checks, conservative split-read analysis.
- `tools/compare_sav88_sav89_v2.py`: named-stream comparisons, cross-year alignment, duplicate-name limitation.
- `tools/review_sav94.py`: header/trailer checks and incomplete stream evidence.
- Existing derivative builders and independent verifiers: explicit record maps, error-flag preservation, and source provenance.
- IBM SC41-0036-02, *Application System/400 Basic Backup and Recovery Guide*: volume identifiers, file labels, sequence numbers and DSPTAP; use as historical operational reference, not proof of every binary field.

**Next action:** implement stage 1 on a dedicated tape feature branch and validate against synthetic cases and private historical captures. Keep the existing DASD development and test branches untouched. No implementation or restore test was performed for this design document.
