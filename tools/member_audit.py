#!/usr/bin/env python3
"""Read-only evidence for missing physical-file members.

Use stopped VM disks or a consistent archive set. Do not infer live
membership from raw names; stale pages may still contain matching bytes.
"""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from as400_browser import Browser
from as400_dasd import EPAHeader, SegmentGroupHeader, SECTOR_SIZE, HEADER_SIZE, SEGMENT_HEADER_SIZE
from as400_disk_container import reserve_vm
from as400_media import DiskSet, DiskSpec
from media_lab import disk_paths


def identity(obj):
    return dict(name=obj.name, type=obj.type_code, library=obj.library_name,
                epa_library=obj.epa_library_name, directory_libraries=obj.context_library_names,
                context=str(obj.epa.context), address=str(obj.object_address))


def member_audit(disks, library, file_name, members):
    inventory = disks.index()
    browser = Browser(disks)
    file_objects = [obj for obj in inventory.objects if obj.type_code == "19/01"
                    and obj.name == file_name]
    candidates = [obj for obj in file_objects if obj.library_name == library]
    wanted_names = {name.upper() for name in members}
    cursor_objects = [obj for obj in inventory.members()
                      if obj.member_file_name == file_name or obj.member_name in wanted_names]
    report = dict(
        units=[dict(unit=unit.spec.unit, image=str(unit.spec.path), sectors=unit.sector_count,
                    issue=unit.issue, origin=unit.scan.origin if unit.scan else None)
               for unit in disks.units],
        issues=list(disks.issues), withheld_extents=len(disks.ambiguous),
        library=library, file=file_name, expected_members=sorted(wanted_names),
        file_candidates=[], cursor_candidates=[], directory_entries=[], raw_matches=[])
    for obj in file_objects:
        report["file_candidates"].append(dict(
            **identity(obj), provenance=disks.provenance(obj.segment),
            context_name_candidates=len(browser.by_file[obj.epa.context.key, obj.name]),
            associated_members=[member.member_name for member in browser.members(obj)]))
    file_payloads = [(obj, disks.read_segment_bytes(obj.segment)) for obj in candidates]
    for obj in cursor_objects:
        entry = dict(**identity(obj), file=obj.member_file_name, member=obj.member_name,
                     provenance=disks.provenance(obj.segment), file_links=[])
        payload = disks.read_segment_bytes(obj.segment)
        for parent, parent_payload in file_payloads:
            entry["file_links"].append(dict(
                file_address=str(parent.object_address),
                same_context=parent.epa.context.key == obj.epa.context.key,
                cursor_address_in_file=parent_payload.find(obj.object_address.to_bytes()),
                file_address_in_cursor=payload.find(parent.object_address.to_bytes())))
        if obj.member_name in wanted_names:
            try:
                info = browser.member_info(obj)
                entry["source_type"] = info.member_type if info else None
                source = browser.source(obj)
                entry["decoded_source_records"] = len(source.records) if source else None
                entry["source_warning"] = source.warning if source else None
            except (OSError, ValueError, KeyError) as exc:
                entry["decode_error"] = str(exc)
        report["cursor_candidates"].append(entry)
    for entry in inventory.context_entries:
        if entry.is_member_cursor and (entry.member_file_name_hint == file_name
                                        or entry.member_name_hint in wanted_names):
            report["directory_entries"].append(dict(
                library=entry.library_name, file=entry.member_file_name_hint,
                member=entry.member_name_hint, address=str(entry.object_address),
                resolved=inventory.resolve_context_entry(entry) is not None))

    # Look for named candidates even outside the recovered inventory. Only
    # exact padded CP037 name components at the expected EPA name position
    # are interpreted as header candidates; they are NOT accepted as objects.
    # Also count literal member-name bytes anywhere as a separate weak clue.
    primary = {segment.start_lba for segment in disks.segments.primary_segments}
    recovered = {obj.segment.start_lba for obj in inventory.objects}
    other_segments = {segment.start_lba for segment in disks.segments.segments} - primary
    rejected = {extent.start_lba for extent in disks.segments.unrecovered_candidates}
    ambiguous = {extent.start_lba for extent in disks.ambiguous}
    epa_offset = HEADER_SIZE + SEGMENT_HEADER_SIZE
    name_offset = epa_offset + 4
    patterns = {name: name.ljust(10).encode("cp037") for name in wanted_names}
    raw_counts = {name: 0 for name in patterns}
    max_details = 100
    omitted = 0
    for unit in disks.units:
        if unit.logical < 0:
            continue
        print(f"Checking raw member names on unit {unit.spec.unit}", file=sys.stderr)
        for first in range(0, unit.sector_count, 16384):
            count = min(16384, unit.sector_count - first)
            block = os.pread(unit.logical, count * SECTOR_SIZE, first * SECTOR_SIZE)
            if len(block) != count * SECTOR_SIZE:
                raise OSError("short logical disk read")
            locations = set()
            for name, pattern in patterns.items():
                offset = block.find(pattern)
                while offset >= 0:
                    raw_counts[name] += 1
                    if offset % SECTOR_SIZE in (name_offset, name_offset + 10, name_offset + 20):
                        locations.add(offset // SECTOR_SIZE)
                    offset = block.find(pattern, offset + 1)
            for local in sorted(locations):
                if len(report["raw_matches"]) >= max_details:
                    omitted += 1
                    continue
                sector = first + local
                lba = unit.base_lba + sector
                page = block[local * SECTOR_SIZE:(local + 1) * SECTOR_SIZE]
                epa = EPAHeader.from_bytes(page[epa_offset:])
                header = SegmentGroupHeader.from_bytes(page[HEADER_SIZE:epa_offset])
                status = ("recovered_object" if lba in recovered else
                          "primary_rejected_by_object_parser" if lba in primary else
                          "secondary_segment" if lba in other_segments else
                          "withheld_overlap_start" if lba in ambiguous else
                          "unrecovered_extent_start" if lba in rejected else
                          "not_a_recovered_segment_start")
                report["raw_matches"].append(dict(
                    unit=unit.spec.unit, sector=sector, status=status,
                    name=epa.name, type=f"{epa.object_type:02X}/{epa.object_subtype:02X}",
                    att1=f"{epa.att1:02X}", printable=epa.name_is_printable,
                    context=str(epa.context), owner=str(header.owner),
                    segment_type=f"{header.segment_type:04X}", pages=header.size_pages))
    report["literal_padded_name_hits"] = raw_counts
    report["raw_matches_omitted"] = omitted
    disks.assert_unchanged()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    select = parser.add_mutually_exclusive_group(required=True)
    select.add_argument("--vm", type=Path, help="stopped VM directory")
    select.add_argument("--images", nargs="+", type=Path, help="complete consistent disk set")
    parser.add_argument("--native-reader", type=Path)
    parser.add_argument("--file", required=True, help="LIB/FILE")
    parser.add_argument("--member", required=True, action="append")
    args = parser.parse_args()
    library, file_name = args.file.upper().split("/", 1)
    with ExitStack() as stack:
        if args.vm:
            vm = args.vm.resolve()
            stack.enter_context(reserve_vm(vm))
            paths = disk_paths(vm)
        else:
            paths = {str(i): path for i, path in enumerate(args.images, 1)}
        disks = stack.enter_context(DiskSet(
            [DiskSpec(unit, path.resolve()) for unit, path in paths.items()],
            native_reader=args.native_reader,
            progress=lambda message, percent: print(
                message + (f" {percent}%" if percent is not None else ""), file=sys.stderr)))
        report = member_audit(disks, library, file_name, args.member)
        print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
