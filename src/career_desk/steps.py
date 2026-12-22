"""Application steps feed: the nested checks and the view. Pure: parsed document in.

contract.check_json checks the top-level keys only; this checks everything below
them. A refusal names the rule, the feed and the entry's ordinal, never a value
or a key name taken from the feed.

The view holds no id: an application is known by its ordinal, and by whether the
applications index has its id.
"""

import datetime
import re

from .contract import Refusal

STEPS_SCHEMA = "application-steps"
_APPLICATION_KEYS = ("id", "steps", "versions", "send")
_VERSION_KINDS = ("resume", "letter")
_VERSION_KEYS = ("count", "latest", "day")
_SEND_KEYS = ("state", "on")
_STEP_STATES = ("done", "left")
_SEND_STATES = ("not sent", "sent")
_LATEST = re.compile(r"v[1-9][0-9]*")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_MAX_UNAPPROVED = 999


def _need(ok, where, rule, what):
    if not ok:
        raise Refusal(f"{where}: {rule}: {what}; ask the sender for a fixed export", rule)


def _closed(value, keys, where, what, optional=()):
    _need(isinstance(value, dict), where, "type", f"{what} is not an object")
    _need(all(k in value for k in keys), where, "missing key", f"{what} lacks a required key")
    _need(all(k in keys or k in optional for k in value), where, "unexpected key", f"{what} has a key the schema does not list")


def _is_count(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_day_or_empty(value):
    if value == "":
        return True
    if not isinstance(value, str) or not _DAY.fullmatch(value):
        return False
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _check_step(step, seen, schema, where):
    _closed(step, ("name", "state"), where, "a step", optional=("unapproved",))
    name = step["name"]
    _need(name in schema["step_names"], where, "step name", "a step name is not one the schema lists")
    _need(name not in seen, where, "repeated step", "a step name repeats")
    seen.add(name)
    _need(step["state"] in _STEP_STATES, where, "step state", "a step state is not done or left")
    if "unapproved" in step:
        count = step["unapproved"]
        _need(name in schema["approval_step_names"], where, "unapproved", "unapproved is on a step that is not an approval step")
        _need(_is_count(count) and count <= _MAX_UNAPPROVED, where, "unapproved",
              f"unapproved is not a whole number from 0 to {_MAX_UNAPPROVED}")


def _check_versions(versions, where):
    _closed(versions, _VERSION_KINDS, where, "versions")
    for kind in _VERSION_KINDS:
        one = versions[kind]
        _closed(one, _VERSION_KEYS, where, f"versions {kind}")
        count, latest = one["count"], one["latest"]
        _need(_is_count(count), where, "version count", f"the {kind} count is not a whole number, 0 or more")
        _need(isinstance(latest, str) and (latest == "" or _LATEST.fullmatch(latest)), where, "latest version",
              f"the {kind} latest version is not v and a number from 1, or empty")
        _need((latest == "") == (count == 0), where, "latest version",
              f"the {kind} latest version must be empty exactly when the count is 0")
        _need(_is_day_or_empty(one["day"]), where, "version day", f"the {kind} day is not a YYYY-MM-DD date or empty")


def check_steps(doc, schema, label):
    """Raise Refusal unless every application passes. doc has passed check_json."""
    pattern = re.compile(schema["id_pattern"])
    ids = set()
    for number, app in enumerate(doc["applications"], start=1):
        where = f"{label}: application {number}"
        _closed(app, _APPLICATION_KEYS, where, "the entry")
        ident = app["id"]
        _need(isinstance(ident, str) and pattern.fullmatch(ident), where, "id", "the id is not id-shaped")
        _need(ident not in ids, where, "repeated id", "the id repeats an earlier entry's")
        ids.add(ident)
        _need(isinstance(app["steps"], list), where, "type", "steps is not a list")
        seen = set()
        for step in app["steps"]:
            _check_step(step, seen, schema, where)
        _check_versions(app["versions"], where)
        _closed(app["send"], _SEND_KEYS, where, "send")
        _need(app["send"]["state"] in _SEND_STATES, where, "send state", "the send state is neither of the two allowed words")
        _need(_is_day_or_empty(app["send"]["on"]), where, "send day", "the send day is not a YYYY-MM-DD date or empty")


def applications_view(doc, index_rows):
    """Return [(view row, index row or None)] for a checked document, in feed order.

    The page and `dump` both take their numbers from the view row. index_rows is
    None when no index was read; in_index is then None, not False.
    """
    by_id = {row["id"]: row for row in index_rows or []}
    out = []
    for number, app in enumerate(doc["applications"], start=1):
        row = by_id.get(app["id"])
        out.append(({
            "n": number,
            "in_index": None if index_rows is None else row is not None,
            "steps": [dict(step) for step in app["steps"]],
            "versions": {kind: dict(app["versions"][kind]) for kind in _VERSION_KINDS},
            "send": dict(app["send"]),
        }, row))
    return out
