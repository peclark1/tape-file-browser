#!/usr/bin/env python3
"""Stage an isolated QA baseline and compare clean logical disk checkpoints."""

import argparse
from contextlib import ExitStack
from itertools import combinations
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from as400_browser import Browser
from as400_disk_container import (QCOW_MAGIC, logical_disk, qcow_size, reserve_disk,
                                  reserve_vm, signature)
from as400_dasd import SECTOR_SIZE
from as400_media import DiskSet, DiskSpec
from as400_records import WINDOW_ENTRIES


def stage(source, target, solstice):
    source = source.resolve(strict=True)
    target = target.absolute()
    if target.resolve().is_relative_to(source):
        raise ValueError("Choose a new lab directory outside the source VM")
    with reserve_vm(source), ExitStack() as holds:
        chassis = source / "chassis.toml"
        config = tomllib.loads(chassis.read_text(encoding="utf-8"))
        model = config.get("machine", {}).get("model")
        if model != "D02" or set(config.get("station", {})) != {"0.0"}:
            raise ValueError("The V2R3 lab requires a D02 baseline with one local console at 0.0")
        disks = []
        for unit, disk in config["disk_unit"].items():
            relative = Path(disk["image"])
            original = source / relative
            if (relative.is_absolute() or not relative.is_relative_to("storage")
                    or original.resolve(strict=True) != original):
                raise ValueError(f"Unit {unit} is outside the baseline's private storage")
            holds.enter_context(reserve_disk(original))
            if Path(f"{original}.fold").exists():
                raise ValueError(f"Unit {unit} has an unsettled Solstice overlay")
            with original.open("rb") as image:
                before = os.fstat(image.fileno())
                header = image.read(112)
            length = qcow_size(header) if header.startswith(QCOW_MAGIC) else before.st_size
            if not length or length % SECTOR_SIZE:
                raise ValueError(f"Unit {unit} has incomplete 520-byte geometry")
            disks.append((original, relative, signature(before)))
        target.mkdir(mode=0o700)
        (target / "chassis.toml").write_bytes(chassis.read_bytes())
        for original, relative, before in disks:
            output = target / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["cp", "--reflink=auto", "--sparse=always", "--", original, output], check=True)
            if before != signature(original.stat()):
                raise ValueError(f"Source disk changed while copying {relative}")
        nvram = source / "storage/sp-nvram.json"
        if nvram.is_file() and not nvram.is_symlink():
            (target / "storage/sp-nvram.json").write_bytes(nvram.read_bytes())
    with socket.socket() as control, socket.socket() as console:
        control.bind(("127.0.0.1", 0))
        console.bind(("127.0.0.1", 0))
        control_port, console_port = control.getsockname()[1], console.getsockname()[1]
    command = [solstice, "config", target, "--listen", "127.0.0.1", "--control-port",
               str(control_port), "--station", f"0.0=3179-2:{console_port}"]
    if "lan" in config:
        command.append("--remove-ethernet")
    subprocess.run(command, check=True)


TREATMENTS = {
    "library": "v2r3-create-library.pack",
    "delete-library": "v2r3-delete-library.pack",
    "source-file": "v2r3-create-source.pack",
    "fixed-file": "v2r3-create-fixed-file.pack",
    "insert-record": "v2r3-insert-fixed-record.pack",
    "source-record": "v2r3-insert-source-record.pack",
    "replace-record": "v2r3-replace-fixed-record.pack",
    "clear-record": "v2r3-clear-fixed-record.pack",
    "folder": "v2r3-create-folder.pack",
    "add-member": "v2r3-add-member.pack",
    "rename-member": "v2r3-rename-member.pack",
}


def run_pair(baseline, results, solstice, runner, experiment="library"):
    """Run both guest arms from one stopped baseline with private transcripts."""
    if baseline.name != "baseline" or not (baseline / "chassis.toml").is_file():
        raise ValueError("Stage the reference machine in a directory named baseline")
    if results.resolve().is_relative_to(baseline.resolve()):
        raise ValueError("Keep QA results outside the staged baseline")
    if not os.environ.get("SOLSTICE_LAB_USER"):
        raise ValueError("Set the disposable lab account in the environment")
    environment = os.environ.copy()
    environment.setdefault("SOLSTICE_LAB_PASSWORD", "")
    results.mkdir(mode=0o700)
    packs = Path(__file__).resolve().parents[1] / "research/media-lab"
    arms = (("control", "v2r3-control.pack"), ("treatment", TREATMENTS[experiment]))
    for name, pack in arms:
        directory = results / name
        log = results / f"{name}.log"
        with log.open("xb") as transcript, reserve_vm(baseline), ExitStack() as disks:
            for image in disk_paths(baseline).values():
                disks.enter_context(reserve_disk(image.resolve(strict=True)))
            result = subprocess.run([runner, "run", packs / pack, "--from", baseline.parent,
                                     "--results", directory, "--solstice", solstice, "--keep"],
                                    stdout=transcript, stderr=subprocess.STDOUT, env=environment)
        if result.returncode:
            raise ValueError(f"The {name} run failed; see its private transcript at {log}")
        checkpoints = list(directory.glob(f"*/kept/{name}"))
        if len(checkpoints) != 1:
            raise ValueError(f"The {name} run did not retain exactly one checkpoint")
        verify_checkpoint(checkpoints[0])
        print(f"{name}: {checkpoints[0]}", flush=True)


def disk_paths(vm):
    with (vm / "chassis.toml").open("rb") as chassis:
        return {number: vm / disk["image"] for number, disk in tomllib.load(chassis)["disk_unit"].items()}


def compare(baseline, control, treatment, native_reader):
    groups = [disk_paths(path) for path in (baseline, control, treatment)]
    if not (groups[0].keys() == groups[1].keys() == groups[2].keys()):
        raise ValueError("The three checkpoints must define the same disk units")
    report = {}
    with ExitStack() as stack:
        for vm in sorted(set((baseline, control, treatment))):
            stack.enter_context(reserve_vm(vm))
        for number in groups[0]:
            disks = [stack.enter_context(logical_disk(group[number], lambda: None, lambda *_: None,
                                                     native_reader)) for group in groups]
            if len({disk[2] for disk in disks}) != 1:
                raise ValueError(f"Disk unit {number} differs in logical size")
            size = disks[0][2]
            before = [signature(os.fstat(disk[0])) for disk in disks]
            changed = [set(), set(), set()]
            header_changes = [0, 0, 0]
            block = SECTOR_SIZE * 2048
            for at in range(0, size, block):
                chunks = [os.pread(disk[1], min(block, size - at), at) for disk in disks]
                if any(len(chunk) != min(block, size - at) for chunk in chunks):
                    raise ValueError(f"Short checkpoint read on disk unit {number}")
                for i, (a, b) in enumerate(combinations(chunks, 2)):
                    if a == b:
                        continue
                    for off in range(0, len(a), SECTOR_SIZE):
                        if a[off:off + SECTOR_SIZE] != b[off:off + SECTOR_SIZE]:
                            changed[i].add((at + off) // SECTOR_SIZE)
                            header_changes[i] += a[off:off + 8] != b[off:off + 8]
            if before != [signature(os.fstat(disk[0])) for disk in disks]:
                raise ValueError(f"Disk unit {number} changed while comparing checkpoints")
            report[number] = dict(
                logical_sectors=size // SECTOR_SIZE,
                baseline_control_changed=len(changed[0]), baseline_treatment_changed=len(changed[1]),
                control_treatment_changed=len(changed[2]), header_changes=header_changes,
                treatment_only_candidates=sorted(changed[1] - changed[0]),
                control_only_candidates=sorted(changed[0] - changed[1]),
            )
    return report


def verify_checkpoint(path):
    """Require the final STOP to attest to power-off, including on older QA."""
    run = path.parent.parent
    event_log = run / "phase-1" / "events.jsonl"
    if path.parent.name != "kept" or not event_log.is_file():
        raise ValueError(f"{path} is not a retained QA checkpoint with an event log")
    summary = run / "summary.json"
    if not summary.is_file() or json.loads(summary.read_text(encoding="utf-8")).get("verdict") != "PASS":
        raise ValueError(f"{path} lacks a completed passing QA run")
    stops = []
    with event_log.open(encoding="utf-8") as handle:
        for line in handle:
            event = json.loads(line)
            if event.get("kind") == "STOP":
                stops.append(event)
    if (not stops or stops[-1].get("class") != "GUEST" or
            not stops[-1].get("text", "").upper().startswith("GUEST POWERED OFF THE MACHINE")):
        raise ValueError(f"{path} lacks a final guest power-off event")


def parse_identity(name):
    selector = re.fullmatch(r"(?:(?P<library>[A-Z0-9_$#@]+)/)?"
                            r"(?P<object>[A-Z0-9_$#@]+)(?:\((?P<member>[A-Z0-9_$#@]+)\))?",
                            name.upper())
    if not selector or (selector["member"] and not selector["library"]):
        raise ValueError("Select a library, LIB/OBJECT, or LIB/FILE(MEMBER)")
    return selector


def check_records(vm, target, payload, native_reader):
    """Report matches for an exact synthetic record without printing guest data."""
    verify_checkpoint(vm)
    selector = parse_identity(target)
    if not selector["member"]:
        raise ValueError("Select a recovered member as LIB/FILE(MEMBER)")
    with reserve_vm(vm), DiskSet([DiskSpec(unit, path) for unit, path in disk_paths(vm).items()],
                                 native_reader=native_reader) as media:
        inventory = media.index()
        members = [obj for obj in inventory.members(library=selector["library"],
                                                    file_name=selector["object"])
                   if obj.member_name == selector["member"]]
        if len(members) != 1:
            raise ValueError(f"Expected exactly one recovered member, found {len(members)}")
        reader = Browser(media).reader(members[0])
        if reader.layout.record_length != len(payload):
            raise ValueError(f"Expected a {reader.layout.record_length}-byte test record")
        matches = []
        for offset in range(0, reader.readable_entries, WINDOW_ENTRIES):
            for record in reader.window(offset).records:
                if record.ordinal and record.data == payload:
                    matches.append(dict(ordinal=record.ordinal, status=f"{record.status:02X}"))
        media.assert_unchanged()
        return dict(readable_entries=reader.readable_entries, matches=matches, warning=reader.warning)


def check_object(control, treatment, name, native_reader, sector_report):
    """Compare recovered identities scoped to a library, file or member."""
    selector = parse_identity(name)
    results = {}
    changes = {unit: set(row["treatment_only_candidates"]) for unit, row in sector_report.items()}
    for vm in (control, treatment):
        with reserve_vm(vm), DiskSet([DiskSpec(unit, path) for unit, path in disk_paths(vm).items()],
                                     native_reader=native_reader) as media:
            inventory = media.index()
            library, name, member = selector["library"], selector["object"], selector["member"]
            if not library:
                matches = [obj for obj in inventory.libraries if obj.name == name]
            elif member:
                matches = [obj for obj in inventory.members(library=library, file_name=name) if obj.member_name == member]
            else:
                matches = [obj for obj in inventory.in_library(library) if obj.name == name]
            rows = []
            for obj in matches:
                extents = media.provenance(obj.segment)
                overlap = sum(len(changes[unit].intersection(range(sector, sector + pages)))
                              for unit, sector, pages, _ in extents)
                rows.append(dict(type=obj.type_code, virtual_address=obj.segment.virtual_address,
                                 locations=extents, treatment_only_sectors_in_extent=overlap))
            results[vm.name] = rows
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    copy = commands.add_parser("stage")
    copy.add_argument("source", type=Path)
    copy.add_argument("baseline", type=Path)
    copy.add_argument("--solstice", type=Path, required=True)
    run = commands.add_parser("run-pair")
    run.add_argument("baseline", type=Path)
    run.add_argument("results", type=Path)
    run.add_argument("--solstice", type=Path, required=True)
    run.add_argument("--runner", type=Path, required=True)
    run.add_argument("--experiment", choices=TREATMENTS, default="library")
    diff = commands.add_parser("compare")
    diff.add_argument("baseline", type=Path)
    diff.add_argument("control", type=Path)
    diff.add_argument("treatment", type=Path)
    diff.add_argument("--native-reader", type=Path, required=True)
    diff.add_argument("--object", "--library", dest="object",
                      help="recovered library, LIB/OBJECT, or LIB/FILE(MEMBER)")
    records = commands.add_parser("records")
    records.add_argument("checkpoint", type=Path)
    records.add_argument("member")
    records.add_argument("--native-reader", type=Path, required=True)
    wanted = records.add_mutually_exclusive_group(required=True)
    wanted.add_argument("--text", help="exact CP037 text including any spaces")
    wanted.add_argument("--hex", help="exact hexadecimal record bytes")
    args = parser.parse_args()
    if args.command == "stage":
        stage(args.source, args.baseline, args.solstice)
    elif args.command == "run-pair":
        run_pair(args.baseline, args.results, args.solstice, args.runner, args.experiment)
    elif args.command == "records":
        payload = args.text.encode("cp037") if args.text is not None else bytes.fromhex(args.hex)
        print(json.dumps(check_records(args.checkpoint, args.member, payload, args.native_reader), indent=2))
    else:
        verify_checkpoint(args.control)
        verify_checkpoint(args.treatment)
        output = dict(sectors=compare(args.baseline, args.control, args.treatment, args.native_reader))
        if args.object:
            output["object"] = check_object(args.control, args.treatment, args.object, args.native_reader,
                                            output["sectors"])
        print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
