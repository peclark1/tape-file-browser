"""Headless AS/400 Disk Explorer API. See docs/MEDIA_EXPLORER.md."""

from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass, replace
import hashlib
import io
import os
from pathlib import Path

from as400_dasd import DASDImage, ObjectInventory, ScanResult, SECTOR_SIZE, SegmentRecoveryResult
from as400_disk_container import DiskSpec, logical_disk, signature


API_VERSION = 1


class Cancelled(Exception):
    """An indexing or content operation was cancelled."""


@dataclass
class DiskUnit:
    spec: DiskSpec
    sector_count: int = 0
    container: str = ""
    issue: str = ""
    scan: ScanResult | None = None
    source: int = -1
    logical: int = -1
    initial: tuple = ()
    base_lba: int = 0
    sha256: str | None = None


class UnitStream(io.RawIOBase):
    def __init__(self, disk_set, unit=None):
        super().__init__()
        self.disk_set = disk_set
        self.unit = unit
        self.position = 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=io.SEEK_SET):
        if whence == io.SEEK_CUR:
            offset += self.position
        elif whence == io.SEEK_END:
            sectors = self.unit.sector_count if self.unit else self.disk_set.sector_count
            offset += sectors * SECTOR_SIZE
        elif whence != io.SEEK_SET:
            raise ValueError("Invalid seek origin")
        if offset < 0:
            raise ValueError("Negative byte offset")
        self.position = offset
        return offset

    def readinto(self, buffer):
        if self.unit is None and self.position >= self.disk_set.size:
            return 0
        disk = self.unit or self.disk_set.unit_for_lba(self.position // SECTOR_SIZE)
        offset = self.position - (0 if self.unit else disk.base_lba * SECTOR_SIZE)
        count = min(len(buffer), disk.sector_count * SECTOR_SIZE - offset)
        if count <= 0:
            return 0
        data = os.pread(disk.logical, count, offset)
        if len(data) != count:
            raise ValueError(f"Short read on disk unit {disk.spec.unit}")
        buffer[:count] = data
        self.position += count
        return count


class LogicalUnit(DASDImage):
    """Legacy sector scanner backed by a logical disk rather than a host file."""

    def __init__(self, disks, unit):
        self.disks = disks
        self.unit = unit
        self.path = os.fspath(unit.spec.path)
        self.sector_count = unit.sector_count

    def _open(self):
        return io.BufferedReader(UnitStream(self.disks, self.unit), buffer_size=1024 * 1024)

    def _checkpoint(self):
        self.disks._checkpoint()


def overlap_groups(extents):
    """Yield connected sets of virtual intervals, including singletons."""
    ordered = sorted(extents, key=lambda extent: extent.virtual_address)
    group = []
    end = -1
    for extent in ordered:
        if extent.virtual_address > end:
            if group:
                yield group
            group = []
        group.append(extent)
        end = max(end, extent.virtual_end)
    if group:
        yield group


def partition_overlaps(extents):
    """Withhold every interval participating in a virtual overlap."""
    clean, ambiguous = [], []
    for group in overlap_groups(extents):
        (clean if len(group) == 1 else ambiguous).extend(group)
    return clean, ambiguous


class DiskSet(DASDImage):
    """System-wide physical catalog with per-unit scans and exact provenance."""

    def __init__(self, specs, *, native_reader=None, cancelled=None, progress=None,
                 semantic=True, release=None):
        self.units = [DiskUnit(spec) for spec in specs]
        if not self.units or len({unit.spec.unit for unit in self.units}) != len(self.units):
            raise ValueError("Select at least one image and use distinct disk-unit identifiers")
        self.native_reader = native_reader
        self.cancelled: Callable[[], bool] = cancelled or (lambda: False)
        self.progress = progress or (lambda _message, _percent: None)
        self.semantic = semantic
        self.release = release
        self.path = "AS/400 disk set"
        self.sector_count = self.size = 0
        self._resources = ExitStack()
        self._entered = False
        self._opened = []
        self._bases = []
        self.ambiguous = []
        self.inventory = None
        self.segments = None

    def __enter__(self):
        if self._entered:
            raise RuntimeError("Disk sets are single-use sessions")
        self._entered = True
        try:
            seen = set()
            for unit in self.units:
                self._checkpoint()
                path = unit.spec.path
                if path is None:
                    unit.issue = "No image configured"
                    continue
                try:
                    original = Path(path).absolute()
                    path = original.resolve(strict=True)
                    if original != path:
                        raise ValueError(f"Disk unit {unit.spec.unit} uses an aliased image path")
                except FileNotFoundError:
                    unit.issue = "Configured image is missing"
                    continue
                info = path.stat()
                if info.st_nlink != 1:
                    raise ValueError(f"Disk unit {unit.spec.unit} has multiple host links")
                identity = (info.st_dev, info.st_ino)
                if identity in seen:
                    raise ValueError("The same physical image is listed as more than one disk unit")
                seen.add(identity)
                (unit.source, unit.logical, size, unit.container) = self._resources.enter_context(
                    logical_disk(path, self._checkpoint, self.progress, self.native_reader,
                                 materialize=self.semantic))
                unit.initial = signature(os.fstat(unit.source))
                if unit.initial != signature(info):
                    raise ValueError(f"Disk unit {unit.spec.unit} changed while opening")
                unit.sector_count = size // SECTOR_SIZE
                unit.base_lba = self.sector_count
                self._bases.append(unit.base_lba)
                self._opened.append(unit)
                self.sector_count += unit.sector_count
                if unit.spec.expected_sectors and unit.sector_count != unit.spec.expected_sectors:
                    unit.issue = f"Configured geometry expects {unit.spec.expected_sectors:,} sectors"
            self.size = self.sector_count * SECTOR_SIZE
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *_exc):
        self.close()

    def close(self):
        self._resources.close()
        for unit in self._opened:
            unit.source = unit.logical = -1

    def _checkpoint(self):
        if self.cancelled():
            raise Cancelled()

    def _open(self):
        if not self.semantic:
            raise ValueError("This session has no semantic disk reader")
        # The combined stream is used for random reads of segment headers and
        # records. Per-unit sequential scans use their own larger buffer.
        return io.BufferedReader(UnitStream(self), buffer_size=8 * 1024)

    def unit_for_lba(self, lba):
        if not 0 <= lba < self.sector_count:
            raise ValueError(f"LBA {lba} outside the disk set")
        return self._opened[bisect_right(self._bases, lba) - 1]

    def location(self, lba):
        """Return (configured unit ID, physical sector within that unit)."""
        unit = self.unit_for_lba(lba)
        return unit.spec.unit, lba - unit.base_lba

    def assert_unchanged(self):
        for unit in self.units:
            if unit.source >= 0:
                if (signature(os.fstat(unit.source)) != unit.initial or
                        signature(Path(unit.spec.path).stat()) != unit.initial):
                    raise ValueError(f"Disk unit {unit.spec.unit} changed during inspection")
            elif unit.spec.path is not None and Path(unit.spec.path).exists():
                raise ValueError(f"Missing or closed disk unit {unit.spec.unit}; reopen the disk set")

    def fingerprints(self):
        """SHA-256 of each physical container, computed lazily for export."""
        self.assert_unchanged()
        for unit in self._opened:
            if unit.sha256 is None:
                self.progress(f"Fingerprinting disk unit {unit.spec.unit}", None)
                unit.sha256 = self._digest(unit.source, unit.initial[2])
        try:
            self.assert_unchanged()
        except (ValueError, OSError):
            for unit in self._opened:
                unit.sha256 = None
            raise
        return {unit.spec.unit: unit.sha256 for unit in self.units}

    def _digest(self, fd, size):
        digest = hashlib.sha256()
        for offset in range(0, size, 1024 * 1024):
            self._checkpoint()
            length = min(size - offset, 1024 * 1024)
            data = os.pread(fd, length, offset)
            if len(data) != length:
                raise ValueError("Short disk read while fingerprinting")
            digest.update(data)
        return digest.hexdigest()

    def duplicate_captures(self, candidates):
        """Check complete logical bytes only for images with matching samples."""
        self.assert_unchanged()
        matched = defaultdict(list)
        for unit in self._opened:
            if unit.spec.path not in candidates:
                continue
            self.progress(f"Checking disk unit {unit.spec.unit} for duplicates", None)
            fd = unit.logical if unit.logical >= 0 else unit.source
            length = unit.sector_count * SECTOR_SIZE if unit.logical >= 0 else unit.initial[2]
            matched[self._digest(fd, length)].append(unit.spec.unit)
        self.assert_unchanged()
        return tuple(tuple(group) for group in matched.values() if len(group) > 1)

    @property
    def issues(self):
        issues = [f"Unit {unit.spec.unit}: {unit.issue}" for unit in self.units if unit.issue]
        if self.ambiguous:
            issues.append(f"{len(self.ambiguous):,} virtual extents overlap and were withheld")
        if not self.semantic:
            issues.append("Semantic decoding is unavailable for this machine architecture or format")
        return issues

    def overlap_summary(self):
        """Describe conflicts without assigning ownership to a withheld copy."""
        counts = Counter()
        by_unit = Counter()
        for group in overlap_groups(self.ambiguous):
            units = [self.location(extent.start_lba)[0] for extent in group]
            by_unit.update(units)
            key = "within_one_unit" if len(set(units)) == 1 else "across_multiple_units"
            counts[key] += 1
            spans = {(extent.virtual_address, extent.virtual_end) for extent in group}
            counts["same_interval" if len(spans) == 1 else "partial_overlap"] += 1
        return {"groups": dict(counts), "withheld_by_unit": dict(by_unit)}

    def overlap_evidence(self):
        """Profile withheld candidates without selecting a copy or returning its payload."""
        self.assert_unchanged()
        prefixes, orders = Counter(), Counter()
        zero_pages, contiguous, longest = 0, 0, 0
        for group in overlap_groups(self.ambiguous):
            self._checkpoint()
            run = 1
            previous = None
            for extent in sorted(group, key=lambda item: item.start_lba):
                prefixes[f"{extent.virtual_address >> 40:02X}"] += 1
                orders[extent.pages] += 1
                if extent.pages == 1:
                    zero_pages += not any(self.read_sector(extent.start_lba).data)
                location = self.location(extent.start_lba)
                if previous and location == (previous[0], previous[1] + 1):
                    run += 1
                    contiguous += 1
                else:
                    run = 1
                longest = max(run, longest)
                previous = location
        self.assert_unchanged()
        return {"address_high_bytes": dict(prefixes), "extent_pages": dict(orders),
                "zero_single_page_payloads": zero_pages, "adjacent_sectors_in_group": contiguous,
                "longest_adjacent_run": longest}

    def index(self):
        """Recover bounded CISC storage and object evidence once per session."""
        self.assert_unchanged()
        if not self.semantic:
            self.segments = SegmentRecoveryResult([], [])
            self.inventory = ObjectInventory([], {})
            self.progress("Disk geometry ready", 100)
            return self.inventory
        candidates = []
        scanned = 0
        for unit in self._opened:
            percent = -1

            def progress(sector):
                nonlocal percent
                next_percent = 100 * (scanned + sector) // self.sector_count
                if sector == unit.sector_count:
                    self.progress(f"Checking storage headers on unit {unit.spec.unit}", None)
                elif percent != next_percent:
                    percent = next_percent
                    self.progress(f"Scanning disk unit {unit.spec.unit}", percent)

            unit.scan = LogicalUnit(self, unit).scan(progress=progress)
            if unit.scan.origin is None:
                unit.issue = (unit.issue + ". " if unit.issue else "") + "No corroborated CISC storage origin"
            candidates.extend(replace(extent, start_lba=extent.start_lba + unit.base_lba)
                              for extent in unit.scan.permanent_candidates)
            scanned += unit.sector_count
        self.progress("Recovering segments and library directories", None)
        clean, self.ambiguous = partition_overlaps(candidates)
        scan = ScanResult(self.path, self.sector_count, 0, 0, 0, None, 0, None,
                          permanent_candidates=clean)
        self.segments = self.recover_segments(scan)
        self.inventory = self.recover_objects(scan, self.segments)
        self.assert_unchanged()
        self.progress("Index ready", 100)
        return self.inventory

    def provenance(self, segment):
        return tuple((*self.location(extent.start_lba), extent.pages, extent.virtual_address)
                     for extent in segment.extents)
