"""Schema check for one CSV feed. Pure: takes text and a schema, returns rows.

Also withhold(), the character rule for export text on its way out: the JSON
feeds' strings are not typed as the CSV cells are.
"""

import csv
import datetime
import io
import json
import re
import unicodedata

# Every pattern is ASCII and is used with fullmatch: a trailing newline is refused.
# Only the two label types take letters beyond ASCII (_label_ok, below).
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_HEX64 = re.compile(r"[0-9a-f]{64}")
# An id (trail row id, application id), minted by the sender.
_OPAQUE_ID = re.compile(r"[A-Z][0-9]{4,6}")
# A company or role (name_label) and an evidence cell (short_label) take letters of
# any language. It is an allow list: letters, ASCII digits, the type's punctuation,
# and accents and vowel signs (marks) that follow a letter.
# The punctuation beyond ASCII is the curly apostrophe, the en dash and the em dash.
_NAME_PUNCT = frozenset(" ._/-&,'()+") | {chr(0x2019), chr(0x2013), chr(0x2014)}
_SHORT_PUNCT = frozenset(" ._-")
_LABEL_MAX = 80
_MARKS_MAX = 4  # in a row; more stack up over the neighbouring lines
# Characters Unicode files as letters or marks that draw as nothing, or as another letter.
_INVISIBLE = ((0x034F, 0x034F), (0x115F, 0x1160), (0x17B4, 0x17B5), (0x180B, 0x180F), (0x3164, 0x3164),
              (0xFE00, 0xFE0F), (0xFFA0, 0xFFA0), (0xE0100, 0xE01EF))
_LOOKALIKE = ((0xFF00, 0xFFEF), (0x1D400, 0x1D7FF))
# What no export or deadline string may hold on the page or in dump: controls (a
# newline and a tab among them, so a note of several lines is withheld whole), format characters,
# surrogates, private use, unassigned, line and paragraph separators, and _INVISIBLE. Which points
# are unassigned follows the running Python's Unicode version. Not the label allow list above: real
# titles can use punctuation it refuses.
_BARRED_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})
# A value held directly under one of these keys is a name, and also bars _LOOKALIKE.
# TODO(name-keys): a new field that holds a company or a title needs its key here.
_NAME_KEYS = frozenset({"company", "role", "employer", "title", "employer_canonical", "title_canonical", "title_display"})
# https, a host of two or more labels (the last starts with a letter), no port.
_URL = re.compile(r"https://(?:[A-Za-z0-9-]+\.)+[A-Za-z][A-Za-z0-9-]*(?:/[!-~]*)?")
_URL_BARRED = frozenset("?#@\\")
_URL_MAX = 300


class Refusal(Exception):
    """The run must stop. The message says what was refused.

    rule is a short fixed name for the broken rule. It never holds a cell
    value, so a page can print it and nothing else. A message never holds a
    cell value or a header name either.
    """

    def __init__(self, message, rule="refused"):
        super().__init__(message)
        self.rule = rule


def _refuse(where, rule):
    raise Refusal(f"{where}: {rule}", rule)


class Withheld(str):
    """What stands where a string was withheld. It reads as the dash (a key may add a number to it);
    the type is what lets the page and dump count it, and tell it from a dash the export sent."""

    def __new__(cls, text="\u2013"):
        return super().__new__(cls, text)


def _barred(text, extra=()):
    return any(unicodedata.category(char) in _BARRED_CATEGORIES
               or any(low <= ord(char) <= high for low, high in _INVISIBLE + extra) for char in text)


def withhold(tree, name=False):
    """A copy of a view model with every barred string, value or dict key, replaced by a Withheld.

    One value goes, never the row or the feed. Apply it to a finished model only: sorting, counting
    and matching must see the raw words. name says the value sits under one of _NAME_KEYS.
    """
    if isinstance(tree, str):
        return Withheld() if _barred(tree, _LOOKALIKE if name else ()) else tree
    if isinstance(tree, list):
        return [withhold(value) for value in tree]
    if not isinstance(tree, dict):
        return tree
    kept = {key for key in tree if not (isinstance(key, str) and _barred(key))}
    out = {}
    for key, value in tree.items():
        new = key
        if key not in kept:  # numbered past any key already there, so that none overwrites another
            new, number = Withheld(), 1
            while new in kept or new in out:
                number += 1
                new = Withheld(f"\u2013 {number}")
        out[new] = withhold(value, key in _NAME_KEYS)
    return out


def count_withheld(tree):
    """How many places in a withheld model hold a Withheld, keys included."""
    if isinstance(tree, dict):
        return sum(count_withheld(key) + count_withheld(value) for key, value in tree.items())
    if isinstance(tree, list):
        return sum(map(count_withheld, tree))
    return int(isinstance(tree, Withheld))


def check_csv(text, schema, label):
    """Return a list of row dicts, or raise Refusal.

    Checks: every schema column present, no extra column, and each cell has its
    column's type. Every type is closed (CSV_TYPES): "opaque_id" is unique in
    the file, "opaque_id_or_empty" too once filled, and "opaque_ref" is an id that
    may repeat; "corrects" is empty or the id of an EARLIER row; "enum" takes the
    values its schema lists, and the Desk's code lists none.
    """
    wanted = [c["name"] for c in schema["columns"]]
    types = {c["name"]: c["type"] for c in schema["columns"]}
    columns = {c["name"]: c for c in schema["columns"]}
    try:
        records = list(csv.reader(io.StringIO(text)))
    except csv.Error:  # a cell over the module's field limit, say
        _refuse(label, "csv")
    if not records:
        _refuse(label, "empty file")
    header = records[0]
    missing = [n for n in wanted if n not in header]
    extra = [n for n in header if n not in wanted]
    if missing:
        _refuse(label, "missing column")
    if extra and not schema.get("extra_columns", False):
        _refuse(label, "unexpected column")
    if len(set(header)) != len(header):
        _refuse(label, "repeated column")
    rows = []
    seen = set()
    for number, fields in enumerate(records[1:], start=2):
        if not fields:
            continue
        where = f"{label}: line {number}"
        if len(fields) != len(header):
            _refuse(where, "field count")
        row = dict(zip(header, fields))
        for name, kind in types.items():
            if kind == "date":
                _check_date(row[name], where)
            elif kind == "enum":
                _check_enum(row[name], where, columns[name])
            else:
                _TYPED[kind](row[name], where, seen)
        for name, kind in types.items():
            if kind in ("opaque_id", "opaque_id_or_empty"):
                seen.add(row[name])
        rows.append(row)
    return rows


def index_ids(rows):
    """({application_id: row}, {role_id: [rows]}) for an applications index's rows.

    A version 1 row has one id, which is an application id, and names no role.
    """
    apps, roles = {}, {}
    for row in rows or []:
        if "role_id" not in row:
            apps[row["id"]] = row
            continue
        if row["application_id"]:
            apps[row["application_id"]] = row
        roles.setdefault(row["role_id"], []).append(row)
    return apps, roles


def index_row(ref, apps, roles):
    """The index row a version 2 row refers to, or None when no row matches it.

    ref fills application_id, role_id, or both; with both, the two must be one row's. A role
    with several applications gives its first, which is enough to say the company and role.
    """
    ident = ref.get("application_id")
    if ident:
        row = apps.get(ident)
        return row if row is not None and ref.get("role_id") in (None, "", row["role_id"]) else None
    found = roles.get(ref.get("role_id"))
    return found[0] if found else None


_JSON_TYPES = {"int": int, "str": str, "list": list, "dict": dict}


def check_json(text, schema, label):
    """Return [document] (one parsed object), or raise Refusal.

    Checks: the text is JSON and an object; every schema key present; no extra
    key unless the schema allows it; each key has its schema type (a bool is
    not an int); each typed_paths entry (a vocab-style path) holds its type wherever it appears; require_version, when the schema has it, equals the feed's
    schema_version. Messages name the feed and a rule, never a value from the
    feed.
    """
    try:
        doc = json.loads(text)
    except ValueError:
        _refuse(label, "json")
    if not isinstance(doc, dict):
        _refuse(label, "json")
    wanted = {k["name"]: k["type"] for k in schema["keys"]}
    if any(n not in doc for n in wanted):
        _refuse(label, "missing key")
    if len(doc) != len(wanted) and not schema.get("extra_keys", False):
        _refuse(label, "unexpected key")
    for name, kind in wanted.items():
        value = doc[name]
        if kind == "date":
            if not isinstance(value, str):
                _refuse(label, "type")
            _check_date(value, label)
        elif kind == "date_or_null":
            # JSON null is the one value a date slot may hold besides a date: no target is set yet.
            # TODO(null-slots): only deadline.working_target uses it; widen the list with care.
            if value is not None:
                if not isinstance(value, str):
                    _refuse(label, "type")
                _check_date(value, label)
        elif kind == "str_or_null":
            # JSON null or a string, and nothing else: a number or a list is not a text slot.
            if value is not None and not isinstance(value, str):
                _refuse(label, "type")
        elif kind == "str_list":
            if not isinstance(value, list) or not value or not all(isinstance(v, str) for v in value):
                _refuse(label, "type")
        elif isinstance(value, bool) or not isinstance(value, _JSON_TYPES[kind]):
            _refuse(label, "type")
    for ref in schema.get("typed_paths", []):
        for value in _walk(doc, ref["path"]):
            if isinstance(value, bool) or not isinstance(value, _JSON_TYPES[ref["type"]]):
                _refuse(label, "type")
    if "require_version" in schema and doc["schema_version"] != schema["require_version"]:
        _refuse(label, "schema_version")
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
        else:
            allowed = set(vocab_doc.get(ref["vocab"], []))
        for word in _walk(doc, ref["path"]):
            if word == "":
                continue
            if not isinstance(word, str) or word not in allowed:
                _refuse(label, "vocab")


def _check_date(value, where):
    # fromisoformat is lenient in newer Pythons; insist on the plain form.
    ok = bool(_DATE.fullmatch(value))
    if ok:
        try:
            datetime.date.fromisoformat(value)
        except ValueError:
            ok = False
    if not ok:
        _refuse(where, "date")


def _check_opaque_id(value, where, seen):
    if not _OPAQUE_ID.fullmatch(value) or value in seen:
        _refuse(where, "id")


def _check_opaque_id_or_empty(value, where, seen):
    if value:
        _check_opaque_id(value, where, seen)


def _check_opaque_ref(value, where, seen):
    # An id that rows may share (one role, several applications), so it is not tested against seen.
    if not _OPAQUE_ID.fullmatch(value):
        _refuse(where, "id")


def _check_utc(value, where, seen):
    ok = bool(_UTC.fullmatch(value))
    if ok:
        try:
            datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            ok = False
    if not ok:
        _refuse(where, "utc")


def _check_sha256(value, where, seen):
    if value and not _HEX64.fullmatch(value):
        _refuse(where, "sha256")


def _check_enum(value, where, column):
    # The schema lists the values; the Desk's code lists none.
    if value not in column.get("values", []):
        _refuse(where, "enum")


def _label_ok(value, punct):
    """1 to 80 characters of the allow list; first a letter or digit, last not a space.

    The value must already be NFC: the Desk refuses, it never rewrites what the
    sender sent. Two limits are accepted: letters that look alike across alphabets
    pass, and the joiners some scripts use inside a word (U+200C, U+200D) are
    refused. Revisit the second if a real name needs one. Which characters are
    letters follows the running Python's Unicode version.
    """
    if not value or len(value) > _LABEL_MAX or value != unicodedata.normalize("NFC", value) or value.endswith(" "):
        return False
    marks = 0
    for i, char in enumerate(value):
        code, category = ord(char), unicodedata.category(char)
        if any(low <= code <= high for low, high in _INVISIBLE + _LOOKALIKE):
            return False
        start = category[0] == "L" or char in "0123456789"
        if i == 0 and not start:
            return False
        if category in ("Mn", "Mc"):
            marks += 1
            if marks > _MARKS_MAX or unicodedata.category(value[i - 1])[0] not in "LM":
                return False
            continue
        marks = 0
        if not (start or char in punct):
            return False
    return True


def _check_name_label(value, where, seen):
    if not _label_ok(value, _NAME_PUNCT):
        _refuse(where, "name label")


def _check_short_label(value, where, seen):
    if not _label_ok(value, _SHORT_PUNCT):
        _refuse(where, "short label")


def url_ok(value):
    """True when a non-empty url passes the url rule: at most _URL_MAX characters, the https posting shape, no barred character."""
    return bool(value) and len(value) <= _URL_MAX and _URL.fullmatch(value) is not None and not _URL_BARRED.intersection(value)


def _check_url(value, where, seen):
    if value and not url_ok(value):
        _refuse(where, "url")


def _check_corrects(value, where, seen):
    # seen holds only ids of EARLIER rows: this row's own id is added after.
    if value and value not in seen:
        _refuse(where, "corrects")


_TYPED = {
    "opaque_id": _check_opaque_id,
    "opaque_id_or_empty": _check_opaque_id_or_empty,
    "opaque_ref": _check_opaque_ref,
    "utc": _check_utc,
    "sha256": _check_sha256,
    "name_label": _check_name_label,
    "short_label": _check_short_label,
    "url": _check_url,
    "corrects": _check_corrects,
}
# The CSV column types there are. A schema that names any other is refused.
CSV_TYPES = frozenset(_TYPED) | {"date", "enum"}


def check_column_types(schema, label):
    """Refuse a CSV schema holding a column type outside CSV_TYPES."""
    if any(c.get("type") not in CSV_TYPES for c in schema["columns"]):
        _refuse(label, "closed type")
