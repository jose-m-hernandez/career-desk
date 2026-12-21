"""Shared test helpers: path setup, a temp copy of the export, a name scan."""

import hashlib
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from career_desk.loader import ENV_VAR  # noqa: E402

FIXTURE_EXPORT = ROOT / "fixtures" / "export"
SCHEMA_DIR = ROOT / "fixtures" / "schemas"

# An invented stand-in for a barred name list. Not a real person.
BARRED_NAMES = ["Jordan Whitfield"]
_YEAR = re.compile(r"\b(?:19|20)\d\d\b")


def name_scan(folder, barred=BARRED_NAMES):
    """Return (file, line number, reason) for each barred name or non-2099 year."""
    found = []
    for path in sorted(Path(folder).rglob("*")):
        if not path.is_file():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for name in barred:
                if name.lower() in line.lower():
                    found.append((path.name, number, "barred name"))
            for year in _YEAR.findall(line):
                if year != "2099":
                    found.append((path.name, number, "year outside 2099"))
    return found


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class ExportCase(unittest.TestCase):
    """Gives each test a temp copy of the invented export in self.export."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(self._cleanup)
        self.export = self.tmp / "export"
        shutil.copytree(FIXTURE_EXPORT, self.export)

    def _cleanup(self):
        for path in [self.tmp, *self.tmp.rglob("*")]:
            if not path.is_symlink():
                path.chmod(0o755 if path.is_dir() else 0o644)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def env(self):
        return {ENV_VAR: str(self.export)}

    def set_manifest_file(self, rel):
        path = self.export / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        if rel is None:
            del data["feeds"][0]["file"]
        else:
            data["feeds"][0]["file"] = rel
        path.write_text(json.dumps(data), encoding="utf-8")
