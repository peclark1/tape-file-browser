"""Local read-only tape library discovery, cached labels, and donor evidence."""
from dataclasses import dataclass, asdict
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import tempfile

from ibm_tape import catalog_ibm
from tape_formats import open_tape_image
from tape_preferences import config_dir

SUFFIXES = {".tap", ".aws", ".awstape"}
WARNING = ("Same-name/positional evidence only. Release and restore compatibility "
           "are unverified; missing records can shift alignment. Never substitutes automatically.")


@dataclass(frozen=True)
class SearchRoot:
    path: str
    recursive: bool = True


@dataclass(frozen=True)
class LibrarySettings:
    roots: tuple = ()
    auto_open: bool = False

    @classmethod
    def load(cls, directory=None):
        path = Path(directory or config_dir()) / "tape-library.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        if not isinstance(raw, dict) or not isinstance(raw.get("roots"), list):
            raise ValueError("Invalid tape-library.json: expected roots list")
        if type(raw.get("auto_open", False)) is not bool:
            raise ValueError("Invalid auto_open setting")
        roots = []
        for row in raw["roots"]:
            if (not isinstance(row, dict) or not isinstance(row.get("path"), str)
                    or not Path(row["path"]).is_absolute() or type(row.get("recursive")) is not bool):
                raise ValueError("Invalid tape library root")
            roots.append(SearchRoot(row["path"], row["recursive"]))
        return cls(tuple(roots), raw.get("auto_open", False))

    def save(self, directory=None):
        path = Path(directory or config_dir()) / "tape-library.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                             prefix=".tape-library-", delete=False) as handle:
                temp = Path(handle.name)
                json.dump(asdict(self), handle, indent=2)
                handle.write("\n")
            os.replace(temp, path)
        finally:
            if temp:
                temp.unlink(missing_ok=True)


def cache_path():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "tape-file-browser" / "library-v1.sqlite3"


def signature(path):
    s = os.stat(path)
    if not stat.S_ISREG(s.st_mode):
        raise ValueError("Not a regular file")
    return json.dumps([s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns])


def discover(roots):
    """Only explicitly configured roots; no directory/file symlink traversal."""
    paths, errors = set(), []
    for root in roots:
        directory = Path(root.path)
        if not directory.is_dir():
            errors.append(f"Unavailable search directory: {directory}")
            continue
        # Resolving the selected root itself is intentional; child links are not followed.
        directory = directory.resolve()
        def onerror(exc):
            errors.append(str(exc))
        for parent, dirs, files in os.walk(directory, followlinks=False, onerror=onerror):
            if not root.recursive:
                dirs[:] = []
            else:
                dirs[:] = [name for name in dirs if not (Path(parent)/name).is_symlink()]
            for name in files:
                path = Path(parent)/name
                if (path.suffix.lower() in SUFFIXES and not path.is_symlink()
                        and path.is_file()):
                    paths.add(str(path))
    return sorted(paths), errors


class TapeLibrary:
    def __init__(self, path=None):
        self.path = Path(path or cache_path())

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=30)
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript("""
          CREATE TABLE IF NOT EXISTS images(path TEXT PRIMARY KEY, signature TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS files(path TEXT NOT NULL REFERENCES images(path) ON DELETE CASCADE,
              ordinal INTEGER NOT NULL, name TEXT NOT NULL, PRIMARY KEY(path, ordinal));
          CREATE INDEX IF NOT EXISTS files_by_name ON files(name);
        """)
        return db

    def refresh(self, roots, progress=None):
        paths, errors = discover(roots)
        indexed = reused = 0
        with self._connect() as db:
            # Remove outdated/unconfigured/unavailable candidates, including old errors.
            db.execute("CREATE TEMP TABLE discovered(path TEXT PRIMARY KEY)")
            db.executemany("INSERT INTO discovered VALUES(?)", ((p,) for p in paths))
            db.execute("DELETE FROM images WHERE path NOT IN (SELECT path FROM discovered)")
            for index, path in enumerate(paths, 1):
                if progress:
                    progress(index, len(paths), path)
                try:
                    stamp = signature(path)
                    saved = db.execute("SELECT signature FROM images WHERE path=?", (path,)).fetchone()
                    if saved and saved[0] == stamp:
                        reused += 1
                        continue
                    db.execute("DELETE FROM images WHERE path=?", (path,))
                    image = open_tape_image(path)
                    cat = catalog_ibm(image)
                    if signature(path) != stamp:
                        raise ValueError("Image changed during cataloging")
                    db.execute("INSERT INTO images VALUES (?,?)", (path,stamp))
                    db.executemany("INSERT INTO files VALUES(?,?,?)",
                                   ((path, f.ordinal, f.name) for f in cat.files if f.name))
                    indexed += 1
                except (ValueError, OSError) as exc:
                    db.execute("DELETE FROM images WHERE path=?", (path,))
                    errors.append(f"{path}: {exc}")
            files = db.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        db.close()
        return {"indexed": indexed, "reused": reused, "files": files, "errors": errors}

    def find_many(self, names, roots=None):
        """Query existing cached labels without walking the collection.

        Optional configured roots constrain an older index after settings edits.
        Stale signatures are excluded, not reindexed implicitly.
        """
        names = sorted(set(names))
        result = {name: [] for name in names}
        if not names or not self.path.exists():
            return result
        scope = None if roots is None else [(Path(r.path).resolve(), r.recursive) for r in roots]
        with self._connect() as db:
            rows = []
            for i in range(0, len(names), 500):
                batch = names[i:i+500]
                marks = ",".join("?" for _ in batch)
                rows.extend(db.execute("SELECT f.name,f.path,f.ordinal,i.signature FROM files f "
                                       "JOIN images i USING(path) WHERE f.name IN ("+marks+") "
                                       "ORDER BY f.path,f.ordinal", batch).fetchall())
        db.close()
        valid = {}
        for name, path, ordinal, stamp in rows:
            if scope is not None and not any(Path(path).parent == root or
                    (recursive and root in Path(path).parents) for root, recursive in scope):
                continue
            if path not in valid:
                try:
                    valid[path] = signature(path) == stamp and not Path(path).is_symlink()
                except (OSError, ValueError):
                    valid[path] = False
            if valid[path]:
                result[name].append((path, ordinal))
        return result

    def indexed_paths(self, roots, query=""):
        """Use the existing index, not directory traversal. Report stale matches."""
        if not self.path.exists():
            return [], []
        scope=[(Path(r.path).resolve(),r.recursive) for r in roots]
        with self._connect() as db:
            rows=db.execute("SELECT path,signature FROM images ORDER BY path").fetchall()
        db.close()
        paths,errors=[],[]
        for path,stamp in rows:
            p=Path(path)
            if query.casefold() not in path.casefold() or not any(
                    p.parent == root or (recursive and root in p.parents) for root,recursive in scope):
                continue
            try:
                if p.is_symlink() or signature(path)!=stamp:
                    raise ValueError("Index entry changed; refresh index or open explicitly")
                paths.append(path)
            except (OSError,ValueError) as exc:
                errors.append(f"{path}: {exc}")
        return paths,errors

    def find(self, name):
        return self.find_many([name])[name]


def _record_hashes(image, item):
    if item.data_index is None:
        return []
    return [(r.error, r.length, hashlib.sha256(image.read_record(r)).digest() if not r.error else None)
            for r in image.files[item.data_index].records]


def _hdr2(item):
    return next((l.text[4:] for l in item.labels if l.kind == "HDR2"), None)


def _strong_slot(image, item):
    # Conservative: section >1 may be part of a spanning file. Leave it for review.
    return (item.status == "complete section" and item.section == 1
            and not item.label_errors and not image.gaps and item.data_index is not None)


def _evidence(target_image, target, target_hashes, image, item):
    donor = _record_hashes(image,item)
    comparable = sum(not a[0] for a in target_hashes)
    matched = mismatched = filled = 0
    recoverable_positions, lost_positions = [], []
    for position,(a,b) in enumerate(zip(target_hashes,donor),1):
        if not a[0] and not b[0]:
            if a[1:] == b[1:]:
                matched += 1
            else:
                mismatched += 1
        if a[0] and not b[0] and a[1] == b[1]:
            filled += 1
            recoverable_positions.append(position)
        if not a[0] and b[0]:
            lost_positions.append(position)
    same_count = len(target_hashes) == len(donor)
    same_lengths = same_count and all(a[1] == b[1] for a,b in zip(target_hashes,donor))
    # Fingerprint deliberately ignores bytes in flagged records. Identical
    # observations are not proof of independent archival reads.
    fingerprint = hashlib.sha256()
    for error,length,digest in donor:
        fingerprint.update(bytes([bool(error)]) + length.to_bytes(8,"big"))
        if digest is not None:
            fingerprint.update(digest)
    attrs = _hdr2(target) is not None and _hdr2(target) == _hdr2(item)
    clean = _strong_slot(image,item) and not item.error_records
    strong = (clean and _strong_slot(target_image,target) and attrs and same_count
              and comparable > 0 and matched == comparable
              and filled == sum(a[0] for a in target_hashes))
    if strong:
        rank = "identical observed data" if not target.error_records else "strong positional match"
    elif not clean:
        rank = "partial / structural review"
    elif mismatched or not same_count or not attrs:
        rank = "different observed data / review"
    else:
        rank = "unverified / review"
    return dict(rank=rank, strong=strong, matched=matched, target_readable=comparable,
                mismatched=mismatched, same_count=same_count, matching_hdr2=attrs,
                flagged_positions_with_readable_same_length_donor=filled,
                donor_records=len(donor), target_records=len(target_hashes),
                donor_flagged=sum(a[0] for a in donor),
                target_flagged=sum(a[0] for a in target_hashes),
                same_lengths=same_lengths, recoverable_positions=recoverable_positions,
                lost_readable_positions=lost_positions,
                observation_fingerprint=fingerprint.hexdigest())


def evaluate_donors(target_path, target_ordinal, name, loaded_paths, library=None,
                    exclude_paths=(), expected_target=None):
    """Refresh images from disk, compare exact-name entries independently.

    Joined volume rows use ordinal=None and receive candidate-only evidence.
    Do not auto-rank a donor strong when records are missing or section boundaries
    are uncertain. Source identity is checked before and after all reads.
    """
    excluded = {os.path.realpath(p) for p in (*exclude_paths, target_path)}
    target_image = target = None
    hashes = []
    if target_ordinal is not None:
        stamp = signature(target_path)
        target_image = open_tape_image(target_path)
        target = next((f for f in catalog_ibm(target_image).files if f.ordinal == target_ordinal),None)
        if (target is None or target.name != name or
                (expected_target is not None and target.to_dict() != expected_target)):
            raise ValueError("Target catalog changed; reopen the tape before comparing")
        hashes = _record_hashes(target_image,target)
    loaded = {os.path.realpath(p) for p in loaded_paths} - excluded
    indexed = {}
    errors = []
    if library:
        try:
            entries = library.find(name)
        except (sqlite3.Error, OSError, ValueError) as exc:
            entries = []
            errors.append(f"Library query failed: {exc}")
        for path, ordinal in entries:
            path = os.path.realpath(path)
            if path not in excluded:
                indexed.setdefault(path,set()).add(ordinal)
    candidates = []
    for path in sorted(loaded | set(indexed)):
        try:
            before = signature(path)
            if target is not None and json.loads(before)[:2] == json.loads(stamp)[:2]:
                continue  # Hard-linked aliases are not independent donor files.
            image = open_tape_image(path)
            cat = catalog_ibm(image)
            local = []
            for item in cat.files:
                if item.name != name or (path not in loaded and item.ordinal not in indexed[path]):
                    continue
                evidence = (_evidence(target_image,target,hashes,image,item) if target else
                            {"rank":"joined target: candidate only", "strong":False})
                local.append(dict(path=path, ordinal=item.ordinal, summary=item.summary(),
                                  loaded=path in loaded, signature=before, donor=item.to_dict(), **evidence))
            if signature(path) != before:
                raise ValueError("Donor changed during evaluation")
            candidates.extend(local)
        except (OSError, ValueError) as exc:
            errors.append(f"{path}: {exc}")
    if target is not None and signature(target_path) != stamp:
        raise ValueError("Target changed during evaluation")
    candidates.sort(key=lambda x: (not x["strong"], -x.get("matched",0),
                                   x.get("mismatched",0), x["donor"]["error_records"], x["path"],x["ordinal"]))
    return {"name": name, "candidates": candidates, "errors": errors, "warning": WARNING}
