# CISC AS/400 MULIC recovery: F04 disk → tape → disk

**Research milestone, 2026-12-30 — PASS (Solstice Restore LIC and exact disk round trip).**

This experiment was prompted by a community recovery question: can a Model-Unique Licensed
Internal Code (MULIC) installation tape be reconstructed from an existing CISC
AS/400 load-source disk? We recovered the installed header and candidate
horizontal control-store microcode from Mark's F04 archival image, constructed
a minimal standard-labeled SIMH tape, supplied it to an OS/400 V2R3 Restore LIC
on a blank Solstice F04, and verified every restored byte against the source.

This is the original research milestone, now complemented by the [standalone MULIC extractor and second-disk evidence](MULIC_EXTRACTOR.md). It is not a GUI/browser export feature.
Neither the archival IBM disk images, IBM microcode, nor the reconstructed
tapes are included in this repository.

## Source evidence and layout

The source raw disk is 1,004,257,800 bytes: 1,931,265 physical 520-byte
sectors. Each sector comprises an eight-byte storage header followed by
512 bytes of data. The unit descriptor at LBA 32 gives relative page zero
at LBA 0x40 and segment-directory page 0x24300 (LBA 0x24340).
The recovered segment directory contains SID 0x8A00 at directory offset
0x7F40 and SID 0x8800 at offset 0x7F60.

| Component | Segment ID | Physical LBA (decimal) | Physical LBA (hex) | Payload |
|---|---|---:|---|---:|
| Install table | 0x8A00 | 148496–148511 | 0x24410–0x2441F | 16 pages |
| Installed MULIC VPD header | 0x8A00 | 148500 | 0x24414 | 512 bytes |
| Candidate control store | 0x8800 | 143680–143807 | 0x23140–0x231BF | 65,536 bytes |

The control-store extent is contiguous and bounded by zero sectors in the
original disk; all 128 sectors have the expected SID. The directory and
actual sector tags independently corroborate the extent. Strip the
eight-byte sector headers, not any bytes within the 512-byte data pages.
Preserve all data bytes in original order.

The installed VPD header at install-table page 4 has these observed fields
(offsets are relative to the 512-byte data page, not the physical sector):

| Offset | Length | Meaning / observed value |
|---|---:|---|
| 0x00 | 4 | Big-endian total file length: 0x10200 (66,048) |
| 0x04 | 4 | Big-endian body length: 0x10000 (65,536) |
| 0x19 | 3 | EBCDIC VPD marker (E5 D7 C4) |
| 0x1C | 4 | Control-store load ID 818000E1 |
| 0xD8 | 4 | EBCDIC processor feature 2534 |
| 0xDC | 1 | Observed zero separator |
| 0xDD | 3 | EBCDIC model F04 |

The header's embedded build timestamp reads 1991-07-23 07:36:57; its
original 512 bytes are retained, including unclassified fields.

All 8,192 aligned eight-byte words in the 64 KiB candidate body begin and
end with FF. That pattern also occurs on genuine F10/F20 tapes in a
reference collection supplied for this research. At corresponding word positions, the F04 candidate
shares 57.57% of words with F10 and 62.40% with F20. Other reference tape
bodies (where 64 KiB is available) show B40 50.17%, B50 49.34%, E60/F70
0% identical aligned words. This is supporting format evidence, not an
authentic F04 tape comparison. No reference-tape bytes were copied or
substituted. There is no zero-filled synthetic control store in the
recovered payload.

## Reconstruction and tape framing

The original 512-byte header is followed by the 65,536-byte body,
for 66,048 data bytes total. All four records are copied from the disk:

| Record | Decimal length | Hex length |
|---|---:|---:|
| VPD header | 512 | 0x0200 |
| Body 1 | 24,576 | 0x6000 |
| Body 2 | 24,576 | 0x6000 |
| Body 3 | 16,384 | 0x4000 |

This record layout matches that of the 64 KiB model-specific files on
genuine reference reels. A new standard-labelled single-file tape uses
80-byte CP037 labels (VOL1/HDR1/HDR2, file data, EOF1/EOF2), with the
file identifier in HDR1/EOF1, undefined-format HDR2/EOF2, proper EOF1
data-block count (4), and SIMH framing:

```text
VOL1 | HDR1 | HDR2 | TM
512 | 24576 | 24576 | 16384 | TM
EOF1 | EOF2 | TM | TM
```

Each record is prefixed and suffixed with its little-endian 32-bit
length; every tape mark is a zero 32-bit length. All records are even
length, so no padding is needed for this reel. The reconstructed
container is 66,536 bytes; the Tape File Browser parser verified nine
records, four tape marks, exact label names, and all four payloads
on read-back.

Two variants were generated:

| Variant | External file identifier | Internal header | Test status |
|---|---|---|---|
| Historical-identity recovery candidate | QFILEMCD.2534.F04 | 2534 / F04 / 818000E1 | Payload verified; not yet IPL-tested |
| Solstice compatibility label test | QFILEMCD.2584.F04 | Same unchanged 2534 / F04 / 818000E1 | Restore LIC and disk round trip passed |

At the time of the test Solstice's F04 model declaration borrowed feature
2584 from the F02. The 2584 variant is explicitly an artificial label
alias for that configuration (volume labels also differ). The *entire*
original IBM header and body remain identical between variants.
The accepted 2584 test does not independently establish that the 2534
label would have failed on that same configuration. See Solstice's
[model configuration](https://github.com/solstice-project/solstice/blob/main/crates/solstice-system/src/config.rs)
and [B10-specific stand-in reel implementation](https://github.com/solstice-project/solstice/blob/main/crates/solstice-media/src/mulic_standin.rs)
for related behavior; the latter uses a synthetic zero body, unlike this recovery.

## V2R3 installation and independent round-trip evidence

A fresh V2R3 F04 VM created in the launcher reached SRC A602 6051, the
MULIC tape request. The 2584 compatibility reel was mounted. Restore LIC
accepted it and the system IPLed to the **IPL or Install the System**
menu. The user supplied both new QCOW2 DASD images while the remaining
OS installation was being completed.

The QCOW2 v3 images were read without modification by resolving the
64 KiB virtual clusters via L1/L2 mapping. Images had no backing file,
encryption or unsupported incompatible features; unmapped/zero
clusters were read as zeros, and unsupported entry bits and out-of-range
cluster offsets were rejected. Each decoded virtual disk was exactly
1,004,257,800 bytes. All virtual sectors were scanned for aligned
header/body anchors and segment identifiers. The matching extent was
read, its eight-byte physical sector headers stripped, and its data
directly compared with the original raw disk. The SIMH file was also
independently re-read using the Tape File Browser parser.

| Component | Original LBA | Restored LBA (dasd0) | Compared bytes | Different bytes |
|---|---:|---:|---:|---:|
| VPD header | 148500 | 148500 | 512 | 0 |
| Control store | 143680–143807 | 143680–143807 | 65,536 | 0 |
| **Total** | | | **66,048** | **0** |

The restored extent contains 128 consecutive SID 0x8800 sectors; the
install table contains 16 SID 0x8A00 sectors. No additional aligned runs
of either SID or matching anchors were found on the load-source image;
no corresponding runs or anchors were found on the second disk.
The restored addresses exactly match the original addresses. This is
a byte-for-byte disk → tape → disk round trip, not merely an accepted
tape mount or a successful prompt transition.

### Reproducibility hashes (SHA-256)

The following hashes identify the archived test inputs and outputs,
without distributing their contents:

| Artifact | SHA-256 |
|---|---|
| Original raw source disk | `49e4e989fcc6732ffb21bd0d0a610ffcf9afd582d5cd84e3af8f02ccc8593898` |
| Header, original/tape/restored | `1c535ffb4a656ba78d62822c283c7214798c45b8cf49527efb4ab177f74c4885` |
| Body, original/tape/restored | `ed652e36735c678f4fa0cbdeb9572a2260ca4a1fe1e090c6e2f8c18a424d46f4` |
| Header + body, original/tape/restored | `311e50fac10ffbc8a19b524ad39e8cdb045113cebb9656e7a7b7f10f5129ba5b` |
| 2534 reconstructed TAP | `468b5bb3b900af9f241acaa2531751f3420712219a0d8c0b64e413fb3a77532c` |
| 2584 compatibility TAP | `eb6e539d98258de6cbf3b88563f80aa6d64e765465d375f1c9c6fa5c1456ce69` |
| New load-source QCOW2 container | `eb6a515444fdcee38d01e11c351b44cf2018ac2d60597293676e55d7773a6762` |
| New load-source virtual disk | `cdf4a5e2b321bd453ea9e2ca77443316b3c09e0823ee57e0c6a14e428cd9f091` |
| New second QCOW2 container | `de31951e7407ab4351e94f6d0fe3e9073e43fb066a2bad98a3977745b79d3387` |
| New second virtual disk | `31b823a29785ccab2cc0f319ba43ff19b2ef4137184e739e625a7c77d5e92e09` |

## Limits and follow-up implementation

- This result establishes a successful F04 Restore LIC round trip in
  Solstice, **not** an independently verified physical-hardware IPL.
  Solstice does not execute the horizontal control-store words.
- The reconstructed reel is not a bit-exact replication of the
  original IBM reel: no original QFILEMCD.0000.F04 initialization file,
  manufacturing records or original labels were available or recreated.
- The F04 SID/LBA mapping and header fields are empirically confirmed
  for the tested disk pair. Do not assume fixed addresses, extents,
  or the same microcode size on other CISC releases/models.
- A fresh install with an F04 declaring processor identifier 2534 has not been tested: Solstice's runtime rejects that configuration before IPL. The compatibility-label result stands; any change to the emulator's hardware definition needs independent physical VPD or hardware-resource evidence. See the second disk's differing embedded identifier in [the extractor notes](MULIC_EXTRACTOR.md).
- The standalone extractor now uses the unit descriptor and segment
  directory, independently corroborates sector tags, validates lengths,
  rejects gaps and ambiguous candidates, reports provenance and SHA-256,
  and exports to a new tape with read-back verification. Future browser
  integration should reuse this code, never silently relabel or fill missing
  microcode. Label aliases must be explicit and separate.
- Investigate generalization to other legitimate load-source images;
  keep source data read-only, use synthetic fixtures in CI, and
  preserve a physical-hardware-validation boundary.
