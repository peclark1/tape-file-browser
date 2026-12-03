# AS/400 desktop explorer and storage milestone

This checkpoint builds on storage revision `4e2e6c6`, launcher revision
`596debc`, and native reader revision `ea26ef4`. The earlier architecture
review remains the starting point for V2R3 and the original work on
[semantic providers and emulator traces](MEDIA_ARCHITECTURE.md).

## Current coverage

| Area | Delivered or independently observed | Open |
| --- | --- | --- |
| Desktop workspace | Lazy, resizable library and member tree, synchronized tabs, fixed-format source, context columns, and separate advanced views. | Interactive user acceptance and workflow feedback. |
| System and ASP identity | Native V1R1 SST confirms units 1–3 and ASP 1 on a disposable reproduction of the B10 configuration. Its DCT matches the original capture, including all three numeric serials and model suffixes. | Independent unit-local identity on an isolated secondary, non-system ASPs, and capture generation. |
| Common object metadata | A fingerprint-bound DSPOBJD provider reads saved QLIDOBJD field descriptors. Validated on V1R1 and V2R3, with V1R1 creation dates independently defined by its DSPFFD outfile. | Descriptions and attributes from general offline object headers, authoritative allocation size units, and creation-date formats on other releases. |
| Command interpretation | V1R1 QSYS38/ADDAJE F4 corroborated the three recovered top-level descriptors. V2R3 CRTDTAARA remains a second native reference. | Type, length, validation, or default location derived generally from saved definitions. |
| MI and emulator observation | Historical V2R3 program identity checks and native CISC object-range reads remain verified. V1R1 cold IPL now provides change evidence for conflict classifications. | Live MI receiver/authority checks and the authoritative storage-directory root. |
| Generic formats and views | Saved physical-file formats decode DSPOBJD and DSPFFD rows. The same launcher components render *FILE, *DTAARA, *JOBD, *DEVD, *CMD and *MSGF providers. | Format-discovery and semantic linkage across additional releases, display schemas, and unsupported encoded values. |

## Exact reproduction of the 3,779 conflicts

The fixture is the user's configured B10 V1R1 machine. Units 1 and 2 use
`native-d1.hda` and `native-d2.hda`. The third configured image was included
for the full-count reproduction. Each image holds 616,392 logical sectors.
Managed origins are 64 on unit 1 and 2,112 on units 2 and 3.

| Selection | Libraries | Objects recovered | Extents withheld |
| --- | ---: | ---: | ---: |
| Original three-unit configuration | 44 | 11,459 | 3,779 |
| The two requested native images | 44 | 11,409 | 2,978 |
| Disposable three-unit clone after a clean IPL and power-off | 44 | 11,459 | 3,188 |

The original conflicts form 247 groups. There are 204 groups within one
unit and 43 spanning multiple units. All are equal-interval single-page
candidates. The high address byte is `C0` on 3,775 and `A0` on four.
There are 1,803 zero payloads and 3,404 candidates adjacent to another
physical sector claiming the same virtual address on the same unit. The
longest such run has 57 sectors. Multiple rows with the same address have
different payloads and pointer controls.

The clean control removed 591 of the overlapping location/address pairs.
The remaining 3,188 were a subset of the initial 3,779. All four `A0`
candidates persisted. The 775 direct member QDDS references and 255 QDDSI
references examined in the original recovered inventory fell outside these
single-page conflicts. The named `MSICKBERT/QCLSRC(INIT)` member opened
from the two requested images and yielded 13 source lines.

The repeated same-unit addresses, empty pages and clean-IPL changes support
a stale or reusable paging-record interpretation for much of the `C0`
population. The extent scan recognizes plausible sector tags, so repeated
relative-record tags can enter its candidate set even when the guest's
current allocation directory would reject them. These observations leave
allocation ownership unresolved. IBM's System/38 VMC documentation
distinguishes permanent and temporary directory entries and describes sector
header recovery as a reconstruction process. The CISC AS/400 release must
be checked independently before importing a System/38 address-bit rule.
See [IBM VMC storage management, pages 7-7 through 7-10](https://bitsavers.computerhistory.org/pdf/ibm/system38/SY21-0889-5_IBM_System_38_Vertical_Microcode_Logic_Overviews_and_Component_Descriptions_6th_ed_198509.pdf#page=120).

A configured-set audit includes the following qualified member check.

```sh
python3 tools/media_lab.py disk-audit --vm /path/to/b10-v1r1-test \
  --member 'MSICKBERT/QCLSRC(INIT)'
```

Use `--images /path/to/native-d1.hda /path/to/native-d2.hda` for the two-unit
comparison. The audit describes headers, group counts, unit locations and
image hashes. It omits payloads and contains no rule that selects a winner
from duplicate mappings.

On the verified V1R1 clone, **STRSST → Work with disk devices → Display disk
configuration** showed ASP 1 and all three 6100-015 units. Native serials
matched the saved DCT on all units after normalization. The saved table
bytes matched before and after the experiment. The V1R1 screen uses
**F12**, then options 5 and 71 to leave the service menus. The support pack
verifies guest power-off after collecting the display. `storage-catalog`
produces a fingerprint-bound configuration catalog for that kept checkpoint.
Attach it from Disk set to see separate native and chassis columns.

On a second disposable copy, a CISC read/write watch on the largest
`C0` group address logged ten real-memory frame mappings, 1,792 read hits,
and 871 write hits during a normal IPL and shutdown. One of the two watched
`A0` addresses produced 25 read and 98 write hits. The other produced no
hits in that run. Reproduce with a loopback CISC debugger, one
`wa ADDRESS 512 rw log` command per selected address, and the V1R1
control pack. The logger measures live virtual memory accesses. Identifying
the corresponding guest-selected disk extents requires independent DASD
trace and directory correlation.

## Common metadata without new per-family storage decoders

On the V1R1 clone, native DSPOBJD created a 399-byte QLIDOBJD outfile
projecting five objects across three families in the test library. The
saved descriptor decoder read names, types, attributes, and descriptions
through the normal database record reader. A second native DSPFFD run
wrote the format description to a QWHDRFFD outfile, which the same reader
opened. DSPFFD independently identified ODOBAT as object attribute,
ODOBTX as text description, ODCDAT as MMDDYY creation date, and ODASP as
ASP number in the V1R1 format. The existing V2R3 DSPOBJD experiment
provides a different saved layout with the same field-name interface.
Only the V1R1 date encoding is enabled for calendar presentation.

`description-catalog CHECKPOINT 'QGPL/ZQMETADATA(ZQMETADATA)' NEW.json`
projects allowlisted fields. For V2R3 QCOW2 supply `--native-reader` as for
the audit. Catalog loading requires the exact set of image fingerprints.
Offline listings still offer recovered identity, primary mapped bytes,
member descriptions, saved entry counts, record length, and backed record
format names. Primary mapped bytes are the recovered primary segment's
extent footprint. A full allocation size needs its own validated source.

For native command prompting, the V1R1 pack opened QSYS38/ADDAJE with F4.
The screen displayed subsystem description, job name and job description
in the order of the offline SBSD, JOB and JOBD descriptors. It also showed
qualified-library subfields, a *LIBL subsystem-library default and a
*SBSD job-description default. These observations corroborate the prompt
interface. They leave the locations of generic default and nested
descriptor definitions open. Program identity, verified native receivers,
and object storage semantics remain separate evidence.

## Reproducibility and review

The five V1R1 QA packs in `research/media-lab` cover a cold control,
configuration display, command prompting, the metadata outfile and
the separate format-description outfile. Stage the V1R1 B10 with
`media_lab.py stage`, set `SOLSTICE_LAB_USER` for the disposable guest,
and run the native QA pack with `--from` set to the parent containing
`baseline`. The format-description run starts from a freshly staged
copy of the retained metadata checkpoint. Validated runtime was Solstice
`d09b56a`. Checkpoint tools verify the final guest power-off. Raw outputs,
catalogs and the guest's extracted source belong in private lab storage.

The launcher tests exercised both B10 source members, tab switching,
search in the current member, two lossless exports, and unchanged source
signatures and fingerprints. With the library and file branches expanded,
switching between sibling members took one selection. The previous
workspace needed Parent plus a selection to switch from an open member.
Opening an already pinned member uses one tab click. Native Qt screenshots
use synthetic data. The [launcher guide](https://github.com/peclark1/solstice-vm-launcher/blob/feature/media-explorer-workspace/docs/DISK_EXPLORER.md)
contains the review views and setup.

Remaining research is centered on disk paging and persistent object
semantics. The next discriminating experiments are a V1R1 non-system ASP
with observed SST assignments, independently corroborated unit-local disk
identification, a restored SMVT/static-directory trace, and access to a
historical MI/API receiver on a disposable guest. These gates remain
necessary before allowing the browser to resolve conflicting allocation
candidates automatically.
