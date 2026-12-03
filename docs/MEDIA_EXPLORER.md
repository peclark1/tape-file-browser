# AS/400 Media Explorer storage API

The Solstice VM Manager Disk Explorer uses the existing CISC recovery engine.
The command-line and Guided 5250 browsers retain their original entry points.

## Session API

`as400_media.API_VERSION` is 1. These imports use the Python standard library
and the existing DASD modules. They can be used in a headless process.

```python
from pathlib import Path
from as400_browser import Browser
from as400_media import DiskSet, DiskSpec

specs = [DiskSpec("1", Path("/archive/unit1.hda")),
         DiskSpec("2", Path("/archive/unit2.qcow2"))]

with DiskSet(specs, native_reader=Path("/build/dasd-read-stream")) as disks:
    inventory = disks.index()
    browser = Browser(disks)
    for library in inventory.libraries:
        print(library.name, disks.provenance(library.segment))
```

Wrap the session in `as400_disk_container.reserve_vm(vm_dir)` for a configured
VM. Hold that lock before reading chassis configuration and for as long as the
session is open. Archive selections must consist of images from the same system.
A missing declared unit yields a disk row with an explicit issue. A lock,
dirty header, unsettled overlay, nonintegral sector size, or unsupported
container aborts the open. Only canonical, single-link regular files are
accepted. Linux readers need permission to create and remove Solstice's
disk reservation sidecar. An existing stale Solstice lock is preserved while
the reader takes the stale takeover reservation.

`progress(message, percent)` receives a percentage or `None` for an
indeterminate stage. `cancelled()` is polled during indexing and content
operations. A large source preview is capped at 5,000 saved entries; export
reads the supported member content separately. A cancellation raises `Cancelled`. Callers should put the session
behind a single worker and close it through its context manager. The session
holds its read-only descriptors, source fingerprints and disk reservations
until it is closed.

The container layer opens image bytes read-only. It uses Solstice's native
QCOW2 implementation for exact logical capacity, dirty-state checks and sparse
allocation. The helper writes a new private sparse raw view, which the session
removes on close. QEMU's `qemu-img convert` is a fallback for 512-byte-aligned
virtual capacities only. Its reported logical size truncates the last eight
bytes of a real 6104-030 image. A missing native helper stops that open.
Backing files, external data files, dirty images and overlay folds are
outside the supported read path. Internal QCOW2 snapshots are not selected
by the explorer. It reads the current image.

## Evidence model

- Per-unit sector headers establish geometry and a managed storage origin.
  Extent candidates retain their disk unit, physical sector and virtual address.
- Recovery joins extents in virtual order across opened disks. The compatibility
  `start_lba` in the combined inventory is an internal coordinate. Present
  `disks.location(lba)` or `disks.provenance(segment)` to reconstruct physical
  addresses. An overlap is withheld with its original physical origins.
- A recovered primary has a complete observed base segment. Other segments
  belonging to that object can still be absent. An unresolved directory
  entry is a separate evidence type. EPA and directory corroboration are
  available independently. Shared library names are labelled with each
  recovered context address. Browse and bulk export use the corresponding
  full EPA context pointer when the library name alone is ambiguous.
- File format references expose saved name and address occurrences. The caller
  explicitly picks a schema, and the record-length guard bounds its
  application. `Browser.reader()` exposes bounded 50-entry windows with saved
  statuses, including the ordinal-zero default.
- `Browser.source()`, `documents()`, `document()`, `journal_links()`,
  `search()`, `find_record()` and `export()` reuse the source, QDOC, journal
  and field decoders. Record decoding preserves unknown representations as
  diagnostics. The graphical client only exposes raw content from bounded
  supported decoders and excludes credential profile content.
- Export creates a new directory with SHA-256 of each source container,
  disk-set issues, extracted identity, encoding and limitations. Source pairs
  UTF-8 fixed columns with original CP037 record bytes and status in JSON.
  CSV and JSON expose records, and BIN stores entry status, record and suffix.
  These outputs are host extracts. The GUI has no save-object or writeback path.

## Coverage

| Format or family | Evidence |
| --- | --- |
| CISC V2R3, standalone and configured multi-unit | Real raw and QCOW2 workflow verification. The browser reports partial and overlapping storage. |
| CISC V1R1 and V3R1 | Real-image primary recovery yielded 44 and 46 libraries respectively. Specific format layouts remain individually evidence-gated. |
| CISC V2R1 | One corrected archive had whole 520-byte geometry but no independently corroborated CISC origin. |
| RISC V4/V5 when opened through VM configuration | Container and capacity inspection. No CISC object or IFS interpretation. |
| Raw with an incomplete final sector | Geometry refused. Keep a separately documented corrected archival copy. |
| Sparse QCOW2 v3 without external dependencies | Exact native access. Aligned virtual capacity also supports QEMU fallback. |
| ASDE/SMVT, IFS, unknown MI types | Forensic evidence only, reflecting the available decoders. |

## Development checkpoints

- Tape main audited at `20c841f`, launcher main at `642775e`, Solstice fork
  main at `4a44e0e`, upstream main at `d09b56a`. Worktrees use separate branches.
- [PRs #41–#49](https://github.com/peclark1/tape-file-browser/pulls) were reviewed
  as a stack. The tested convergence point is #49 `a9ac9b2`, which includes
  #41 and #43–#48, plus a reviewed integration of the binding and EPTAB work
  from the independently stacked #40 and #42. It retains developer-facing
  Guided object workflows alongside the GUI. The EPTAB/COSD semantics and
  JOBSCD/SQLPKG hypotheses remain bounded by their own validators.
- [PR #10](https://github.com/peclark1/tape-file-browser/pull/10) supplies
  [storage-directory evidence](AS400_ASDE_RESEARCH.md). Its bootstrap probes
  remain on the research branch. QDDSI improvements previously developed
  there were integrated via PRs #11–#13. The permanent directory root is
  still unconfirmed.
- PR #8 is superseded by the merged DASD TUI in #9. PR #15 is an independent
  command-keyword exploration with user-facing workflow overlap in #19–#20.
  PRs #1 and #2 concern tape formats. No tape PR is needed to open disks.
- Launcher #43/#44 are separate remote-media and Windows draft work.
  Solstice fork #1/#4 cover CISC LAN, #2 System/38 tape, #6 CISC IPL
  diagnostics and #7 B10 geometry. The explorer consumes the current upstream
  storage API. It adds a read-only native adapter without changing emulator
  runtime or guest write behavior.

See [the research lab](MEDIA_RESEARCH_LAB.md) for experiments and validation.
