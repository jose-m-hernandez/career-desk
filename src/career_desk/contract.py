"""Schema check for one CSV feed. Pure: takes text and a schema, returns rows."""

import csv
import datetime
import io
import json
import re

_UTC = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
# Closed charset for an id (trail row id, application id). Opaque text.
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")


class Refusal(Exception):
    """The run must stop. The message says what to do.

    rule is a short fixed name for the broken rule. It never holds a cell
    value, so a page can print it and nothing else.
    """

    def __init__(self, message, rule="refused"):
        super().__init__(message)
        self.rule = rule


def check_csv(text, schema, label):
    """Return a list of row dicts, or raise Refusal.

    Checks: every schema column present, no extra column, date columns hold
    a real YYYY-MM-DD date. Text columns are opaque. Type "id" is non-empty,
    a closed charset, and unique in the file; "utc" is YYYY-MM-DDTHH:MM:SSZ;
    "sha256" is empty or 64 lowercase hex; "corrects" is empty or the id of an
    EARLIER row. A column's type is its schema's say; the Desk lists no kind
    and no stage name.
    """
    wanted = [c["name"] for c in schema["columns"]]
    types = {c["name"]: c["type"] for c in schema["columns"]}
    columns = {c["name"]: c for c in schema["columns"]}
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration:
        raise Refusal(f"{label}: file is empty; ask the sender for a fresh export", "empty file")
    missing = [n for n in wanted if n not in header]
    extra = [n for n in header if n not in wanted]
    if missing:
        raise Refusal(f"{label}: missing column(s) {missing}; fix the export or the schema", "missing column")
    if extra and not schema.get("extra_columns", False):
        raise Refusal(f"{label}: unexpected column(s) {extra}; fix the export or the schema", "unexpected column")
    if len(set(header)) != len(header):
        raise Refusal(f"{label}: a column name repeats; fix the export", "repeated column")
    rows = []
    seen = set()
    for number, fields in enumerate(reader, start=2):
        if not fields:
            continue
        if len(fields) != len(header):
            raise Refusal(f"{label}: line {number} has {len(fields)} fields, expected {len(header)}", "field count")
        row = dict(zip(header, fields))
        for name, kind in types.items():
            if kind == "date":
                _check_date(row[name], f"{label}: line {number} column {name}")
            elif kind == "enum":
                _check_enum(row[name], f"{label}: line {number} column {name}", columns[name])
            elif kind in _TYPED:
                _TYPED[kind](row[name], f"{label}: line {number} column {name}", seen)
        for name, kind in types.items():
            if kind == "id":
                seen.add(row[name])
        rows.append(row)
    return rows


_JSON_TYPES = {"int": int, "str": str, "list": list, "dict": dict}


def check_json(text, schema, label):
    """Return [document] (one parsed object), or raise Refusal.

    Checks: the text is JSON and an object; every schema key present; no extra
    key unless the schema allows it; each key has its schema type (a bool is
    not an int); each typed_paths entry (a vocab-style path) holds its type wherever it appears; require_version, when the schema has it, equals the feed's
    schema_version. Messages name a rule and a key from the SCHEMA, never a
    value from the feed.
    """
    try:
        doc = json.loads(text)
    except ValueError:
        raise Refusal(f"{label}: file is not JSON; ask the sender for a fresh export", "json")
    if not isinstance(doc, dict):
        raise Refusal(f"{label}: JSON top level is not an object; ask the sender for a fresh export", "json")
    wanted = {k["name"]: k["type"] for k in schema["keys"]}
    missing = [n for n in wanted if n not in doc]
    if missing:
        raise Refusal(f"{label}: missing key(s) {missing}; fix the export or the schema", "missing key")
    if len(doc) != len(wanted) and not schema.get("extra_keys", False):
        raise Refusal(f"{label}: unexpected key(s) in the file; fix the export or the schema", "unexpected key")
    for name, kind in wanted.items():
        value = doc[name]
        if kind == "date":
            if not isinstance(value, str):
                raise Refusal(f"{label}: key {name!r} is not a date string; fix the export", "type")
            try:
                _check_date(value, f"{label}: key {name!r}")
            except Refusal:
                raise Refusal(f"{label}: key {name!r} is not a YYYY-MM-DD date; fix the export", "date")
        elif kind == "str_list":
            if not isinstance(value, list) or not value or not all(isinstance(v, str) for v in value):
                raise Refusal(f"{label}: key {name!r} is not a non-empty list of strings; fix the export", "type")
        elif isinstance(value, bool) or not isinstance(value, _JSON_TYPES[kind]):
            raise Refusal(f"{label}: key {name!r} is not of type {kind}; fix the export", "type")
    for ref in schema.get("typed_paths", []):
        for value in _walk(doc, ref["path"]):
            if isinstance(value, bool) or not isinstance(value, _JSON_TYPES[ref["type"]]):
                raise Refusal(f"{label}: the value at {ref['path']} is not of type {ref['type']}; fix the export", "type")
    if "require_version" in schema and doc["schema_version"] != schema["require_version"]:
        raise Refusal(f"{label}: schema_version is not the one this Desk reads ({schema['require_version']}); ask for a matching export", "schema_version")
    return [doc]


def _walk(value, path):
    """Yield the values a vocab path points at. a[] = each list item, a{} = each key."""
    if not path:
        yield value
        return
    head, _, rest = path.partition(".")
    if head.endswith("[]"):
        items = value.get(head[:-2]) if isinstance(value, dict) else None
        for item in items if isinstance(items, list) else []:
            yield from _walk(item, rest)
    elif head.endswith("{}"):
        obj = value.get(head[:-2]) if isinstance(value, dict) else None
        for key in obj if isinstance(obj, dict) else []:
            yield from _walk(key, rest)
    else:
        if isinstance(value, dict) and head in value:
            yield from _walk(value[head], rest)


def check_vocab(doc, schema, vocab_doc, label):
    """Every word at a schema vocab_ref path is allowed, or refuse by rule 'vocab'.

    A ref names its list one of two ways: "vocab" is a list in the vocab feed;
    "values_of" is a key of the feed's own document whose string VALUES are the
    allowed words (a bucket is checked against the values of stage_buckets, not
    against a vocabulary). An empty string is allowed. The word is never put in
    the message.
    """
    for ref in schema.get("vocab_refs", []):
        if "values_of" in ref:
            source = doc.get(ref["values_of"])
            allowed = {v for v in source.values() if isinstance(v, str)} if isinstance(source, dict) else set()
            listname = f"the values of {ref['values_of']}"
        else:
            allowed = set(vocab_doc.get(ref["vocab"], []))
            listname = f"{ref['vocab']} of the vocab feed"
        for word in _walk(doc, ref["path"]):
            if word == "":
                continue
            if not isinstance(word, str) or word not in allowed:
                raise Refusal(f"{label}: a word at {ref['path']} is not in {listname}; the sender adds it first", "vocab")


def _check_date(value, where):
    # fromisoformat is lenient in newer Pythons; insist on the plain form.
    ok = len(value) == 10 and value[4] == "-" and value[7] == "-"
    if ok:
        try:
            datetime.date.fromisoformat(value)
        except ValueError:
            ok = False
    if not ok:
        raise Refusal(f"{where} is not a date (want YYYY-MM-DD, got {value!r})", "date")


def _check_id(value, where, seen):
    if not value:
        raise Refusal(f"{where} is empty; every row needs an id, fix the export", "id")
    if not _ID.match(value) or value.endswith("\n"):
        raise Refusal(f"{where} is not a valid id (1 to 32 characters of A-Za-z0-9 _ -; got {value!r}); fix the export", "id")
    if value in seen:
        raise Refusal(f"{where} repeats id {value!r}; ids must be unique, fix the export", "id")


def _check_utc(value, where, seen):
    ok = bool(_UTC.match(value))
    if ok:
        try:
            datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            ok = False
    if not ok:
        raise Refusal(f"{where} is not UTC ISO-8601 (want YYYY-MM-DDTHH:MM:SSZ, got {value!r}); fix the export", "utc")


def _check_sha256(value, where, seen):
    if value and not _HEX64.match(value):
        raise Refusal(f"{where} is not empty or 64 lowercase hex characters (got {value!r}); fix the export", "sha256")


def _check_enum(value, where, column):
    # The schema lists the values; the Desk's code lists none.
    if value not in column.get("values", []):
        raise Refusal(f"{where} is not one of the schema's listed values (got {value!r}); fix the export or the schema", "enum")


# Provisional charset for short_label: the sender owns the final one.
_SHORT_LABEL = re.compile(r"^[A-Za-z0-9 ._/-]{1,80}$")


def _check_short_label(value, where, seen):
    # fullmatch-style: "$" would accept a trailing newline, so test the end too.
    if not _SHORT_LABEL.match(value) or value.endswith("\n"):
        raise Refusal(f"{where} is not a short label (1 to 80 characters of A-Za-z0-9 space . _ / -; got {value!r}); fix the export", "short label")


def _check_corrects(value, where, seen):
    # seen holds only ids of EARLIER rows: this row's own id is added after.
    if value and value not in seen:
        raise Refusal(f"{where} names {value!r}, which is not an earlier row's id; fix the export", "corrects")


_TYPED = {"id": _check_id, "utc": _check_utc, "sha256": _check_sha256, "short_label": _check_short_label, "corrects": _check_corrects}
