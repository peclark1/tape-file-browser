# AS/400 MULIC Extractor 0.1.3 (experimental)

Recover installed model-unique licensed internal code from a CISC AS/400
load-source disk and build a single-file, standard-labeled SIMH tape image.

This is a standalone, dependency-free Python 3.10+ command-line utility for
Windows, macOS and Linux. No IBM code, disk images or tape files are included.
Use images you are authorized to access, and keep backups.

## Start here

From the repository root (no installer needed), or copy just [mulic_extract.py](../tools/mulic_extract.py) elsewhere and run it there. First decompress any ZIP containing your disk image.
The input must be a raw disk dump with 520-byte physical sectors (8-byte
storage header plus 512-byte data). Do not use a 512-byte sector dump,
a tape image or a live system's disk device.

Inspect without creating anything:

    python3 tools/mulic_extract.py loadsource.hda

If the output identifies the expected machine, create a new tape:

    python3 tools/mulic_extract.py loadsource.hda --expect-model F04 -o mulic.tap

On Windows use `py -3` instead of `python3` if appropriate. The --expect-model
option is optional, but strongly recommended for recovery work. Change F04 to the model actually recorded in the recovered header, which
may differ from the chassis designation (see Patrik's disk below). If copying the script alone outside this repository, omit the tools/ prefix from the example commands. The generated file identifier is derived from the original
header; no model or feature override is available in this version.
Use --volume ABC123 if a particular volume serial is needed.

For a QCOW2 image, first convert a copy to raw using qemu-img, then inspect
the raw image; conversion is not handled by this utility. A successful run
returns JSON with the recovered metadata, source LBAs, payload hashes and
(if exporting) generated tape SHA-256 and verified record sizes.

The source must be a regular disk image file and is opened read-only. No existing output file may be overwritten.
If the utility fails, do not create a tape by guessing offsets or replacing
missing bytes; share the error and disk format information for investigation.

## Implementation and evidence

- Read LBA 32's unit descriptor (observed CISC layout).
- Resolve the relative segment directory, including unused zero pages.
- Find directory entries 0x8A00 (install table) and 0x8800 (control store);
  independently scan for matching aligned physical sector tags.
- Require a single contiguous extent for each, matching its directory pointer.
- Locate a unique VPD header, confirm embedded model/feature, length and load ID.
- Require 32 KiB or 64 KiB complete contiguous VPD-declared body; reject uniform
  payload, zero-filled data pages inside the payload, conflicting tags and
  ambiguous headers. A longer tagged allocation is accepted only when **every**
  data byte after the declared body is zero (P03 evidence below). Never trim
  zeros inside the VPD-declared payload.
- Report the FF-edge word count (format evidence; not a universal requirement).
- Copy the complete 512-byte header and body byte for byte. Generate new
  CP037 VOL1/HDR1/HDR2 and EOF1/EOF2 labels, splitting the body into 24 KiB
  blocks and a final remainder. Verify the written tape by parsing its SIMH
  record boundaries, labels and marks and comparing every payload byte.
- No synthesis, gap filling or relabeling of the recovered processor identity.

The tool supports the layout observed in the F04 source, not all CISC disk
formats. Reconstructing a full IBM distribution reel (including any original
initialization files or manufacturing labels) is outside its scope.
The 32 KiB body path has synthetic unit-test coverage; it is not demonstrated
on a real disk. The P02 and P03 ID 6 archives described below match this same layout, but
physical IPL/restore compatibility has not been validated. Other machines
may still use different layouts or VPD fields.
Passing structural checks is not proof of executable microcode integrity or
physical hardware compatibility; an actual restore test is still required.

## Regression evidence

Real archival F04 source (Mark's disk): automatic recovery produced feature
2534, model F04, load ID 818000E1, VPD LBA 148500, body LBA 143680–143807,
and the following previously verified payload SHA-256 values:

    source  49e4e989fcc6732ffb21bd0d0a610ffcf9afd582d5cd84e3af8f02ccc8593898
    header  1c535ffb4a656ba78d62822c283c7214798c45b8cf49527efb4ab177f74c4885
    body    ed652e36735c678f4fa0cbdeb9572a2260ca4a1fe1e090c6e2f8c18a424d46f4
    joined  311e50fac10ffbc8a19b524ad39e8cdb045113cebb9656e7a7b7f10f5129ba5b

The new reel has records 512, 24576, 24576, 16384 bytes and a 66536-byte
SIMH container. Generated tape labels (including volume and date) may differ
from the earlier experimental reel, so use payload hashes for comparison.
### Second real disk — Patrik's P02-sourced SCSI ID 6

The disk's reported physical capacity is 2,019,430 sectors; the unit descriptor
ends at LBA 2,015,232 (exclusive). The remaining 4,198 sectors are entirely
zero. Version 0.1.1 accepts that zero-only padding but rejects nonzero data
beyond the declared extent. The exact same MULIC LBAs and SID layout as the
F04 were identified automatically. The header's own EBCDIC fields identify
2583 / F04, not P02; the build date is 1992-11-06 00:42:01 and load ID is
818000E1. The 64 KiB control-store body matches Mark's F04 in every byte.
The 512-byte headers differ at 22 bytes. Both disks were re-exported using
version 0.1.2 and independently parsed with Tape File Browser; each source's
whole-image SHA-256 was unchanged before and after the test. Output uses QFILEMCD.2583.F04,
the embedded identity, without changing the payload. This does not establish
what label the physical P02 requests, nor that the model field is always the
physical chassis. IBM Advanced Series Handbook GA19-5486-12, printed p. 25,
documents performance equivalence of the 9401 P02 and 9402 F04.

The physical feature-to-model mapping remains unresolved. IBM's later
*AS/400 CISC System Builder* (REDP0042, printed p. 111) lists marketing
feature/CCIN 2534 for E25, 2583 for F25, and 2586 for F04. That table does
not match the two embedded MULIC identifiers, so it is not safe to infer
a physical processor feature from these recovered fields alone. Capturing
physical VPD/resource-list information or an original model-specific tape
would help resolve the distinction. No claim that the F04 hardware feature
must be 2534 or the P02 hardware feature must be 2583 is made here.

    source  7cb20c8a445999f61ad71a6b2f8cb834bd055d039d68263df42f345948372b98
    header  34e1affbdd7ceaec1e9ec5c64a6cccbb65a3c7144c0cbff35cc25557be086640
    body    ed652e36735c678f4fa0cbdeb9572a2260ca4a1fe1e090c6e2f8c18a424d46f4
    joined  f764c6720c8862da2071f040f3eb6ceb410ee81bfa1b3ddb11eb9dbb24daefa5

The earlier F04 2584 compatibility-labeled tape completed a Solstice V2R3
Restore LIC round trip; the historical 2534 label from this tool has not been
IPL-tested. Solstice does not execute the horizontal control store.

See [the F04 recovery, tape framing and round-trip research notes](F04_MULIC_RECOVERY.md).

Run the included synthetic regression suite:

    python3 -m unittest discover -s tests -p "test_mulic_extract.py" -v

The 23 focused synthetic tests passed locally. The suite also opens the synthetic generated reel using the independent Tape File Browser parser. It contains no IBM microcode. Its artificial P02 identity does not
imply the real P02 has feature 2534 or that we have tested a physical P02 IPL.

Version 0.1.2 adds explicit regular-file and QCOW2 rejection and repository-parser compatibility testing. The recovery algorithm and generated payload are unchanged from 0.1.1.

### Third real disk — Patrik's P03-sourced SCSI ID 6

Version 0.1.2 rejected this disk because SID 0x8800 occupies **256** contiguous
520-byte tagged sectors, while the original 512-byte VPD header declares
65,536 body bytes (128 data pages). Independent inspection of each page found
exactly 128 populated pages followed by 128 entirely zero data pages. The
extra pages still carry the same SID: this is allocation padding, not a
second control-store body, and not a reason to export 128 KiB of microcode.

| Item | Mark F04 | Patrik P02 ID 6 | Patrik P03 ID 6 |
|---|---|---|---|
| Embedded feature / model | 2534 / F04 | 2583 / F04 | 2031 / 00E |
| Load ID | 818000E1 | 818000E1 | 84800015 |
| Embedded build timestamp | 1991-07-23 07:36:57 | 1992-11-06 00:42:01 | 1994-01-03 13:37:22 |
| VPD LBA | 148500 | 148500 | 148500 |
| Body LBA range | 143680–143807 | 143680–143807 | 143680–143807 |
| Tagged allocation pages | 128 | 128 | 256 |
| Verified zero suffix pages | 0 | 0 | 128 |
| VPD-declared body bytes | 65536 | 65536 | 65536 |

The P03 unit descriptor ends at LBA 3,842,048 (exclusive); physical capacity
is 4,204,913 520-byte sectors. The 362,865 additional physical sectors are
verified zero independently of the control-store allocation padding.
All 8192 aligned eight-byte words within the declared 64 KiB body have
FF edges; 5129 of 8192 match the F04 body at corresponding offsets.
The P03 body is distinct from the F04/P02 body.

The observed model-like identifier at VPD +0xDD is literal EBCDIC **00E**,
not the physical chassis designation P03. This exact additional spelling is
accepted; arbitrary unknown model-like identifiers are still rejected.
The original feature string is 2031 and load ID is 84800015.
IBM's later CISC System Builder (REDP0042, section 3.8) also lists 2031 as
a Model 200 processor feature; this alone does not establish any P03-to-200
hardware equivalence or prove which tape file name the P03 firmware requests.

The reconstructed candidate uses the original embedded identity
`QFILEMCD.2031.00E`. Neither its 512-byte VPD nor 65536-byte body was modified.
The tape contains four data records (512, 24576, 24576, 16384), five labels,
four tape marks and 66,536 container bytes. Independent Tape File Browser
read-back verified all payload bytes, the record and tape mark counts, and
the HDR1 file ID. A physical Restore LIC/IPL test and an original P03 reel
comparison remain outstanding.

    source  45e980af550b3d8a021d3cfb67f88fc7f0bce5d11e7e5f009a2ca6e90d9cb890
    header  7fb52e725d69198ac27cbee17b6c4cf304ed83855f37f70426fdfb160e73d359
    body    967809704876a991af5c475e739102c29e768a1a7b83f1fd1abc23c7f7c36517
    joined  40abfd7c23f43f00043642169ad8d6fa6b3a4ee642e55766c82c7821c0701d95

Inspect and export using the embedded identifier:

    python3 tools/mulic_extract.py p03-original-install-id6.hda
    python3 tools/mulic_extract.py p03-original-install-id6.hda --expect-model 00E -o P03-mulic.tap

Use the archival copy, never a live disk. Version 0.1.3 additionally reports
the allocated last LBA, allocated sector count and verified zero-padding
sector count separately from the VPD body range. The synthetic suite adds
positive over-allocation coverage and rejects nonzero extra pages, truncated
extents and unknown model identifiers. All three real input payload hashes
match their independently calculated reference values with 0.1.3.
