"""The desk's own reading of the feeds: what is due, which sources need a look,
which rows match no application, and which counts disagree. Same page rules as
page.py: every cell escaped, no script, no link.

Nothing here adds a fact. Where the export does not carry one, the page says so.
"""

import datetime

from . import page as P
from .contract import Refusal
from .deadline import build_deadline
from .jobs_core import view_model
from .jobs_page import _Cells
from .loader import EXPORT_SCHEMA, INDEX_SCHEMA, TRAIL_SCHEMA, VOCAB_SCHEMA
from .steps import STEPS_SCHEMA

DUE_DAYS = 7
DUE_ROWS = 5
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


def unmatched(entries, model):
    """(feed, count) for rows whose application id no index row has. Never the id."""
    rows = _index_rows(entries)
    if rows is None:
        return []
    ids = {row["id"] for row in rows}
    found = []
    steps = _only(entries, STEPS_SCHEMA)
    if steps is not None and steps.state == "ok":
        found.append((STEPS_SCHEMA, sum(a["id"] not in ids for a in steps.rows[0]["applications"])))
    found.append((TRAIL_SCHEMA, sum(e.orphan_rows for e in entries)))
    if model is not None:
        found.append((EXPORT_SCHEMA, sum(a.get("application_id") not in ids for a in model["applications"])))
    return [(feed, n) for feed, n in found if n]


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
    parts.extend(f"{feed}: {n} {'row matches' if n == 1 else 'rows match'} no application"
                 for feed, n in unmatched(entries, model))
    unread = sum(e.orphan_unread for e in entries)
    if unread:
        parts.append(f"{TRAIL_SCHEMA}: {unread} unread {'file matches' if unread == 1 else 'files match'} no application")
    return (f'<details class="sources">\n<summary>Sources: {P.e("; ".join(parts))}</summary>\n'
            f"{feeds_panel}\n</details>")


# ---- counts that disagree ----

def faults(model):
    """A named line when two counts of the same thing differ. Neither is picked.

    Like is compared with like only, roles with roles: the roles the rail's applications
    name against the roles funnel's applied row. The unsent list counts roles and the
    steps feed applications with no role id, so those two are not compared.
    """
    if model is None:
        return ""
    rail = next((col.get("parts", {}).get("applied_roles") for col in model["rail"] if col["key"] == "pursuing"), None)
    funnel = next((r.get("count") for r in model["jobs_funnel"]["roles_funnel"] if r.get("key") == "applied"), None)
    if rail is None or funnel is None or rail == funnel:
        return ""
    line = f"Counts disagree (applied roles): the rail says {rail}, the funnel says {funnel}."
    return f'<p class="warn">{P.e(line)}</p>'


# ---- due ----

def _day(value):
    try:
        return datetime.date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _is_closed(app):
    return app.get("bucket") == "closed" or bool(app.get("closed_as"))


def _closed_in_index(row):
    return bool(row) and row["stage"] in P.CLOSED_STAGES


def _link(row):
    return f' <span class="linkish">{P.e(row["link"])}</span>' if row and row["link"] else ""


def due_rows(entries, model):
    """(date or None, company, action, index row or None) for every open row with an action or a date."""
    by_id = {row["id"]: row for row in _index_rows(entries) or []}
    out = []
    listed = [(a, by_id.get(a.get("application_id"))) for a in model["applications"] if not _is_closed(a)]
    listed += [(a, None) for a in model["unsent_applications"]]  # a role id only: no join to the index
    for app, row in listed:
        date, action = app.get("next_action_date"), app.get("next_action")
        if date or action:
            out.append((_day(date), app.get("employer_canonical"), action, row))
    out.sort(key=lambda x: (x[0] is None, x[0] or datetime.date.max))  # stable: file order within a day
    return out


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
    items = []
    for date, company, action, row in shown[:DUE_ROWS]:
        if date is None:
            word, cls = "no date", "dim"
        elif date < today:
            word, cls = "Overdue", "fail"
        elif date == today:
            word, cls = "Today", "stale"
        else:
            word, cls = date.isoformat(), ""
        closed = " · closed in the index" if _closed_in_index(row) else ""
        items.append(f'<li><span class="{cls}">{word}</span> · {cells.name(company)} · {cells.text(action)}{closed}{_link(row)}</li>')
    body = []
    if not any(r[0] is not None for r in shown):
        later = next((r for r in rows if r[0] is not None), None)
        if later is None:
            body.append("<p>Nothing due, and no next date on record.</p>")
        else:
            closed = " (closed in the index)" if _closed_in_index(later[3]) else ""
            body.append(f"<p>Nothing due. Next: {cells.name(later[1])}, {later[0].isoformat()}{closed}.</p>")
    if items:
        body.append('<ul class="steps">\n' + "\n".join(items) + "\n</ul>")
    if len(shown) > DUE_ROWS:
        body.append(f"<p>{len(shown) - DUE_ROWS} more</p>")
    body.append('<p class="quiet">Who acts next is not in this export.</p>')
    return P._panel(title, "Source: the export feed's applications and unsent applications.", "\n".join(body))


def due(entries, model, now):
    schemas = (EXPORT_SCHEMA, VOCAB_SCHEMA, INDEX_SCHEMA) + refused_deadline(entries)  # its links are the index's
    return mark(due_panel(entries, model, now), entries, schemas, now)


# ---- applications order ----

def next_steps(rows, model):
    """{index id: (sort key, cell html)}. A row the export says nothing about has no entry."""
    out = {}
    if model is None:
        return out
    ids = {row["id"] for row in rows}
    cells = _Cells()
    for app in model["applications"]:
        ident = app.get("application_id")
        date, action = app.get("next_action_date"), app.get("next_action")
        if ident in ids and (date or action):
            day = _day(date)
            word = day.isoformat() if day else "no date"
            out[ident] = ((day is None, day or datetime.date.max), f"{word} · {cells.text(action)}")
    return out
