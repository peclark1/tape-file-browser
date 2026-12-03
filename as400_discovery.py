"""Bounded identification of disk images before a storage recovery session."""

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile

from as400_dasd import HEADER_SIZE, SECTOR_SIZE
from as400_disk_container import logical_disk, signature


IMAGE_SUFFIXES = {".dsk", ".hda", ".img", ".qcow2", ".raw"}
INITIAL_SECTORS = 96
_RCP = "Reallocation Control Page".ljust(32).encode("cp037")
_IMD1 = "IMD1".encode("cp037")


@dataclass(frozen=True)
class ConfiguredUnitEvidence:
    number: int
    serial: str | None
    model: str | None


@dataclass(frozen=True)
class DiskIdentity:
    path: Path
    sectors: int
    container: str
    load_source_evidence: bool
    formatted: bool
    dct_label: str | None
    dct_units: tuple[ConfiguredUnitEvidence, ...]
    dct_hash: str
    sample_hash: str
    file_signature: tuple
    issue: str = ""

    @property
    def role(self):
        if self.load_source_evidence:
            return "Load-source evidence"
        return "Unidentified unit"

    @property
    def summary(self):
        if self.issue:
            return self.issue
        signals = [self.role, f"{self.sectors:,} sectors"]
        if self.formatted:
            signals.append("RCP present")
        if self.dct_label:
            units = ", ".join(str(unit.number) for unit in self.dct_units)
            signals.append(f"{self.dct_label} · listed units {units}")
        return " · ".join(signals)


def _sample_qcow(fd, length, native_reader, checkpoint):
    if native_reader is None:
        raise ValueError("Install the native reader with --range support to identify this QCOW2")
    with tempfile.TemporaryFile() as errors, tempfile.TemporaryFile() as output:
        command = [os.fspath(native_reader), str(fd), "--range", "0", str(length)]
        with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=output,
                              stderr=errors, pass_fds=(fd,)) as process:
            try:
                while True:
                    checkpoint()
                    try:
                        result = process.wait(timeout=0.1)
                        break
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
        if result:
            errors.seek(0)
            raise ValueError(errors.read(512).decode(errors="replace").strip() or "QCOW2 probe failed")
        output.seek(0)
        return output.read(length + 1)


def identify(path, *, native_reader=None, checkpoint=lambda: None):
    """Read at most 96 logical sectors, under the same exclusion as the full reader."""
    path = Path(path).absolute()

    def progress(_message, _percent):
        pass

    container = ""
    sectors = 0
    file_sig = ()
    try:
        if path.resolve(strict=True) != path or path.stat().st_nlink != 1:
            raise ValueError("Use the original path of a single-link image")
        with logical_disk(path, checkpoint, progress, materialize=False) as (fd, logical, size, container):
            sectors = size // SECTOR_SIZE
            file_sig = signature(os.fstat(fd))
            length = min(size, INITIAL_SECTORS * SECTOR_SIZE)
            data = (os.pread(logical, length, 0) if logical >= 0 else
                    _sample_qcow(fd, length, native_reader, checkpoint))
            if len(data) != length or file_sig != signature(path.stat()):
                raise ValueError("Image changed or was short while reading identification bytes")
    except (ValueError, OSError) as error:
        return DiskIdentity(path, sectors, container, False, False, None, (), "", "", file_sig, str(error))

    def payload(sector):
        offset = sector * SECTOR_SIZE + HEADER_SIZE
        return data[offset:(sector + 1) * SECTOR_SIZE]

    dct = payload(33)
    label = dct[0x18:0x20].decode("cp037")
    count = int.from_bytes(dct[:2], "big")
    slots = tuple(dct[offset:offset + 32] for offset in range(32, (count + 1) * 32, 32)) if 1 <= count <= 15 else ()
    units = ()
    dct_hash = ""
    if (label in {"DCT 0100", "DCT 0300"} and slots and not any(dct[(count + 1) * 32:])
            and all(1 <= slot[4] <= 126 for slot in slots)
            and len({slot[4] for slot in slots}) == count):
        units = tuple(_configured_unit(slot) for slot in slots)
        # Compare the exact saved table, including bytes whose purpose is unknown.
        dct_hash = hashlib.sha256(dct).hexdigest()
    else:
        label = None
    return DiskIdentity(path, sectors, container, payload(0).startswith(_IMD1),
                        payload(0x50).startswith(_RCP), label, units, dct_hash,
                        hashlib.sha256(data).hexdigest(), file_sig)


def _configured_unit(slot):
    # Packed serial digits and model text agree with known B10 per-unit VPD.
    digits = slot[7:11].hex()
    model = slot[16:19].decode("cp037")
    return ConfiguredUnitEvidence(slot[4], digits[1:] if digits.isdecimal() and digits[0] == "0" else None,
                                  model if re.fullmatch(r"[0-9]{3}", model) else None)


def discover(selected, *, locations=(), native_reader=None, checkpoint=lambda: None,
             progress=lambda _message, _percent: None, limit=80):
    """List nearby candidates, keeping alternatives unselected and membership unverified."""
    selected = list(dict.fromkeys(Path(path).absolute() for path in selected))
    directories = dict.fromkeys([*(path.parent for path in selected),
                                *(Path(path).expanduser() for path in locations)])
    candidates = dict.fromkeys(selected)
    for directory in directories:
        checkpoint()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    checkpoint()
                    if len(candidates) >= limit:
                        break
                    if Path(entry.name).suffix.lower() in IMAGE_SUFFIXES and entry.is_file(follow_symlinks=False):
                        candidates.setdefault(Path(entry.path).absolute())
        except OSError:
            continue
    identities = []
    for index, path in enumerate(candidates, 1):
        checkpoint()
        progress(f"Identifying image {index} of {len(candidates)}", None)
        identities.append(identify(path, native_reader=native_reader, checkpoint=checkpoint))
    return identities


def selection_warnings(identities):
    """Describe evidence of conflict without turning a partial probe into an ASP inventory."""
    warnings = []
    good = [item for item in identities if not item.issue]
    configurations = {item.dct_hash for item in good if item.dct_hash}
    if sum(item.load_source_evidence for item in good) > 1:
        warnings.append("More than one image has a load-source marker. These may be separate systems or captures.")
    samples = {(item.sectors, item.sample_hash) for item in good}
    if len(samples) < len(good):
        warnings.append("Some images have identical size and opening sectors. They may be duplicate captures.")
    if len(configurations) > 1:
        warnings.append("Saved disk tables differ. The images may come from different systems or configurations.")
    elif configurations and all(item.dct_hash for item in good):
        expected = len(good[0].dct_units)
        if len(good) > 1:
            warnings.append(f"The selected images share a disk table listing {expected} units. "
                            "An exact table match alone cannot identify a secondary capture or its generation.")
        if len(good) < expected:
            warnings.append(f"At least {expected - len(good)} listed disk units are missing.")
    if any(not item.load_source_evidence for item in good):
        warnings.append("At least one disk has no independently established unit number or ASP.")
    warnings.append("ASP membership and capture compatibility are unverified.")
    return tuple(warnings)


def chassis_warnings(identities, specs, assignments):
    """Compare the VM inventory against each independently read saved table."""
    by_path = {item.path: item for item in identities}
    warnings = []
    for spec in specs:
        item = by_path.get(spec.path)
        if item is None or item.issue:
            continue
        assignment = assignments.get(spec.unit, {})
        if item.load_source_evidence and not assignment.get("load_source", spec.unit == "1"):
            warnings.append(f"VM unit {spec.unit} is configured as secondary but its image has an IMD1 marker.")
        if not item.dct_units:
            continue
        entries = {str(unit.number): unit for unit in item.dct_units}
        saved = entries.get(spec.unit)
        if saved is None:
            warnings.append(f"VM unit {spec.unit} does not appear in its saved disk table.")
            continue
        serial = assignment.get("serial")
        if saved.serial and isinstance(serial, str) and serial.isdecimal() and int(serial) != int(saved.serial):
            warnings.append(f"VM unit {spec.unit} has a different numeric serial in the saved table.")
        unavailable = set(entries).difference(candidate.unit for candidate in specs
                                              if candidate.path in by_path and not by_path[candidate.path].issue)
        if unavailable:
            missing = ", ".join(sorted(unavailable, key=int))
            warnings.append(f"The saved disk table lists units without a readable VM image: {missing}.")
    return tuple(dict.fromkeys(warnings))
