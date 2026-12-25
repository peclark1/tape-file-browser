"""Small, non-critical preferences and evidence-labelled filename mappings."""
from dataclasses import dataclass
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import tempfile


def config_dir():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "tape-file-browser"


class FileDialogPreferences:
    def __init__(self, directory=None):
        self.path = Path(directory if directory is not None else config_dir()) / "file-dialogs.json"
        self.last = None
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(value, dict) and isinstance(value.get("last_directory"), str):
                candidate = Path(value["last_directory"])
                if candidate.is_absolute() and candidate.is_dir():
                    self.last = candidate
        except (OSError, ValueError):
            pass

    def folder(self, fallback=None):
        for folder in (self.last, fallback):
            if folder is not None and Path(folder).is_dir():
                return Path(folder).absolute()
        return None

    def remember(self, selected_path):
        folder = Path(selected_path).absolute().parent
        if not folder.is_dir():
            return
        self.last = folder
        # Preference failures must never interrupt archival operations.
        temp = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                             prefix=".file-dialogs-", delete=False) as handle:
                temp = Path(handle.name)
                json.dump({"last_directory": str(folder)}, handle)
                handle.write("\n")
            os.replace(temp, self.path)
        except OSError:
            pass
        finally:
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass


@dataclass(frozen=True)
class NameMapping:
    pattern: str
    description: str
    confidence: str
    source: str

    def as_dict(self):
        return dict(pattern=self.pattern, description=self.description,
                    confidence=self.confidence, source=self.source)


def _read_mappings(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("expected a list of mapping objects")
    rules = []
    patterns = set()
    for row in data:
        if not isinstance(row, dict):
            raise ValueError("each mapping must be an object")
        values = [row.get(field) for field in ("pattern", "description", "confidence", "source")]
        if any(not isinstance(v, str) or not v.strip() or not v.isprintable() for v in values):
            raise ValueError("each mapping requires printable pattern, description, confidence and source")
        if row["confidence"] not in ("documented", "inferred", "user"):
            raise ValueError("confidence must be documented, inferred or user")
        pattern = row["pattern"].upper()
        if pattern in patterns:
            raise ValueError("duplicate pattern: " + pattern)
        patterns.add(pattern)
        rules.append(NameMapping(pattern, *values[1:]))
    # Exact rules precede globs within a layer; glob order is explicit.
    return sorted(rules, key=lambda rule: any(c in rule.pattern for c in "*?["))


class FileNameMappings:
    def __init__(self, directory=None, bundled=None):
        self.user_path = Path(directory if directory is not None else config_dir()) / "ibm-file-mappings.json"
        self.bundled_path = Path(bundled) if bundled is not None else Path(__file__).with_name("ibm_file_mappings.json")
        self.warnings = []
        self.rules = []
        for path, optional in ((self.user_path, True), (self.bundled_path, False)):
            try:
                self.rules.extend(_read_mappings(path))
            except FileNotFoundError:
                if not optional:
                    self.warnings.append(f"Missing mapping file: {path}")
            except (OSError, ValueError) as exc:
                self.warnings.append(f"Could not load mappings from {path}: {exc}")

    def lookup(self, name):
        return next((rule for rule in self.rules if fnmatchcase(name.upper(), rule.pattern)), None)

    def display(self, name):
        rule = self.lookup(name)
        return f"{rule.description} [{rule.confidence}]" if rule else ""

    def details(self, name):
        rule = self.lookup(name)
        if rule:
            return (f"Filename interpretation: {rule.description}\n"
                    f"Evidence level: {rule.confidence}\nMapping source: {rule.source}\n"
                    "Filename mapping only; not a saved-content or compatibility guarantee.\n\n")
        return ""
