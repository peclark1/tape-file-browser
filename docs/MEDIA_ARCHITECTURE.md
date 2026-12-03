# AS/400 Media Explorer architectural reassessment

The December 3 prototype keeps the read-only disk and object engine as its
offline foundation. It adds disk identification before indexing, a shared
semantic model, and an optional catalog of values obtained by OS/400. The
[workspace prototype](https://github.com/peclark1/solstice-vm-launcher/tree/feature/media-explorer-workspace)
renders those views with the same components for each supported family.
The previous launcher and reader branches are review baselines.

## Disk identity and ASP evidence

The discovery probe reads at most the first 96 logical 520-byte sectors
through a Solstice disk reservation. It works on raw captures and on clean
QCOW2 through the reader's bounded range command. It reports IMD1 at sector
zero as load-source evidence. An RCP signature describes disk formatting
state when present. Host-side VPD, a matching model, filename, capacity or RCP alone cannot
establish system membership. Solstice's SP system VPD and I/O device table
describe what the emulator presents to the guest. The RCP describes
reallocation. The SMVT/ASDE work is concerned with virtual storage ownership.
See [the prior DCT and storage-directory probes](AS400_ASDE_RESEARCH.md) and
[Solstice's on-disk description and VPD code](https://github.com/neutronstarz/solstice/blob/d09b56ae6eda4f84b9167f345b3cc0aca2374a64/crates/solstice-system/src/dasd.rs).

An exact `DCT 0100` or `DCT 0300` table at physical sector 33 with bounded
32-byte entries gives the following new evidence.

| Evidence | Technical result |
| --- | --- |
| Known four-unit B10 archive, two-unit D02 archive, and two-unit V1R1 B10 emulator | All selected members of each group contained an identical copy of that group's table. The three tables differed. Single-unit V2R3 and V3R1 images also had distinct tables. |
| Configured B10 unit numbers | Entry byte +4 independently matched assignments 1, 2, 3 and 5. It also matched the two-unit emulator inventories. The gap in the B10 table is preserved. |
| Configured B10 disk serials and models | Packed decimal digits in entry bytes +7..+10 agreed with all six explicitly configured numeric serials across the physical and emulated B10 groups. Model text at +16..+18 agreed with those model suffixes. This is bounded evidence for those forms. V2R3 SST also displayed an alphanumeric D02 serial, whose encoding is open. |
| Standalone role | IMD1 was present on the known load-source captures and absent on their secondaries. A matching DCT is evidence of a shared saved configuration. Each secondary may carry the entire table, so the table alone cannot identify the capture's own unit. |
| V2R3 guest configuration | `STRSST` → **Work with disk units** → **Display disk configuration** → **Display disk configuration status** showed unit 1, ASP 1, type 6104, model 030. Adding a blank disk to the disposable chassis left the SST configured inventory at one. Both runs powered off cleanly and their load-source DCT stayed identical. The attached disk had no recognized DCT. |

The exact DCT hash is a grouping signal with separate image and sample
fingerprints. The workspace reports different tables, duplicate candidates,
and fewer selected captures than listed units. It verifies the logical bytes
of duplicate candidates before indexing, leaves suggested images unselected,
and requires an explicit selection for standalone recovery. For a stopped
VM the launcher uses the chassis assignment and reports disk evidence
alongside it. The same DCT can survive several checkpoints. The prototype
therefore leaves machine serial, individual secondary identity, ASP and
capture generation unresolved unless independent evidence exists. Both SST
arms display a system ASP. A controlled non-system ASP would be necessary
to interpret candidate fields that are constant in the current samples.
IBM describes the load source and the DST/SST configuration displays in
[AS/400 Disk Storage Topics and Tools](https://www.redbooks.ibm.com/redpapers/pdfs/redp0111.pdf#page=52).
The separate B/manual DST probe reached the DST password prompt and stopped.
The lab does not have a verified service credential for this seed.

### Overlaps and the reported source member

The three inputs from interactive acceptance were unavailable as an
identified group. The two comparisons below used independently configured
captures. The audit preserves the original inputs and reports metadata
without dumping recovered source or record contents.

| Selection | Libraries | Objects | Withheld extents | Conflict groups |
| --- | ---: | ---: | ---: | --- |
| Two-unit V2R3 D02 archive | 46 | 21,839 | 4,400 | 209 within one unit, 60 across units |
| Units 1, 2 and 3 of the four-unit B10 archive | 4 | 4,569 | 12,276 | 618 within unit 3 |

All conflict groups in these runs consisted of equal virtual intervals.
This confirms that overlaps can occur within a single capture and that
matching configuration tables alone cannot resolve them. It leaves the
roles of stale allocations and permanent storage directories open.
The reported 44 libraries, 11,459 objects and 3,750 withheld extents were
not reproduced by these selections. On the known V2R3 pair, both
`QRPG/QARPGSRC(PROOF)` and `QGPL/QRPGSRC(PROOF)` produced 23 validated
source lines. Unit 1 alone recovered the reported member's cursor but could
not resolve its data space. Unit 2 alone did not recover the qualified
cursor. The same loader opened the member when both units were present.
The published audit contains counts and recovery states.

Use the same probe for the original selection once its image paths are available.

```sh
python3 tools/media_lab.py disk-audit --native-reader /path/to/dasd-read-stream \
  --images /path/to/first /path/to/second /path/to/third \
  --member 'QRPG/QARPGSRC(PROOF)'
```

`--probe-only` skips object indexing and full hashing. The record reader
distinguishes a missing data space, a direct target inside a withheld
virtual interval, conflicting owner-matched data extents, an unsupported
saved link, and a genuinely empty record range.

## How OS/400 supplies semantics

| Mechanism | Observed or documented scope | Implication for the explorer |
| --- | --- | --- |
| Physical-file format descriptors | On the V2R3 guest, `DSPOBJD OUTPUT(*OUTFILE)` built a physical file. Its saved row displayed through DSPPFM and recovered offline as named fields, including object library, name and type. The existing record reader handled it without a DSPOBJD-specific record decoder. | Use saved schemas where the file and format relationship is established. Retain explicit format selection where saved descriptions are ambiguous. |
| Saved command descriptors and prompt resources | The existing bounded parser recovers ordered keywords and some linked prompt text. V2R3 `DSPCMD CMD(QSYS/DSPJOBD)` ran in the lab. The [keyword study](AS400_CMD_PARAMETER_RESEARCH.md) and [interactive definition study](INTERACTIVE_COMMAND_EXPLORATION.md) cover order, defaults, prompt text, message objects and candidate processor links. | An interface schema can render a command form. Display files, message IDs and help/panel groups can supply labels, choices and context. Current object state needs separate evidence. |
| MI instructions | IBM's later docs describe [MATSOBJ](https://www.ibm.com/docs/en/i/7.5.0?topic=instructions-materialize-system-object-matsobj) for a system object's identity and size, [MATCTX](https://www.ibm.com/docs/en/i/7.5.0?topic=instructions-materialize-context-matctx) for context membership, and [MATPG](https://www.ibm.com/docs/en/i/7.4.0?topic=m-materialize-program-matpg) for program-specific information. Their inputs include live pointers and receiver areas. | Useful comparators for identity and relationships. Their operation and authority on the V2R3 fixture require a historical program or documented release interface. |
| OS/400 retrieval APIs | Later references cover [QUSROBJD](https://www.ibm.com/docs/en/i/7.6.0?topic=q-retrieve-object-description-qusrobjd) `OBJD0100`, [QUSLOBJ](https://www.ibm.com/docs/en/i/7.5.0?topic=q-list-objects-quslobj) `OBJL0100`, [QUSLFLD](https://www.ibm.com/docs/en/i/7.6.0?topic=q-list-fields-quslfld) `FLDL0100`, and [QUSLMBR](https://www.ibm.com/docs/en/i/7.6.0?topic=q-list-database-file-members-quslmbr) `MBRL0100`. The list APIs write a user space. IBM specifies user-space change authority and file/library access for QUSLFLD. | An API receiver is a scoped output format. Observing a saved program name is insufficient to establish V2R3 availability or compatible invocation. |
| Family-specific retrieval | Later IBM docs describe [QWDRJOBD](https://www.ibm.com/docs/en/i/7.4.0?topic=ssw_ibm_i_74%2Fapis%2Fqwdrjobd.html), [QDCRDEVD](https://www.ibm.com/docs/en/i/7.5.0?topic=ssw_ibm_i_75%2Fapis%2FQDCRDEVD.html), and [QCDRCMDI](https://www.ibm.com/docs/en/i/7.5.0?topic=ssw_ibm_i_75%2Fapis%2Fqcdrcmdi.html). The latter returns command attributes and requires `*USE` on the command and `*EXECUTE` on its library. [QCDRCMDD](https://www.ibm.com/docs/en/i/7.4.0?topic=ssw_ibm_i_74%2Fapis%2Fqcdrcmdd.html) is a later command-definition XML interface. | API and display output can complement one another. Historical invocation, exact receiver variants, and authority checks remain release-specific experiments. No universal object schema was demonstrated. |

### Native display and trace experiments

1. Stage a stopped disposable D02 V2R3 baseline containing the synthetic
   `ZQAX4K1` library from the media lab. Run
   `v2r3-semantic-catalog.pack` with the native QA runner on the staged copy.
   The experiment created a fixed 16-character data area and a job
   description with priorities 7 and 6. It observed their native displays,
   created the object-description outfile, verified its identity in DSPPFM,
   and reached a verified guest power-off.
2. Run `python3 tools/media_lab.py semantic-catalog RESULTS/kept/semantic NEW.json`.
   The tool extracts allowlisted fields from bounded matching display frames,
   discards raw transcripts, and binds the output to the exact fingerprinted
   kept disk set and V2R3. **Disk set → Load OS/400 catalog** applies those
   values to uniquely matched objects. An unrelated capture or modified
   source fails validation. Offline browsing works without a catalog or IPL.
3. Stage the kept result again. Find the synthetic objects' virtual
   addresses in Advanced. On the disposable copy configure the CISC
   debugger with a loopback `console_listen` address and
   `console_commands = ["wa JOBD_ADDRESS_PLUS_100 64 r log", "wa DTAARA_ADDRESS_PLUS_100 64 r log"]`.
   Replace each placeholder with hexadecimal, adding `0x100` to that
   capture's object address. Run `v2r3-semantic-watch.pack` using the same
   host and QA runner. The verified run used historical Solstice
   `c89715b`. The public upstream implementation was audited at `d09b56a`.
   Use `watch-summary DEBUGGER_LOG SUMMARY_JSON --from-step 1
   --to-step 2 --address HEX --length 64` for the job description and
   steps 3–4 for the data area. The summary emits PCs, relative offsets and
   widths. Keep the actual debugger and console logs private.

The watched job-description interval yielded three guest reads of the
first two prefix bytes during DSPJOBD. Saved priority locations remain
unresolved. The watched data-area interval yielded six reads, including
the character selector, a two-byte length, and the start of the value by a
move instruction. This corroborates the existing offline character layout
independently of binary differencing. A complete trace from MI pointer
resolution to each displayed field remains open. The same
guest-property pipeline renders both families. The DSPOBJD outfile exercises
the schema mechanism with a separate, previously unmodeled file.

The recovered V2R3 QSYS directory also contained program identities for
QUSROBJD, QUSLOBJ, QUSLFLD, QUSLMBR, QWDRJOBD, QDCRDEVD, and QCDRCMDI.
The directory check did not find QCDRCMDD. The `v2r3-semantic-references.pack`
run corroborated QWDRJOBD and QUSLFLD through DSPOBJD in the V2R3 guest.
The receiver layouts and permissions on this release remain unverified.
The same run obtained category, type and model through DSPDEVD. The
CRTDTAARA F4 prompt showed character, decimal, and logical choices, the
*CURLIB default, and nested length fields. These are native command
interface observations. To generate the observed device fields for the
kept reference capture, add `--object '*MACHINE/DSP01' '*DEVD'` to
`semantic-catalog`.

Current [Solstice debugger documentation](https://github.com/neutronstarz/solstice/blob/d09b56ae6eda4f84b9167f345b3cc0aca2374a64/docs/debugger.md)
separates the IMPI console from the PowerPC AS native/GDB endpoints.
CISC offers instruction inspection, virtual/real memory reads, breakpoints,
watchpoints, and offline inspection of snapshots. The PowerPC AS debugger
also exposes detailed translations, mapping and display provenance,
structured trace results and live checkpoint controls. Checkpoint and
copy-on-write support must be checked against the architecture and build
used for an experiment. This CISC run used a new disposable QA copy
and logged existing read watchpoints. It required no emulator runtime change.

## Architecture decision and evaluation

| Approach | Correctness, delivery cost and maintenance | Offline and release characteristics |
| --- | --- | --- |
| Individual procedural decoders | Useful for strongly corroborated binary structure, but costly when each object needs field research and a distinct view. | Good offline where layouts are validated. Portability must be demonstrated. |
| Declarative byte layouts | Could share validation and primitive conversions. Moving guessed offsets into definitions leaves the cost of discovering them. | Quick at runtime, but only applicable to validated releases and complete covered extents. |
| Saved self-descriptions | Existing file schemas work across independently defined files and V2R3 outfiles, with little family-specific code. Command schemas have narrower applicability. | Works offline where the description and its cross-reference survive. Descriptor support is release-gated. |
| MI/API receivers and guest catalogs | Reuse OS/400's own interpretation and expose scoped, typed output. Run once per exact capture and validate fingerprints on attachment. | Needs a bootable copy to generate. A validated catalog is available offline with its matching capture. Missing or unbootable archives still use the offline engine. |
| Emulator observation | Range watches can verify how a guest reads a field. Instrumentation and capture matching make this a lab workflow. | Emulator/release dependent. Useful evidence for promoting offline support. |
| Hybrid renderer and providers | A shared property/text/table model reduces frontend work. It carries provenance, confidence, release, content state, and explicit limits. Existing validated decoders, discovered formats and guest results fit that model. | Offline is the default. Guest values provide optional enrichment. The implementation keeps specialized interpretation explicit where evidence requires it. |

The prototype covers source members, saved records, files, character data
areas, job descriptions, device description candidates, and saved command
parameters through the same small set of views. The guest-confirmed provider
covers *JOBD, *DTAARA and the reference *DEVD. The *MSGF adapter demonstrates
reuse on a sixth family. It presents message IDs and literal text in the
same table viewer. It recovered the first 50 IDs on the examined QCPFMSG
and QSQLMSG, where the first page's text remained opaque. A synthetic
fixture independently verified literal text and the label for compressed
entries. Validate the stored command-parameter links before exposing
additional defaults or variable lengths.
A new family that has typed fields or a saved table should need a provider,
with the existing UI consuming its structured result.

The workspace uses a sidebar and one main pane, with parent/history and
qualified navigation. Opening a source or data member is one table action
after entering its file. Source and database results have separate content
views. Details about storage, directory evidence, overlapping extents and
selected hex ranges are available through Advanced. The comparison
implementation remains launchable behind an environment flag.

## Remaining experiments

- Record the reported three paths and their capture provenance, rerun
  the audit, and determine whether a qualified target points into its
  withheld ranges. Investigate same-interval ownership using a repeated
  clean snapshot and an observed directory restore.
- Operate DST on a disposable installation with known service credentials
  and observe actual disk addition, missing-unit behavior, replacement,
  and allocation to a second ASP. Compare independent unit-local serials
  and generation markers with the repeated table before auto-assigning
  secondaries. Extend the probe only when new layouts are corroborated.
- Invoke historical API/MI receivers in a known guest with the documented
  permissions and validate the returned formats. Repeat the device
  description reference across device classes and trace nested command prompts. Extend the
  trace from the candidate object selector into the job description's
  associated spaces and display construction.
- Accept the replacement through interactive use on the intended archives,
  including keyboard navigation and missing-content cases. Continue
  independent CISC release and RISC/IFS validation.

The later desktop and B10 checkpoint is recorded in [AS/400 desktop explorer and storage milestone](MEDIA_DESKTOP_MILESTONE.md).
