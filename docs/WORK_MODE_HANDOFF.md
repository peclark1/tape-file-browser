# AS/400 CISC Guided 5250 Explorer — Work-mode handoff

**Purpose:** provide a durable, version-controlled technical handoff across normal chat, ChatGPT Work, future assistants, and Joe's testing. Read this file at the **start and end** of each substantial work session. Treat GitHub and verified source bytes as authoritative; this file is a navigation aid that must be refreshed when facts change.

**Status checked:** October 10, 2026 (US Central), against GitHub PR details. Verify live status before acting.

## Desktop explorer and B10 storage milestone

The [desktop milestone](MEDIA_DESKTOP_MILESTONE.md) tracks the V1R1
acceptance fixture and research. Use the existing
`feature/media-explorer-workspace` and `feature/media-architecture` branches.
The persistent navigation tree and retained tabs were exercised on real
source members. Native V1R1 SST confirmed the three-unit configuration
and its ASP. A clean IPL eliminated 591 candidate conflicts. The completed
B10 bus trace found 478 original candidates read before any traced write,
including 14 for a single watched virtual address. The trace cannot
establish page ownership. The chassis supplies configured VM membership,
standalone archives use assisted identification, and the browser still
withholds overlapping extents. Further ASP, SMVT and ASDE work is deferred
in the milestone's research backlog.

The current priority is reusable OS/400 object interpretation. Open a
QLIDOBJD outfile member and select **Use Object Descriptions** to apply its
values in the current workspace. V1R1 native DSPOBJD and DSPFFD matched
object size and both dates for the synthetic data area in
`research/media-lab/v1r1-shared-values.pack`. V2R3 independently exercised
common metadata with two saved layout candidates and opened the data-area
value. The V3R1 desktop test opens the memberless QADSPOBJ model file and
lists its supported fields. Native V3R1 validation requires an independently
known credential for the disposable lab. Next, find a
historical object-description receiver or expand the saved model-file
comparisons for a release with a verifiable guest session.

## AS/400 Media Explorer architecture — December 3, 2026

The [architectural reassessment](MEDIA_ARCHITECTURE.md) records the current
work and supersedes the per-type sequence for the Media Explorer. The storage
prototype adds bounded raw/QCOW2 disk discovery, saved DCT comparison, a
shared semantic model, and fingerprint-bound native display catalogs. V2R3
DSPOBJD outfiles recovered offline with the existing schema machinery. A
controlled CISC watch run corroborated character data-area reads and narrowed
the first job-description reads. The remaining gates include unit-local
identity, controlled non-system ASPs, saved configuration generation,
release-specific API/MI receivers, and the original three-image selection.

The VM Manager prototype has a single content workspace, nested members,
and a separate evidence view. The earlier launcher branch and documented
workflows remain review baselines. Development branches are
`feature/media-architecture` in this repository, `feature/media-explorer-workspace`
in the launcher, and `feature/as400-media-probe` in the Solstice fork.

## VM Manager Disk Explorer — December 2, 2026

The integration worktree starts at audited PR #49 head `a9ac9b2`. It retains
the Guided 5250 workflows and adds a GUI-independent disk set, read-only
Solstice container support, cross-unit extent provenance, guarded content
views, and nondestructive export. The launcher integration and native
QCOW2 adapter live on separate feature branches. See the
[API and branch audit](MEDIA_EXPLORER.md) and
[reproducible research ledger](MEDIA_RESEARCH_LAB.md).

The GUI and headless APIs were exercised on real V2R3 raw and QCOW2 disk
sets. Local regressions covered missing units, overlaps, conversion,
cancellation and export. Independently controlled V2R3 guest experiments
corroborated library create/delete, fixed and source file creation,
member add/rename, QDOC folder identity, and fixed-record insertion,
replacement, and clearing. The controlled fixed record was also verified
in the Qt browser and JSON export. Original archive fingerprints matched
before and after the checks. The SEU input-field probe, controlled
allocation and keyed-field experiments, and unverified release-specific
layouts remain in the research ledger.

## Ranked queue follow-on physical evidence — October 11, 2026

On the original extracted read-only Mark V2R3 and Pete B10 images, a bounded first-primary scan of MI 0E/0C `*JOBSCD` found one Mark candidate `QDFTJOBSCD` at LBA 1,751,104 and none on Pete. Its actual first primary starts +0x100 with `64 00 01 D0 00 14`, unlike supported archival-index header variants; three physically nearby virtual pages (0, 1, 2) were observed, and reassembled bytes at the known other-index +0x420/+0x42A candidate root/page-size positions are zero. **Do not** reuse the existing machine-index parser merely from type similarity; the absence of a root at this location is not proof the scheduling structure is empty. Keep JOBSCD queued pending a supported layout and exact saved-key boundaries. One Mark 02/02 `*SQLPKG` physical primary `QSQLPKG2` was observed at LBA 1,810,462, none Pete; no SQLPKG field meanings are inferred. These are physical observations, *not* production recovered-object acceptance. Next inspect a corroborated period-specific SQLPKG structure or continue another ranked family with a validated user workflow.

## Cross-release saved COSD workflow — October 11, 2026

On successor branch `feature/eptab-exact-position-navigation`, independently developed CISC 14/01 COSD byte-profile code and synthetic tests from `feature/cosd-cross-release-profiles` were integrated into current `Guided5250`, production browser construction and the type ledger. `DSPCOSD COSD(*ALL/#*) SLOT(8)` opens eight guarded 48-byte saved slots, exact original bytes and offsets, and side-by-side slot/whole-profile comparisons across historical recovered origins. Mark/Pete 00000001/000000DF first-primary variant evidence and shared-name exact-equality are physical-primary research, *not* runtime COSD class-of-service semantics or complete normal recovered-image validation. The tracker advances **56 partial / 212 queued / zero universally complete**. Synthetic regressions were ported from the research branch; confirm CI on final exact head, and run immutable original recovered-app acceptance before claiming full validation. Prior COSD research branch, PR #48 and stable main remain untouched. See `docs/COSD_WORKFLOW.md`. After this checkpoint move through ranked JOBSCD, SQLPKG, DBRCVR, and related types; do not confuse one partial workflow with program completion.

## Exact EPTAB saved-position navigation — October 11, 2026

Continuation branch `feature/eptab-exact-position-navigation` starts after PR #48, leaving both PR #48 and stable `main` unchanged. `DSPEPTAB EPTAB(*ALL/QDMEPTB) POS(250)` now opens the original, zero-based saved u16 word at the exact byte offset, without paging through all 512 slots. Supported positions are 0..511; `POS` and `WORD` filtering are mutually exclusive. Multiple candidate origins retain the requested position while selecting an origin; origin checks and Back still use the existing bounded read-only service. Synthetic regression exercises values, end position, malformed arguments and command routing. No new binary semantics or additional type coverage are claimed: tracker remains **55 partial / 213 queued**. GitHub CI must be verified at the exact head and normal recovered-original validation remains pending. Next high-value research is queued `*JOBSCD` 0E/0C and `*COSD` 14/01 after reviewing original-image evidence; do not create a guessed decoder merely to count a type.

## Integrate independent BNDDIR/SRVPGM and cross-release EPTAB workflows — October 10, 2026

Branch `feature/binding-eptab-integration` starts from green EDTIDX/SRMIDX PR #47. Previously separately-tested PR #40 `feature/binding-directory-members` and PR #42 `feature/eptab-saved-word-browser` have been ported *without altering their original review branches* into the latest stack: original `as400_binding_directories.py`, `as400_eptab.py`, their existing synthetic regressions, real-image SHA-guarded validators and evidence docs, plus fresh Guided 5250 command integration and read-only services. `DSPBNDDIR` navigates 48-byte saved records; `DSPSRVPGM` reverses exact name/type candidate records; `DSPEPTAB` browses all 512 u16 positions with exact virtual-offset reconstruction, WORD filtering and Back. No `*LIBL` linker semantics, exports or EPTAB character conversions inferred. Tracker **55 partial / 213 queued / zero universally decoded**; CI exact latest head must be checked. Real-image recovered-object full acceptance remains gated until validator runs on both immutable originals. Prior PRs #40/#42 remain open and unchanged; do not auto-merge. Continue ranked types after integration, without waiting for prompts.

## Saved CISC EDTIDX and SRMIDX machine-index keys — October 10, 2026

Successor branch `feature/edtidx-srmidx-key-navigation` starts from reviewed DTAQ PR #46, leaving stable main unchanged. Mark V2R3 independent physical first-primary survey found 4 MI 0E/D0 EDTIDX (uniform +0x100 200000160012 header) and 10 MI 0E/C8 SRMIDX (observed 200000160006 / 20000016000C / 60000032001B variants), with +0x420 candidate saved roots, +0x42A 2048 pages on the physically adjacent areas for 4 EDTIDX and nine SRMIDX; one physically adjacent SRMIDX root is zero. Pete B10 has no matching physical signatures. Existing read-only release-2 virtual-extent-aware machine-index traversal now accepts only those exact header variants, root/page guards and strict tree pages. New `DSPEDTIDX` / `DSPSRMIDX` commands page/filter/inspect saved **opaque** keys with Back. No editing actions, service-state or resource record semantics inferred. Full recovered-object original-image acceptance pending; physical neighbors aren't proof. CI and synthetic regressions must be checked at exact latest head. Ledger **52 partial / 216 queued / 0 universal completeness** pending CI. See `docs/EDTIDX_SRMIDX_WORKFLOW.md`. Continue prioritized type work, never treat PR creation as completion.

## Saved DTAQ bounded first-page raw pairs — October 10, 2026

Development branch `feature/dtaq-first-page-evidence` succeeds tested product PR #45 without modifying main or other review branches. Three Mark V2R3 0A/01 QNMACDQ EPA first-page candidates at LBA 1759088/1871066/1872555 share +0x140 saved control and exactly nine 16-byte address-shaped pairs at primary +0x170..+0x1FF, with +0x100 first-byte variants 0x40/0x50, and matching relative low-three-byte progressions. Physical neighboring next pages differ; do not concatenate them. `DSPDTAQ DTAQ(*ALL/QNMACDQ) SLOT(9)` adds guarded read-only selection, exact raw bytes, candidate historical-origin comparisons and Back. These are NOT certified queue pointers, contents, live message order, count or capacity. Full virtual recovered-object acceptance remains pending. New tests and CI must be checked at exact head. Tracker **50 partial / 218 queued / zero universal complete** pending green CI. See `docs/DTAQ_FIRST_PAGE_WORKFLOW.md`. Continue deeper verified object types and address reconstruction; don't treat preliminary queue pointers as full decoder.

## Product load/definition same-name and saved-token navigation — October 10, 2026

Branch `feature/product-descriptor-links` starts from tested CNVTBL PR #44, preserving prior test branches and stable main. `DSPPRDLOD` validates strict Mark V2R3 19/1D +0x100 raw 0x14A, 24 printable EBCDIC token bytes and independent +0x164 EPA self-name echoes (40/40 physical-primary probes). It browses exact-byte equal tokens across recovered origins and candidate same-name 19/1B PRDDFN identities. `DSPPRDDFN` uses supported Pete B10 +0x100 raw 0x1F0, shows two literal EBCDIC text regions +0x104..+0x137 and +0x138..+0x143, and reverse same-name PRDLOD candidates. Mark PRDDFN alternate lengths 703/26353/32053 preserve raw value and cross-type identity links but withhold text semantics. Read-only physical surveys: Mark 40 PRDLOD/3 PRDDFN with 2 exact same-name cross-type matches, Pete 0 PRDLOD/4 PRDDFN. **Name equality is not binary product dependency; text tokens are not certified release/license/status fields.** Full virtual recovered-original app acceptance remains outstanding. New synthetic tests plus full-suite CI to verify exact head. Tracker **49 partial / 219 queued / zero universal completions** pending tests. See `docs/PRODUCT_DESCRIPTOR_WORKFLOW.md`. Next: inspect high-value non-product queued families (DTAQ evidence gate, COSD cross-release, older CLD) and deepen existing file/command/journal relationships. Do not stop with just a PR.

## Saved CISC CNVTBL 256-pair positions and peer comparison — October 10, 2026

Successor `feature/cnvtbl-saved-map-explorer` starts from unmerged WSCST PR #43, preserving the already-tested main and earlier review branches. `DSPCNVTBL CNVTBL(*ALL/TBT*) POS(128)` implements a 256-position two-byte saved-byte table browser for 19/FB `*CNVTBL`: 32-position pages, exact slot/primary byte offsets, direct one-based position lookup, and comparisons with other recovered CNVTBL origins by pair inequality and 512-byte array equality, all with selectable peer origin and Back. All ambiguous pair numeric meaning, direction and CCSID are explicitly unknown. A read-only physical-primary survey found 41 Mark V2R3 candidates (21 raw +0x100 selector 0001, 20 selector 0002), all presenting a contiguous 256-pair first+second-page region beginning +0x102; Pete B10 yielded no 19/FB physical candidate. This is independent **physical evidence only**; the production reader requires gap-free virtual extent recovery, and whole-image app-mode original-image acceptance remains outstanding. Synthetic tests, full CI status and PR number must be checked on the exact final head. Ledger **47 partial / 221 queued / zero universally complete** pending CI. See `docs/CNVTBL_WORKFLOW.md`. Next: validate actual recovered CNVTBL bytes on Mark and continue another high-ranked type (DTAQ evidence gate, PRDDFN or COSD cross-release); do not treat the CNVTBL review checkpoint as program completion.

## WSCST saved TRANSFORM exact-name candidates — October 10, 2026

Successor branch `feature/wscst-transform-candidates` starts from the stable, unmerged GSS PR #41 head `f35bf5ae`; main stays at the user-approved 44-type tested release. `DSPWSCST WSCST(*ALL/QWPPAN2180)` now validates an independently corroborated 19/38 compiled TRANSFORM wrapper: +0x100 0x34, class 0002, EBCDIC TRANSFORM and TRANSFRM, +0x104 declared payload size and two +0x34-adjusted echoes. Only exact 30-byte EBCDIC padded saved names at +0x824 and +0x1024 are exposed and matched to individual recovered WSCST primaries with selectable original source/target and reverse links, preserving missing/duplicate/unassigned origins and unreadable candidate counts. Direct read-only first-page/physical-contiguous scans found 66 Mark V2R3 WSCST signature candidates all sharing the same nested headers, no Pete candidates; 55/24 candidate slots inside length bounds, 18/13 accepted padded names, and 4/9 same-name WSCST physical identity matches, respectively. **These are candidate name correlations, not actual printer transformation semantics or proven inheritance.** See `docs/WSCST_WORKFLOW.md` and SHA-safe optional recovered-original `tools/validate_wscst_workflows.py`. Synthetic tests for selection/Back/malformed data and combined **18-family** acceptance have passed on this branch; verify final exact-head CI. Tracker **46 partial / 222 queued / 0 complete**. Keep new work separate from tested main pending user acceptance; continue ranked types and decode depth rather than stop at a PR.

## GSS saved symbol offset table -> bounded raw byte records — October 10, 2026

User explicitly authorized merging the review stack for hands-on testing. GitHub PRs #16–#39 were merged sequentially into `main` (last merge commit `20c841ff`), and the corresponding `main` GitHub Actions synthetic suite passed. Prior unrelated draft/tape PRs #1, #2, #8, #10 and #15 were **not** merged. Main now records **44 partial / 224 queued / zero universal completions**.

Successor development branch `feature/gss-saved-symbol-records` starts from that stable main commit without installing or editing original images. `DSPGSS GSS(*ALL/ADMUVGEP) SLOT(11)` implements read-only 19/0C GSS 004A/4009 variant saved-symbol table inspection: a strict header with two corroborated length fields; 176 two-byte offset slots relative to primary +0x124; bounded C1-tagged byte records with FF00 boundaries between adjacent distinct pointers; last-record tail flagged as unverified; 50-row navigation, duplicate aliases, empty slots, exact offsets/hex, Back. Independent read-only original-image physical signature probes found 10 supported Mark V2R3 GSS candidates and five Pete B10, **all with 94 nonzero saved slot pointers**. Several shared names have byte-identical pointer tables and 93 FF00-delimited record transitions; Mark physical-contiguous failures are not normal virtual-extent failures. The other GSS variants are **withheld**, not guessed. The grammar for actual graphical strokes/glyphs and code-point mapping is not decoded. The SHA-protected opt-in `tools/validate_gss_workflows.py` and 17-family `tools/validate_recent_workflows.py` need full production recovered-object execution on each original before claiming whole-image acceptance. This branch advances the ledger to **45 partial / 223 queued** when CI is green; see `docs/GSS_WORKFLOW.md`. This new branch is **not** part of the already-tested merge release and must remain separate until its own review/acceptance.

Continue materially through ranked types and alternate verified layouts, avoiding collision with any other in-progress feature branch. No automatic future merging implied.

## MSGF ↔ ALRTBL saved ID navigation depth — October 10, 2026

Successor branch `feature/message-alert-reverse-nav` starts from unchanged PR #36 head `d350c03`. It adds a cached reverse lookup for all strict 0E/09 C-tag seven-character saved IDs, linking selected `DSPMSGD` message records back to matching saved alert keys by *exact* table name and ID. Reverse discovery remains available even when older-release MSGF 0280 record text storage is absent; unsupported alert roots are explicitly counted as withheld. Multiple same-name alert origins remain distinct; 50 displayed key actions at once with command follow-up. The forward `DSPALRTBL` → independently verified `DSPMSGD` path is preserved. `tools/validate_alert_tables.py` now includes reverse and Back walkthrough; `tests/test_message_alert_reverse_workflows.py` includes missing-text, duplicate source, invalid-root and selection regressions. **342 synthetic tests passed** at `e8684f56`; no complete real-image app audit yet. This deepens two previously partial type families without changing the counts **42 partial / 226 queued / 0 delivered**. Next: type-specific program product-definition records (`*PRDDFN`), high-value journal/data queues if verified, and full-image acceptance. Do not merge stacked PRs or main without user authorization.

## Independent JRNRCV -> JRN saved parent address — October 10, 2026

Successor branch `feature/receiver-journal-backpointers` starts from PR #38 head `28339c5`, preserving earlier PR/CI testing branch and main. The `DSPJRNRCV` screen now decodes a **separate full eight-byte saved journal owner pointer at receiver primary +0x108** when the independently corroborated release-common control bytes are present (+0x100 first byte 02/03, +0x106..+0x107 0001). Exact extender/address matching links journal primaries even when neither of the journal-side +0x110/+0x240 saved receiver slots mentions them. `DSPJRN` shows distinct receiver-owned pointer confirmations without duplicating existing linked receiver rows. Null/unsupported/missing pointers and duplicate origins are kept distinct. Read-only physical-primary scan found 13/15 Mark and 4/11 Pete receiver candidates have full owner-key matches, the remaining 2/7 have zero pointer bytes; this is not full-image app recovery evidence or active receiver association. New synthetic regressions cover the two release variations, null, wrong extender, independent direct-only links, unreadable layout, and cache behavior. CI **352 tests passing** at `27bc17ac` (verify head), plus SHA-protected whole-image journal validator now checks direct receiver parent evidence. Tracker remains **44 partial / 224 queued / zero universal completions**. Next: DTAQ physical evidence remains insufficient for safe record decoding (three Mark 0A/01 primaries with different control variants, none Pete); pivot to another corroborated family and deeper verified links. No merges requested.

## Verified full-address journal -> receiver navigation — October 10, 2026

Branch `feature/journal-receiver-pointers` starts at PR #37 head `70bdfbb`, preserving PR #37, older testing branches and main. Two new type-specific Guided commands `DSPJRN` (09/01) and `DSPJRNRCV` (07/01) expose corroborated full eight-byte saved internal receiver addresses at journal +0x110 and +0x240 and cross-link exact YYSGHDR receiver segment-owner extender/address bytes (not name similarity) with reverse journal source links, duplicate/missing/null origins and Back. A direct read-only original-image physical signature scan found Mark 10 JRN and 15 JRNRCV candidates, 8/10 journals with exact receiver matches at both slots, while Pete B10 has 4 JRN and 11 JRNRCV candidates, 4/4 with full-address matches at both slots. Mark/Pete share +0x100 `0006001A`, +0x106 `000A`, but differ at +0x104; this undecoded difference is allowed. Other pointer-like occurrences +0x280, +0x2C0, +0x380 etc are **not** decoded as linked chain order. No journal entry bodies, current status or chronology inferred. Original images were probed read-only, no recovered bytes committed; full-image app recovered-virtual validation not yet run. Added `tests/test_journal_receiver_workflows.py`, SHA-guarded `tools/validate_journal_receivers.py`, and enlarged one-pass acceptance to **16 recent types**. The synthetic suite passed **348 tests** at `e426c7c7` (check final branch CI); ledger **44 partial / 224 queued / zero complete**. See `docs/JOURNAL_RECEIVER_WORKFLOW.md`. Next: inspect *DTAQ (rank 41), *AUTL/*EDTIDX and higher-value stored structures, continue type iteration without stopping at the review PR.

## Bidirectional alert-table / message-definition saved-ID navigation — October 10, 2026

Successor branch `feature/message-alert-reverse-nav` starts from PR #36 head `d350c03c`, preserving PR #36 and older test branches and main. The existing `DSPMSGD` record view now lists supported C-tag saved *ALRTBL index keys with an exact same-name, same-seven-character MSGF ID, using a cached read-only `AlertTableExplorer` reverse lookup. This is **candidate byte/ID equality**, not a valid historic alert ownership pointer, action or delivery. When message text storage is unreadable (Pete), the selected saved message ID still permits this reverse evidence view. Missing alert-table roots are tracked as withheld, all duplicated origins retained, up to 50 links displayed with filtered `DSPALRTBL` follow-up. The SHA-protected `tools/validate_alert_tables.py` now exercises reverse selected MSGF -> ALRTBL -> Back, once executed on each extracted original. **342 synthetic tests pass** at head `e8684f56`; the subsequent validator change `a3d5c6b` also passed CI. Ledger remains **42 partial / 226 queued**, no universal completions; this is depth work, not a new type. Future: journal-to-receiver internal address relationships; raw probes have found exact eight-byte candidate pointers in both images. Confirm results in normal recovered virtual extents. No merges authorized.

## Alert-table saved key -> exact MSGF ID navigation — October 10, 2026

Successor branch `feature/alert-table-msgf-links` starts from PR #35 head `c9c60ca`, keeping earlier PR test branches and main fixed. `DSPALRTBL ALRTBL(*ALL/QPQMSGF) MSGID(PQT*)` now reconstructs supported 12-byte release-2 0E/09 ALRTBL index keys (+0x100 `6000000C0008`, root +0x420, Mark page 2048 / Pete page 1024), pages 50 keys, filters raw KEYHEX or candidate seven-character MSGID, and opens strict C-prefix message-ID candidates. Same-name recovered *MSGF primaries are displayed as name candidates; a **message_action** link is shown only when an independent supported MSGF index contains that exact seven-character ID. Existing MessageExplorer separately validates record storage/text and never executes a message/alert. The 4 trailing key bytes and C/D-tag semantics are unknown. Direct read-only physical primary probe: Mark QCPFMSG 2,708 keys, Mark/Pete QPQMSGF 41 keys each and all 41 byte-identical cross-release (26 C-tag IDs / 15 D-tag opaque); Mark QPQMSGF MSGF independently returned 295 IDs including all 26 alert C-tag candidates. Pete QCPFMSG alert and QPQMSGF MSGF direct physical adjacency did not reconstruct, not proof of absence. Synthetic suite **334 tests passed** at `8b69ebb` (check exact-head CI); SHA-protected opt-in original-image validator `tools/validate_alert_tables.py` and consolidated **14-family** acceptance runner added but whole application-model Mark/Pete validation still needs execution. Ledger **42 partial / 226 queued / zero universal completions**. Continue into new independently verifiable families and improve existing message/alert reverse navigation, not treat this PR as program completion.

## Bidirectional printer/spool token evidence — October 10, 2026

Branch `feature/spool-bidirectional-token-nav` starts from PR #34 at `f41f176`, preserving the older review branch and main. The existing `DSPSPLCB` viewer now includes reverse same-token links to saved PRTQ machine-index keys decoded by the same shared, cached `PrinterQueueExplorer`. Each is a selectable archived queue-key origin; previously added PRTQ -> SPLCB forward links continue to preserve duplicate or absent matches. PRTQ roots unavailable under the supported structure are reported as **withheld**, never as negative proof of a historical spool entry. Reverse links are bounded to 50 view rows with a documented filtered DSPPRTQ follow-up. `tools/validate_printer_queues.py` checks navigation both ways and SHA integrity once run against originals. Dedicated new synthetic regressions passed; full suite **328 tests passed** at `09ecfdd`, exact final commit CI to be checked. This is depth work, **not** a newly audited type: ledger remains **41 partial / 227 queued / 0 complete**. User acceptance and full recovered-object validation remain outstanding; next investigate high-value JRN/DTAQ relationships, or strengthen database/command decoding where evidence is sufficient.

## PRTQ → SPLCB saved token-candidate navigation — October 10, 2026

Branch `feature/prtq-spool-token-links` starts at PR #33 head `96834cc` with all earlier PR test branches and main unchanged. `DSPPRTQ PRTQ(*ALL/QSPSIDQ) TOKEN(SP0002)` reconstructs strict release-2 0E/C7 printer-queue terminal keys from saved absolute root +0x420 and page size +0x42A, pages by 50, filters exact KEYHEX or supported ten-byte `SPdddd`+EBCDIC-space prefix, opens opaque hex/CP037 keys, and follows exact-token *SPLCB origins through +0x1C5 field (all ambiguous matches retained). Independent raw physical-primary probes: Mark 15 PRTQ candidates, 7 have an in-primary root and plausible 2048-byte page-size; Pete 3 candidates, all three have in-primary root and 1024-byte page-size. One Pete QSPSIDQ primary yielded two 26-byte keys under physical-contiguous release-2 traversal; token `SP0002` also occurred in two physical SPLCB candidates, one second token had no same-token SPLCB observation. This is **byte equality only, not certified spool ownership/job/pointer**. No original image modified or committed. `tools/validate_printer_queues.py` and extended 13-family acceptance runner require normal recovered-object execution on originals; do not claim full-image acceptance from physical probes. Dedicated synthetic and aggregate harness tests **320 passed** at `61d4837` (verify exact-head CI); ledger **41 partial / 227 queued / 0 delivered**. See `docs/PRINTER_QUEUE_WORKFLOW.md`. Resume other ranked families (JRN/DTAQ) only if a substantive binary workflow is possible; else deepen validated existing areas and run human acceptance.

## One-pass original-image acceptance checkpoint — October 10, 2026

Successor branch `feature/recovered-workflow-acceptance` starts from unchanged PR #32 / `feature/edit-description-masks` at `22f5868`. It adds `tools/validate_recent_workflows.py` for the twelve newly advanced job/profile/print/index/menu/edit families since 29 partials, with one physical scan and recovered-object inventory build per original image, exact selected-object Guided command/detail/Back tests, explicit withheld/absent categories, aggregate-only JSON and before/after SHA256. `tests/test_recent_workflow_acceptance.py` checks six representative workflows on synthetic data plus privacy/absence tests; **314 tests passed** on run `38098193702`. Real original-image normal recovery acceptance must still run on Mark and Pete; physical-primary direct probes by the assistant are not equivalent. `docs/RECOVERED_WORKFLOW_ACCEPTANCE.md` supplies detached-worktree tests and human TUI examples. No new type was promoted by general testing: ledger remains **40 partial / 228 queued** with 0 universally delivered. Separate testing branches and main preserved. Next: investigate high-value saved printer queue / spool cross-links, continue full MI inventory and deeper verified decoding.

## Forty partial CISC MI workflows milestone — October 10, 2026

Successor branch `feature/edit-description-masks` starts from PR #31 head `dcbdf23`, preserving PR #31 and prior review branches and main. `DSPEDTD EDTD(*ALL/QEDIT*)` browses recovered 19/08 edit descriptions, validates supported leading EBCDIC digit, the empirically stored 30-byte punctuation/zero pattern +0x124, optional 0..8-byte printable sign token length/bytes +0x188/+0x189, and Y/N-shaped observed byte +0x1C9. A peer comparison list preserves every recovered origin, with Back. Direct first-sector physical probes corroborate all 5 Mark V2R3 and 2 Pete B10 QEDIT5..9 candidates, including cross-release equality of QEDIT6/QEDIT8 masks, sign token and flag. No numeric output semantics, live formatting or CCSID interpretation. Synthetic suite **306 tests pass** at `3ee6533`, with later docs/SHA-original-image validator; validate exact head CI before acceptance. Full ledger **40 partial / 228 queued**, no universal completions. No prior branch merged. Next phase: focus human TUI acceptance on representative file, message, print, job, security-safe profile, panel and edit workflows; improve depth and work further ranked types beyond this milestone without claiming 268 done. See `docs/EDIT_DESCRIPTION_WORKFLOW.md`.

## PNLGRP compiled tagged-symbol workflow — October 10, 2026

Successor branch `feature/pnlgrp-symbol-browser` starts from PR #30 head `f4e7206`; PR #30 and all older branches remain unchanged. `DSPPNLGRP PNLGRP(*ALL/*) NAME(CRT*) AT(0)` now navigates individual recovered 19/15 PNLGRP objects, bounded 32 KiB virtual scan windows, 50-entry pages, exact 13/length/CP037 name-shaped tagged literal bytes and tentative related *CMD name-prefix primaries with Back. Header +0x100 Mark `00000100` in 513 physical primary candidates; Pete `00000050` in 234. First64 physically adjacent pages contain 12,224 name-shaped tagged sequences in 121 Mark primary candidates and 32,579 in 219 Pete candidates; these **physical scans are not full recovered virtual-app results**. Earlier UIM MENU→PNLGRP direct name/address hypotheses remain negative; UIM option/behavior and symbol role are not decoded. Synthetic suite **302 tests pass** at `4d9e7f1d` on initial updated ledger; source-attached SHA-safe original-image aggregate validator and evidence doc need actual per-image execution before acceptance. Ledger **39 partial / 229 queued**, 0 universally delivered. Next: advance another high-impact family and improve TUI decode depth; do not stop at a review PR.

## Saved JMQ 16-byte slot browsing — October 10, 2026

Branch `feature/job-message-queue-entries` starts from PR #29 head `3a65d2b` without altering previous review branches or main. `DSPJMQ JMQ(*ALL/QJOBMSGQ)` now traverses a guarded 18/A0 +0x800 u16 saved-slot count and +0x810 16-byte slots, 50 rows per page with selectable opaque bytes and Back. Direct read-only Mark physical primary probe found all 415 QJOBMSGQ candidates have common +0x100 prefix; 410 had 14-byte-zero header tail and the declared count of nonzero 16-byte entries; 409 had a zero next slot. The 5 anomalies may be noncontiguous or unsupported. Pete B10 contained no qualifying 18/A0 physical primary candidates, so no B10 decoder coverage is implied. No live message count, job owner, pointer, status or chronological order is inferred. See `docs/JMQ_WORKFLOW.md` and SHA-safe opt-in `tools/validate_jmq_workflows.py`. Ledger **38 partial / 230 queued**, 0 universally decoded; CI synthetic test suite **295 tests** after additions (verify the current head's exact run). Continue to PNLGRP and additional high-value type evidence.

## SPLCB name-slot and token inspection — October 10, 2026

New successor branch `feature/spool-control-name-links` starts at the unchanged PR #28 head `728bb82`. `DSPSPLCB` opens recovered 19/C2 primaries, two exact ten-byte EBCDIC padded name slots and `SPdddd` candidate tokens, and follows uniquely scoped recovered object name/library matches. Duplicate and absent origins are visible. A physical read-only two-image census found 415 Mark and 19 Pete SPLCB primaries; 56/5 complete candidate name pairs matched raw EPA name identities, and 391/15 SP-shaped tokens. These remain **name/byte candidates** rather than verified spool pointers, saved job identities, devices or active queue entries. Add `docs/SPOOL_CONTROL_WORKFLOW.md` and SHA-original-image aggregate validator. Existing synthetic fixture tests pass; ledger now **37 partial/231 queued**, universal completions zero. CI on exact head must be checked. Continue with JMQ/PNLGRP or a deeper user-visible family when their structure is proven.

## QLDA candidate 1024-byte data windows — October 10, 2026

Successor branch `feature/job-local-data-explorer` starts from PR #27 head `df1d58a`, leaving PR #27 and preceding test branches untouched. `DSPLDA LDA(*ALL/QLDA)` navigates a guarded 1024-byte candidate local-data region, one-based byte positions, blank/nonblank summary, hex/CP037 preview, 128-byte Next/Previous, and Back. Decode requires +0x100 `D3F0055F`, +0x15D `040400`, entire gap-free +0x160..0x55F region, and +0x560 marker `01`. Read-only raw physical signature probe: 414/414 Mark and 20/20 Pete matched prefix + marker. Four to eight Mark physical contiguous probes show an anomalous/truncated post region; this is not a production recovered-extent claim. Unsupported variants are withheld. Synthetic suite **290 tests passed** at `49d83e7`, no merge. Ledger **36 partial / 232 queued / 0 universally delivered**. Opt-in SHA-protected original-image aggregate validator and caveats at `docs/LOCAL_DATA_WORKFLOW.md`. Resume with JMQ, SPLCB and panel-group evidence, not merely another PR.

## SCHIDX/MSRVI opaque-index workflow — October 10, 2026

Successor branch `feature/schidx-msrvi-index-browser` starts at PR #26 head `fbdba73`, preserving earlier PRs and main. `DSPSCHIDX` and `DSPMSRVI` navigate recovered 0E/07 and 0E/91 opaque release-2 tree keys with page-size/root checking, exact hexadecimal prefix filters, bounded 50-entry windows, byte-detail views, and Back. 1024/2048 root layouts were probed on Mark and Pete; no scheduler action, service-record pointer or active status is decoded. The +0x106 scalar meaning remains unknown, and count discrepancies are surfaced without suppressing keys. Tracker: **35 partial / 233 queued / 0 universally delivered**. Synthetic suite **286 tests passed** at GitHub Actions run `38096731040`, commit `51b729da`; the opt-in full-image SHA validator was added subsequently and requires an actual original-image run before claiming coverage. See `docs/ARCHIVAL_INDEX_WORKFLOWS.md`, `tools/validate_archival_indexes.py`. Continue with JMQ/LDA/PNLGRP and then high-priority decode depth, not just generic identifiers. Publish review PR before continuing. Do not merge without permission.

## SBSD/CLS name-evidence continuation — October 10, 2026

Successor branch `feature/sbsd-name-evidence-explorer` starts from PR #25 head `e8e3aa8`, preserving PR #25 and earlier branches for separate testing. `DSPSBSD` now exposes bounded literal ten-byte EBCDIC name occurrences to *JOBQ, *CLS and *PGM recovered primaries; self-echo offsets are withheld and counted. `DSPCLS` supplies reversed occurrence navigation into candidate subsystems. These are **name matches, not independently decoded pointers, class assignments, initial programs or live job queues**. Read cap 16 KiB, window 50, synthetic malformed/duplicate/Back coverage and a read-only SHA verifier are added. Direct raw-header study found 15 SBSD physical primary candidates on Mark, 4 on Pete, with multiple corroborated ten-byte candidates on Mark but unproven roles. Capability ledger **33 partial, 235 queued, zero universal completions**. Review CI results on this successor head; if further binary evidence is insufficient, pursue the next ranked JMQ/LDA/PNLGRP and queue families rather than declaring the program complete.

## Identity-only INTPRF continuation — October 10, 2026

Successor branch `feature/internal-profile-identity-explorer` starts from PR #24 at `4189371`, keeping PR #24, PR #23 and main fixed for testing. The new `DSPINTPRF INTPRF(*ALL/*)` navigates 0E/C4 archived internal-profile identity -> same-name 08/01 user-profile candidates using recovered EPA metadata only. It never reads credential or authorization payloads. Missing and duplicate name correlations are explicit and not interpreted as certified binary pointers. A direct physical-sector **name-only** census found 17 0E/C4 candidates (16 distinct matching names, one duplicated) on Mark and 4 candidates (one name match) on Pete; do not conflate raw primary candidates with complete recovery. Ledger: **31 partial, 237 queued**, zero universally completed. Synthetic tests, original-image validator, installation, and source-backed limitations are documented; check GitHub CI before accepting the checkpoint. Next: JMQ/LDA/PNLGRP/SBSD/CLS investigation, moving past unsolved semantics without inventing fields.

## OUTQ saved index checkpoint — October 10, 2026

Successor branch `feature/outq-saved-entry-explorer` starts at PR #23 head `8ddc9cb` without modifying that test branch. The new `WRKOUTQ OUTQ(*ALL/QPRINT) FORM(*STD) KEYHEX(C1)` path is read-only: it reconstructs 48-byte tree keys using the independently observed root/page-size control fields, pages/filter candidates, and permits exact opaque key-byte inspection. FA-prefixed control-like terminals are counted separately and never presented as historical live spool entries. Form tokens are supported *as byte candidates only*. `research/mi_capabilities.json` now records 30 partial / 238 queued and zero universal completions. Synthetic tests and GitHub CI results must be checked on the new branch before treating this as validated. Both original disk images were inspected separately read-only; full recovery/UI validation against them remains a follow-up. Further OUTQ semantics, INTPRF/JMQ/LDA and SBSD/CLS are queued.

## AFP continuation checkpoint — October 10, 2026

RCT commit `257ae2c3f4cd23af5ee6183bbb8376eaefceb48f` is published in PR #23
and passed Tests run `38089817781`. Continued with print resources. `DSPAFP`
adds structured-field/boundary browsing for FNTRSC, FORMDF and PAGDFN, with
FOCA-coded-font dependencies navigable to begin-kind-corroborated targets.
Mark: 1,547 resources, 9,912 fields, all 2,542 dependencies corroborated. Pete:
597 resources, 2,922 fields, 478 corroborated / 520 missing dependencies.
The newer architecture references and independently checked CISC wrapper
offsets are distinguished in EXTENDED_TYPE_WORKFLOWS.md. Rendering is not claimed.

Current ledger: **29 partial / 239 queued**; 34 binary/evidence-reviewed types.
Fourteen newly advanced workflow families in this successor branch.
270 synthetic tests pass; original hashes unchanged. The UIM/PNLGRP simple
name/address hypotheses failed and are documented. Work remains active.

## RCT continuation checkpoint — October 10, 2026

Prior follow-on commit `8247c44dfdd1a9c51c909fa0ddbf043c5706aa5d` is published
in PR #23 and passed Tests run `38089462003`. Work continued through RCT.
`DSPRCT` now provides byte-prefix key lookup -> exact-owner, length/repeated-key
validated record -> paged opaque bytes. 36,794 Mark records pass; all 8,451 Pete
index entries remain navigable with explicit unavailable-storage diagnostics.
Both original hashes remain unchanged; six model paths and 266 synthetic tests
pass, plus isolated installed-module imports.

Current ledger: **26 partial / 242 queued**, zero universal completions; 31 types
have some audited binary/evidence coverage. RCT is the eleventh newly advanced
family in this successor branch. Full record semantics remain unknown.
JMQ/LDA direct-address probes are documented; next investigation is the UIM
MENU -> PNLGRP relationship. Earlier checkpoint counts below are historical.

## Continued after publication — October 10, 2026

[PR #23](https://github.com/peclark1/tape-file-browser/pull/23) is open on
`feature/message-index-workflows`, targeting #22. Initial implementation
`fb581ac5b29aee861c9533650aa1f3a5fb4671a9` passed Tests run `38088615048`.
Local Git push lacks credentials, so publication uses the connected GitHub
Git-data API; content trees are compared before synchronizing the local branch.

Work continued immediately after publication. Added JOBD/JOBQ saved-reference
navigation (`DSPJOBD` / `WRKJOBQ`) and MSGQ -> corroborated MSGF-ID navigation
(`DSPMSG`). All 34 Mark JOBD and 10 Pete JOBD queue paths pass forward/reverse/Back
walkthroughs; five Pete descriptions retain unresolved references. Three queue
reference walkthroughs per image pass; 97 Mark and 93 Pete references have IDs
confirmed, three Pete references do not. No live jobs/message chronology are
claimed. Safe profile-name links never inspect credentials.

Ledger: **25 partial / 243 queued**. The full-inventory task remains active.
See extended workflow documentation and the refreshed aggregate validation JSON.
Program reference exploration was added after the queue pass: DSPPGM reaches
command definitions through qualified-name candidates. It does not decode MI
instructions or establish CPP pointers. Original walkthroughs pass on three
programs per image; 773/218 program primaries have candidates. This supersedes
the earlier checkpoint note keeping PGM queued after identity-only navigation.

Library diagnostics now scope entries by full context address and retain all
matching primary candidates. Missing/ambiguous/resolved filters and paging are
reachable through WRKTYP TYPE(*LIB), option 5 on a primary. Mark/Pete: 61/185
missing references, 21,531/206 resolved; three model walkthroughs each pass.

Follow-on validation: **263 tests pass**, isolated installed-module imports pass,
and both original hashes remain unchanged. The aggregate validator's program
checks were moved out of an unreachable loader branch into the inventory loop;
the refreshed report now includes all six program walkthroughs.

All currently added workflow modules are included in the installer/uninstaller.

## Sustained cross-family checkpoint — October 10, 2026

Branch `feature/message-index-workflows` starts from PR #22 head `03cb891`.
PR #21/#22 and main remain untouched. The user explicitly reaffirmed continuing
through the ranked queue without stopping for reprompts at commits/tests/PRs.
The continuation contract is now also in AGENTS.md.

Delivered Guided paths: MSGF ID -> validated record -> literal text/opaque bytes;
QDDSI keyed entries -> exact two-pointer member match -> candidate record window;
DEVD/CTLD/LIND address-occurrence navigation; P/F MENU qualified-name target
navigation; QDIDX entry -> OIRS identity-slot cross-check / missing primary
candidate, with reverse OIRS -> index navigation. Detailed evidence, bounds,
manual references, probes and remaining experiments are in
[EXTENDED_TYPE_WORKFLOWS.md](EXTENDED_TYPE_WORKFLOWS.md).

The ledger now records **21 partial / 247 queued**, zero universal completions.
Six newly audited partial families: MSGF, CTLD, LIND, MENU, QDIDX and OIRS.
PGM stays queued: following a menu to program identity is not a program decoder.

Original validation aggregates are in `research/extended_workflow_validation.json`:
Mark 39,107 message IDs / 86,043 corroborated records / 1,984 literal text records;
Pete 27,920 IDs with text storage unavailable. Mark 128,347 / Pete 20,022 index
terminals; partial keys remain partial. Three Mark and one Pete key-to-record
model walkthroughs passed. Configuration: 43 / 8 full-address occurrences.
Mark 17,611 directory identities match candidate repository slots; Pete 254
identities retain missing-repository diagnostics. Both SHA-256 hashes match the
previous checkpoint and remain unchanged after validation. Originals remain
0444. No private records or manuals are committed.

Synthetic tests, strict page bounds, installed-module smoke test, generated
reports and UI keyboard/rendering checks accompany the implementation. This
is model/curses-loop validation, not a human terminal acceptance test.

Next queue: deeper UIM MENU structures; MSGF compression and Pete's older
text-storage ownership; JOBD/queue relationships; MSGQ/PGM evidence gates.
Do not stop at publication of this checkpoint if execution capacity remains.

## Explicit records and folder navigation — October 10, 2026

Current work branch: `feature/explicit-record-explorer`, based on PR #21 head
`a6bdcbe4129efb5f2b27bd3e489bf4649522aa98`. [PR #22](https://github.com/peclark1/tape-file-browser/pull/22) is open, ready
for review, and targets PR #21. Implementation commit
`ac3ba31515a5bb6da4c8b3e49b29e97b94c513f5` passed
[Tests run 38057345370](https://github.com/peclark1/tape-file-browser/actions/runs/38057345370).
A documentation-only follow-up records publication; the PR head is authoritative.
PR #21's `feature/type-capability-workflows` remains unchanged for user testing.
Main and Joe's stable version are untouched; no merge is authorized.

**Delivered:** member **6** → explicit format/raw choice → 50-entry windows →
record → fields, status filters, paging and Back; DSPFD → format → Records →
member retains the exact selected schema. Member **9** now reaches storage from
the actual curses key loop (PR #21 model supported it, but its key loop did not).
`WRKFLR` → folder → anchor source or roots → parents/children/candidate objects
adds a useful FLR workflow. The installer now includes all three workflow
modules, fixing PR #21's omitted capability module; an isolated installation
smoke test passes. WOSEFDOC's observed field width is corrected from
12 to 20 bytes, corroborated by all 11 recovered Mark WOSFMT14 descriptors.

**Validation:** 242 synthetic tests pass, including actual key-loop 6/9,
malformed/short records, virtual gaps/overlaps, explicit duplicate format
selection, invalid numbers, and anchor ambiguity/cycles. Compilation, shell
syntax, generated-report consistency and whitespace checks pass. Read-only
original validation opened 3,779 Mark and 528 Pete member readers; first and
last windows had no storage warnings. Three original UI record walkthroughs
and whole-stream comparisons per image pass; explicit schema walkthroughs
pass (3 Mark, 1 Pete). Mark's folder graph has 1,885 records, 1,867 parent edges,
1,882 paths reaching roots and 3 missing-parent paths. Both image hashes remain
unchanged and originals remain 0444. Aggregate results only are committed.

**Unresolved:** Pete has 91 cursors with absent QDDS primaries and 325 without
recovered owner-matched 03B4 groups. Its four folders have no recovered anchor
source. Record ordinals do not independently rule out missing initial groups.
Format and anchor key occurrences are candidate associations, not ownership.
CP037 is a display lens; 80/C0 are status hints. No live commands are executed.

See [workflow instructions, evidence and blockers](RECORD_AND_FOLDER_WORKFLOWS.md)
and `research/record_workflow_validation.json`. Capability progress is now
15 partial / 253 queued, independently of decoder maturity. The all-268 mandate
continues; a PR is a review checkpoint.

**Precise next steps:** incorporate the user's PR #21/TUI findings; inspect
Pete's missing storage targets using full internal addresses and older-release
header evidence; discriminate FILE/FMT ownership pointers and FLR self-key vs
child-key arrays using cross-object negative controls. If either is blocked,
advance ranked QDDSI/INX key navigation or device configuration with a complete
Guided workflow. Retain ambiguous/missing evidence rather than guessing.

## Active mandate and cross-type results — October 10, 2026

The accepted program is sustained material improvement across **all 268 documented
MI types**, using the ranked inventory as a queue. Command exploration is one
workstream. Research → implementation → Guided workflow → testing must continue
across type families; a commit/PR is a checkpoint, not program completion.
Generic browsing does not promote 268 types to decoded. This section supersedes
older command-only next-step instructions below.

Branch `feature/type-capability-workflows` is based on #20 at
`2cd7d0bdf6999717f649166e892f940c54690acb`. [PR #21](https://github.com/peclark1/tape-file-browser/pull/21) is open and ready
for review, targeting #20. Implementation commit
`943476c5b7d7a79790768e93ef962a7f3c16ffa1` passed
[GitHub Actions Tests run 38055836048](https://github.com/peclark1/tape-file-browser/actions/runs/38055836048).
The documentation-only publication follow-up leaves the tested implementation
unchanged; the PR head is the authoritative final revision.
Live startup review confirmed #15–#20 all open,
#15–#18 drafts; none merged. Main remains `bcf80ded77bdda86b57b5870bb1cd61c2d68810f`.
Joe's stable checkout is untouched. No merge is authorized.

**Delivered in this pass:** nine types have new or newly integrated Guided paths:
FILE, FMT, MEM, QDDS, QDDSI, TBL, DTAARA, DOC and DOCBSS.

- `WRKTYP` lists all catalog types plus recovered unidentified codes; Enter
  navigates recovered primaries. `WRKOBJ OBJ(*ORPHAN/*) OBJTYPE(*TBL)` searches
  otherwise hard-to-reach namespaces, retaining duplicate origins. Exact catalog
  names take precedence over wildcard interpretation. Unknown raw codes stay raw.
- `DSPFD FILE(library/file)` → every format candidate → selectable field
  descriptors. 5 on a file opens schemas; 12 retains member navigation.
- 9 on a member → exact QDDS/QDDSI pointer targets → layout/key specifications
  → reverse member references → 5 for content. No same-name pointer substitution.
- `DSPTBL TBL(*ALL/QASCII) HEX(C1C2C3)` → 256-byte map, sample result, individual
  byte evidence and collision inspection. HEX is an offline extension.
- `DSPDTAARA DTAARA(*ALL/*)` → selector-04 values by position, exact hex and
  CP037 display. Other selectors are withheld; no inferred numeric conversion.
- `WRKOBJ OBJ(QDOC/*) OBJTYPE(*DOC)` → all name-convention DOCBSS candidates →
  validated byte streams/ranges, including owner-matched contiguous continuations.
  Name matching is not claimed to be an ownership pointer.

**Evidence:** TBL and character DTAARA are new empirical partial decoders. The
other workflows reuse existing validated components with bounded virtual-extent
reads. New readers stop at gaps instead of shifting later bytes into the gap.
FILE format associations remain literal name/address evidence, not decoded FCB
fields; schema completeness and DOC companion ownership are not claimed.
Profile credential payloads remain excluded.

**Validation:** 228 synthetic tests pass, including new malformed/truncated/type
bounds, duplicate identities, exact pointers, continuation validation, UI Back,
keyboard/rendering and orphan isolation. Python compilation, shell syntax,
three generated-report sync checks and whitespace checks pass. Whole-image
recovery/validation runs completed on both originals, followed by real-image
navigation walkthroughs using the already-recovered inventory caches. These
walkthroughs caught and fixed exact *TBL selection; both images then passed
catalog/table/byte, file/format/field and member/storage/reverse/Back paths.
This is not a manual Tilix acceptance test on Joe's workstation.

| Observed result | Mark | Pete |
|---|---:|---:|
| TBL maps opened | 629 | 88 |
| Character DTAARA opened | 35 | 54 |
| DTAARA variants explicitly withheld | 2 | 0 |
| FILE primaries inspected | 1,343 | 942 |
| FCB format candidate links | 1,714 | 454 |
| FMT field descriptors | 13,786 | 4,077 |
| Exact member/storage links | 4,063 | 909 |
| DOCBSS streams validated/opened | 1,832 | 0 recovered |

Counts are normal recovery results, not physical EPA candidate or live-object
counts. Mark's normal recovery identifies 112 raw type codes, unlike the older
104-code conservative physical-signature survey; those different methods must
not be conflated. Aggregate-only results, sizes and unchanged hashes are in
`research/type_capability_validation.json`. No image or private value is committed.
Original files remain 0444 and hashes unchanged after all validation.

**Full queue:** `research/mi_capabilities.json` and generated
`docs/MI_CAPABILITY_PROGRESS.md` contain 14 audited partial workflows (including
five prior ones), 254 queued, zero universally completed. Queued means no audited
type-specific Guided outcome yet; it does not erase existing forensic decoders.
Binary inventory now has 30 reviewed types: 238 catalog-only, 12 identity,
6 evidence, 10 partial, 2 substantial. None means universally complete.

**Remaining issues and precise next work:**

1. Continue FILE/FMT/OIRS/QDDS/QDDSI: carry the user's explicit format selection
   into a selectable record view; do not silently choose the first name match.
   Start `as400_capabilities.py:CapabilityExplorer.file_rows` and existing
   `as400_dasd_tool.py:_resolve_format_fields` / `_tui_member_data_lines`.
2. Research MSGF ID/key → exact text records in virtual order, then MENU/PGM
   links, using the ranked queue. These are still queued, not newly declared
   blocked or completed by generic object browsing. Retain CMD nested QUAL/ELEM
   and value conversion experiments as a parallel queue item, not the whole scope.
3. DTAARA selector 03 (one Mark specimen, length-like word 15) and 84 (one,
   word 1) are specifically withheld. Known numeric/logical definitions and
   several corresponding values/display outputs would resolve storage/scale
   ambiguities. The program proceeded to DOC/DOCBSS instead of waiting.
4. DOC/FLR: use independently validated QDLS anchor/path relationships to
   navigate folders; replace companion-name conventions only with stronger
   evidence. Pete has no normally recovered DOCBSS samples to validate that path.
5. Keep iterating across remaining ranked families. Do not treat this review
   checkpoint or partial-workflow count as completion of the full inventory.

Reproduce with `python as400_dasd_tool.py browse5250 /path/to/image.hda` and
commands above. Original validation: `python tools/validate_type_capabilities.py
/path/to/image.hda`. Detailed bounds/source notes:
[TYPE_CAPABILITY_WORKFLOWS.md](TYPE_CAPABILITY_WORKFLOWS.md).

## Scope correction — October 10, 2026

PR #19 is an **intermediate keyword-browsing increment**, not completion of
Interactive Command Exploration. The user explicitly rejected stopping after
that increment. Continue research across related structures, integrate and test
real prompting/definition capabilities, or demonstrate a genuine blocker and
implement the next useful capability. Tests/commits/PR publication are gates,
not a reason to stop. Missing schema documentation alone is not a blocker.

A matching source/compiled-object/F4 triplet would strengthen validation, but
is NOT a prerequisite to testing pointer/boundary hypotheses using the available
images. No additional user permission is needed for the already authorized
read-only research, feature-branch implementation, testing and PR publication.
Main and Joe's stable checkout remain protected; do not merge without approval.

Continuation branch: `feature/command-prompt-links`, based on #19 at `9dd282f`.
The original session record below is historical and superseded by this correction.

## Continuation results — October 10, 2026

**Working capability delivered:** a navigable read-only prompt form with
per-parameter linked labels and display hints, tentative default/value tokens,
exact reference evidence, and Back restoring the selected prompt. Open
`DSPCMD CMD(QIWS/CPYTOPCD)`, select **Prompt form**, use arrows/Page keys and
Enter to inspect a parameter. The top heading distinguishes linked text from
candidate default/value meanings. No commands execute or values are editable.

This resolves the earlier prompt-link "blocker": testing relative references
on the existing images was sufficient to establish the empirical layout.
`as400_cmd.py:recover_definition_links` validates the ordinal descriptor chain,
a secondary chain, exact length-prefixed prompt records and bounded tag/length
attribute records. CPYTOPCD's secondary order ends TRNIGC, RCDFMT, while
stored ordinal order ends RCDFMT, TRNIGC. No modern ordering is imposed.
TRNIGC's blank historical prompt is preserved rather than invented.

**Validation:** 212 synthetic tests pass, including relocated references,
cycles, malformed/truncated records, incomplete lists, fragmented extent reads,
8 KiB cap and keyboard/rendering at 80x24 and 64x16. Compilation, shell syntax,
inventory/priority synchronization and diff whitespace checks pass. Full
original-image validator runs pass for Mark and Pete; hashes match the
previous session and remain unchanged after validation. 2,571 / 476 complete
keyword tables have validated primary descriptor chains; 13,851 / 2,889
nonblank prompt labels and 16,163 / 2,538 nonblank display hints are linked.
These counts are not unique live objects or proofs of complete semantics.

**Scope still unfinished:** type/translation semantics, definitive defaults,
complete choices/ranges/required flags, nested QUAL/ELEM, MSGF/CPP pointer
relationships, historical F4 behavior and Pete's identity inconsistencies.
The milestone has moved beyond keyword browsing; the entire roadmap is not
complete. The [prompt-link record](CMD_PROMPT_LINKS.md) gives exact structures,
negative tests, original-image findings and remaining experiments.

**Precise next work:** start in `recover_definition_links` tag 01/02 handling.
Follow both value references and conversion bytes for CPYTOPCD REPLACE and
TRNFMT, contrast CRTCMD MAXPOS binary/numeric cases, then establish subordinate
file/library qualifier ownership using explicit references. Do not wait for
external documentation before testing those relationships. Preserve candidate
labels until semantics are established. Keep scope-based acceptance checks;
PR publication and passing tests alone are not completion criteria.

Git: continuation branch `feature/command-prompt-links` targets #19's
`feature/interactive-command-explorer` at `9dd282f`. [PR #20](https://github.com/peclark1/tape-file-browser/pull/20) is open for review.
Implementation commit `03a2ad11eb0d66feee36e4c1220ecf1084c17132` passed
[GitHub Actions Tests run 38053877451](https://github.com/peclark1/tape-file-browser/actions/runs/38053877451).
A documentation-only follow-up records publication and corpus ordering counts;
the PR head identifies that final revision. PR #19's title/body now explicitly
mark it as intermediate and link #20. #15–#19 are still open and unmerged.
Main and Joe's stable checkout remain unchanged; no merges are authorized.

## Latest capability session — October 9–10, 2026

**Intermediate increment delivered (milestone unfinished):** an intentional safe subset
of historical command-definition recovery. Branch
`feature/interactive-command-explorer`, based on `feature/mi-full-corpus-survey`
commit `f3bb5394d3d9be9f426176ae459917ac4519c168`.
[PR #19](https://github.com/peclark1/tape-file-browser/pull/19) is open,
ready for review, targeting the #18 survey branch. Implementation commit:
`430b64e87b920b9bad46a6e46cc6bc4345b5707d`; this handoff publication adds a
metadata-only follow-up. GitHub Actions Tests run
[38024171555](https://github.com/peclark1/tape-file-browser/actions/runs/38024171555)
passed on the implementation commit. Main remains `bcf80ded`; no merge or
stable-checkout update occurred. Final PR head is the authoritative current
revision; no additional implementation changes follow the tested commit.

- `WRKCMD CMD(*ALL/CPY*)` searches all recovered *CMD identities, including
  unassigned primaries; duplicates retain library and LBA. `DSPCMD CMD(QIWS/CPYTOPCD)` opens the definition, as does Enter/5 in normal object
  navigation. Stored keywords are selectable; Enter shows field offsets,
  ordinal, origin and unknown attributes. Back restores the selected row.
- Summary includes recovery diagnostics and library-assignment provenance;
  Evidence retains unclassified text; PGM matches navigates matching recovered
  program identities without claiming a validated CPP pointer.
- Details wrap at ordinary terminal widths. F4 still selects implemented
  offline browser operations. No CL execution or editable parameter values.
- Selectively incorporated #15's decoder/tests/research, then added structured
  diagnostics, duplicate-keyword rejection, UI integration and regression tests.
  No pending branch was merged into main. #15 itself remains unchanged.
- Startup live review: #15–18 all open drafts, no submitted reviews, each head's
  PR-triggered GitHub Actions Tests run successful. Stack topology below holds.

**Validation:** 201 synthetic tests passed (`python3 -m unittest discover -s tests -v`), module compilation, shell syntax, both generated-report checks,
 and `git diff --check`. Frontend key-loop/rendering tests cover 80x24 and
 64x16; original-image model workflows cover CPYTOPCD (9), CRTCMD (27),
 ADDPFM (6), DSPCMD (2) on Mark plus unassigned ADDPFM (5) on Pete.
 This is not a manual test in Joe's Tilix environment.

Both ZIPs extracted successfully with CRC validation; original HDA sizes are
1,004,257,800 and 320,523,840 bytes. Extracted images are mode 0444, outside
Git, opened read-only; SHA-256 unchanged after full original-image validation.
Normal recovery found 3,118 / 1,098 commands, of which 2,571 / 476 have complete
empirical keyword sequences. Pete has 1,096 unassigned command primaries;
these are now reachable with `WRKCMD CMD(*ORPHAN/*)`. They are distinct from
physical-signature counts and do not establish active/consistent commands.

**Evidence and blockers:** keywords/count/ordinals are empirical partial
decoding; types/defaults/choices/prompts/CPP pointers and historical F4 order
remain unknown. Pete CPYTOPCD and CRTCMD have missing required ordinal slots.
Pete's library-assigned STRDFU primary contains CRTDUPOBJ-like payload clues;
it is expressly excluded as a semantically validated example. Exact LBAs,
offsets, negative evidence and required comparison inputs are in
[the capability record](INTERACTIVE_COMMAND_EXPLORATION.md).

**Next session:** start at `as400_cmd.py:recover_parameter_keywords`,
`as400_5250.py:Guided5250.explore_command`, and the capability record's
blockers. Test bounded descriptor/prompt pointer hypotheses against the available
virtual-order primaries. Seek a period-correct source/compiled-object/DSPCMD or F4
triplet as corroboration, not an assumed prerequisite. Separately compare Pete LBA 587728 EPA/context and
payload against another capture to investigate stale/reused/renamed storage;
do not rename it from text clues. Until that evidence exists, retain the
safe browsing workflow and prioritize user-tested navigation improvements.
Joe can reproduce with `python3 as400_dasd_tool.py browse5250 /path/to/marks.hda`,
then the WRKCMD/DSPCMD commands above. Opt-in whole-image checks are in
`tools/validate_command_exploration.py`; see capability record for exact commands.

## Repository and branch topology

- Repository: https://github.com/peclark1/tape-file-browser
- `main` includes Guided 5250 Explorer via merged PR #14. Its stable code should remain usable by Joe.
- [PR #15](https://github.com/peclark1/tape-file-browser/pull/15): `feature/cmd-parameter-evidence` **draft**, targets `main`. A separate experimental *CMD keyword/ordinal decoder, including the five-character `TOFLR` and `TODOC` strings. **Not incorporated into PRs #16–18.**
- [PR #16](https://github.com/peclark1/tape-file-browser/pull/16): `feature/mi-object-research-inventory` **draft**, targets `main`; 268-type inventory and documentation framework.
- [PR #17](https://github.com/peclark1/tape-file-browser/pull/17): `feature/mi-cmd-msgf-menu-pgm-research` **draft**, targets the #16 branch; documented command/message/menu/program relationships and two-image census.
- [PR #18](https://github.com/peclark1/tape-file-browser/pull/18): `feature/mi-full-corpus-survey` **draft**, targets the #17 branch; 268-type prioritized survey and complete physical-sector candidate census.
- **Stack order:** `main ← #16 ← #17 ← #18`; #15 is independent. Don't assume a checkout of `main` includes research in draft branches. Do not directly push experimental changes to `main` or merge pending PRs without review/approval.
- When implementing command enhancements that require #15 and survey foundations, deliberately create a new **capability branch** from the right source and integrate or cherry-pick relevant changes only after checking conflicts, tests, and current PR state. Do not blindly merge the entire branches together.

## Essential project facts

- App is a **read-only** GTK4/tape/browser and experimental CISC OS/400 DASD explorer, with terminal Guided 5250 mode via `as400-dasd browse5250 /path/to/image.hda` (or entry point verified in the checked-out README). Supports libraries, objects, members, records, source views, and evidence-labeled forensic screens.
- Historical CISC AS/400 sectors are **520 bytes physical**, usually comprising an **8-byte physical header** and **512-byte logical payload**. Reassemble object data through **virtual extents**, not an unsupported assumption of contiguous physical pages.
- IBM published 268 later-version MI catalog labels: **102 external and 166 internal**. **Not** all are certified to exist in V2R3.
- Initial survey decoder audit: **28 type-specific reviews**; **240 catalog-only**. Maturity labels distinguish object identity, unclassified byte evidence, partial decoding and substantial decoding; none claims a universal complete decoder.
- Surveyed two private HDA archives: Mark V2R3 (`marks.hda.zip`) and Pete B10 (`petes.hda.zip`). A conservative complete physical-primary signature survey observed **109 raw MI codes** across both (106 in the published later IBM catalog); **0E/00, 19/C4, 19/ED** remain unidentified. These are **physical candidate signatures**, not an inventory of live/context-confirmed objects.
- Mark: **1,931,265** 520-byte sectors, **20,271** candidate primary pages, **104** raw MI codes; Pete: **616,392** sectors, **7,570** candidates, **64** raw MI codes. **162 of the 268 names** had no signature match; this does not demonstrate absence.
- A local archive contains **17 AS/400 PDF manuals** plus a separate disk-storage Redbook (**18 PDFs**). The automated exact-token pass recorded **764** mentions covering **86** types. Automated lexical matches are **unverified leads**, distinct from manually verified PDF-page citations.
- `*CMD` main-branch viewer shows command identity and empirical printable-text/processor candidates. Draft #15 adds conservative structured keyword/ordinal evidence, NOT complete default/prompt/CPP pointer decoding.

## Source-of-truth files (on their indicated branches)

| Path | Why read it |
|---|---|
| `README.md` | User-facing operation and current entry points |
| `docs/MI_OBJECT_INVENTORY.md` | All 268 type names with audited maturity |
| `research/mi_object_reviews.json` | Implementation symbols, associated interfaces and programs, relationships with evidence qualifiers, next research steps |
| `research/manual_sources.json` | Local manual filenames and confirmed PDF page locations |
| `docs/MI_MANUAL_SCAN_FIRST_PASS.md` | Unverified 18-PDF lexical leads |
| `docs/MI_INTERACTIVE_OBJECT_RELATIONSHIPS.md` | Documented *CMD/*MSGF/*MENU/*PGM relationships and two-image evidence |
| `research/mi_full_image_census.json` | Aggregated full-image raw MI candidate counts, no raw records |
| `research/mi_lexical_type_coverage.json` | Per-type automated PDF name hits (not field descriptions) |
| `research/mi_survey_scoring.json` | Editable value/unlock/evidence/feasibility/coverage assumptions |
| `docs/MI_SURVEY_PRIORITIES.md` | All 268 preliminary research priorities |
| `docs/MI_FULL_SURVEY_V1.md` | Survey method, uncertainty and proposed workstreams |
| `docs/AS400_CMD_PARAMETER_RESEARCH.md` (**#15 branch**) | Experimental V2R3 parameter count/keyword/ordinal evidence |
| `docs/WORK_MODE_HANDOFF.md` | This continuity record: update after each work milestone |

## Development philosophy — accepted by user

**Capability-driven, not decoder-driven.** A substantial Work session should iterate through analysis → implementation → integration → tests → evaluation **until either** (a) an independently demonstrable improvement in the user's actual application workflow exists, **or** (b) a concrete blocker is documented and the effort pivots to the next best capability. Finding one byte offset, writing a research note, creating a PR, or passing a single test is not by itself the definition of done.

Use the 268-type inventory and scores as **research prioritization**, not a rigid alphabetical task list. Favor reusable infrastructure across object families. Avoid a polished but falsely decoded screen.

## Proposed first capability milestone: Useful Command Exploration

**User-visible goal:** In Guided 5250, open multiple recovered `*CMD` objects and browse a structured, read-only approximation of their command definitions, substantially more useful than today's flat EBCDIC string list. Preserve IBM's historic vocabulary and clear evidence qualifiers.

**Initial specimens:** `QIWS/CPYTOPCD` (9 observed V2R3 keywords including 5-character `TOFLR` and `TODOC`), `CRTCMD`, `ADDPFM`, `DSPCMD`, plus independent commands on another image where context-confirmed. Command parameters should be traversable in logical order with object origin and raw offsets accessible. Correlate prompt text, choice values, defaults, and processing-program/message-file names **only when structurally established**; otherwise clearly label unknown/unverified information. Nothing should execute.

**Useful acceptance checks:**

1. From normal Guided 5250 navigation, select a real `*CMD`, enter the improved command-definition view, browse parameters, and return/back out using consistent keys; terminal layout works at ordinary dimensions.
2. At least three independent representative commands are presented with correct independently validated parameter keyword counts and names where recoverable. `CPYTOPCD` visibly includes its 9 correctly spelled names, including `TOFLR`, `TODOC`, and `TRNIGC`; don't silently impose modern IBM i F4 field ordering on V2R3.
3. Distinguish *verified binary fields*, *correlated candidate clues*, and *unknown* in the interface. Do not misidentify a printable string as a verified parameter descriptor, default, or CPP pointer.
4. Preserve read-only guarantees, bounded offset/extent reads, corrupted/truncated-image behavior, and tests using synthetic data. Run the entire relevant automated suite and, where available, inspect a real image read-only. If original image bytes are inaccessible to Work, state that limitation and give reproducible test steps for the user's Ubuntu setup.
5. Update documentation and the inventory's maturity status only to the degree warranted by evidence. Include a short 'what the user can now do' demonstration in the PR.

**Escalation/pivot:** If message/prompt/CPP link structure cannot be reliably recovered after a reasonable evidence-driven exploration, write the exact blocker (sample/offsets/attempted methods/negative evidence/what input would resolve it). Deliver a safe usable subset of command browsing if possible; otherwise pivot to a visible file/member/record navigation enhancement. Do not call documentation-only progress a completed capability milestone.

## Safety and engineering boundaries

- **Never write or modify `.hda` images.** Prefer read-only opening and virtual-extent-aware reconstruction.
- Never commit the actual disk images, manual PDF payloads, original private account records, passwords, user-profile credential bytes, or large recovered proprietary source fragments.
- Avoid printing unbounded *USRPRF raw bytes; show only safe non-sensitive identities and independently established correlations.
- **Do not assume IBM API receiver layouts equal original CISC on-disk layouts.** Separate historic documented logical behavior, observed bytes, tentative hypotheses, and verified offsets.
- Unknown/undocumented MI codes must remain raw code values until independently identified; do not fabricate types or infer fields from adjoining numbers.
- Keep output deterministic; synthetic positive and negative tests; test incomplete images and duplicate names; preserve historical original-image immutability.
- Use a new capability feature branch/PR, working through substantial improvements before finishing; preserve coherent commits, link blockers and tests, and do not merge to main without authorization.

## Work-session startup checklist

1. Confirm access to the repository and this handoff; inspect `git status`, default branch, open PRs (#15–18), their dependencies, review state and current CI. Report any differences from the recorded state.
2. Read the current `README.md`, the inventory, survey, *CMD research, and test entry points from the correct feature branches. Inspect actual code before assuming earlier chat descriptions are current.
3. Set a **demonstrable user workflow** as the milestone and note baseline vs acceptance tests. Work over related components and iterate rather than stopping on an isolated discovery.
4. Check whether the two archival images and historical manuals are accessible in the Work environment. Their existence in the user's ChatGPT Project does **not** prove they are present on Work's computer; never pretend to test raw bytes that cannot be read.
5. Commit code and documentation to an appropriate **new branch**. Update this handoff with the final session state.

## Required end-of-session continuity record

Before ending a substantial Work session, update this file (or a link from it) with:

- **User-visible capability delivered:** exact before/after path through the app and example specimen names.
- **Git state:** base branch, feature branch, PR URL, last commit SHA, CI/test commands and results.
- **Evidence status:** which fields are verified, which are merely suggested by raw strings, and what remains unknown.
- **Blockers or pivots:** precise reason, objects/specimens tried, next proof/input needed and chosen alternative.
- **Next session starting point:** first file/function to inspect, specific next action, and how Joe/user can reproduce the new behavior.

Do not rely on a final chat summary as the only durable record. Update the version-controlled project handoff and reference it in the closing message.
