"""Read an export folder, only through its manifest. Never writes."""

import datetime
import json
import os
import re
import sys
from pathlib import Path

from .contract import Refusal, check_csv, check_json, check_vocab

ENV_VAR = "DESK_EXPORT_DIR"
DEFAULT_SCHEMA_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "schemas"
_SCHEMA_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
INDEX_SCHEMA = "applications-index"
TRAIL_SCHEMA = "trail"
EXPORT_SCHEMA = "export"
VOCAB_SCHEMA = "vocab"


class Feed:
    def __init__(self, name, rows, freshness, application_id=None):
        self.name = name
        self.rows = rows
        self.freshness = freshness
        self.application_id = application_id


class Entry:
    """One manifest row after the read: state is ok, missing or refused.

    rule is the fixed name of the broken rule (never a cell value); reason is
    the full refusal message for the command line.
    """

    def __init__(self, name, file, schema, freshness, application_id):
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
    if not root.is_dir():
        raise Refusal(f"{ENV_VAR} does not name a folder; check the path (use an absolute path, or run from the repo root)", "variable")
    return root.resolve()


def _safe_path(root, rel, label):
    """Resolve a manifest path inside root, or refuse."""
    if not isinstance(rel, str) or not rel:
        raise Refusal(f"{label}: the manifest row has no file; fix the manifest", "manifest row")
    if os.path.isabs(rel) or Path(rel).is_absolute():
        raise Refusal(f"{label}: absolute path {rel!r} is not allowed; use a path inside the export", "path")
    if ".." in Path(rel).parts:
        raise Refusal(f"{label}: path {rel!r} contains '..'; use a path inside the export", "path")
    path = (root / rel).resolve()
    if path != root and root not in path.parents:
        raise Refusal(f"{label}: path {rel!r} leaves the export folder; use a path inside it", "path")
    if not path.is_file():
        raise Refusal(f"{label}: file {rel!r} is missing; ask the sender for a fresh export", "file missing")
    return path


def _load_schema(schema_id, schema_dir, label):
    if not isinstance(schema_id, str) or not _SCHEMA_ID.match(schema_id):
        raise Refusal(f"{label}: schema id {schema_id!r} is not valid; fix the manifest", "schema")
    path = Path(schema_dir) / f"{schema_id}.schema.json"
    if not path.is_file():
        raise Refusal(f"{label}: no schema named {schema_id!r}; add it or fix the manifest", "schema")
    return json.loads(path.read_text(encoding="utf-8"))


def read_export(env=None, schema_dir=None):
    """Read every manifest row; return (root, [Entry]). Never raises for one bad feed.

    Raises Refusal for the variable, a missing manifest or an unreadable one.
    A feed that fails is an Entry with state refused (or missing) and its rule.
    """
    root = export_dir(env)
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        raise Refusal("manifest.json is missing from the export; ask the sender for a fresh export", "manifest missing")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        rows = manifest["feeds"]
        if not isinstance(rows, list):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        raise Refusal("manifest.json is not readable (want a 'feeds' list); ask for a fresh export", "manifest")
    schema_dir = DEFAULT_SCHEMA_DIR if schema_dir is None else Path(schema_dir)
    entries = []
    for raw in rows:
        if not isinstance(raw, dict):
            entry = Entry(None, None, None, None, None)
            entry.fail("refused", Refusal("manifest.json has a feed row that is not an object; fix the manifest", "manifest row"))
            entries.append(entry)
            continue
        entry = Entry(raw.get("name"), raw.get("file"), raw.get("schema"), raw.get("freshness"), raw.get("application_id"))
        entries.append(entry)
        label = f"feed {entry.name!r}"
        try:
            path = _safe_path(root, entry.file, label)
            schema = _load_schema(entry.schema, schema_dir, label)
            if not isinstance(entry.freshness, str) or not entry.freshness:
                raise Refusal(f"{label}: no freshness stamp in the manifest; fix the manifest", "freshness")
            entry.schema_doc = schema
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                raise Refusal(f"{label}: file is not UTF-8 text; ask the sender for a fresh export", "encoding")
            if schema.get("format") == "json":
                entry.rows = check_json(text, schema, label)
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
        label = f"feed {e.name!r}"
        if not isinstance(e.application_id, str) or not e.application_id:
            e.fail("refused", Refusal(f"{label}: the manifest row has no application_id; fix the manifest", "application_id missing"))
        elif e.application_id not in ids:
            e.fail("refused", Refusal(f"{label}: unknown application_id (not an id in the applications index); fix the manifest or the index", "unknown application_id"))
        elif e.application_id in named:
            e.fail("refused", Refusal(f"{label}: a second trail feed names the same application_id; one trail file per application", "duplicate application_id"))
        else:
            named.add(e.application_id)


def _join_vocab(entries):
    """An export feed's stage and state words must be in the vocab feed. Refuse by rule name."""
    vocabs = [e for e in entries if e.schema == VOCAB_SCHEMA and e.state == "ok"]
    for e in entries:
        if e.schema != EXPORT_SCHEMA or e.state != "ok" or not e.schema_doc.get("vocab_refs"):
            continue
        label = f"feed {e.name!r}"
        if len(vocabs) != 1:
            e.fail("refused", Refusal(f"{label}: needs exactly one good vocab feed to check its words; ask for a fresh export", "vocab feed"))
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
    return {e.name: Feed(e.name, e.rows, e.freshness, e.application_id) for e in entries}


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
        print(f"{feed.name}: {len(feed.rows)} rows, {state} as of {feed.freshness}")
    return 0
