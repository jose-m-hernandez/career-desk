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
from .contract import _OPAQUE_ID, Refusal, check_column_types, check_csv, check_json, check_vocab, index_ids
from .steps import STEPS_SCHEMA, check_steps

ENV_VAR = "DESK_EXPORT_DIR"
DEFAULT_SCHEMA_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "schemas"
_SCHEMA_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
INDEX_SCHEMA = "applications-index"
TRAIL_SCHEMA = "trail"
EXPORT_SCHEMA = "export"
_EXPORT_FILE = "export.json"  # the one file an export feed may be read from (intake.FEEDS)
VOCAB_SCHEMA = "vocab"
# The feeds with a version 2 shape: a version 2 manifest reads each by <id>.v2.schema.json.
# A list in code and not "the file is there", so that a missing v2 schema refuses the feed
# instead of quietly reading it as version 1.
_HAS_V2 = frozenset({INDEX_SCHEMA, EXPORT_SCHEMA, STEPS_SCHEMA})
# A view takes one export, one deadline and one index: with two it can show neither, so no command exits 0.
# Steps and vocab are not here: a second one of either is refused where it is read.
# TODO(one-of): a new feed that a view takes exactly one of belongs here.
_ONE_OF = (EXPORT_SCHEMA, "deadline", INDEX_SCHEMA)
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
        self.application_id = application_id  # a trail's: the id it names, whichever kind id_key says
        self.id_key = "application_id"  # or "role_id": version 2, a trail of a role not yet sent
        self.version = 1  # the manifest's contract version, the same on every entry
        self.state = "ok"
        self.view_refused = False  # read, then refused by the view built from it (desk.read_model)
        self.schema_doc = None
        self.rows = None
        self.rule = None
        self.reason = None
        self.lacks_key = False  # the export feed lacks a required key; render then exits non-zero
        # A trail whose application the index, though read, does not have. Version 1 refuses it; in
        # version 2 it is read, not drawn, and stated as a fault (desk.py).
        self.orphan = False
        self.unchecked = False  # a version 2 trail with no index read: its id may be unmatched, so it is not shown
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


def _load_schema(schema_id, schema_dir, label, version=1):
    if not isinstance(schema_id, str) or not _SCHEMA_ID.match(schema_id):
        raise Refusal(f"{label}: schema", "schema")
    suffix = ".v2" if version == 2 and schema_id in _HAS_V2 else ""  # no id holds a dot (_SCHEMA_ID)
    path = Path(schema_dir) / f"{schema_id}{suffix}.schema.json"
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


def _name_missing_key(root, entry, schema_dir):
    """Check an export feed already refused for something else for a missing key, at any depth.

    render does not exit 0 on a missing key, so no other fault may hide one. The key
    lists are the export's whatever the row names, as the row may be what is wrong: the
    export schema's top-level keys first, then every object's (intake.check_keys).
    The entry is left as it is when the file cannot be read and parsed.
    """
    try:
        text = _safe_path(root, entry.file, entry.label).read_text(encoding="utf-8")
        # Only the key names are used, so an integer stays as its digits. Converting one over the
        # limit some Pythons set (4300 digits by default) raises ValueError, which would leave the
        # missing key unsaid and render exiting 0. Change this if a value is ever read from doc.
        doc = json.loads(text, parse_int=str)
        keys = _load_schema(EXPORT_SCHEMA, schema_dir, entry.label, entry.version)["keys"]
    except (Refusal, OSError, ValueError, RecursionError):
        return
    if not isinstance(doc, dict):
        return
    try:
        key = next((k["name"] for k in keys if k["name"] not in doc), None)
        if key is not None:
            raise Refusal(f"{entry.label}: {key}: missing key", "missing key")
        intake.check_keys(EXPORT_SCHEMA, doc, entry.label, entry.version)
    except Refusal as err:
        entry.lacks_key = True
        # The line's key path is the Desk's own names for the keys, never a word from the feed.
        entry.fail("refused", Refusal(f"{err} in {entry.file}", err.rule))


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
    version = manifest.get("schema_version", 1)
    if type(version) is not int or version not in (1, 2):  # the value is not echoed
        raise Refusal("manifest.json has a schema_version the Desk does not know; ask for a fresh export", "schema_version")
    schema_dir = DEFAULT_SCHEMA_DIR if schema_dir is None else Path(schema_dir)
    entries = []
    for position, raw in enumerate(rows, start=1):
        if not isinstance(raw, dict):
            entry = Entry(None, None, None, None, None, _feed_label(None, position))
            entry.version = version
            entry.fail("refused", Refusal("manifest.json has a feed row that is not an object; fix the manifest", "manifest row"))
            entries.append(entry)
            continue
        name, application_id, role_id = raw.get("name"), raw.get("application_id"), raw.get("role_id")
        entry = Entry(_text(name), _text(raw.get("file")), _text(raw.get("schema")), _text(raw.get("freshness")),
                      _text(application_id), _feed_label(name, position))
        entry.version = version
        entries.append(entry)
        label = entry.label
        try:
            if not isinstance(name, str) or not (application_id is None or isinstance(application_id, str)):
                raise Refusal(f"{label}: manifest row", "manifest row")
            if "role_id" in raw:  # version 2, a trail row, in place of application_id
                if version != 2 or entry.schema != TRAIL_SCHEMA or "application_id" in raw or not isinstance(role_id, str):
                    raise Refusal(f"{label}: manifest row", "manifest row")
                entry.application_id, entry.id_key = role_id, "role_id"
            path = _safe_path(root, entry.file, label)
            schema = _load_schema(entry.schema, schema_dir, label, version)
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
                try:
                    entry.rows = check_json(text, schema, label)
                except Refusal as err:
                    if entry.schema != EXPORT_SCHEMA or err.rule != "missing key":
                        raise
                    entry.lacks_key = True
                    # The key is the schema's name for it, never a word from the feed.
                    doc = json.loads(text)
                    key = next(k["name"] for k in schema["keys"] if k["name"] not in doc)
                    raise Refusal(f"{label}: {key}: {err.rule} in {entry.file}", err.rule)
                if entry.schema == STEPS_SCHEMA:
                    check_steps(entry.rows[0], schema, label, version)
                try:
                    intake.check_feed(entry.schema, entry.rows[0], label, version)
                except Refusal as err:
                    if entry.schema != EXPORT_SCHEMA or err.rule != "missing key":
                        raise
                    entry.lacks_key = True
                    # entry.file passed check_binding, so it is the feed's one fixed name
                    raise Refusal(f"{err} in {entry.file}", err.rule)
            else:
                entry.rows = check_csv(text, schema, label)
                if version == 2 and entry.schema == INDEX_SCHEMA:
                    intake.check_index(entry.rows, label)
                    for row in entry.rows:  # "id" is what the page lists, selects and links a row by
                        row["id"] = row["application_id"] or row["role_id"]
        except Refusal as err:
            entry.fail("missing" if err.rule == "file missing" else "refused", err)
            if entry.file == _EXPORT_FILE and not entry.lacks_key:
                _name_missing_key(root, entry, schema_dir)
    _refuse_repeated_index(entries)
    _join(entries)
    _join_steps(entries)
    _join_vocab(entries)
    return root, entries


def _refuse_repeated_index(entries):
    """Two index entries: neither is read, since a view takes one (_ONE_OF). Each entry that reads gets the
    reason second_feeds gives; one already refused keeps its own fault, which says more.
    """
    doubled = [err for err in second_feeds(entries) if err.rule == f"{INDEX_SCHEMA} feed"]
    if doubled:
        for e in entries:
            if e.schema == INDEX_SCHEMA and e.state == "ok":
                e.fail("refused", doubled[0])


def _index_read(e):
    """An index the join may take ids from: read, and with a stamp that reads (the page refuses the rest)."""
    from .page import _parse_stamp  # imported here: page imports this module
    return e.schema == INDEX_SCHEMA and e.state == "ok" and _parse_stamp(e.freshness) is not None


def _join(entries):
    """A trail feed names its application (or in version 2 its role). Check it against the index ids."""
    rows = []
    index_read = any(_index_read(e) for e in entries)
    for e in entries:
        if _index_read(e):
            rows.extend(e.rows)
    apps, roles = index_ids(rows)
    ids = {"application_id": apps, "role_id": roles}
    named = set()
    for e in entries:
        if e.schema != TRAIL_SCHEMA:
            continue
        key = e.id_key
        # Before any other rule: whatever else is wrong with the feed, an id the index lacks is not drawn.
        if index_read and isinstance(e.application_id, str) and e.application_id and e.application_id not in ids[key]:
            e.orphan = True
            count = len(e.rows) if e.state == "ok" else e.read_rows
            e.orphan_rows = count or 0
            e.orphan_unread = count is None
        e.unchecked = e.version == 2 and not index_read
        if e.state != "ok":
            continue
        label = e.label
        if not isinstance(e.application_id, str) or not e.application_id:
            e.fail("refused", Refusal(f"{label}: {key} missing", f"{key} missing"))
        elif e.application_id not in ids[key] and not (e.orphan and e.version == 2):
            e.fail("refused", Refusal(f"{label}: unknown {key}", f"unknown {key}"))
        elif (key, e.application_id) in named:
            e.fail("refused", Refusal(f"{label}: duplicate {key}", f"duplicate {key}"))
        elif e.file != f"trail-{e.application_id}.csv":
            e.fail("refused", Refusal(f"{label}: trail file name", "trail file name"))
        else:
            named.add((key, e.application_id))
    # A role's trail that every one of its applications has its own trail in place of would be shown nowhere.
    for e in entries:
        if e.schema == TRAIL_SCHEMA and e.state == "ok" and e.id_key == "role_id" and not e.orphan:
            if all(("application_id", row["id"]) in named for row in roles[e.application_id]):
                e.fail("refused", Refusal(f"{e.label}: duplicate role_id", "duplicate role_id"))


def _join_steps(entries):
    """Refuse a steps feed with an entry that names, by role_id, a role already sent.

    Only a version 2 entry has a role_id, and one that fills it is not sent (intake.py). A role
    with an unsent index row has that row only (intake.check_index), so any application_id on the
    role's rows means it was sent, and the entry would take a sent application's row. With no
    index read there is nothing to check against. The line names the entry's place, never its id.
    """
    _, roles = index_ids([row for e in entries if e.schema == INDEX_SCHEMA and e.state == "ok" for row in e.rows])
    for e in entries:
        if e.schema != STEPS_SCHEMA or e.state != "ok":
            continue
        for number, app in enumerate(e.rows[0]["applications"], start=1):
            if any(row["application_id"] for row in roles.get(app.get("role_id"), [])):
                e.fail("refused", Refusal(f"{e.label}: entry {number}: applications[].role_id: sent role", "sent role"))
                break


def trails_by_row(entries, rows):
    """{index row id: trail entry}. A row takes the trail naming it, else (version 2) the one naming its role."""
    apps, roles = index_ids(rows)
    trails = [e for e in entries if e.schema == TRAIL_SCHEMA]
    out = {}
    for e in trails:
        if e.id_key == "role_id":
            for row in roles.get(e.application_id, []):
                out[row["id"]] = e
    for e in trails:
        if e.id_key == "application_id" and e.application_id in apps:
            out[e.application_id] = e
    return out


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
    """Return {feed name: Feed}, or raise Refusal. Of two rows that share a name the later is kept;
    the plain read lists every row (_feed_list).
    """
    return _feeds(_read_all_ok(env, schema_dir))


def _read_all_ok(env, schema_dir):
    """The manifest's entries, every one of them read, or raise Refusal for the first that is not."""
    from .page import _apply_freshness  # imported here: page imports this module
    _, entries = read_export(env, schema_dir)
    _apply_freshness(entries)  # an unreadable stamp is refused, as on the page
    for e in entries:
        if e.state != "ok":
            raise Refusal(e.reason, e.rule)
    doubled = second_feeds(entries)  # after the feeds' own faults, which say more
    if doubled:
        raise doubled[0]
    return entries


def second_feeds(entries):
    """A Refusal for each kind of feed in _ONE_OF that the manifest names more than once."""
    return [Refusal(f"the manifest names more than one {schema} feed; ask for a fresh export", f"{schema} feed")
            for schema in _ONE_OF if sum(e.schema == schema for e in entries) > 1]


def _feed_list(entries):
    """One Feed per manifest row, in manifest order. A name is the sender's word and can repeat."""
    return [Feed(e.name, e.rows, e.freshness, e.application_id, e.label) for e in entries]


def _feeds(entries):
    return {feed.name: feed for feed in _feed_list(entries)}


def main(argv=None):
    try:
        entries = _read_all_ok(None, None)
        feeds = _feed_list(entries)  # before the views: a refused one drops its entry's rows
        from . import desk  # imported here: desk imports this module
        model = desk.read_model(entries)  # as the page does: a view that refuses the export or the deadline marks it
        for e in entries:
            if e.view_refused:
                raise Refusal(f"{e.label}: {e.rule}: {e.reason}", e.rule)
        faults = desk.fault_lines(entries, model)  # version 2's; none in version 1
    except Refusal as err:
        print(f"refused: {err}", file=sys.stderr)
        return 2
    from .page import FUTURE, _future, _shown, _stale_days  # imported here: page imports this module
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    for feed in feeds:
        days = _stale_days(feed.freshness, now)
        state = "fresh" if days is None else f"stale, {days} d,"
        if _future(feed.freshness, now):
            state = f"{FUTURE},"
        print(f"{feed.label}: {len(feed.rows)} rows, {state} as of {_shown(feed.freshness)}")  # local, as the page shows it
    for line in faults:  # stated like a stale feed: nothing is refused, so the exit stays 0
        print(f"fault: {line}")
    return 0
