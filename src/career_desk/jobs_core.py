"""Jobs core view model. Pure: parsed export document in, view model out.

It never reads a file, never runs a program, never looks at the run date:
the clock is the export's own generated_at. Same document, same output, on
any day.

Returns buckets, summary, lastUpdated, funnel, applications, rail, jobs_funnel
and, from view_model, the pass-through panels (panels.py).
Ages are calendar days counted from the export's own generated_at, never the run date.

A refusal names a rule and never a value from the document.

A string holding a hidden character leaves build() as contract.Withheld.

A version 2 export (schema_version 2) also gives each next action's writer and date
and a counts block, which the model carries as the sender computed it.
"""

import datetime
import re

from .contract import Refusal, withhold

SCHEMA_VERSIONS = (1, 2)
BUCKETS = ["live", "bench", "watchlist", "closed"]
# pipeline_state of a role with no application -> bucket. Display logic: the Desk's, not a vocabulary.
STATE_BUCKET = {
    "pursue": "live", "exception_needed": "live", "applied": "live", "interviewing": "live",
    "discovered": "bench",
    "watchlist": "watchlist",
    "closed_posting_gone": "closed", "closed_no_response": "closed", "closed_by_owner": "closed",
    "completed_no_further_action": "closed", "dropped_from_marketplace": "closed",
}
# Window start used when the export carries no `since` (an invented date).
SINCE = "2099-01-01"

# Furthest stage reached -> rail column. Display logic: the Desk's, not a vocabulary (stages outside it are
# the uncolumned ones: declined_by_owner, rejected, withdrawn, ghosted).
STAGE_COLUMN = {
    "applied": "applied", "resume_to_recruiter": "applied",
    "recruiter_screen": "interviewed", "hm_screen": "interviewed", "technical": "interviewed", "onsite": "interviewed",
    "offer": "offered", "accepted": "signed",
}
# closed_as values in display order. Ghosted is the export's word and never folds into Rejected.
CLOSED_AS = (("ghosted", "No reply"), ("rejected", "Rejected"), ("withdrawn", "Withdrawn"), ("declined_by_owner", "Declined by me"))
PARKED_STATES = ("discovered", "watchlist")
CLOSED_STATES = ("closed_posting_gone", "closed_no_response", "closed_by_owner", "completed_no_further_action", "dropped_from_marketplace")
CHANNEL_GROUPS = ("direct", "recruiter", "referral", "marketplace")
SUMMARY_FIELDS = "pursue_now exception_needed live_applications eligible_live"

APPLICATION_FIELDS = (
    "application_id role_id sent_at first_stage channel channel_kind channel_group recruiter counts_as_application "
    "latest_stage latest_stage_at bucket resume_version_id evidence_tier reached_stage closed_as employer_canonical "
    "title_canonical pipeline_state priority next_action next_action_date last_changed req_id_or_url first_sighted "
    "last_sighted sighting_count next_actor next_actor_source next_action_written"
)
FUNNEL_FIELDS = {
    "discovered": "count since note",
    "applied": "count direct via_recruiter other since note",
    "engaged_recruiters": "count names since",
    "spoken_live": "count names since floor deprecated",
    "spoken_with": "count names by_medium calls_by_medium since floor note",
    "met_in_person": "count names since",
    "interviews": "count since source",
    "offers": "count since",
    "offered": "count since note",
    "accepted": "count since note",
    "reached": "counts since note",
    "sighted": "count distinct_roles since source note",
    "calls_held": "count since note",
    "rejections": "count since",
    "recruiters_silent": "count names days_threshold as_of note",
}

# A day, or a day with a time and an optional zone (the forms the sender writes).
_RECORD_DATE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})(?:T([01]\d|2[0-3]):([0-5]\d)(?::([0-5]\d)(?:\.\d+)?)?"
    r"(Z|[+-](?:(?:0\d|1[0-3]):[0-5]\d|14:00))?)?$"
)


def _need(cond, rule, message):
    if not cond:
        raise Refusal(f"jobs core: {message}; ask the sender for a fresh export", rule)


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _record_time(value):
    """Epoch seconds for a record date, or None when it is not a real one.

    A day alone counts as midnight UTC; a time with no zone counts as UTC.
    """
    if not isinstance(value, str):
        return None
    m = _RECORD_DATE.match(value)
    if not m or value.endswith("\n"):
        return None
    try:
        day = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None
    hour, minute, second = (int(m.group(i) or 0) for i in (4, 5, 6))
    stamp = datetime.datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=datetime.timezone.utc)
    zone = m.group(7)
    offset = 0
    if zone and zone != "Z":
        offset = (1 if zone[0] == "+" else -1) * (int(zone[1:3]) * 60 + int(zone[4:6])) * 60
    return stamp.timestamp() - offset


def _need_date(value, what):
    t = _record_time(value)
    _need(t is not None, "bad date", f"{what} is not a valid date")
    return t


def clock_from(doc):
    """The run's clock: the export's own generated_at, as epoch seconds. Never the run date."""
    _need(isinstance(doc, dict) and "generated_at" in doc, "missing key", 'the export is missing "generated_at"')
    return _need_date(doc["generated_at"], "generated_at")


def _project(row, fields, nested=None):
    _need(isinstance(row, dict), "scalar field", "an export row is not an object")
    out = {}
    for key in fields.split():
        if key not in row:
            continue  # absent stays absent
        value = row[key]
        if nested and key in nested:
            out[key] = nested[key](value)
        else:
            _need(not isinstance(value, (dict, list)), "scalar field", "a scalar slot holds an object or a list")
            out[key] = value
    return out


def _rows(fields):
    def go(values):
        _need(isinstance(values, list), "scalar field", "an export list is not a list")
        return [_project(r, fields) for r in values]
    return go


def _counts(m):
    _need(isinstance(m, dict), "scalar field", "a count map is not an object")
    return {k: n for k, n in m.items() if isinstance(n, (int, float)) and not isinstance(n, bool) and n >= 0}


def _names(v):
    _need(isinstance(v, list) and all(isinstance(x, str) for x in v), "scalar field", "a name list is not a list of strings")
    return v


def _funnel_view(funnel):
    out = {}
    for key, fields in FUNNEL_FIELDS.items():
        if key not in funnel:
            continue
        out[key] = _project(funnel[key], fields, {"names": _names, "counts": _counts, "by_medium": _counts, "calls_by_medium": _counts})
    return out


def _newest_record_day(apps, roles, doc, now):
    """Newest day among the export's own records. Dates after the clock are plans, not events."""
    best_time, best = None, ""

    def see(v):
        nonlocal best_time, best
        if v is None or v == "":
            return
        t = _need_date(v, "a record date")
        if t <= now and (best_time is None or t >= best_time):
            best_time, best = t, v[:10]

    for a in apps:
        see(a.get("sent_at"))
        see(a.get("latest_stage_at"))
    for r in roles:
        see(r.get("last_changed"))
    for key in ("interviews", "conversations"):
        for item in doc.get(key) or []:
            see(item.get("date") if isinstance(item, dict) else None)
    _need(best != "", "no dated record", "the export has no dated record, so no as-of date can be stated")
    return best


def _opt_count(node):
    """A funnel count when it is a non-negative whole number; None means an older export without it."""
    c = node.get("count") if isinstance(node, dict) else None
    return c if _is_int(c) and c >= 0 else None


def build_rail(apps, roles, funnel, other=None):
    """The six-column rail. Counts from Applied rightward are the export's funnel, never recomputed.

    other is version 2's counts.applied.other, shown beside direct and via recruiter.
    """
    def num(path, key):
        node = funnel.get(key)
        _need(_opt_count(node) is not None, "funnel count", f"the funnel has no non-negative whole number at {path}")
        return node["count"]

    discovered = num("discovered.count", "discovered")
    applied_n = num("applied.count", "applied")
    interviews = num("interviews.count", "interviews")
    offers = num("offers.count", "offers")
    rejections = num("rejections.count", "rejections")
    for a in apps:
        _need(isinstance(a.get("role_id"), str) and a["role_id"], "no role_id", "an application has no role_id")
        _need(isinstance(a.get("latest_stage"), str) and a["latest_stage"], "no latest_stage", "an application has no latest_stage")
        _need(isinstance(a.get("bucket"), str), "bad bucket", "an application has no bucket")
    for r in roles:
        _need(isinstance(r.get("pipeline_state"), str), "bad pipeline_state", "a role has no pipeline_state")
    counted = [a for a in apps if a.get("counts_as_application") is not False]

    def n_state(states):
        return len([r for r in roles if r["pipeline_state"] in states])

    def n_stage(stage):
        return len([a for a in counted if a["latest_stage"] == stage])

    role_ids_with_app = len({a["role_id"] for a in apps})

    def exit_(key, label, kind, count, **extra):
        return {"key": key, "label": label, "kind": kind, "count": count, **extra}

    sightings = _opt_count(funnel.get("sighted"))
    offered = _opt_count(funnel.get("offered"))
    accepted = _opt_count(funnel.get("accepted"))
    split = offered is not None and accepted is not None
    # Exits by column are placed only when every counted application carries both fields; an unknown stage
    # or outcome fails loudly rather than being dropped. Otherwise the older, caveated form.
    by_reach = len(counted) > 0 and all("reached_stage" in a and "closed_as" in a for a in counted)
    if by_reach:
        for a in counted:
            rs, ca = a["reached_stage"], a["closed_as"]
            _need(isinstance(rs, str) and rs in STAGE_COLUMN, "unknown reached_stage", "an application has a reached_stage outside the stage map")
            _need(ca is None or (isinstance(ca, str) and (ca == "" or ca in dict(CLOSED_AS))), "unknown closed_as", "an application has a closed_as outside the closed list")

    def closed_at(col, kind):
        return len([a for a in counted if STAGE_COLUMN.get(a["reached_stage"]) == col and a["closed_as"] == kind])

    def closed_exits(col, keep_zero):
        out = [exit_(k, label, "closed", closed_at(col, k), **({"note": "21+ days of silence, not a rejection"} if k == "ghosted" else {}))
               for k, label in CLOSED_AS]
        return [e for e in out if keep_zero or e["count"] > 0]

    sighted = {"key": "sighted", "label": "Sighted", "unit": "roles", "count": discovered}
    if sightings is not None:
        sighted["sightings"] = sightings
        sighted["sightings_note"] = "sightings with date_observed since the window start; rows with no date are not counted"
    else:
        sighted["sightings"] = None
        sighted["needs"] = "sightings as `sighted` in the funnel (this export does not carry it)"
    sighted["exits"] = [
        exit_("parked", "Parked", "parked", n_state(PARKED_STATES), parts={"bench": n_state(("discovered",)), "watchlist": n_state(("watchlist",))}),
        exit_("closed", "Closed", "closed", n_state(CLOSED_STATES)),
    ]
    pursuing = {
        "key": "pursuing", "label": "Pursuing", "unit": "roles",
        "count": n_state(("pursue", "exception_needed")) + role_ids_with_app,
        "parts": {"ready": n_state(("pursue",)), "blocked": n_state(("exception_needed",)), "applied_roles": role_ids_with_app},
        "exits": [exit_("blocked", "Currently ineligible", "blocked", n_state(("exception_needed",)))],
    }
    open_n = len([a for a in counted if a["bucket"] == "live"])
    applied_node = funnel["applied"]
    if by_reach:
        applied_exits = [exit_("open", "Open", "open", open_n)] + closed_exits("applied", True)
    else:
        applied_exits = [
            exit_("open", "Open", "open", open_n),
            exit_("ghosted", "No reply after applying", "closed", n_stage("ghosted"),
                  note="spans Applied to Accepted until exits are placed by reached_stage (now in the export); 21+ days of silence, not a rejection"),
            exit_("rejected", "Rejected", "closed", rejections),
            exit_("withdrawn", "Withdrawn", "closed", n_stage("withdrawn")),
            exit_("declined_by_owner", "Declined by me", "closed", n_stage("declined_by_owner")),
        ]
    applied = {"key": "applied", "label": "Applied", "unit": "applications", "count": applied_n,
               "direct": applied_node.get("direct"), "via_recruiter": applied_node.get("via_recruiter"), "exits": applied_exits}
    if other is not None:
        applied["other"] = other
    if by_reach:
        interviewed = {"key": "interviewed", "label": "Interviewed", "unit": "interviews", "count": interviews,
                       "exits": closed_exits("interviewed", False),
                       "exits_note": "exits count applications that stopped here; the column counts interviews"}
    else:
        interviewed = {"key": "interviewed", "label": "Interviewed", "unit": "interviews", "count": interviews, "exits": [],
                       "needs": "exits by column: the sender exports reached_stage and closed_as per application; this export lacks them"}
    if split:
        offered_col = {"key": "offered", "label": "Offered", "unit": "applications", "count": offered,
                       "exits": closed_exits("offered", False) if by_reach else [],
                       "note": "distinct applications with an offer or accepted event"}
        signed = {"key": "signed", "label": "Accepted", "unit": "applications", "count": accepted,
                  "exits": closed_exits("signed", False) if by_reach else [],
                  "note": "distinct applications with an accepted event"}
    else:
        needs = "split funnel.offers into offered and accepted"
        offered_col = {"key": "offered", "label": "Offered", "unit": "applications", "count": offers, "exits": [],
                       "note": "funnel.offers counts offer plus accepted; cannot be isolated yet", "needs": needs}
        signed = {"key": "signed", "label": "Accepted", "unit": "applications", "count": 0 if offers == 0 else None, "exits": [],
                  "note": "funnel.offers counts offer plus accepted; zero is exact, a non-zero value cannot be split", "needs": needs}
    return [sighted, pursuing, applied, interviewed, offered_col, signed]


def _note(doc, key):
    v = doc.get(key)
    _need(not isinstance(v, (dict, list)), "scalar field", "a note slot holds an object or a list")
    return v


def build_jobs_funnel(doc, apps):
    """Live applications with their age, exits by outcome and stage, and the sender's own summary figures.

    days_since_last_event is the calendar-day gap from the export's own generated_at; the run date is
    never read, so a rerun on the same export is the same.
    """
    gen_at = doc.get("generated_at")
    gen_time = _need_date(gen_at, "generated_at")
    gen = gen_at[:10]
    gen_day = datetime.date.fromisoformat(gen)
    counted = [a for a in apps if a.get("counts_as_application") is not False]
    live = []
    for a in counted:
        if a.get("bucket") != "live":
            continue
        at = a.get("latest_stage_at")
        event_time = _need_date(at, "latest_stage_at")
        event_day = at[:10]
        timed = len(at) > 10 and len(gen_at) > 10
        _need(event_time <= gen_time if timed else event_day <= gen, "live event after export date", "a live application's latest event is after the export date")
        age = max(0, (gen_day - datetime.date.fromisoformat(event_day)).days)
        _need(a.get("channel_group") in CHANNEL_GROUPS, "bad channel_group", "a live application has no valid channel_group")
        _need(isinstance(a.get("next_actor"), str) and isinstance(a.get("next_actor_source"), str), "no next_actor", "a live application has no next_actor or next_actor_source")
        row = {"application_id": a.get("application_id"), "role_id": a.get("role_id"), "stage": a.get("latest_stage"),
               "last_event": a.get("latest_stage"), "last_event_at": event_day, "days_since_last_event": age,
               "channel": a.get("channel"), "channel_group": a["channel_group"],
               "company": a.get("employer_canonical"), "role": a.get("title_canonical"),
               "next_action": a.get("next_action"), "next_action_date": a.get("next_action_date"),
               "evidence_tier": a.get("evidence_tier"), "next_actor": a["next_actor"], "next_actor_source": a["next_actor_source"]}
        if "next_action_written" in a:  # version 2
            row["next_action_written"] = a["next_action_written"]
        if "priority" in a:  # optional in both versions
            row["priority"] = a["priority"]
        # absent stays absent for these fields; channel and evidence_tier are null
        for key in ("application_id", "role_id", "stage", "last_event", "company", "role", "next_action", "next_action_date"):
            src = {"stage": "latest_stage", "last_event": "latest_stage", "company": "employer_canonical", "role": "title_canonical"}.get(key, key)
            if src not in a:
                del row[key]
        live.append(row)
    by_stage = {}
    for r in live:
        if "stage" in r:
            by_stage[r["stage"]] = by_stage.get(r["stage"], 0) + 1
    exits = {k: {} for k, _ in CLOSED_AS}
    for a in counted:
        closed = a.get("closed_as")
        if closed is None or closed == "":
            continue
        _need(isinstance(closed, str) and closed in exits, "unknown closed_as", "an application has a closed_as outside the closed list")
        st = a.get("reached_stage")
        _need(isinstance(st, str) and st != "", "no reached_stage", "a closed application has no reached_stage")
        exits[closed][st] = exits[closed].get(st, 0) + 1
    _need(isinstance(doc.get("roles_funnel"), list), "missing key", "the export has no roles_funnel list")
    summary = doc.get("summary")
    _need(isinstance(summary, dict), "missing key", "the export has no summary object")
    for k in SUMMARY_FIELDS.split():
        _need(summary.get(k) is not None, "missing key", "the export summary is missing a required figure")
    s = _project(summary, SUMMARY_FIELDS)
    return {
        "as_of": gen, "days_since_basis": "export generated_at date",
        "roles_funnel": _rows("stage key count")(doc["roles_funnel"]), "roles_funnel_note": _note(doc, "roles_funnel_note"),
        "pursue_now": s["pursue_now"], "exception_needed": s["exception_needed"],
        "live_applications": s["live_applications"], "eligible_live": s["eligible_live"],
        "summary_note": _note(doc, "summary_note"),
        "live_count": len(live), "live_by_stage": by_stage, "live": live, "exits": exits, "needs": [],
    }


def build(doc, now):
    """The view model for one export document, with the clock given as epoch seconds."""
    _need(isinstance(doc, dict), "missing key", "the export is not an object")
    _need(_is_int(doc.get("schema_version")) and doc["schema_version"] in SCHEMA_VERSIONS, "schema_version", "the export is not schema_version 1 or 2")
    version = doc["schema_version"]
    counts = doc.get("counts") if version == 2 else None
    _need(version == 1 or isinstance(counts, dict), "missing key", 'the export is missing "counts"')
    for k in ("stage_buckets", "applications", "roles_without_application", "funnel"):
        _need(doc.get(k) is not None, "missing key", f'the export is missing "{k}"')
    _need(isinstance(doc["applications"], list) and isinstance(doc["roles_without_application"], list), "missing key", "applications or roles_without_application is not a list")
    _need(isinstance(doc["funnel"], dict), "missing key", "funnel is not an object")

    apps = _rows(APPLICATION_FIELDS)(doc["applications"])
    # A role with no application may be named by company and role, so they are copied for those
    # rows only; an application's two names are employer_canonical and title_canonical.
    roles_no_app = _rows(APPLICATION_FIELDS + " company role")(doc["roles_without_application"])
    funnel = _funnel_view(doc["funnel"])

    # newest application per role; a tie goes to the later row
    by_role = {}
    for a in apps:
        _need(a.get("bucket") in BUCKETS, "bad bucket", "an application has a bucket outside live, bench, watchlist, closed")
        t = _need_date(a.get("latest_stage_at"), "latest_stage_at") if a.get("latest_stage_at") not in (None, "") else float("-inf")
        cur = by_role.get(a.get("role_id"))
        if cur is None:
            by_role[a.get("role_id")] = (a, t)
        elif t >= cur[1]:
            by_role[a.get("role_id")] = (a, t)  # same dict slot: first-seen order kept
    for r in roles_no_app:
        _need(r.get("pipeline_state") in STATE_BUCKET, "bad pipeline_state", "a role has a pipeline_state outside the closed vocabulary")

    buckets = {b: [] for b in BUCKETS}
    entries = [(a, a) for a, _ in by_role.values()] + [(None, r) for r in roles_no_app]
    total = 0
    for app, r in entries:
        total += 1
        stage = (app.get("latest_stage") or "") if app else ""
        _need(not (app and not stage), "no latest_stage", "an application has no latest_stage")
        bucket = app["bucket"] if app else STATE_BUCKET[r["pipeline_state"]]
        label = f"{stage} {app['latest_stage_at']}" if stage else r.get("pipeline_state", "")
        blocked = bucket == "live" and not stage and r.get("pipeline_state") == "exception_needed"
        out = {}

        def put(key, source_key):
            if source_key in r:
                out[key] = r[source_key]

        put("id", "role_id")
        put("company", "employer_canonical")
        put("role", "title_canonical")
        put("company", "company")  # a row with no application (roles_no_app, above)
        put("role", "role")
        out["department"] = ""
        put("priority", "priority")
        out["priority_note"] = ""
        out["bucket"] = bucket
        out["remote_eligibility"] = ""
        out["location"] = ""
        put("url", "req_id_or_url")
        out["status"] = label
        out["constraints"] = ["exception_needed"] if blocked else []
        put("pipeline_state", "pipeline_state")
        out["stage"] = stage
        out["stage_at"] = app["latest_stage_at"] if stage else ""
        out["referral"] = ""
        out["resume_variant"] = ""
        out["applied_date"] = (app.get("sent_at") or "") if app else ""
        put("next_action", "next_action")
        put("next_action_date", "next_action_date")
        put("last_changed", "last_changed")
        out["notes"] = ""
        buckets[bucket].append(out)

    counted = len([a for a in apps if a.get("counts_as_application") is not False])
    applied = funnel.get("applied")
    count = applied.get("count") if isinstance(applied, dict) else None
    _need(count is not None, "missing key", "the funnel has no applied.count")
    _need(_is_int(count) and count == counted, "count mismatch", "funnel.applied.count does not equal the number of counted applications")
    # The summary count must equal the number of application rows; an uncounted row is refused.
    _need(counted == len(apps), "summary count", "an application row is not counted; the summary count and the row count must agree")

    as_of = _newest_record_day(apps, roles_no_app, doc, now)
    blocked_n = len([x for x in buckets["live"] if x["constraints"]])
    # view_model's clock is the export's generated_at, so this is the day the export was made and
    # the note says that. A caller of build() that passes another clock would have to reword it.
    generated_day = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).strftime("%Y-%m-%d")
    since = doc.get("since") or SINCE
    summary = {"total": total, "live": len(buckets["live"]), "bench": len(buckets["bench"]), "applications": counted}
    summary["note"] = (
        f"Generated from the export since {since} (schema v{version}). "
        f"lastUpdated is the newest dated record in the export ({as_of}); the export was generated {generated_day}. "
        f"Live includes {blocked_n} role(s) marked Currently ineligible (not applicable as-is)."
    )
    other = None
    if counts is not None:
        _need(isinstance(counts.get("applied"), dict), "scalar field", "counts.applied is not an object")
        other = counts["applied"].get("other")
    rail = build_rail(apps, roles_no_app, funnel, other)
    jobs_funnel = build_jobs_funnel(doc, apps)
    from .panels import build_panels  # panels imports this module: import at call time

    model = {"buckets": buckets, "summary": summary, "lastUpdated": as_of, "funnel": funnel, "applications": apps, "rail": rail, "jobs_funnel": jobs_funnel}
    model.update(build_panels(doc))
    if counts is not None:  # the sender's figures, as given
        model["counts"] = counts
    # Last, so that everything above ran on the raw words: a withheld value drops no row and raises nothing.
    return withhold(model)


def view_model(doc):
    """build() with the clock taken from the export itself."""
    return build(doc, clock_from(doc))
