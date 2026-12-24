"""Deadline view. Pure: the deadline feed and the export in, the view out.

Builds the deadline, target offer date and offers.
`processes` sits beside deadline and offers, one row per live application;
`sheetState` is that application's bucket. The deadline file's free `note` is
not carried, and `offer_target` is not repeated here (it is a top-level key of
the view model).

Amount-shaped text comes out null and is counted in `redacted`. The count is the
only trace: neither the value nor its field is named. A refusal names a rule,
never a value.

A string holding a hidden character comes out as contract.Withheld; `redacted`
does not count it.
"""

import re
import unicodedata

from .contract import Withheld, withhold
from .jobs_core import _is_int, _need, _need_date, _record_time

# The amount test: a currency sign, a decimal, a thousands comma, a run of 3+ digits,
# or a number followed by usd / dollar(s) / k / m. The long s and the Kelvin sign fold into
# s and k, so they are named here (re.ASCII keeps \b and the digit class to ASCII).
_WS = "\\s\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
_AMOUNT = re.compile(
    r"[0-9]+\.[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+|\b[0-9]{3,}\b"
    rf"|\b[0-9]+[{_WS}]*(?:u[s\u017f]d|dollar[s\u017f]?|[km\u212a])\b",
    re.IGNORECASE | re.ASCII,
)
# ISO dates, compact record dates and identifiers such as P1 stay intact: dates are blanked before the test.
_DAY = re.compile(r"\b(?:19|20)[0-9]{2}-?(?:0[1-9]|1[0-2])-?(?:0[1-9]|[12][0-9]|3[01])\b", re.ASCII)
_ISO_DAY = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_MD_NAME = re.compile(r"([A-Za-z0-9_.-]+)\.md\b")
_BUCKETS = ("live", "bench", "watchlist", "closed")


class Redactions:
    """guardedText with a count: an amount-shaped string becomes None and is counted."""

    def __init__(self):
        self.count = 0

    def text(self, v):
        if not isinstance(v, str) or v == "":
            return None
        prose = _DAY.sub(" ", v.replace("_", " "))
        if any(unicodedata.category(ch) == "Sc" for ch in prose) or _AMOUNT.search(prose):
            self.count += 1
            return None
        return v

    def record_name(self, v):
        """A source's record NAME, never a path or prose: the first '<name>.md' token without its extension.

        withhold() judges the whole string first: the cut would drop a hidden character standing outside the name."""
        if not isinstance(v, str):
            return None
        held = withhold(v)
        if isinstance(held, Withheld):
            return held  # the view's own withhold() passes its dash through, still counted
        m = _MD_NAME.search(v)
        return self.text(m.group(1)) if m else None


def _date_or_null(v, what):
    if v is None or v == "":
        return None
    _need(_record_time(v) is not None, "bad date", f"{what} is not a valid date")
    return v[:10]


def _first(a, *keys):
    """The first key whose value is present and not null (an empty string counts)."""
    for k in keys:
        if a.get(k) is not None:
            return a[k]
    return None


def _as_of_day(v):
    _need(isinstance(v, str) and _ISO_DAY.match(v) and _record_time(v) is not None, "bad date", "a live application's last_changed is not a day")
    return v


def build_processes(doc, g):
    """One row per live application, key order included.

    `sheetState` is the application's bucket through the amount guard. The schema and the
    live filter leave only "live" reachable, so the guard cannot null it today; it is kept anyway."""
    apps = doc.get("applications")
    _need(isinstance(apps, list), "missing key", "the export has no applications list")
    for a in apps:
        _need(isinstance(a, dict), "scalar field", "an application is not an object")
        _need(a.get("bucket") in _BUCKETS, "bad bucket", "an application has a bucket outside live, bench, watchlist, closed")
    rows = []
    for a in (x for x in apps if x["bucket"] == "live"):
        role_id = a.get("role_id") or a.get("id")  # an empty role_id falls back to id
        _need(isinstance(role_id, str) and role_id != "", "missing key", "a live application has no role_id")
        guarded_id = g.text(role_id)  # once: each call that nulls a value counts it
        rows.append({
            "roleId": guarded_id if guarded_id is not None else "[redacted]",
            "employer": g.text(_first(a, "employer_canonical", "company")),
            "title": g.text(_first(a, "title_canonical", "role")),
            "stage": g.text(_first(a, "latest_stage", "stage")),
            "state": g.text(a.get("pipeline_state")),
            "lastContact": _date_or_null(_first(a, "last_event_at", "latest_stage_at"), "a live application's last contact"),
            "nextAction": g.text(a.get("next_action")),
            "nextActionDate": _date_or_null(a.get("next_action_date"), "a live application's next_action_date"),
            "priority": g.text(a.get("priority")),
            "sheetState": g.text(a.get("bucket")),  # the application's bucket
            "asOf": _as_of_day(a.get("last_changed")),
        })
    return rows


def build_deadline(deadline, doc):
    """The deadline view: owner, deadline, targetOfferDate, offers, processes, redacted."""
    _need(isinstance(deadline, dict), "missing key", "the deadline feed is not an object")
    _need(_is_int(deadline.get("schema_version")) and deadline["schema_version"] == 1, "schema_version", "the deadline feed is not schema_version 1")
    for k in ("note owner updated hard_date hard_date_meaning hard_date_source working_target working_target_kind "
              "working_target_meaning working_target_source offers_source").split():
        _need(k in deadline, "missing key", f'the deadline feed is missing "{k}"')
        _need(not isinstance(deadline[k], (dict, list)), "scalar field", "a scalar slot holds an object or a list")
    _need(isinstance(doc, dict), "missing key", "the export is not an object")
    updated = deadline["updated"]
    _need(isinstance(updated, str) and _ISO_DAY.match(updated) and _record_time(updated) is not None, "bad date", "updated is not a day")
    _need_date(doc.get("generated_at"), "generated_at")
    export_day = doc["generated_at"][:10]
    funnel = doc.get("funnel")
    offered = funnel.get("offered") if isinstance(funnel, dict) else None
    count = offered.get("count") if isinstance(offered, dict) else None
    _need(_is_int(count) and count >= 0, "funnel count", "funnel.offered.count is not a non-negative whole number")

    g = Redactions()
    view = {
        "owner": g.text(deadline["owner"]),
        "deadline": {
            "date": _date_or_null(deadline["hard_date"], "hard_date"),
            "label": g.text(deadline["hard_date_meaning"]),
            "source": g.record_name(deadline["hard_date_source"]),
            "asOf": updated,
        },
        "targetOfferDate": {
            "date": _date_or_null(deadline["working_target"], "working_target"),
            "kind": g.text(deadline["working_target_kind"]),
            "label": g.text(deadline["working_target_meaning"]),
            "source": g.record_name(deadline["working_target_source"]),
            "asOf": updated,
        },
        "offers": {"count": count, "source": "export", "asOf": export_day},
        "processes": build_processes(doc, g),
    }
    view["redacted"] = g.count
    return withhold(view)  # last: the amount test and the dates above read the raw words
