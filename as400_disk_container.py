"""Read-only logical byte access for Linux-hosted Solstice DASD."""

from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

SECTOR_BYTES = 520
QCOW_MAGIC = b"QFI\xfb"
LOCK_PID = re.compile(rb"solstice pid ([1-9][0-9]*) holds ")


@dataclass(frozen=True)
class DiskSpec:
    unit: str
    path: Path | None
    expected_sectors: int | None = None


def signature(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def open_regular(path):
    # Nonblocking prevents a replaced path pointing to a FIFO from waiting.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise ValueError(f"{path} is not a regular file")
    return fd


def stale_lock(path):
    fd = open_regular(path)
    try:
        info = signature(os.fstat(fd))
        match = LOCK_PID.match(os.read(fd, 4096))
    finally:
        os.close(fd)
    if match:
        pid = int(match[1])
        if 0 < pid <= 2**31 - 1:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return info
            except PermissionError:
                pass
    raise ValueError(f"{path} indicates an active writer or an unreadable lock")


@contextmanager
def exclusive_sidecar(path, media):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    inode = os.fstat(fd).st_ino
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(os.fsencode(f"solstice pid {os.getpid()} holds {media}\n"))
        yield
    finally:
        if path.lstat().st_ino == inode:
            path.unlink()


@contextmanager
def reserve_disk(path):
    """Use Solstice's exclusive sidecar, preserving pre-existing stale locks."""
    lock = Path(f"{path}.lock")
    takeover = Path(f"{lock}.takeover")
    if lock.exists() or lock.is_symlink():
        previous = stale_lock(lock)
        with exclusive_sidecar(takeover, path):
            if signature(lock.lstat()) != previous:
                raise ValueError(f"{lock} changed while opening the disk")
            yield
    else:
        with exclusive_sidecar(lock, path):
            if takeover.exists() or takeover.is_symlink():
                raise ValueError(f"{takeover} indicates an unresolved takeover")
            yield


@contextmanager
def reserve_vm(vm):
    """Hold the shared side of the Unix Solstice machine flock."""
    import fcntl

    path = vm / ".lock"
    try:
        fd = open_regular(path)
    except FileNotFoundError:
        fd = os.open(path, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError(f"{vm.name} is active; stop the VM before opening its disk set") from exc
        if not stat.S_ISREG(os.fstat(fd).st_mode) or os.fstat(fd).st_ino != path.lstat().st_ino:
            raise ValueError(f"{path} changed while acquiring the VM lock")
        yield
    finally:
        os.close(fd)


def qcow_size(header):
    if len(header) < 104 or int.from_bytes(header[4:8], "big") != 3:
        raise ValueError("Only Solstice-compatible QCOW2 version 3 is supported")
    if any(header[8:20]):
        raise ValueError("QCOW2 backing files are unsupported")
    if any(header[32:36]) or any(header[72:80]):
        raise ValueError("QCOW2 is dirty, corrupt, encrypted, or uses unsupported features")
    return int.from_bytes(header[24:32], "big")


@contextmanager
def logical_disk(path, checkpoint, progress, native_reader=None, *, materialize=True):
    """Yield source FD, logical FD, logical size and container format."""
    with reserve_disk(path):
        marker = Path(f"{path}.fold")
        if marker.exists() or marker.is_symlink():
            raise ValueError(f"{path.name} has an unsettled Solstice overlay")
        source = open_regular(path)
        try:
            header = os.pread(source, 112, 0)
            qcow = header.startswith(QCOW_MAGIC)
            size = qcow_size(header) if qcow else os.fstat(source).st_size
            if not size or size % SECTOR_BYTES:
                raise ValueError(f"{path.name} has no whole 520-byte sector geometry")
            if not qcow:
                yield source, source, size, "Raw"
                return
            if not materialize:
                yield source, -1, size, "QCOW2"
                return
            if native_reader:
                command = [os.fspath(native_reader), str(source)]
            else:
                qemu = shutil.which("qemu-img")
                if not qemu or size % 512:
                    raise ValueError("This QCOW2 requires Solstice's dasd-read-stream helper for exact capacity")
                command = [qemu, "convert", "-f", "qcow2", "-O", "raw", "-S", "4096",
                           f"/proc/self/fd/{source}"]
            progress("Reading sparse QCOW2 clusters", None)
            with tempfile.TemporaryDirectory(prefix="as400-dasd-") as work:
                raw = Path(work) / "logical.raw"
                with tempfile.TemporaryFile() as errors:
                    with subprocess.Popen([*command, raw], pass_fds=(source,), stderr=errors,
                                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL) as process:
                        try:
                            while True:
                                checkpoint()
                                try:
                                    result = process.wait(timeout=0.15)
                                    break
                                except subprocess.TimeoutExpired:
                                    pass
                        finally:
                            if process.poll() is None:
                                process.kill()
                                process.wait()
                    if result:
                        errors.seek(0)
                        diagnostic = errors.read(2048).decode(errors="replace").strip()
                        raise ValueError(f"QCOW2 reader failed ({result}): {diagnostic}")
                logical = open_regular(raw)
                try:
                    if os.fstat(logical).st_size != size:
                        raise ValueError("QCOW2 reader returned an unexpected logical capacity")
                    yield source, logical, size, "QCOW2"
                finally:
                    os.close(logical)
        finally:
            os.close(source)
