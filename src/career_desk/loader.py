"""Read an export folder, only through its manifest. Never writes."""

import csv
import datetime
import io
import json
import os
import re
import sys
from pathlib import Path

from . import intake
from .contract import _OPAQUE_ID, Refusal, check_column_types, check_csv, check_json, check_vocab
from .steps import STEPS_SCHEMA, check_steps

ENV_VAR = "DESK_EXPORT_DIR"
DEFAULT_SCHEMA_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "schemas"
_SCHEMA_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
INDEX_SCHEMA = "applications-index"
TRAIL_SCHEMA = "trail"
EXPORT_SCHEMA = "export"
VOCAB_SCHEMA = "vocab"
# A manifest name is printed only when it is one of these; else the feed's position.
# A list and not a shape: any lower-case word, a company's slug included, fits a shape.
# A new kind of feed needs its name added here to be named in output.
_PRINTABLE_NAMES = frozenset({"applications-index", "trail", "export", "vocab", "deadline", "application-steps"})
# The closed set of feed file names, with trail-<id>.csv beside it. A manifest
# row cannot make any other name allowed. A new JSON feed needs its ruled row in intake.py.
_CLOSED_FILES = frozenset({"applications-index.csv"}) | frozenset(intake.FEEDS)
_TRAIL_FILE = re.compile(f"trail-{_OPAQUE_ID.pattern}\\.csv")


def _feed_label(name, position):
    """What a printed line calls the feed. position counts manifest rows from 1."""
    if isinstance(name, str) and name in _PRINTABLE_NAMES:
        return name
    return f"feed {position}"


def _text(value):
    """A manifest value an entry may keep: a string, else None (never a list or an object)."""
    return value if isinstance(value, str) else None


class Feed:
    def __init__(self, name, rows, freshness, application_id=None, label=None):
        self.name = name
        self.label = label
        self.rows = rows
        self.freshness = freshness
        self.application_id = application_id


class Entry:
    """One manifest row after the read: state is ok, missing or refused.

    rule is the fixed name of the broken rule (never a cell value); reason is
    the full refusal message for the command line.
    """

    def __init__(self, name, file, schema, freshness, application_id, label):
        self.label = label
        self.name = name
        self.file = file
        self.schema = schema
        self.freshness = freshness
        self.application_id = application_id
        self.state = "ok"
        self.view_refused = False  # read, then refused by the view built from it (desk.read_model)
        self.schema_doc = None
        self.rows = None
        self.rule = None
        self.reason = None
        self.lacks_key = False  # the export feed lacks a required key; render then exits non-zero
        self.orphan = False  # a trail whose application the index, though read, does not have
        self.orphan_rows = 0  # its rows
        self.orphan_unread = False  # a trail like that whose rows could not be counted
        self.read_rows = None  # a trail's rows, when its text was read

    def fail(self, state, err):
        self.state = state
        self.rows = None
        self.rule = err.rule
        self.reason = str(err)


def _data_rows(text):
    """The rows under the header, blank lines apart, or None when the text does not read as CSV."""
    try:
        found = sum(1 for row in csv.reader(io.StringIO(text)) if row)
    except csv.Error:
        return None
    return max(0, found - 1)


def export_dir(env=None):
    """The export folder from the variable alone. No default, no fallback."""
    env = os.environ if env is None else env
    value = env.get(ENV_VAR, "")
    if not value.strip():
        raise Refusal(f"{ENV_VAR} is not set; set it to the export folder you were sent (use an absolute path, or run from the repo root)", "variable")
    root = Path(value)
    try:
        found = root.is_dir()
        resolved = root.resolve() if found else None
    except OSError:  # no search permission, a name too long: the error would quote the path
        raise Refusal(f"{ENV_VAR} is unreadable; check the path and the permissions on the folder and its parents", "unreadable")
    if not found:
        raise Refusal(f"{ENV_VAR} does not name a folder; check the path (use an absolute path, or run from the repo root)", "variable")
    return resolved


def _safe_path(root, rel, label):
    """Resolve a manifest path inside root, or refuse."""
    if not isinstance(rel, str) or not rel:
        raise Refusal(f"{label}: manifest row", "manifest row")
    if os.path.isabs(rel) or Path(rel).is_absolute():
        raise Refusal(f"{label}: path", "path")
    if ".." in Path(rel).parts:
        raise Refusal(f"{label}: path", "path")
    try:
        path = (root / rel).resolve()
        inside = path == root or root in path.parents
        found = inside and path.is_file()
    except (OSError, ValueError, RuntimeError):  # a name too long, a symlink loop (3.9): the error quotes the path
        raise Refusal(f"{label}: path", "path")
    if not inside:
        raise Refusal(f"{label}: path", "path")
    if not found:
        raise Refusal(f"{label}: file missing", "file missing")
    return path


def _check_folder(root, rows):
    """Refuse a folder holding anything but the manifest, the files it lists from the closed set, and .DS_Store.

    Each of those must be a regular file and not a symlink. The refusal gives a count and no name.
    """
    allowed = {"manifest.json", ".DS_Store"}
    for raw in rows:
        name = raw.get("file") if isinstance(raw, dict) else None
        if isinstance(name, str) and (name in _CLOSED_FILES or _TRAIL_FILE.fullmatch(name)):
            allowed.add(name)
    try:
        with os.scandir(root) as found:
            unlisted = sum(not (item.name in allowed and item.is_file(follow_symlinks=False)) for item in found)
    except OSError:  # the error would quote the path
        raise Refusal("the export folder could not be listed; check its permissions", "unlisted")
    if unlisted:
        raise Refusal(f"the export folder holds {unlisted} unlisted item(s); remove them or ask for a fresh export",
                      "unlisted")


def _load_schema(schema_id, schema_dir, label):
    if not isinstance(schema_id, str) or not _SCHEMA_ID.match(schema_id):
        raise Refusal(f"{label}: schema", "schema")
    path = Path(schema_dir) / f"{schema_id}.schema.json"
    try:
        found = path.is_file()
    except OSError:  # as in _safe_path: the error would quote the schema id
        found = False
    if not found:
        raise Refusal(f"{label}: schema", "schema")
    schema = json.loads(path.read_text(encoding="utf-8"))
    if schema.get("format") != "json":
        check_column_types(schema, label)
    return schema


def read_export(env=None, schema_dir=None):
    """Read every manifest row; return (root, [Entry]). Never raises for one bad feed.

    Raises Refusal for the variable, a missing manifest or an unreadable one,
    and for a folder holding an unlisted item (rule unlisted), before any feed is opened.
    A feed that fails is an Entry with state refused (or missing) and its rule.
    """
    root = export_dir(env)
    manifest_path = root / "manifest.json"
    unreadable = "manifest.json is unreadable; check its permissions and the export folder's, or ask for a fresh export"
    try:
        found = manifest_path.is_file()
    except OSError:  # the error would quote the path
        raise Refusal(unreadable, "unreadable")
    if not found:
        raise Refusal("manifest.json is missing from the export; ask the sender for a fresh export", "manifest missing")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        rows = manifest["feeds"]
        if not isinstance(rows, list):
            raise TypeError
    except OSError:
        raise Refusal(unreadable, "unreadable")
    except (ValueError, KeyError, TypeError, RecursionError):
        raise Refusal("manifest.json is not readable (want a 'feeds' list); ask for a fresh export", "manifest")
    _check_folder(root, rows)
    schema_dir = DEFAULT_SCHEMA_DIR if schema_dir is None else Path(schema_dir)
    entries = []
    for position, raw in enumerate(rows, start=1):
        if not isinstance(raw, dict):
            entry = Entry(None, None, None, None, None, _feed_label(None, position))
            entry.fail("refused", Refusal("manifest.json has a feed row that is not an object; fix the manifest", "manifest row"))
            entries.append(entry)
            continue
        name, application_id = raw.get("name"), raw.get("application_id")
        entry = Entry(_text(name), _text(raw.get("file")), _text(raw.get("schema")), _text(raw.get("freshness")),
                      _text(application_id), _feed_label(name, position))
        entries.append(entry)
        label = entry.label
        try:
            if not isinstance(name, str) or not (application_id is None or isinstance(application_id, str)):
                raise Refusal(f"{label}: manifest row", "manifest row")
            path = _safe_path(root, entry.file, label)
            schema = _load_schema(entry.schema, schema_dir, label)
            ruled = intake.check_binding(entry.file, entry.schema, schema, label)
            if not isinstance(entry.freshness, str) or not entry.freshness:
                raise Refusal(f"{label}: freshness", "freshness")
            entry.schema_doc = schema
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                raise Refusal(f"{label}: encoding", "encoding")
            except OSError:  # the error would quote the file name
                raise Refusal(f"{label}: unreadable", "unreadable")
            if entry.schema == TRAIL_SCHEMA:
                entry.read_rows = _data_rows(text)
            if ruled:  # parse refusals, then the schema's checks, then the ruled row
                intake.check_parse(text, label)
                entry.rows = check_json(text, schema, label)
                if entry.schema == STEPS_SCHEMA:
                    check_steps(entry.rows[0], schema, label)
                try:
                    intake.check_feed(entry.schema, entry.rows[0], label)
                except Refusal as err:
                    if entry.schema != EXPORT_SCHEMA or err.rule != "missing key":
                        raise
                    entry.lacks_key = True
                    # entry.file passed check_binding, so it is the feed's one fixed name
                    raise Refusal(f"{err} in {entry.file}", err.rule)
            else:
                entry.rows = check_csv(text, schema, label)
        except Refusal as err:
            entry.fail("missing" if err.rule == "file missing" else "refused", err)
    _join(entries)
    _join_vocab(entries)
    return root, entries


def _join(entries):
    """A trail feed names its application. Check it against the index ids."""
    ids = set()
    index_read = any(e.schema == INDEX_SCHEMA and e.state == "ok" for e in entries)
    for e in entries:
        if e.schema == INDEX_SCHEMA and e.state == "ok":
            ids.update(row["id"] for row in e.rows)
    named = set()
    for e in entries:
        if e.schema != TRAIL_SCHEMA:
            continue
        # Before any other rule: whatever else is wrong with the feed, an id the index lacks is not drawn.
        if index_read and isinstance(e.application_id, str) and e.application_id and e.application_id not in ids:
            e.orphan = True
            rows = len(e.rows) if e.state == "ok" else e.read_rows
            e.orphan_rows = rows or 0
            e.orphan_unread = rows is None
        if e.state != "ok":
            continue
        label = e.label
        if not isinstance(e.application_id, str) or not e.application_id:
            e.fail("refused", Refusal(f"{label}: application_id missing", "application_id missing"))
        elif e.application_id not in ids:
            e.fail("refused", Refusal(f"{label}: unknown application_id", "unknown application_id"))
        elif e.application_id in named:
            e.fail("refused", Refusal(f"{label}: duplicate application_id", "duplicate application_id"))
        elif e.file != f"trail-{e.application_id}.csv":
            e.fail("refused", Refusal(f"{label}: trail file name", "trail file name"))
        else:
            named.add(e.application_id)


def _join_vocab(entries):
    """An export feed's stage and state words must be in the vocab feed. Refuse by rule name."""
    vocabs = [e for e in entries if e.schema == VOCAB_SCHEMA and e.state == "ok"]
    for e in entries:
        if e.schema != EXPORT_SCHEMA or e.state != "ok":
            continue
        label = e.label
        if len(vocabs) != 1:
            e.fail("refused", Refusal(f"{label}: vocab feed", "vocab feed"))
            continue
        try:
            refs = list(intake.VOCAB_REFS) + e.schema_doc.get("vocab_refs", [])
            check_vocab(e.rows[0], {"vocab_refs": refs}, vocabs[0].rows[0], label)
        except Refusal as err:
            e.fail("refused", err)


def load_export(env=None, schema_dir=None):
    """Return {feed name: Feed} for every row in the manifest, or raise Refusal."""
    return _feeds(_read_all_ok(env, schema_dir))


def _read_all_ok(env, schema_dir):
    """The manifest's entries, every one of them read, or raise Refusal for the first that is not."""
    from .page import _apply_freshness  # imported here: page imports this module
    _, entries = read_export(env, schema_dir)
    _apply_freshness(entries)  # an unreadable stamp is refused, as on the page
    for e in entries:
        if e.state != "ok":
            raise Refusal(e.reason, e.rule)
    return entries


def _feeds(entries):
    return {e.name: Feed(e.name, e.rows, e.freshness, e.application_id, e.label) for e in entries}


def main(argv=None):
    try:
        entries = _read_all_ok(None, None)
        feeds = _feeds(entries)  # before the views: a refused one drops its entry's rows
        from . import desk  # imported here: desk imports this module
        desk.read_model(entries)  # as the page does: a view that refuses the export or the deadline marks it
        for e in entries:
            if e.view_refused:
                raise Refusal(f"{e.label}: {e.rule}: {e.reason}", e.rule)
    except Refusal as err:
        print(f"refused: {err}", file=sys.stderr)
        return 2
    from .page import FUTURE, _future, _stale_days  # imported here: page imports this module
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    for feed in feeds.values():
        days = _stale_days(feed.freshness, now)
        state = "fresh" if days is None else f"stale, {days} d,"
        if _future(feed.freshness, now):
            state = f"{FUTURE},"
        print(f"{feed.label}: {len(feed.rows)} rows, {state} as of {feed.freshness}")
    return 0
