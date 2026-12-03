#!/usr/bin/env python3
"""Bind manually transcribed native DSPFD counts to the exact stopped capture.

Supply only counts observed on the same installation and snapshot. Fingerprints
protect against accidental reuse with a different capture; they cannot verify
the correctness of the operator's transcription. Disk images are never written.
"""
import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from as400_browser import Browser
from as400_disk_container import reserve_vm
from as400_media import DiskSet, DiskSpec
from media_lab import disk_paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vm", required=True, type=Path)
    parser.add_argument("--native-reader", type=Path)
    parser.add_argument("--release", required=True)
    parser.add_argument("--count", action="append", required=True, help="LIB/FILE=COUNT from native DSPFD")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    release = args.release.upper()
    if not re.fullmatch(r"V[1-9][0-9]*R[1-9][0-9]*(?:M[0-9]+)?", release):
        parser.error("Supply the actual OS/400 release, for example V2R3")
    objects, seen = [], set()
    for value in args.count:
        match = re.fullmatch(r"([A-Z#@$][A-Z0-9#@$_.]{0,9})/([A-Z#@$][A-Z0-9#@$_.]{0,9})=(\d+)", value.upper())
        if not match or int(match[3]) > 2147483647:
            parser.error("Expected LIB/FILE=COUNT")
        library, name, count = match[1], match[2], int(match[3])
        if (library, name) in seen:
            parser.error("Duplicate file")
        seen.add((library, name))
        objects.append(dict(library=library, name=name, type="*FILE", display="DSPFD",
                            fields={"observed_member_count": count}))
    vm = args.vm.resolve()
    with reserve_vm(vm), DiskSet(
            [DiskSpec(unit, path.resolve()) for unit, path in disk_paths(vm).items()],
            native_reader=args.native_reader,
            progress=lambda message, percent: print(
                message + (f" {percent}%" if percent is not None else ""), file=sys.stderr)) as disks:
        inventory = disks.index()
        for row in objects:
            matches = [obj for obj in inventory.objects if obj.type_code == "19/01"
                       and obj.library_name == row["library"] and obj.name == row["name"]]
            if len(matches) != 1:
                raise ValueError(f"Cannot uniquely identify {row['library']}/{row['name']} on this capture")
        fingerprints = disks.fingerprints()
        if not fingerprints or any(value is None for value in fingerprints.values()):
            raise ValueError("All configured disks must be present and fingerprinted")
        disks.assert_unchanged()
        document = dict(version=1, release=release, units=fingerprints, objects=objects,
                        observation="Operator-transcribed native DSPFD member counts")
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(document, output, indent=2)
            output.write("\n")
    print(args.output)


if __name__ == "__main__":
    main()
