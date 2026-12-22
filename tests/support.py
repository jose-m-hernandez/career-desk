"""Shared test helpers: path setup, a temp copy of the export, a name scan."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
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


def _fold(text):
    """NFKD, marks dropped, casefolded: an accented and a plain spelling compare equal."""
    plain = unicodedata.normalize("NFKD", text)
    return "".join(c for c in plain if not unicodedata.category(c).startswith("M")).casefold()


def name_scan(folder, barred=BARRED_NAMES):
    """Return (file, line number, reason) for each barred name or non-2099 year.

    A name is compared as written and also folded, so accents on either side do not hide it.
    """
    found = []
    for path in sorted(Path(folder).rglob("*")):
        if not path.is_file():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for name in barred:
                if name.lower() in line.lower() or _fold(name) in _fold(line):
                    found.append((path.name, number, "barred name"))
            for year in _YEAR.findall(line):
                if year != "2099":
                    found.append((path.name, number, "year outside 2099"))
    return found


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# Invented. A manifest word or file name that must reach no output.
PLANT = "ZZPLANTED"


def run_desk(export, *args):
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONIOENCODING="utf-8", **{ENV_VAR: str(export)})
    return subprocess.run([sys.executable, "-B", "-m", "career_desk", *args], env=env,
                          capture_output=True, text=True, encoding="utf-8")


def three_commands(case, export, out, *render_args):
    """Read, render and dump on export: no traceback, PLANT in no output. Returns (runs, page)."""
    page_file = Path(out) / "index.html"
    page_file.unlink(missing_ok=True)
    runs = [run_desk(export), run_desk(export, "render", "--out", str(out), *render_args), run_desk(export, "dump")]
    for run in runs:
        case.assertNotIn("Traceback", run.stdout + run.stderr)
        case.assertNotIn(PLANT, run.stdout + run.stderr)
    page = page_file.read_text(encoding="utf-8")
    case.assertNotIn(PLANT, page)
    return runs, page


def panel(page, title):
    """The one panel with this exact heading."""
    start = page.index(f"<h3>{title}</h3>")
    return page[start:page.index("</section>", start)]


def edit_row(export, index, **changes):
    """Change keys of one manifest row."""
    path = Path(export) / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["feeds"][index].update(changes)
    path.write_text(json.dumps(data), encoding="utf-8")


def use_fixture(export, name):
    """Replace the temp export with a copy of another shipped one."""
    shutil.rmtree(export)
    shutil.copytree(ROOT / "fixtures" / name, export)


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
