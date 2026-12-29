"""The ruled intake rows for the JSON feeds, as code.

Held here and not in the schema files: the manifest picks the schema id and read_export
takes a schema folder, so a rule that lived only in a schema could be swapped out.

Every object is closed and holds all of its row's keys; the optional keys are
steps[].unapproved, applications[].priority, and company and role in roles_without_application[];
stage_buckets is the one map. A refusal names the feed, the row's own key
path, a rule from a fixed set and at most an entry number: never a value, never a key
taken from the feed.

There are two contract versions, named by the manifest (loader.py). The export and the
steps feed have a version 2 row of their own (_ROWS_V2), built beside the version 1 row and
not over it, so that no version 2 rule reaches a version 1 export. The vocab and deadline
feeds are the same in both. README.md lists every version 2 field.

Vocabulary membership is not checked here (loader._join_vocab does it, over VOCAB_REFS);
the lists a row writes out are.
"""

import datetime
import json
import re
import string

from .contract import _DATE, _NAME_PUNCT, _OPAQUE_ID, _UTC, Refusal, _label_ok

# The one file a ruled feed may be read from -> the one schema id it may name.
FEEDS = {
    "application-steps.json": "application-steps",
    "deadline.json": "deadline",
    "export.json": "export",
    "vocab.json": "vocab",
}
# Where the export row says a word is "in" a list. Applied whatever the schema file says.
VOCAB_REFS = (
    {"path": "applications[].latest_stage", "vocab": "STAGE_VOCAB"},
    {"path": "applications[].reached_stage", "vocab": "STAGE_VOCAB"},
    {"path": "applications[].closed_as", "vocab": "STAGE_VOCAB"},
    {"path": "stage_buckets{}", "vocab": "STAGE_VOCAB"},
    {"path": "roles_without_application[].pipeline_state", "vocab": "CLOSED_VOCAB"},
    {"path": "applications[].bucket", "values_of": "stage_buckets"},
)

# phrase: printable ASCII punctuation but / backslash @, plus space, U+2019, U+2013, U+2014.
_PHRASE_PUNCT = (frozenset(string.punctuation) - {"/", chr(92), "@"}) | {" ", chr(0x2019), chr(0x2013), chr(0x2014)}
_WORD = re.compile(r"[a-z][a-z0-9_]{0,39}")
_TIME = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
_LATEST = re.compile(r"v[1-9][0-9]*")
# Version 2's versions (each latest and the sent one) stop at v999, so that no such field can carry
# a long number. Version 1's latest keeps _LATEST, any length: capping it would refuse exports that
# are accepted now.
_SHORT_VERSION = re.compile(r"v[1-9][0-9]{0,2}")
# A phrase holds no URL: no scheme (a colon followed at once by a non-space) and
# no query, searched anywhere in it. A bare domain passes: it cannot be told from a file name.
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*:\S")
_QUERY = re.compile(r"\?[A-Za-z0-9]")


def check_binding(file, schema_id, schema, label):
    """True for a ruled JSON feed, False for any other feed; refuse a feed that is half of one."""
    if not (file in FEEDS or schema_id in FEEDS.values() or schema.get("format") == "json"):
        return False
    if FEEDS.get(file) != schema_id or schema.get("format") != "json":
        raise Refusal(f"{label}: intake binding", "intake binding")
    return True


def check_parse(text, label):
    """Refuse what a plain parse would let through or crash on. Runs before every other check."""

    def refuse(rule):
        raise Refusal(f"{label}: {rule}", rule)

    def pairs(items):
        out = dict(items)
        if len(out) != len(items):
            refuse("repeated key")
        return out

    def constant(_):  # NaN, Infinity, -Infinity
        refuse("non-finite number")

    try:
        json.loads(text, object_pairs_hook=pairs, parse_constant=constant)
    except (ValueError, RecursionError):
        refuse("json")


def check_feed(schema_id, doc, label, version=1):
    """Raise Refusal unless the parsed document holds exactly what its row names."""
    rows = _ROWS_V2 if version == 2 and schema_id in _ROWS_V2 else _ROWS
    rows[schema_id](doc, "", (label, None))


def check_keys(schema_id, doc, label, version=1):
    """Raise Refusal for the first required key the document lacks at any depth, and for nothing else.

    For a feed already refused (loader._name_missing_key): every type, value and extra key is
    passed over, so that no other fault hides a missing key. The line is check_feed's own.
    """
    rows = _ROWS_V2 if version == 2 and schema_id in _ROWS_V2 else _ROWS
    _keys(rows[schema_id], doc, "", (label, None))


def check_index(rows, label):
    """The rules of a version 2 applications index that run across its rows.

    Each column's own shape is the schema's (role_id id-shaped, application_id id-shaped or
    empty and never twice). Here: no id is both a role's and an application's, and a role with
    an unsent row has that row only, so that a role_id names one unsent application.
    """
    roles = [row.get("role_id", "") for row in rows]
    sent = {row.get("application_id", "") for row in rows} - {""}
    for number, row in enumerate(rows, start=1):
        _need(row.get("role_id") and row["role_id"] not in sent, (label, number), "role_id", "id")
        if not row.get("application_id"):
            _need(roles.count(row["role_id"]) == 1, (label, number), "role_id", "unsent role")


def _need(ok, where, path, rule):
    if not ok:
        label, entry = where
        number = "" if entry is None else f": entry {entry}"
        raise Refusal(f"{label}{number}: {path or 'top level'}: {rule}", rule)


# Every check is called as check(value, path, where). A check that holds other checks also has
# check.keys, called the same way, which looks only for missing keys (check_keys).
# TODO(containers): a new kind of check that holds other checks needs its own .keys, or a key
# missing inside it goes unnamed when the feed has another fault.
def _keys(check, value, path, where):
    if hasattr(check, "keys"):
        check.keys(value, path, where)


def _leaf(rule, ok):
    def check(value, path, where):
        _need(ok(value), where, path, rule)
    return check


def _obj(fields, optional=(), then=None):
    """A closed object: no key outside fields, and every key of fields but the optional ones."""
    def check(value, path, where):
        _need(isinstance(value, dict), where, path, "type")
        _need(all(key in fields for key in value), where, path, "unexpected key")
        for name, inner in fields.items():
            sub = f"{path}.{name}" if path else name
            if name in value:
                inner(value[name], sub, where)
            else:
                _need(name in optional, where, sub, "missing key")
        if then:
            then(value, path, where)

    def keys(value, path, where):
        if not isinstance(value, dict):
            return
        for name, inner in fields.items():
            sub = f"{path}.{name}" if path else name
            if name in value:
                _keys(inner, value[name], sub, where)
            else:
                _need(name in optional, where, sub, "missing key")

    check.keys = keys
    return check


def _list(inner, unique=None, rule="repeated id", filled=False):
    def check(value, path, where):
        _need(isinstance(value, list), where, path, "type")
        _need(value or not filled, where, path, "empty list")
        seen = set()
        for number, item in enumerate(value, start=1):
            at = where if where[1] is not None else (where[0], number)
            inner(item, f"{path}[]", at)
            if unique:
                _need(item[unique] not in seen, at, f"{path}[].{unique}", rule)
                seen.add(item[unique])

    def keys(value, path, where):
        if not isinstance(value, list):
            return
        for number, item in enumerate(value, start=1):
            _keys(inner, item, f"{path}[]", where if where[1] is not None else (where[0], number))

    check.keys = keys
    return check


def _map(key_check, value_check):
    def check(value, path, where):
        _need(isinstance(value, dict), where, path, "type")
        for key, item in value.items():
            key_check(key, path + "{}", where)
            value_check(item, path + "{}", where)

    def keys(value, path, where):
        if not isinstance(value, dict):
            return
        for item in value.values():
            _keys(value_check, item, path + "{}", where)

    check.keys = keys
    return check


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _int(top=None):
    def check(value, path, where):
        _need(_is_int(value), where, path, "type")
        _need(value >= 0 and (top is None or value <= top), where, path, "range")
    return check


def _is_date(value):
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        return False
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_utc(value):
    if not isinstance(value, str) or not _UTC.fullmatch(value):
        return False
    try:
        datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    return True


def _or_empty(ok):
    return lambda value: value == "" or ok(value)


def _matches(pattern):
    return lambda value: isinstance(value, str) and pattern.fullmatch(value) is not None


def _enum(words, empty=False):
    allowed = frozenset(words.split("|") if isinstance(words, str) else words) | ({""} if empty else set())
    return _leaf("enum", lambda value: isinstance(value, str) and value in allowed)


def _is_phrase(value):
    return (isinstance(value, str) and _label_ok(value, _PHRASE_PUNCT) and "www." not in value.lower()
            and not _SCHEME.search(value) and not _QUERY.search(value))


_version = _leaf("schema_version", lambda value: _is_int(value) and value == 1)
_version_2 = _leaf("schema_version", lambda value: _is_int(value) and value == 2)
_utc = _leaf("utc", _is_utc)
_date = _leaf("date", _or_empty(_is_date))
_required_date = _leaf("date", _is_date)
_time = _leaf("time", _or_empty(_matches(_TIME)))
_count = _int(99999)
_offers = _int(99)
_bool = _leaf("bool", lambda value: isinstance(value, bool))
_id = _leaf("id", _matches(_OPAQUE_ID))
_id_or_empty = _leaf("id", _or_empty(_matches(_OPAQUE_ID)))
_word = _leaf("word", _matches(_WORD))
_name = _leaf("name label", _or_empty(lambda value: isinstance(value, str) and _label_ok(value, _NAME_PUNCT)))
_phrase = _leaf("phrase", _or_empty(_is_phrase))
_empty = _leaf("written empty", lambda value: isinstance(value, str) and value == "")
# The working target may be null (no date set yet). Its two texts are checked together below.
_date_or_null = _leaf("date", lambda value: value is None or _is_date(value))
_phrase_or_null = _leaf("phrase", lambda value: value is None or _or_empty(_is_phrase)(value))


def _fields(names, check):
    return {name: check for name in names.split()}


# ---- version 2: the ids a row names its application by ----

# A row that refers to an application carries both keys and fills one: application_id once
# sent, role_id before. Two keys rather than one id so that neither is ever read as the other.
_REFERENCE = {"application_id": _id_or_empty, "role_id": _id_or_empty}


def _one_id(row, path, where):
    _need((row["application_id"] == "") != (row["role_id"] == ""), where, f"{path}.application_id", "one id")


# ---- vocab ----

_vocab = _obj(_fields("CLOSED_VOCAB STAGE_VOCAB", _list(_word, filled=True)))


# ---- application-steps ----

_STEP_NAMES = ("posting saved", "employer research", "requirement map", "apply-or-drop verdict", "resume",
               "resume lines approved", "letter", "letter lines approved", "letter structure", "reader test",
               "files to send")
_APPROVAL_STEPS = ("resume lines approved", "letter lines approved")


def _step_rules(step, path, where):
    _need("unapproved" not in step or step["name"] in _APPROVAL_STEPS, where, f"{path}.unapproved", "unapproved")


def _version_rules(one, path, where):
    _need((one["latest"] == "") == (one["count"] == 0), where, f"{path}.latest", "latest version")


def _versions(latest):
    """A steps entry's resume and letter versions; latest is the pattern a version number takes."""
    one = _obj({
        "count": _int(),
        "latest": _leaf("latest version", _or_empty(_matches(latest))),
        "day": _date,
    }, then=_version_rules)
    return _obj({"resume": one, "letter": one})


_steps = _obj({
    "schema_version": _version,
    "applications": _list(_obj({
        "id": _id,
        "steps": _list(_obj({
            "name": _enum(_STEP_NAMES),
            "state": _enum("done|left"),
            "unapproved": _int(999),
        }, optional=("unapproved",), then=_step_rules), unique="name", rule="repeated step"),
        "versions": _versions(_LATEST),
        "send": _obj({"state": _enum("not sent|sent"), "on": _date}),
    }), unique="id"),
})


# Version 2: four states, every step listed, and the resume version that was sent.
def _all_steps(app, path, where):
    _one_id(app, path, where)
    # The names are from the list and none repeats, so the count alone says whether one is left out.
    _need(len(app["steps"]) == len(_STEP_NAMES), where, f"{path}.steps", "missing step")
    # An application id exists once it is sent, so a sent entry cannot be named by its role.
    _need(app["send"]["state"] != "sent" or app["application_id"] != "", where, f"{path}.application_id", "sent id")


def _sent_version_rules(send, path, where):
    _need((send["resume_version"] == "") == (send["state"] == "not sent"), where, f"{path}.resume_version", "sent version")


def _one_entry_each(doc, path, where):
    seen = set()
    for number, app in enumerate(doc["applications"], start=1):
        ident = app["application_id"] or app["role_id"]  # _one_id: exactly one is filled
        _need(ident not in seen, (where[0], number), "applications[]", "repeated id")
        seen.add(ident)


_steps_2 = _obj({
    "schema_version": _version_2,
    "applications": _list(_obj({
        **_REFERENCE,
        "steps": _list(_obj({
            "name": _enum(_STEP_NAMES),
            "state": _enum("done|left|not_needed|unknown"),
            "unapproved": _int(999),
        }, optional=("unapproved",), then=_step_rules), unique="name", rule="repeated step"),
        "versions": _versions(_SHORT_VERSION),
        "send": _obj({
            "state": _enum("not sent|sent"),
            "on": _date,
            "resume_version": _leaf("sent version",
                                    lambda value: value in ("", "unknown") or _matches(_SHORT_VERSION)(value)),
        }, then=_sent_version_rules),
    }, then=_all_steps)),
}, then=_one_entry_each)


# ---- deadline ----

def _working_target_rules(deadline, path, where):
    """With no working date the kind and meaning are written empty; with one, each is a phrase or "".

    A text written against a null date would describe a target nobody has set, so it is refused
    as written, not as a bad phrase. A dated target with a null text is a missing phrase.
    """
    for name in ("working_target_kind", "working_target_meaning"):
        if deadline["working_target"] is None:
            _need(deadline[name] in (None, ""), where, name, "written empty")
        else:
            _need(deadline[name] is not None, where, name, "phrase")


_deadline = _obj({
    "schema_version": _version,
    **_fields("hard_date updated", _required_date),
    **_fields("hard_date_meaning hard_date_source owner", _phrase),
    **_fields("note working_target_source offers_source", _empty),
    # Overrides of the three keys above: a null working target is allowed (DEV-20261221-22).
    "working_target": _date_or_null,
    "working_target_kind": _phrase_or_null,
    "working_target_meaning": _phrase_or_null,
}, then=_working_target_rules)


# ---- export ----

_STAGES = "applied|resume_to_recruiter|recruiter_screen|hm_screen|technical|onsite|offer|accepted"
_BUCKETS = "live|bench|watchlist|closed"
_STATES = ("pursue|exception_needed|applied|interviewing|discovered|watchlist|closed_posting_gone|"
           "closed_no_response|closed_by_owner|completed_no_further_action|dropped_from_marketplace")


def _live_rules(app, path, where):
    if app["bucket"] == "live":
        for name in ("latest_stage_at", "last_changed"):
            _need(app[name] != "", where, f"{path}.{name}", "empty when live")
        _need(app["channel_group"] != "", where, f"{path}.channel_group", "empty when live")


# Who may be said to act next, in both versions.
_ACTORS = "you|them|career|unknown"
# The fixed words, in both versions: each field takes one word of its list or is empty, never free text.
# A sender that knows none of them writes every one empty and leaves priority out.
_PRIORITIES = "P0|P1|P2|P3"
_INTERVIEW_KINDS = "recruiter_screen|hm_screen|technical|onsite|company_call|take_home|online_assessment"
_INTERVIEW_STATUSES = "scheduled"  # a pinned interview is one still to come
_MEDIA = "phone|video|in_person"
_SEND_STATES = "prepared|held"

_APPLICATION = {
    "application_id": _id,
    "role_id": _id,
    "sent_at": _date,
    "channel_group": _enum("direct|recruiter|referral|marketplace", empty=True),
    "counts_as_application": _bool,
    "latest_stage": _word,
    "latest_stage_at": _date,
    "bucket": _enum(_BUCKETS),
    "reached_stage": _enum(_STAGES),
    "closed_as": _enum("ghosted|rejected|withdrawn|declined_by_owner", empty=True),
    **_fields("employer_canonical title_canonical", _name),
    "next_action": _phrase,
    "next_action_date": _date,
    "last_changed": _date,
    # A version 1 sender may name who acts, from the closed list, or leave it empty (version 2
    # overrides this and refuses empty). The source beside it is free text there, so it stays empty.
    "next_actor": _enum(_ACTORS, empty=True),
    "next_actor_source": _empty,
    "priority": _enum(_PRIORITIES, empty=True),
}
_application = _obj(_APPLICATION, optional=("priority",), then=_live_rules)

_funnel_count = _obj({"count": _count})

_UNSENT = {
    "role_id": _id_or_empty,
    **_fields("employer_canonical title_canonical", _name),
    "send_state": _enum(_SEND_STATES, empty=True),
    "next_action": _phrase,
    "next_action_date": _date,
}
_PINNED = {
    "date": _date,
    "start_time_pt": _time,
    "kind": _enum(_INTERVIEW_KINDS, empty=True),
    "status": _enum(_INTERVIEW_STATUSES, empty=True),
    "medium": _enum(_MEDIA, empty=True),
    "company": _name,
}

_EXPORT = {
    "schema_version": _version,
    "generated_at": _utc,
    "since": _date,
    **_fields("source next_actor_note", _empty),
    **_fields("pinned_interviews_note unsent_applications_note roles_funnel_note", _phrase),
    "stage_buckets": _map(_word, _enum(_BUCKETS)),
    "applications": _list(_application, unique="application_id"),
    # A role with no application has no index row to take a name from, so the sender may name it:
    # the page's Currently ineligible list reads these. Both versions take them, since the sender
    # writes version 1 and a version 2 export would need fields it does not have. Optional, so a row
    # without them still reads, and checked as an application's employer and title are. Which rows
    # carry them is the sender's rule, not checked here.
    "roles_without_application": _list(_obj({
        "pipeline_state": _enum(_STATES), "last_changed": _date, **_fields("company role", _name),
    }, optional=("company", "role"))),
    "interviews": _list(_obj({"date": _date})),
    "conversations": _list(_obj({"date": _date})),
    "display": _obj({}),
    "funnel": _obj({
        "discovered": _funnel_count,
        "applied": _obj(_fields("count direct via_recruiter", _count)),
        **_fields("interviews offers rejections sighted offered accepted", _funnel_count),
    }),
    "offer_target": _obj({
        **_fields("target offered accepted", _offers),
        **_fields("unit hard_date_status working_target_status", _empty),
        **_fields("hard_date working_target_date as_of", _date),
        **_fields("hard_date_rule working_target_rule source", _phrase),
    }),
    "pinned_interviews": _list(_obj(_PINNED)),
    "unsent_applications": _list(_obj(_UNSENT)),
    "summary": _obj(_fields("pursue_now exception_needed live_applications eligible_live", _count)),
    "roles_funnel": _list(_obj({
        "stage": _empty,
        "key": _enum(_STAGES + "|interviewed|offered|signed", empty=True),
        "count": _count,
    })),
    "work_search": _obj({
        **_fields("action due due_note note", _phrase),
        "as_of": _date,
        "weeks": _list(_obj(_fields("week_start week_end", _date))),
    }),
}
_export = _obj(_EXPORT)


# ---- export, version 2 ----

# Who acts next. A blank on the record crosses as "unknown", so an empty string is refused.
_actor = _enum(_ACTORS)


def _written_rules(row, path, where):
    """next_action_written is a date exactly when the row has a next action (its words or its date).

    TODO(verb): when the next action crosses as a verb, the verb joins the two tested here; until
    then a sender that blanks the words of an undated action has no way to say there is one.
    """
    has = row["next_action"] != "" or row["next_action_date"] != ""
    _need((row["next_action_written"] != "") == has, where, f"{path}.next_action_written", "written date")


def _live_rules_2(app, path, where):
    _live_rules(app, path, where)
    _written_rules(app, path, where)


def _reference_row(fields):
    """A closed object that names its application by one of the two ids."""
    return _obj({**fields, **_REFERENCE}, then=_one_id)


_application_2 = _obj({**_APPLICATION, "next_actor": _actor, "next_action_written": _date}, optional=("priority",),
                      then=_live_rules_2)

# The stages before applied. A version 2 roles funnel names every row: no empty key, and not
# "signed", the older second name for the accepted column.
_FUNNEL_KEYS_2 = "sighted|eligible|pursue|" + _STAGES + "|interviewed|offered"

# The sender's own counts, one block. Ranges and shapes are refused here; whether they add up
# is a fault the Desk states (desk.count_faults), never a refusal and never a new figure.
_counts = _obj({
    "applied": _obj(_fields("total direct via_recruiter other", _count)),
    "interviews": _count,
    "reached": _obj(_fields("applied resume_to_recruiter recruiter_screen hm_screen technical onsite", _count)),
    **_fields("offered accepted live not_sent", _count),
})

_export_2 = _obj({
    **_EXPORT,
    "schema_version": _version_2,
    "applications": _list(_application_2, unique="application_id"),
    "interviews": _list(_reference_row({"date": _date})),
    "pinned_interviews": _list(_reference_row(_PINNED)),
    "unsent_applications": _list(_obj({
        **_UNSENT, "role_id": _id, "next_actor": _actor, "next_action_written": _date,
    }, then=_written_rules)),
    "roles_funnel": _list(_obj({"stage": _empty, "key": _enum(_FUNNEL_KEYS_2), "count": _count}),
                          unique="key", rule="repeated stage"),
    "counts": _counts,
})

_ROWS = {"application-steps": _steps, "deadline": _deadline, "export": _export, "vocab": _vocab}
_ROWS_V2 = {"application-steps": _steps_2, "export": _export_2}
