# AS/400 media research lab

With access to the private VM Manager repository, see
[Disk Explorer setup and usage](https://github.com/peclark1/solstice-vm-launcher/blob/feature/as400-disk-explorer/docs/DISK_EXPLORER.md).

Use a known installed D02 V2R3 system as the seed. Keep QA runs and raw outputs
outside the repository. The operator profile must belong to the disposable
research installation. Current native QA builds can log the values typed
into a field whose display attributes do not mark it hidden. Use disposable
credentials and keep all transcripts private.

## Reproduce

1. Stage the baseline with
   `python3 tools/media_lab.py stage STOPPED_VM LAB/baseline --solstice SOLSTICE`.
   The stage operation holds VM and disk reservations, copies private DASD
   images and the service-processor store, and configures loopback-only
   console/control ports in the copy. It strips a configured Ethernet
   attachment from the copy. The source chassis and disk contents stay intact.
2. Set the disposable account in `SOLSTICE_LAB_USER`. Supply
   `SOLSTICE_LAB_PASSWORD` for a lab console that displays a password field. Syntax-check
   `research/media-lab/v2r3-control.pack` and
   `research/media-lab/v2r3-create-library.pack` with `solstice-qa check`.
3. Run `python3 tools/media_lab.py run-pair LAB/baseline NEW_RESULTS
   --solstice SOLSTICE --runner SOLSTICE_QA`. It holds reservations on the
   staged baseline, keeps transcripts private, and verifies the final stop
   of each guest. To use the native runner directly, call `solstice-qa run
   PACK --from LAB --results NEW_RESULTS --solstice SOLSTICE --keep`. Run
   sequentially for a shared staged chassis.
   For concurrent experiments, stage two independently configured copies with
   identical disk fingerprints and separate ports. Keep results only if QA
   reaches the expected guest power-down and writes its `kept` checkpoint.
4. Run `python3 tools/media_lab.py compare LAB/baseline CONTROL/kept/control
   TREATMENT/kept/treatment --native-reader DASD_READ_STREAM --object ZQAX4K1`.
   Both checkpoints must come from clean guest shutdown.
   The tool measures logical sector differences, changed headers, candidates
   outside the control's change set, and recovered virtual and physical
   locations for the selected experimental identity. A follow-up can use
   `--object LIB/FILE` or `--object "LIB/FILE(MEMBER)"`. The treatment candidates can
   include time or workload variation. Repeat with another synthetic name and
   compare actual DSPLIB observations before assigning binary semantics.

Follow-on packs provide isolated `delete-library`, `source-file`,
`fixed-file`, `add-member`, `rename-member`, `folder`, `insert-record`,
`replace-record` and `clear-record` cases for `run-pair --experiment`. Stage each preceding
treatment checkpoint as the baseline for the next operation. Each pack
requires an independently verified guest confirmation and a clean STOP.
The creation and deletion cases below were verified against the guest. Further
cases have separate runtime results.

## Local resources checked

- Working launcher checkout and installed PySide6 virtual environment. The
  Solstice fork, upstream source, side-by-side emulator builds and native
  QA runners are available.
- `~/solstice-vms` contains CISC D02 and B10 V1–V3 and RISC V4/V5 configurations.
  Real V2R3 validation used the stopped `v2r3-clean-d02` QCOW2 and
  `mark-d02` two-unit raw VM. Some VM directories contain blank or stale
  sibling containers. Use the explicitly configured disk paths.
- `~/disk-archives` has 520-byte raw archives and length-correct recovered
  variants. `~/tape-archives` has V1/V2/V3 install and distribution sets.
  The upstream QA tree contains V2R3 install/distribution recipes.
- The mounted IBM AS400 collection contains Mark’s surviving source image,
  Pete’s B10 captures in `disk_backups`, V2R3 distribution and licensed-program
  media, hardware reference PDFs, and `AS400 CISC hardware related manuals.zip`.
  `~/Downloads/as400 manuals.zip` is also present. The existing
  [manual source inventory](../research/manual_sources.json) records reviewed
  sections and titles for AS/400 and System/38. Relevant corpus topics are
  permanent-context machine indexes, storage-directory terminology,
  database space formats and QDLS. Later IBM docs remain conceptual evidence
  across releases. No manuals or archive contents are committed here.

## Acceptance ledger

| Workflow | Evidence |
| --- | --- |
| Open stopped VM; browse libraries; find and export source | Real V2R3, Qt offscreen, with original SHA-256 unchanged |
| Browse database fields, raw/decoded records and CSV export | Real V2R3, Qt offscreen |
| Browse QDOC folders and preview and extract document bytes | Real V2R3 Qt preview and API export |
| Global object search, physical storage and directory evidence | Real V2R3 Qt offscreen |
| Raw standalone and multiple configured disk units | Real two-unit V2R3 raw archives and synthetic cross-unit regression |
| Incomplete set and cancelling background work | Synthetic Qt and storage tests |
| Dirty, active and unsettled images refused | Synthetic storage tests |
| Guest experiment control and treatment | The V2R3 CRTLIB/DSPLIB case and paired no-operation control reached clean guest power-off. The library was recovered only in the treatment. |
| File and member allocation | Controlled V2R3 source and fixed file creation, member addition and rename, and QDOC folder creation corroborated by clean guest checkpoints. |
| Fixed-record changes | Controlled V2R3 insert, replace, and clear. The original record was also verified in the Qt browser and JSON export. |
| Storage-directory checkpoint decoding | See the [ASDE evidence](AS400_ASDE_RESEARCH.md) and [remaining cases](#remaining-cases). |

The `v2r3-clean-d02` baseline reached sign-on and IPL Options but its
interactive job ended abnormally on side A. Explicit initial-menu fields
triggered an invalid-menu response. Repeated sign-on reached the same
abnormal end. A second seed, `v2r3-add-marks-lpps`, also failed on A/M.
Its own prior logs show a successful B/N IPL and guest power-off. The exact
historical emulator revision `c89715b` was rebuilt locally for a paired run.
Reviewing the captured 5250 forms showed that these seeds display a Sign On
screen without a password field. The second input in the initial pack was
sent to Program/procedure. The corrected pack branches on password-field
presence and fails promptly if the interactive job still ends abnormally. The comparison independently checks the final native STOP event so an
older runner’s generic GUEST exit cannot be mistaken for a power-off.

### V2R3 library allocation confirmed

On December 2, 2026 the matched B/N control and treatment ran on the
`c89715b` Solstice build. OS/400 confirmed `CRTLIB LIB(ZQAX4K1)`, and
`DSPLIB` independently displayed the new library. Both runs ended with
the guest power-off event. The read-only parser recovered the 04/01
`ZQAX4K1` library primary only in the treatment. It occupied eight
sectors starting at physical sector 1,747,208 on unit 1, at virtual
address `008EDE000000`.

- The no-operation IPL and shutdown changed 27,497 sectors from baseline.
- The treatment changed 27,756 sectors from baseline.
- The two final captures differed in 5,684 sectors. The treatment
  changed 692 sectors that the control had left untouched, including four
  sectors in the library primary. That set
  includes background differences, so an individual difference alone
  is insufficient to identify an allocation record.

Retain the control and treatment together. This validates the library's
recoverable identity and physical placement. It leaves the SMVT/ASDE
directory root and allocator semantics unresolved.

A repeat with `ZQAX4K2` began from a disk with the same SHA-256, passed
the guest confirmation and power-off, and independently recovered the
new name at the same virtual address and physical location. This repeat
had 706 treatment-only candidate sectors, of which four intersected the
primary extent. Allocation location is repeatable for this starting disk
and operation. Candidate-sector totals include system activity.

### File creation and library deletion

The next clean checkpoint supplied an identical starting disk for the
no-operation control and three independent treatments.

| Operation | Guest evidence | Offline evidence |
| --- | --- | --- |
| CRTSRCPF QXASRC | File creation and DSPFD confirmed the 92-byte source file. | 19/01 primary at unit 1 sector 1,592,950. Format candidates describe six zoned sequence bytes, six zoned date bytes and 80 character bytes. |
| CRTPF QXADATA | File creation and DSPFD confirmed a 16-byte record length. | Separate treatment recovered a 19/01 primary at that same location. Its saved format has one 16-byte CHAR field and its QXADATA member cursor is present. |
| DLTLIB ZQAX4K1 | OS/400 confirmed deletion and DSPLIB reported the library absent. | The primary was present in the no-operation control and absent in the treatment. |

These file format references are FCB name evidence. This fixture
did not produce independently corroborated literal format addresses.
The original disk images remained separate from the QA copies.

### Member and folder evidence

OS/400 confirmed `ADDPFM MBR(ZQAPROBE)` on the staged source file.
On this release `DSPFD TYPE(*MBRLIST)` opened **Display Spooled File**
with a **Member List**. The successful rerun validated that screen and
kept a clean checkpoint. The explorer recovered the new 0D/50 member
cursor only in the treatment. Its five logical pages occupied a
four-sector and a one-sector extent on unit 1, beginning at physical
sector 1,192,152. Three of those sectors intersected the treatment-only
candidate set. A separate native test established that the source file
had no default `QXASRC` member by that name.

For `CRTFLR FLR(ZQALAB)`, OS/400 displayed the new folder in WRKFLR,
then powered off normally. The control had 18 recovered folder
primaries and no `ZQALAB` anchor. The treatment had 19 and a complete
`ZQALAB` anchor chain at unit 1 sector 1,326,688. This validates the
observed top-level QDOC relationship on this dataset. Deeper path
variants and the PowerPC IFS remain independently gated.

The rename used that added-member checkpoint as a fresh matched baseline.
OS/400 confirmed the rename and displayed the member list before guest
power-off. The recovered cursor had the old member name only in the
control and the new `ZQARENAME` name only in the treatment. Its full
virtual address and both disk extents were identical across the pair.
Two treatment-only candidate sectors intersected the primary.

### Database fixture preparation

The fixed-file checkpoint contains the 16-byte QXADATA format and its
member cursor. The command catalog retained a STRSQL primary in the
downlevel QSYSV2R2M0 library, but the V2R3 interactive guest reported the
command unavailable through its library list. This is an independent
example of a physically recovered object that is unavailable to the
running system's command environment. A speculative INZPFM parameter
value was also rejected and produced no checkpoint.

V2R3 executed UPDDTA on the disposable file and presented the temporary
DFU **WORK WITH DATA IN A FILE** view in **ENTRY** mode. The insert pack
uses that actual screen and checks the result through DSPPFM before
powering off. The `records` verifier requires an exact CP037 string or
hexadecimal value, excludes the default entry, and reports only the
matching saved ordinal and status. IBM’s command reference describes
the temporary DFU model separately from the V2R3 experiment.
[IBM UPDDTA reference](https://www.ibm.com/docs/en/i/7.5.0?topic=ssw_ibm_i_75%2Fcl%2Fupddta.htm)

UPDDTA rejected the source physical file with “is not a data file.” The
source schema and member allocation experiments are complete for this
fixture. The Source Entry Utility opened the synthetic member in a disposable
guest. The QA operator found no editable field at row 4, column 3 on
the observed Beginning of data line. The attempted insertion stopped
before writing a line. The next experiment needs the V2R3 editor's actual
5250 input-field map or another supported source-file facility.
[IBM's later SEU prefix-command example](https://www.redbooks.ibm.com/redbooks/pdfs/sg246208.pdf#page=644)
provides a comparison for the V2R3 form.

The corrected V2R3 DFU run added one record, confirmed the observed
**End Data Entry** screen, independently displayed `MEDIA LAB RECORD`
through DSPPFM, and powered the guest off. The recovered QDDS record
window had two entries. The exact sixteen CP037 bytes occurred in user
ordinal 1 at status `80`, with a separate default entry at ordinal 0.
The lookup reported no incomplete-storage warning. This is a controlled
known-content reference for the existing fixed-record decoder.

From that checkpoint, the control retained the original row. The
DFU change treatment displayed the new value through DSPPFM and
verified it offline at the same ordinal 1 and status `80`. The old
value was absent from the replacement checkpoint. The independent
CLRPFM treatment reported the synthetic member cleared and powered
off normally. Its recovered data-space layout declared zero user
records, with one readable default entry. The GUI integration test
also displayed and exported the original controlled row and verified
the exported bytes.

## Remaining cases

| Case | Next evidence needed |
| --- | --- |
| Known source-line contents | Capture the V2R3 SEU input-field map or use another supported source-file editor. Write a known line and compare guest display, recovered sequence/date/source bytes, and the source export. |
| Keyed files and overlapping access paths | Use a controlled keyed file with known values, then change one record or key and compare the saved records and access paths. |
| Extent allocation and disk placement | Capture a file allocation that the guest confirms spans several extents or disk units, with enough known contents to verify reads across the boundaries. |
| Deeper QDOC paths | Capture nested folders and a known document payload, then verify parent relationships and exported bytes. |
| ASDE/SMVT storage-directory root | Correlate the loader's pointer and generation with the same clean checkpoint, then repeat on an independent capture. See [ASDE evidence](AS400_ASDE_RESEARCH.md). |
| Release-specific CISC layouts and RISC/IFS | Confirm the V2R1 CISC origin and validate release-specific record layouts separately. For RISC, use a known guest object and IFS file with independently verified contents. |

### Instrumentation boundary

Current Solstice provides CISC debugger checkpoints with copy-on-write
disk layers and a `disk_writes = "new"` destination. This lab uses the
verified native QA kept-machine copy path for replayable clean shutdown
comparisons. It retains the native STOP event, the console evidence and
the complete sector delta. To revisit SMVT/ASDE, use CISC inspection
and a checkpoint around the suspected directory restore, then require a
repeated read of the proposed root on independent clean copies. Sector
change concentration or an embedded name alone is insufficient.
