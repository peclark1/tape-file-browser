#!/usr/bin/env python3
"""Stage an isolated QA baseline and compare clean logical disk checkpoints."""

import argparse
from collections import Counter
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
from as400_discovery import identify, selection_warnings
from as400_guest_catalog import capture_disk_configuration, capture_frames, capture_object, object_descriptions
from as400_media import DiskSet, DiskSpec
from as400_records import WINDOW_ENTRIES
from as400_semantics import Interpreter


def semantic_catalog(checkpoint, output, selection=()):
    """Export the allowlisted semantic experiment values, bound to its kept media."""
    verify_checkpoint(checkpoint)
    transcript = checkpoint.parent.parent / "phase-1" / "console.txt"
    frames = list(capture_frames(transcript.read_text(encoding="utf-8")))
    targets = selection or (("ZQAX4K1/ZQASEMDA", "*DTAARA"), ("ZQAX4K1/ZQASEMJB", "*JOBD"))
    objects = []
    for qualified, family in targets:
        library, slash, name = qualified.upper().partition("/")
        if not slash or not library or not name or family not in {"*DTAARA", "*JOBD", "*DEVD"}:
            raise ValueError("Select an allowlisted display using LIB/OBJECT and its object type")
        objects.append(capture_object(frames, library, name, family))
    with reserve_vm(checkpoint), DiskSet([DiskSpec(unit, path) for unit, path in disk_paths(checkpoint).items()],
                                        semantic=False) as disks:
        write_catalog(checkpoint, output, disks, "V2R3", objects)


def write_catalog(checkpoint, output, disks, release, objects, *, storage=None):
    output = output.absolute()
    if output.resolve().is_relative_to(checkpoint.resolve()):
        raise ValueError("Write the catalog outside the checkpoint VM")
    fingerprints = disks.fingerprints()
    if not fingerprints or any(item is None for item in fingerprints.values()):
        raise ValueError("The catalog requires every configured image")
    document = {"version": 1, "release": release, "units": fingerprints, "objects": objects}
    if storage is not None:
        if set(storage) != set(fingerprints):
            raise ValueError("The V1R1 SST unit inventory differs from the kept VM configuration")
        document["storage"] = storage
    fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as entry:
        json.dump(document, entry, indent=2)
        entry.write("\n")


def description_catalog(checkpoint, identity, output, native_reader):
    """Recover a guest-created object outfile using its saved database schema."""
    verify_checkpoint(checkpoint)
    target = parse_identity(identity)
    if not target["member"]:
        raise ValueError("Select the outfile member as LIB/FILE(MEMBER)")
    summary = checkpoint.parent.parent / "summary.json"
    release = json.loads(summary.read_text(encoding="utf-8"))["release"]
    with reserve_vm(checkpoint), DiskSet([DiskSpec(unit, path) for unit, path in disk_paths(checkpoint).items()],
                                        native_reader=native_reader) as disks:
        inventory = disks.index()
        members = [member for member in inventory.members(library=target["library"], file_name=target["object"])
                   if member.member_name == target["member"]]
        if len(members) != 1:
            raise ValueError("The object-description outfile member must have a unique recovered identity")
        objects = object_descriptions(Browser(disks), members[0], release)
        write_catalog(checkpoint, output, disks, release, objects)
        return len(objects)


def storage_catalog(checkpoint, output):
    verify_checkpoint(checkpoint)
    run = checkpoint.parent.parent
    release = json.loads((run / "summary.json").read_text(encoding="utf-8"))["release"]
    if not re.fullmatch(r"V1R1(?:M\d+)?", release):
        raise ValueError("This storage catalog parser is validated for V1R1")
    storage = capture_disk_configuration(capture_frames((run / "phase-1/console.txt").read_text(encoding="utf-8")))
    with reserve_vm(checkpoint), DiskSet([DiskSpec(unit, path) for unit, path in disk_paths(checkpoint).items()],
                                        semantic=False) as disks:
        write_catalog(checkpoint, output, disks, release, [], storage=storage)
    return len(storage)


def watch_summary(debug_log, qa_summary, from_step, to_step, address, length):
    """Join a CISC read watch with a QA command window without publishing bytes."""
    with qa_summary.open(encoding="utf-8") as source:
        steps = json.load(source)["phases"][0]["steps"]
    if not (1 <= from_step < to_step <= len(steps) and 0 <= address and 1 <= length <= 0x10000):
        raise ValueError("Select ordered QA steps and a bounded object range")
    first, last = (steps[index - 1]["reached_step"] for index in (from_step, to_step))
    if not isinstance(first, int) or not isinstance(last, int):
        raise ValueError("The selected QA steps lack native instruction counts")
    reads = Counter()
    access = None
    with debug_log.open(encoding="utf-8") as source:
        for line in source:
            if line.startswith("LOG watch "):
                access = re.match(r"LOG watch \d+ hit \d+: read (\d+) bytes at ([0-9A-F]+).* by ([0-9A-F]+)\s", line)
            elif access and (step := re.match(r"step (\d+)\b", line)):
                size, location, instruction = int(access[1]), int(access[2], 16), access[3]
                if first < int(step[1]) <= last and address <= location < address + length:
                    reads[location - address, size, instruction] += 1
                access = None
    return {"instruction_window": [first, last], "read_count": sum(reads.values()),
            "observations": [dict(offset=offset, width=width, pc=pc, count=count)
                             for (offset, width, pc), count in sorted(reads.items())]}


def stage(source, target, solstice):
    source = source.resolve(strict=True)
    target = target.absolute()
    if target.resolve().is_relative_to(source):
        raise ValueError("Choose a new lab directory outside the source VM")
    with reserve_vm(source), ExitStack() as holds:
        chassis = source / "chassis.toml"
        config = tomllib.loads(chassis.read_text(encoding="utf-8"))
        model = config.get("machine", {}).get("model")
        if model not in {"B10", "D02"} or set(config.get("station", {})) != {"0.0"}:
            raise ValueError("Use a B10 or D02 baseline with one local console at 0.0")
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


def disk_audit(paths, reader, *, vm=None, member=None, probe_only=False):
    """Describe selected capture provenance and withhold content from the audit output."""
    with ExitStack() as stack:
        if vm:
            stack.enter_context(reserve_vm(vm))
            paths = disk_paths(vm)
        probes = {unit: identify(path, native_reader=reader) for unit, path in paths.items()}
        output = {"units": {unit: {"image": item.path.name, "evidence": item.summary,
                                   "dct": item.dct_hash or None, "opening_sha256": item.sample_hash or None}
                            for unit, item in probes.items()},
                  "warnings": selection_warnings(tuple(probes.values()))}
        if probe_only:
            return output
        disks = stack.enter_context(DiskSet([DiskSpec(unit, path) for unit, path in paths.items()],
                                            native_reader=reader))
        inventory = disks.index()
        output.update(libraries=len(inventory.libraries), objects=len(inventory.objects),
                      withheld_extents=len(disks.ambiguous), overlaps=disks.overlap_summary(),
                      overlap_evidence=disks.overlap_evidence(),
                      fingerprints=disks.fingerprints())
        if member:
            wanted = parse_identity(member)
            if not wanted["member"]:
                raise ValueError("Use the qualified member name LIB/FILE(MEMBER)")
            interpreter = Interpreter(Browser(disks))
            output["members"] = []
            for obj in inventory.members(library=wanted["library"], file_name=wanted["object"]):
                if obj.member_name == wanted["member"]:
                    view = interpreter.view(obj)
                    output["members"].append(dict(state=view.state, reason=view.message,
                                                  source_lines=len(view.text.splitlines()) if view.text else 0))
        disks.assert_unchanged()
        return output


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
    catalog = commands.add_parser("semantic-catalog", help="bind native display observations to a kept capture")
    catalog.add_argument("checkpoint", type=Path)
    catalog.add_argument("output", type=Path)
    catalog.add_argument("--object", action="append", nargs=2, metavar=("LIB/NAME", "TYPE"))
    descriptions = commands.add_parser("description-catalog", help="read a native object-description outfile")
    descriptions.add_argument("checkpoint", type=Path)
    descriptions.add_argument("member", help="the outfile member as LIB/FILE(MEMBER)")
    descriptions.add_argument("output", type=Path)
    descriptions.add_argument("--native-reader", type=Path)
    storage = commands.add_parser("storage-catalog", help="bind a V1R1 SST disk configuration to its checkpoint")
    storage.add_argument("checkpoint", type=Path)
    storage.add_argument("output", type=Path)
    audit = commands.add_parser("disk-audit", help="identify disks and report withheld overlaps without exporting contents")
    selection = audit.add_mutually_exclusive_group(required=True)
    selection.add_argument("--vm", type=Path)
    selection.add_argument("--images", type=Path, nargs="+")
    audit.add_argument("--native-reader", type=Path)
    audit.add_argument("--member")
    audit.add_argument("--probe-only", action="store_true")
    watch = commands.add_parser("watch-summary", help="summarize CISC object reads during a QA step window")
    watch.add_argument("debugger_log", type=Path)
    watch.add_argument("qa_summary", type=Path)
    watch.add_argument("--from-step", type=int, required=True)
    watch.add_argument("--to-step", type=int, required=True)
    watch.add_argument("--address", type=lambda value: int(value, 16), required=True)
    watch.add_argument("--length", type=int, required=True)
    args = parser.parse_args()
    if args.command == "stage":
        stage(args.source, args.baseline, args.solstice)
    elif args.command == "run-pair":
        run_pair(args.baseline, args.results, args.solstice, args.runner, args.experiment)
    elif args.command == "records":
        payload = args.text.encode("cp037") if args.text is not None else bytes.fromhex(args.hex)
        print(json.dumps(check_records(args.checkpoint, args.member, payload, args.native_reader), indent=2))
    elif args.command == "semantic-catalog":
        semantic_catalog(args.checkpoint, args.output, args.object)
    elif args.command == "description-catalog":
        print(description_catalog(args.checkpoint, args.member, args.output, args.native_reader))
    elif args.command == "storage-catalog":
        print(storage_catalog(args.checkpoint, args.output))
    elif args.command == "disk-audit":
        paths = {str(i): path for i, path in enumerate(args.images or (), 1)}
        print(json.dumps(disk_audit(paths, args.native_reader, vm=args.vm, member=args.member,
                                    probe_only=args.probe_only), indent=2))
    elif args.command == "watch-summary":
        print(json.dumps(watch_summary(args.debugger_log, args.qa_summary, args.from_step, args.to_step,
                                       args.address, args.length), indent=2))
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
