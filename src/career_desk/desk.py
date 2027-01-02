"""The desk's own reading of the feeds: the top lines, what is due, which sources need a look,
which rows match no application, and which counts disagree or do not add up.
Same page rules as page.py: every cell escaped, no script, no link.

Nothing here adds a fact. Where the export does not carry one, the page says so.
A version 2 model is known by its counts block, a version 2 export by its entries.
"""

import datetime

from . import page as P
from .contract import _DATE, _OPAQUE_ID, Refusal, index_ids, index_row
from .deadline import build_deadline
from .jobs_core import view_model
from .jobs_page import _Cells, interview_start
from .loader import EXPORT_SCHEMA, INDEX_SCHEMA, TRAIL_SCHEMA, VOCAB_SCHEMA
from .steps import STEPS_SCHEMA
from .words import ACTOR_WORDS, INTERVIEW_KIND_WORDS, MEDIUM_WORDS, stage_word

DUE_DAYS = 7
DUE_ROWS = 5  # shown open; the rest of what is due folds under them
# The Due list's words for the export's weekly action: fixed, so that row draws no export text.
WORK_SEARCH_ACTION = "Weekly work-search action"
# The feeds the page's sections draw from, listed by the manifest or not, and what the Sources line calls each.
EXPECTED = ((INDEX_SCHEMA, "applications index"), (TRAIL_SCHEMA, "trail"), (EXPORT_SCHEMA, "jobs export"),
            (VOCAB_SCHEMA, "vocab"), (STEPS_SCHEMA, "application steps"), (P.DEADLINE_SCHEMA, "deadline"))


def _only(entries, schema):
    found = [x for x in entries if x.schema == schema]
    return found[0] if len(found) == 1 else None


def _index_rows(entries):
    index = _only(entries, INDEX_SCHEMA)
    return index.rows if index is not None and index.state == "ok" else None


def read_model(entries):
    """The export's view model, or None when there is no one export that reads.

    A feed that read but that its view refuses, the export or the deadline, is marked refused
    here. So call this before anything counts, names or draws the state of a feed.
    """
    export = _only(entries, EXPORT_SCHEMA)
    if export is None or export.state != "ok":
        return None
    try:
        model = view_model(export.rows[0])
    except Refusal as err:  # the Jobs panels name the rule
        _refuse_view(export, err)
        return None
    deadline = _only(entries, P.DEADLINE_SCHEMA)
    if deadline is not None and deadline.state == "ok":
        try:
            build_deadline(deadline.rows[0], export.rows[0])
        except Refusal as err:  # the deadline panel names the rule
            _refuse_view(deadline, err)
    return model


def _refuse_view(entry, err):
    entry.fail("refused", err)
    entry.view_refused = True


def refused_deadline(entries):
    """(deadline,) when the deadline's view was refused: Due and Applications are marked with it too."""
    return (P.DEADLINE_SCHEMA,) if any(x.schema == P.DEADLINE_SCHEMA and x.view_refused for x in entries) else ()


# ---- sources ----

def status(entry, now):
    """None for a fresh feed, else what is wrong with it."""
    if entry.state != "ok":
        return entry.state
    if P._future(entry.freshness, now):
        return P.FUTURE
    if P._stale_days(entry.freshness, now) is not None:
        return "stale"
    return None


def _problem(entry, now):
    word = status(entry, now)
    if word is None:
        return None
    return f"{entry.label}: {word}" if word == P.FUTURE else f"{entry.label} is {word}"


def warning(entries, now):
    """The line at the top of the page, or nothing when every expected feed is there and fresh."""
    found = [x for x in (_problem(e, now) for e in entries) if x]
    listed = {e.schema for e in entries}
    found += [f"{schema} is missing" for schema, _ in EXPECTED if schema not in listed]
    if not found:
        return ""
    return f'<p class="warn">Check the sources. {P.e("; ".join(found))}.</p>'


def mark(panel_html, entries, schemas, now):
    """Put a line under the panel's heading for each feed of these kinds that is not fresh."""
    found = [x for x in (_problem(e, now) for e in entries if e.schema in schemas) if x]
    if not found:
        return panel_html
    return panel_html.replace("</h3>", f'</h3>\n<p class="warnmark">Source problem. {P.e("; ".join(found))}.</p>', 1)


# The view model's id keys, and which of index_ids' two maps each is looked up in: 0 application
# ids, 1 role ids. "id" is a bucket entry's, and a bucket entry is a role.
# TODO(id-keys): a new model key that holds an id belongs here, or dump prints it unmatched.
_ID_KEYS = {"application_id": 0, "role_id": 1, "roleId": 1, "id": 1}


def hide_unmatched(model, entries):
    """A version 2 view model with each id the index lacks, under its own kind, replaced by words.

    With no index read nothing can be matched, so every id is replaced. Returns a new model.
    """
    rows = _index_rows(entries)
    known = index_ids(rows)
    words = "not checked" if rows is None else "not in the index"

    def walk(value, key=None):
        if isinstance(value, dict):
            return {k: walk(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [walk(v) for v in value]
        # id-shaped only: an empty string and the deadline view's "[redacted]" are not ids
        if key in _ID_KEYS and isinstance(value, str) and _OPAQUE_ID.fullmatch(value) and value not in known[_ID_KEYS[key]]:
            return words
        return value

    return walk(model)


# The version 2 export lists whose every row names an application.
_REFERRING = ("applications", "unsent_applications", "interviews", "pinned_interviews")


def _version_2(entries):
    return any(e.version == 2 for e in entries)


def unmatched(entries, model):
    """(feed, count) for rows that no index row matches. Never the id."""
    rows = _index_rows(entries)
    if rows is None:
        return []
    apps, roles = index_ids(rows)
    ids = set(apps)
    second = _version_2(entries)
    found = []
    steps = _only(entries, STEPS_SCHEMA)
    if steps is not None and steps.state == "ok":
        listed = steps.rows[0]["applications"]
        missed = (sum(index_row(a, apps, roles) is None for a in listed) if second
                  else sum(a["id"] not in ids for a in listed))
        found.append((STEPS_SCHEMA, missed))
    found.append((TRAIL_SCHEMA, sum(e.orphan_rows for e in entries)))
    if model is not None:
        if second:
            doc = _only(entries, EXPORT_SCHEMA).rows[0]
            missed = sum(index_row(a, apps, roles) is None for key in _REFERRING for a in doc[key])
        else:
            missed = sum(a.get("application_id") not in ids for a in model["applications"])
        found.append((EXPORT_SCHEMA, missed))
    return [(feed, n) for feed, n in found if n]


def _unmatched_line(feed, n):
    return f"{feed}: {n} {'row matches' if n == 1 else 'rows match'} no application"


def _empty_trail_lines(entries):
    """The line for unmatched trails that were read and hold no row, which a count of rows cannot show.

    Only a version 2 entry can be both unmatched and read.
    """
    n = sum(e.orphan and e.state == "ok" and not e.orphan_rows for e in entries)
    return [f"{TRAIL_SCHEMA}: {n} empty {'file matches' if n == 1 else 'files match'} no application"] if n else []


def count_faults(model):
    """The sums of a version 2 counts block that do not hold, each in words with its figures.

    Compared and said, never corrected: no figure is derived and neither side is picked. Empty
    for a version 1 model, which has no block.
    """
    if model is None or "counts" not in model:
        return []
    counts, funnel, offer = model["counts"], model["funnel"], model["offer_target"]
    applied, reached = counts["applied"], counts["reached"]
    total, offered = applied["total"], counts["offered"]
    equal = [
        ("direct + via recruiter + other", applied["direct"] + applied["via_recruiter"] + applied["other"],
         "applied total", total),
        ("reached applied", reached["applied"], "applied total", total),
        ("applied total", total, "funnel applied", funnel["applied"]["count"]),
        ("applied direct", applied["direct"], "funnel applied direct", funnel["applied"]["direct"]),
        ("applied via recruiter", applied["via_recruiter"], "funnel applied via recruiter",
         funnel["applied"]["via_recruiter"]),
        ("interviews", counts["interviews"], "funnel interviews", funnel["interviews"]["count"]),
        ("offered", offered, "funnel offered", funnel["offered"]["count"]),
        ("offered", offered, "offer target offered", offer["offered"]),
        ("accepted", counts["accepted"], "funnel accepted", funnel["accepted"]["count"]),
        ("accepted", counts["accepted"], "offer target accepted", offer["accepted"]),
        ("live", counts["live"], "summary live applications", model["jobs_funnel"]["live_applications"]),
        ("not sent", counts["not_sent"], "unsent application rows", len(model["unsent_applications"])),
    ]
    at_most = [(f"reached {stage_word(stage).lower()}", reached[stage], "applied total", total)  # a word, never a code
               for stage in ("resume_to_recruiter", "recruiter_screen", "hm_screen", "technical", "onsite")]
    at_most += [("offered", offered, "applied total", total), ("accepted", counts["accepted"], "offered", offered),
                ("live", counts["live"], "applied total", total)]
    wrong = [f"{name} is {value}, {other_name} is {other}" for name, value, other_name, other in equal if value != other]
    wrong += [f"{name} is {value}, above {cap_name} ({cap})" for name, value, cap_name, cap in at_most if value > cap]
    return wrong


def fault_lines(entries, model):
    """What the plain read and dump say is wrong in a version 2 export; nothing for version 1."""
    if not _version_2(entries):
        return []
    lines = [_unmatched_line(feed, n) for feed, n in unmatched(entries, model)]
    lines += _empty_trail_lines(entries)
    wrong = count_faults(model)
    if wrong:
        lines.append(f"counts do not add up: {'; '.join(wrong)}")
    return lines


def _section_status(entries, schema, now):
    """None when the section drawing on this kind of feed has a fresh one, else what is wrong."""
    found = [e for e in entries if e.schema == schema]
    if not found:
        return "missing"
    if len(found) > 1 and schema != TRAIL_SCHEMA:  # the section takes one and shows none of two
        return "refused"
    words = {status(e, now) for e in found}
    for word in ("missing", "refused", P.FUTURE, "stale"):
        if word in words:
            return word
    return None


def _freshness_line(entries, now):
    """"all fresh", or how many of the expected feeds are fresh and which are not."""
    wrong = {}
    for schema, name in EXPECTED:
        word = _section_status(entries, schema, now)
        if word is not None:
            wrong.setdefault(word, []).append(name)
    if not wrong:
        return "all fresh" if all(status(e, now) is None for e in entries) else "check the warning at the top"
    fresh = len(EXPECTED) - sum(len(names) for names in wrong.values())
    listed = "; ".join(f"{word}: {', '.join(wrong[word])}"
                       for word in ("missing", "refused", P.FUTURE, "stale") if word in wrong)
    return f"{fresh} of {len(EXPECTED)} fresh, {listed}"


def sources(entries, model, now, feeds_panel):
    """The foot of the page: one line, the feed table folded under it."""
    parts = [_freshness_line(entries, now)]
    parts.extend(_unmatched_line(feed, n) for feed, n in unmatched(entries, model))
    parts.extend(_empty_trail_lines(entries))
    unread = sum(e.orphan_unread for e in entries)
    if unread:
        parts.append(f"{TRAIL_SCHEMA}: {unread} unread {'file matches' if unread == 1 else 'files match'} no application")
    return (f'<details class="sources">\n<summary>Sources: {P.e("; ".join(parts))}</summary>\n'
            f"{feeds_panel}\n</details>")


# ---- counts that disagree ----

def faults(model):
    """A named line when two counts of the same thing differ, and one when a counts block does not add up.

    Like is compared with like only, roles with roles: the roles the rail's applications
    name against the roles funnel's applied row. The unsent list counts roles and a
    version 1 steps feed applications with no role id, so those two are not compared.
    """
    if model is None:
        return ""
    lines = []
    rail = next((col.get("parts", {}).get("applied_roles") for col in model["rail"] if col["key"] == "pursuing"), None)
    funnel = next((r.get("count") for r in model["jobs_funnel"]["roles_funnel"] if r.get("key") == "applied"), None)
    if not (rail is None or funnel is None or rail == funnel):
        lines.append(f"Counts disagree (applied roles): the rail says {rail}, the funnel says {funnel}.")
    wrong = count_faults(model)
    if wrong:
        lines.append(f"Counts do not add up: {'; '.join(wrong)}.")
    return "\n".join(f'<p class="warn">{P.e(line)}</p>' for line in lines)


# ---- due ----

def _day(value):
    """The day a plain YYYY-MM-DD string names, else None.

    The shape is tested first because newer Pythons' fromisoformat also reads week and compact
    forms, and the page must not differ by which Python renders it.
    """
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


def _is_closed(app):
    return app.get("bucket") == "closed" or bool(app.get("closed_as"))


def _closed_in_index(row):
    return bool(row) and row["stage"] in P.CLOSED_STAGES


def _link(row):
    return f' <span class="linkish">{P.e(row["link"])}</span>' if row and row["link"] else ""


def _who(app, second):
    """Who acts next and when that was written, or nothing. The words come from a closed list.

    Every version 2 row names someone. Version 1 may leave next_actor empty, so a version 1 row
    says who acts only when it names one; it never has a written date.
    """
    actor = app.get("next_actor")
    if not (second or actor):
        return ""
    written = app.get("next_action_written")
    line = f" · who acts: {P.e(ACTOR_WORDS.get(actor, actor))}"
    return f"{line} · written {P.e(written)}" if written else line


def export_rows(rows, model):
    """(index row id, export row) for every export row that an index row matches.

    Each id matches its own kind only: an application_id equal to some row's role_id matches
    nothing. A version 2 unsent row matches the index row of its role that is not yet sent.
    """
    apps, roles = index_ids(rows)
    if "counts" not in model:  # version 1: an application id is the only id
        return [(a.get("application_id"), a) for a in model["applications"] if a.get("application_id") in apps]
    out = []
    for app in model["applications"]:
        row = index_row(app, apps, roles)
        if row is not None:
            out.append((row["id"], app))
    for app in model["unsent_applications"]:
        out.extend((row["id"], app) for row in roles.get(app.get("role_id"), []) if not row["application_id"])
    return out


def due_rows(entries, model):
    """(date or None, company, action, index row or None, export row or None), soonest first.

    One for every open application or unsent one with an action or a date, and one for the
    weekly work-search action, which is no application: its company and both rows are None.
    """
    by_id, roles = index_ids(_index_rows(entries))  # roles is empty in version 1
    out = []
    second = "counts" in model
    listed = [(a, index_row(a, by_id, roles) if second else by_id.get(a.get("application_id")))
              for a in model["applications"] if not _is_closed(a)]
    # An unsent row has a role id only: a version 1 index has none to join it to.
    listed += [(a, roles.get(a.get("role_id"), [None])[0]) for a in model["unsent_applications"]]
    for app, row in listed:
        date, action = app.get("next_action_date"), app.get("next_action")
        if date or action:
            out.append((_day(date), app.get("employer_canonical"), action, row, app))
    # Only `due` is read: the export's own action and notes are left to the Jobs work search panel.
    # It is a free phrase, so anything but a date (a withheld value too) is no date, never printed.
    # TODO(work-search-words): if the sender starts to send the action's words, decide whether
    # they replace the fixed ones here.
    out.append((_day(model["work_search"].get("due")), None, WORK_SEARCH_ACTION, None, None))
    out.sort(key=lambda x: (x[0] is None, x[0] or datetime.date.max))  # stable: file order within a day
    return out


def _due_list(items):
    return '<ul class="steps">\n' + "\n".join(items) + "\n</ul>"


def due_panel(entries, model, now):
    title = "Due"
    if model is None:
        return P._panel(title, "Source: the export feed.",
                        '<p>Not known: no jobs export was read, so the page cannot say what is due.</p>')
    today = P._in_zone(now).date()
    last = today + datetime.timedelta(days=DUE_DAYS)
    rows = due_rows(entries, model)
    shown = [r for r in rows if r[0] is None or r[0] <= last]
    cells = _Cells()
    second = "counts" in model
    items = []
    for date, company, action, row, app in shown:
        if date is None:
            word, cls = "no date", "dim"
        elif date < today:
            word, cls = "Overdue", "fail"
        elif date == today:
            word, cls = "Today", "stale"
        else:
            word, cls = date.isoformat(), ""
        closed = " · closed in the index" if _closed_in_index(row) else ""
        if app is None:  # the work-search row: no company to name and nobody to say acts
            what = P.e(action)
        else:
            what = f"{cells.name(company)} · {cells.text(action)}{_who(app, second)}"
        items.append(f'<li><span class="{cls}">{word}</span> · {what}{closed}{_link(row)}</li>')
    body = []
    if not any(r[0] is not None for r in shown):
        later = next((r for r in rows if r[0] is not None), None)
        if later is None:
            body.append("<p>Nothing due, and no next date on record.</p>")
        else:
            closed = " (closed in the index)" if _closed_in_index(later[3]) else ""
            what = P.e(later[2]) if later[4] is None else cells.name(later[1])  # the work-search row has no company
            body.append(f"<p>Nothing due. Next: {what}, {later[0].isoformat()}{closed}.</p>")
    if items:
        body.append(_due_list(items[:DUE_ROWS]))
    if len(items) > DUE_ROWS:
        # Folded, not cut: nothing else on the page lists what is due, and it has no script.
        body.append(f"<details>\n<summary>{len(items) - DUE_ROWS} more</summary>\n{_due_list(items[DUE_ROWS:])}\n</details>")
    # For a version 1 export that names nobody: one named application is enough to drop the line.
    if not second and not any(a.get("next_actor") for a in model["applications"]):
        body.append('<p class="quiet">Who acts next is not in this export.</p>')
    return P._panel(title, "Source: the export feed's applications, unsent applications and work search.", "\n".join(body))


def due(entries, model, now):
    schemas = (EXPORT_SCHEMA, VOCAB_SCHEMA, INDEX_SCHEMA) + refused_deadline(entries)  # its links are the index's
    return mark(due_panel(entries, model, now), entries, schemas, now)


# ---- at a glance ----

def _in_days(day, today):
    """How far off a day is, in words."""
    n = (day - today).days
    if n == 0:
        return "today"
    count = f"{abs(n)} day" + ("" if abs(n) == 1 else "s")
    return f"in {count}" if n > 0 else f"{count} ago"


def _due_line(entries, model, today, cells):
    """What is late or due, from the rows the Due panel lists, and the next date after that.

    An open item with an action and no date is counted, so that "nothing is due" never hides one.
    """
    rows = due_rows(entries, model)
    late = sum(r[0] is not None and r[0] < today for r in rows)
    now_due = sum(r[0] == today for r in rows)
    said = [f"{late} overdue"] if late else []
    if now_due:
        said.append(f"{now_due} due today")
    line = ", ".join(said) + "." if said else "Nothing is overdue or due today."
    later = next((r for r in rows if r[0] is not None and r[0] > today), None)
    if later is not None:
        what = P.e(later[2]) if later[4] is None else cells.name(later[1])  # the work-search row has no company
        line += f" Next: {what}, {later[0].isoformat()} ({_in_days(later[0], today)})."
    elif not said:
        line += " No next date is on record."
    undated = sum(r[0] is None and r[4] is not None for r in rows)
    if undated:
        line += f" {undated} open {'item has' if undated == 1 else 'items have'} no date."
    return f'<span class="fail">{line}</span>' if late else line


def _unconverted(row):
    """A Pacific date and time that reads but cannot be placed on the clock: the zone data is missing."""
    try:
        datetime.datetime.strptime(f"{row.get('date')} {row.get('start_time_pt')}", "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return False
    return True


def _interview_line(model, now, cells):
    """The soonest pinned interview still to come. One with no time counts through the end of its day.

    A timed one that cannot be converted is not past by its date alone. A Pacific day one back may still
    be ahead in a zone east of Pacific, so it is shown as given, with its time and that the zone was not
    converted. Two days back it cannot be: a local day starts no earlier than 10:00 UTC the day before, and
    a Pacific day ends at 08:00 UTC the day after. The 10:00 and 08:00 are the widest zone offsets (UTC+14
    and UTC-8), so this is a bound, not a guess about the sender's zone.
    """
    here = P._in_zone(now)
    ahead, past = [], 0
    for row in model["pinned_interviews"]:
        start = interview_start(row.get("date"), row.get("start_time_pt"))
        unsure = start is None and _unconverted(row)
        day = start.date() if start is not None else _day(row.get("date"))
        if day is None:
            continue  # one with no date is neither ahead nor past: the panel below lists it
        if unsure:
            if (here.date() - day).days <= 1:
                ahead.append((day, True, None, len(ahead), row, True))
            else:
                past += 1
            continue
        if day < here.date() if start is None else start < here:
            past += 1
            continue
        ahead.append((day, start is None, start, len(ahead), row, False))
    if not ahead:
        gone = f" {past} listed {'is' if past == 1 else 'are'} past." if past else ""
        return f"No upcoming interview in this export.{gone}"
    chosen = min(ahead, key=lambda x: (x[0], x[1], x[2] or here, x[3]))
    day, untimed, start, _, row, unsure = chosen
    if unsure:  # as the sender wrote it; no "in N days", since it cannot be placed against now
        when, gap = f"{day.isoformat()} {row.get('start_time_pt')} PT, time zone could not be converted", ""
    else:
        when = day.isoformat() if untimed else f"{start:%Y-%m-%d %H:%M} {start.tzname()}"
        gap = f" ({_in_days(day, here.date())})"
    parts = [f"Next interview: {P.e(when)}{gap}", cells.name(row.get("company"))]
    for words, code in ((INTERVIEW_KIND_WORDS, row.get("kind")), (MEDIUM_WORDS, row.get("medium"))):
        if code:  # empty until the sender sends the word
            parts.append(cells.text(words.get(code, code)))
    if len(ahead) > 1:
        # Another at the same date and time is not after this one: "upcoming" is true of all of them.
        tied = any(a[:3] == chosen[:3] for a in ahead if a is not chosen)
        parts.append(f"{len(ahead) - 1} more {'upcoming' if tied else 'after it'}")
    return " · ".join(parts)


def _days_left(name, date, today):
    day = _day(date)
    if day is None:
        return f"{name}: no date set."
    left = (day - today).days
    if left > 0:
        said = f"{left} day{'' if left == 1 else 's'} left"
    else:
        said = "today" if left == 0 else f"passed {_in_days(day, today)}"
    return f"{name}: {day.isoformat()}, {said}."


def _deadline_line(entries, today):
    entry = _only(entries, P.DEADLINE_SCHEMA)
    if entry is None or entry.state != "ok":
        return "Deadline: not known, no deadline feed was read."
    feed = entry.rows[0]
    return f'{_days_left("Deadline", feed["hard_date"], today)} {_days_left("Target offer date", feed["working_target"], today)}'


def _live_line(model, cells):
    """How many are live, how many of those say nothing about what is next, and the offers."""
    live = [a for a in model["applications"] if a.get("bucket") == "live" and not _is_closed(a)]
    blank = sum(not (a.get("next_action") or a.get("next_action_date")) for a in live)
    offers = (model["funnel"].get("offered") or {}).get("count")
    unsaid = f" With no next step: {blank}." if blank else ""
    return f"Live applications: {len(live)}.{unsaid} Offers: {cells.text(offers)}."


def glance(entries, model, now):
    """The first panel: what is due, the next interview, the days left, and how many are live."""
    title = "At a glance"
    if model is None:
        body = "<p>Not known: no jobs export was read.</p>"
    else:
        today, cells = P._in_zone(now).date(), _Cells()
        body = _due_list(f"<li>{line}</li>" for line in (
            _due_line(entries, model, today, cells), _interview_line(model, now, cells), _deadline_line(entries, today),
            _live_line(model, cells)))
    schemas = (EXPORT_SCHEMA, VOCAB_SCHEMA, INDEX_SCHEMA, P.DEADLINE_SCHEMA)  # the index matches rows for the due line
    return mark(P._panel(title, "Source: the export and deadline feeds.", body), entries, schemas, now)


# ---- applications order ----

def _next_step(app, cells, second):
    """((no real step, sort key), cell html) for one export row, or None when it says nothing.

    A version 1 row may name who acts and give no step: its cell says so, or nothing on the page
    would. It sorts with the undated steps. Version 2 names someone on every row, so there the
    name alone says nothing.
    """
    date, action = app.get("next_action_date"), app.get("next_action")
    if date or action:
        day = _day(date)
        word = day.isoformat() if day else "no date"
        return (False, (day is None, day or datetime.date.max)), f"{word} · {cells.text(action)}{_who(app, second)}"
    if not second and app.get("next_actor"):
        return (True, (True, datetime.date.max)), f"no next step{_who(app, second)}"
    return None


def next_steps(rows, model):
    """{index id: (sort key, cell html)}. A row the export says nothing about has no entry.

    Several export rows can match one index row (two unsent applications for one role, say): it
    keeps the smallest sort key, so the earliest date, a dated step over an undated one, and on
    a tie the first in file order.

    Any real step for the same index row replaces a version 1 cell that only names who acts.
    """
    out = {}  # {index id: ((no real step, sort key), cell)}
    if model is None:
        return out
    cells = _Cells()
    second = "counts" in model  # _who: whether a row with nobody named still says so
    for ident, app in export_rows(rows, model):
        step = _next_step(app, cells, second)
        if step is not None and (ident not in out or step[0] < out[ident][0]):
            out[ident] = step
    return {ident: (rank[1], cell) for ident, (rank, cell) in out.items()}


def applications_panel(entry, model, now):
    """The Applications table drawn from the export, for a manifest that lists no applications index.

    The export has no link and names no trail, so there is no column for either. It is one row per
    sent application; those not sent yet have their own panel. A version 2 id is not shown, as
    everywhere on a page with no index to check it against.
    """
    cells, second = _Cells(), "counts" in model
    ranked = any(a.get("priority") for a in model["applications"])  # no column unless one application names a priority
    opened, closed = [], []
    for position, app in enumerate(model["applications"]):
        over = _is_closed(app)
        step = None if over else _next_step(app, cells, second)
        if over:
            next_cell = P._td("none", "dim")
        else:
            next_cell = P._td("no next step", "dim nw") if step is None else P._td_html(step[1], "brk")
        shown = "not checked" if second else cells.ident(app.get("application_id"))
        row = (f'<tr>{P._td_html(shown, "mono")}{P._td_html(cells.name(app.get("employer_canonical")))}'
               f'{P._td_html(cells.text(stage_word(app["latest_stage"])))}{next_cell}'
               f'{P._td_html(cells.name(app.get("title_canonical")))}'
               f'{P._td_html(cells.text(app.get("priority")), "nw") if ranked else ""}'
               f'{P._td_html(cells.text(app.get("sent_at")), "nw")}{P._td_html(cells.text(app.get("latest_stage_at")), "nw")}</tr>')
        if over:
            closed.append(row)
        else:
            opened.append(((step is None, step[0][1] if step else (True, datetime.date.max), position), row))
    head = ["Id", "Company", "Stage", "Next step", "Role", *(["Priority"] if ranked else []), "Sent", "Last event"]
    if opened:
        body = P._table(head, [row for _, row in sorted(opened)], "Scroll sideways for the date columns.", "apps")
    else:
        body = '<p class="quiet">Nothing open.</p>'
    if closed:
        body += f"\n<details>\n<summary>Closed ({len(closed)})</summary>\n{P._table(head, closed, '', 'apps')}\n</details>"
    src = (f"Source: {P.e(P._file(entry))}, {len(model['applications'])} rows. As of {P.e(P._shown(entry.freshness))}"
           f"{P._stale_mark(entry, now)}. No applications index is delivered, so these are the export's own rows. "
           "Open ones first, by next date.")
    return P._panel("Applications", src, body)
