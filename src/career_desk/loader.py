"""Read an export folder, only through its manifest. Never writes."""

import datetime
import json
import os
import re
import sys
from pathlib import Path

from .contract import Refusal, check_column_types, check_csv, check_json, check_vocab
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
        self.schema_doc = None
        self.rows = None
        self.rule = None
        self.reason = None

    def fail(self, state, err):
        self.state = state
        self.rows = None
        self.rule = err.rule
        self.reason = str(err)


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

    Raises Refusal for the variable, a missing manifest or an unreadable one.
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
    except (ValueError, KeyError, TypeError):
        raise Refusal("manifest.json is not readable (want a 'feeds' list); ask for a fresh export", "manifest")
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
            if not isinstance(entry.freshness, str) or not entry.freshness:
                raise Refusal(f"{label}: freshness", "freshness")
            entry.schema_doc = schema
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                raise Refusal(f"{label}: encoding", "encoding")
            except OSError:  # the error would quote the file name
                raise Refusal(f"{label}: unreadable", "unreadable")
            if schema.get("format") == "json":
                entry.rows = check_json(text, schema, label)
                if entry.schema == STEPS_SCHEMA:
                    check_steps(entry.rows[0], schema, label)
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
    for e in entries:
        if e.schema == INDEX_SCHEMA and e.state == "ok":
            ids.update(row["id"] for row in e.rows)
    named = set()
    for e in entries:
        if e.schema != TRAIL_SCHEMA or e.state != "ok":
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
        if e.schema != EXPORT_SCHEMA or e.state != "ok" or not e.schema_doc.get("vocab_refs"):
            continue
        label = e.label
        if len(vocabs) != 1:
            e.fail("refused", Refusal(f"{label}: vocab feed", "vocab feed"))
            continue
        try:
            check_vocab(e.rows[0], e.schema_doc, vocabs[0].rows[0], label)
        except Refusal as err:
            e.fail("refused", err)


def load_export(env=None, schema_dir=None):
    """Return {feed name: Feed} for every row in the manifest, or raise Refusal."""
    from .page import _apply_freshness  # imported here: page imports this module
    _, entries = read_export(env, schema_dir)
    _apply_freshness(entries)  # an unreadable stamp is refused, as on the page
    for e in entries:
        if e.state != "ok":
            raise Refusal(e.reason, e.rule)
    return {e.name: Feed(e.name, e.rows, e.freshness, e.application_id, e.label) for e in entries}


def main(argv=None):
    try:
        feeds = load_export()
    except Refusal as err:
        print(f"refused: {err}", file=sys.stderr)
        return 2
    from .page import _stale_days  # imported here: page imports this module
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    for feed in feeds.values():
        days = _stale_days(feed.freshness, now)
        state = "fresh" if days is None else f"stale, {days} d,"
        print(f"{feed.label}: {len(feed.rows)} rows, {state} as of {feed.freshness}")
    return 0
