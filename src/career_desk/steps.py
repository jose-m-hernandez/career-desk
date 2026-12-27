"""Application steps feed: the nested checks and the view. Pure: parsed document in.

contract.check_json checks the top-level keys only; this checks everything below
them. A refusal names the rule, the feed and the entry's ordinal, never a value
or a key name taken from the feed.

The view holds no id: an application is known by its ordinal, and by whether the
applications index has its id.

Contract version 2 (check_steps' version) names an entry by application_id or
role_id, lists every step in one of four states and says which resume version
was sent; its view adds the "N of M" numbers.
"""

import datetime
import re

from .contract import Refusal, index_ids, index_row

STEPS_SCHEMA = "application-steps"
_APPLICATION_KEYS = ("id", "steps", "versions", "send")
_APPLICATION_KEYS_2 = ("application_id", "role_id", "steps", "versions", "send")
_VERSION_KINDS = ("resume", "letter")
_VERSION_KEYS = ("count", "latest", "day")
_SEND_KEYS = ("state", "on")
_SEND_KEYS_2 = ("state", "on", "resume_version")
_STEP_STATES = ("done", "left")
_STEP_STATES_2 = ("done", "left", "not_needed", "unknown")
_SEND_STATES = ("not sent", "sent")
_LATEST = re.compile(r"v[1-9][0-9]*")
_SENT_VERSION = re.compile(r"v[1-9][0-9]{0,2}")  # version 2's resume_version: v1 to v999 (intake.py)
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


def _check_step(step, seen, schema, where, states=_STEP_STATES):
    _closed(step, ("name", "state"), where, "a step", optional=("unapproved",))
    name = step["name"]
    _need(name in schema["step_names"], where, "step name", "a step name is not one the schema lists")
    _need(name not in seen, where, "repeated step", "a step name repeats")
    seen.add(name)
    _need(step["state"] in states, where, "step state", f"a step state is not {', '.join(states[:-1])} or {states[-1]}")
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


def _check_id(app, ids, pattern, where, version):
    """The entry's one id, id-shaped and not an earlier entry's. Version 2 keeps it under one of two keys.

    The same id under the other key repeats too: it cannot be both an application's and a role's.
    """
    if version == 2:
        filled = [app[key] for key in ("application_id", "role_id") if app[key] != ""]
        _need(len(filled) == 1, where, "id", "exactly one of application_id and role_id must be filled")
        ident = filled[0]
    else:
        ident = app["id"]
    _need(isinstance(ident, str) and pattern.fullmatch(ident), where, "id", "the id is not id-shaped")
    _need(ident not in ids, where, "repeated id", "the id repeats an earlier entry's")
    ids.add(ident)


def check_steps(doc, schema, label, version=1):
    """Raise Refusal unless every application passes. doc has passed check_json."""
    pattern = re.compile(schema["id_pattern"])
    keys, send_keys, states = ((_APPLICATION_KEYS_2, _SEND_KEYS_2, _STEP_STATES_2) if version == 2
                               else (_APPLICATION_KEYS, _SEND_KEYS, _STEP_STATES))
    ids = set()
    for number, app in enumerate(doc["applications"], start=1):
        where = f"{label}: application {number}"
        _closed(app, keys, where, "the entry")
        _check_id(app, ids, pattern, where, version)
        _need(isinstance(app["steps"], list), where, "type", "steps is not a list")
        seen = set()
        for step in app["steps"]:
            _check_step(step, seen, schema, where, states)
        if version == 2:
            _need(len(seen) == len(schema["step_names"]), where, "missing step", "a step is not listed")
        _check_versions(app["versions"], where)
        _closed(app["send"], send_keys, where, "send")
        _need(app["send"]["state"] in _SEND_STATES, where, "send state", "the send state is neither of the two allowed words")
        _need(_is_day_or_empty(app["send"]["on"]), where, "send day", "the send day is not a YYYY-MM-DD date or empty")
        if version == 2:
            _need(app["send"]["state"] != "sent" or app["application_id"] != "", where, "sent id",
                  "a sent entry must fill application_id")
            sent = app["send"]["resume_version"]
            ok = sent == "" if app["send"]["state"] == "not sent" else (
                sent == "unknown" or (isinstance(sent, str) and _SENT_VERSION.fullmatch(sent)))
            _need(ok, where, "sent version",
                  "resume_version must be empty when not sent, else v and a number from 1 to 999, or unknown")


def applications_view(doc, index_rows):
    """Return [(view row, index row or None)] for a checked document, in feed order.

    The page and `dump` both take their numbers from the view row. index_rows is
    None when no index was read; in_index is then None, not False. A version 2
    row also has "done", "of" (the steps less those not needed) and "unknown".
    """
    apps, roles = index_ids(index_rows)
    out = []
    for number, app in enumerate(doc["applications"], start=1):
        second = "id" not in app
        row = index_row(app, apps, roles) if second else apps.get(app["id"])
        view = {
            "n": number,
            "in_index": None if index_rows is None else row is not None,
            "steps": [dict(step) for step in app["steps"]],
            "versions": {kind: dict(app["versions"][kind]) for kind in _VERSION_KINDS},
            "send": dict(app["send"]),
        }
        if second:
            found = [step["state"] for step in app["steps"]]
            view.update(done=found.count("done"), of=len(found) - found.count("not_needed"), unknown=found.count("unknown"))
        out.append((view, row))
    return out
