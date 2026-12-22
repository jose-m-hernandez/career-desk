"""The Jobs section of the one page. Pure: manifest entries in, panel HTML out.

Reads only what the loader and the view model already hold. Same page rules as
page.py: every cell escaped, no script, no link, no image; a missing or refused
feed shows its own state and never a zero; a feed older than STALE_DAYS says so.

Amount-shaped text: a free-text cell that matches the deadline view's own test is
shown as a dash and counted (the count is printed, the value and its field are
not). Cells that hold only a count, a date or a fixed label are not tested.
"""

import re

from . import page as P
from .contract import Refusal
from .deadline import Redactions, build_deadline
from .dump import DEADLINE_SCHEMA
from .funnel_page import stage_funnel_panel
from .jobs_core import view_model
from .loader import EXPORT_SCHEMA

DASH = "\u2013"
_PLAIN_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class _Cells:
    """Escapes cells; an amount-shaped free-text value becomes a dash and is counted."""

    def __init__(self):
        self.guard = Redactions()

    def text(self, value):
        if value is None or value == "":
            return DASH
        shown = self.guard.text(value) if isinstance(value, str) else str(value)
        return P.e(shown) if shown is not None else DASH

    def name(self, value):
        """A company, role, employer or title: as text, then isolated. A dash is bare."""
        shown = self.text(value)  # once: each withheld value is counted once
        return shown if shown == DASH else f"<bdi>{shown}</bdi>"

    def ident(self, value):
        """An id keeps digit runs (R-100); anything not id-shaped is tested as text."""
        if isinstance(value, str) and _PLAIN_ID.match(value):
            return P.e(value)
        return self.text(value)

    def num(self, value):
        return P.e(value)


def _td(inner, cls=""):
    return f'<td class="{cls}">{inner}</td>' if cls else f"<td>{inner}</td>"


def _keyed(key, value):
    """A number the read-back test finds by key."""
    return f'<td class="nw" data-key="{P.e(key)}">{P.e(value)}</td>'


def _pairs(c, d):
    """key value, key value: scalars only, in the order given."""
    return ", ".join(f"{c.text(k)} {c.text(v)}" for k, v in d.items() if not isinstance(v, (dict, list)))


def _src(entry, now, extra=""):
    return f"Source: {P.e(P._file(entry))}. As of {P.e(P._shown(entry.freshness))} UTC{P._stale_mark(entry, now)}.{extra}"


def _state_panel(title, entry, what):
    """The panel for a feed that is absent, missing or refused. Never a number."""
    if entry is None:
        return P._no_feed_panel(title, what)
    if entry.state == "missing":
        return P._panel(title, f"Source: {P.e(P._file(entry))}. No feed found.", '<p class="quiet">No feed found.</p>')
    return P._panel(title, f"Source: {P.e(P._file(entry))}. Refused.", P._refused_body(entry.rule))


def _kv_panel(title, src, rows, note=None, hint=None):
    body = "\n".join(f"<tr>{_td(P.e(k), 'nw')}{v}</tr>" for k, v in rows)
    table = f'<div class="scroll"><table><tbody>\n{body}\n</tbody></table></div>'
    if hint:
        table += f'\n<p class="hint">{P.e(hint)}</p>'
    if note:
        table += f'\n<p class="quiet" style="margin-top:8px">{note}</p>'
    return P._panel(title, src, table)


def _rows_table(head, rows, hint, empty):
    if not rows:
        return f'<p class="quiet">{P.e(empty)}</p>'
    return P._table(head, rows, hint)


def _counts_panel(model, entry, now, c):
    s = model["summary"]
    rows = [
        ("Live roles", _keyed("summary.live", s["live"])),
        ("Bench roles", _keyed("summary.bench", s["bench"])),
        ("Applications", _keyed("summary.applications", s["applications"])),
        ("Roles in all", _keyed("summary.total", s["total"])),
        ("Newest record", _td(P.e(model["lastUpdated"]), "nw")),
    ]
    return _kv_panel("Jobs: counts", _src(entry, now), rows, c.text(s["note"]))


def _rail_panel(model, entry, now, c):
    body = []
    for col in model["rail"]:
        detail = _pairs(c, {k: v for k, v in col.items() if k in ("direct", "via_recruiter", "sightings")})
        if isinstance(col.get("parts"), dict):
            detail = (detail + "; " if detail else "") + _pairs(c, col["parts"])
        exits = "; ".join(f"{c.text(x['label'])} {c.num(x['count'])}" for x in col["exits"])
        body.append(
            f'<tr>{_td(c.text(col["label"]), "nw")}{_td(c.text(col["unit"]), "nw")}'
            f'{_keyed("rail." + col["key"], col["count"])}{_td(detail or DASH, "brk")}{_td(exits or DASH, "brk")}</tr>'
        )
    table = P._table(["Column", "Unit", "Count", "Detail", "Exits"], body, "Scroll sideways for the detail and exits columns.")
    return P._panel("Jobs: rail", _src(entry, now, " Six columns, left to right; exits count what stopped there."), table)


def _chart_panel(model, entry, now, c):
    # Its own _Cells, not c: the panel below draws the same stage labels and counts any it withholds,
    # so counting them here too would raise the page's withheld-text figure twice for one label.
    return stage_funnel_panel(model["jobs_funnel"], _src(entry, now), _Cells())


def _funnel_panel(model, entry, now, c):
    f = model["jobs_funnel"]
    # A row with no stage or count key reads as None rather than stopping the render.
    stages = [f'<tr>{_td(c.text(r.get("stage")), "nw")}{_keyed("funnel.roles." + str(i), r.get("count"))}</tr>'
              for i, r in enumerate(f["roles_funnel"])]
    summary = [
        ("Pursue now", _keyed("funnel.pursue_now", f["pursue_now"])),
        ("Exception needed", _keyed("funnel.exception_needed", f["exception_needed"])),
        ("Live applications", _keyed("funnel.live_count", f["live_count"])),
        ("Live by stage", _td(_pairs(c, f["live_by_stage"]) if f["live_by_stage"] else DASH)),
    ]
    live = []
    for r in f["live"]:
        live.append(
            f'<tr>{_td(c.ident(r["application_id"]), "mono")}{_td(c.name(r["company"]))}{_td(c.name(r["role"]))}'
            f'{_td(c.text(r["stage"]))}{_td(c.text(r["last_event_at"]), "nw")}{_td(c.num(r["days_since_last_event"]), "nw")}'
            f'{_td(c.text(r["next_action"]), "brk")}{_td(c.text(r["next_action_date"]), "nw")}</tr>'
        )
    live_table = _rows_table(["Application", "Company", "Role", "Stage", "Last event", "Days", "Next action", "Next date"], live,
                             "Scroll sideways for the days and next-action columns.", "No live applications in this export.")
    top = "".join(f"<tr>{_td(P.e(k), 'nw')}{v}</tr>" for k, v in summary)
    stage_table = _rows_table(["Stage", "Roles"], stages, "", "No role funnel in this export.")
    note = c.text(f["roles_funnel_note"]) if f.get("roles_funnel_note") else ""
    inner = (f'<div class="scroll"><table><tbody>\n{top}\n</tbody></table></div>\n{stage_table}\n'
             f'<p class="quiet" style="margin-top:8px">{note}</p>\n{live_table}')
    return P._panel("Jobs: funnel and live applications", _src(entry, now, f" As of {P.e(f['as_of'])}."), inner)


def _offer_panel(model, entry, now, c):
    o = model["offer_target"]
    rows = [(k.replace("_", " "), _td(c.text(v), "brk") if isinstance(v, str) else _keyed("offer_target." + k, v))
            for k, v in o.items()]
    return _kv_panel("Jobs: offer target", _src(entry, now), rows)


def _work_panel(model, entry, now, c):
    w = model["work_search"]
    rows = [(k.replace("_", " "), _td(c.text(w[k]), "brk")) for k in ("action", "due", "due_owner", "due_note", "as_of", "note") if k in w]
    weeks = [f'<tr>{_td(c.text(x.get("week_start")), "nw")}{_td(c.text(x.get("week_end")), "nw")}</tr>' for x in w.get("weeks", [])]
    inner = "\n".join(f"<tr>{_td(P.e(k), 'nw')}{v}</tr>" for k, v in rows)
    week_table = _rows_table(["Week start", "Week end"], weeks, "", "No weeks listed.")
    return P._panel("Jobs: work search", _src(entry, now), f'<div class="scroll"><table><tbody>\n{inner}\n</tbody></table></div>\n{week_table}')


def _pinned_panel(model, entry, now, c):
    rows = [
        f'<tr>{_td(c.text(r.get("date")), "nw")}{_td(c.text(r.get("start_time_pt")), "nw")}{_td(c.text(r.get("kind")))}'
        f'{_td(c.text(r.get("status")))}{_td(c.name(r.get("company")))}{_td(c.text(r.get("medium")))}</tr>'
        for r in model["pinned_interviews"]
    ]
    table = _rows_table(["Date", "Time (PT)", "Kind", "Status", "Company", "Medium"], rows,
                        "Scroll sideways for the company and medium columns.", "No pinned interviews in this export.")
    return P._panel("Jobs: pinned interviews", _src(entry, now), table + f'\n<p class="quiet" style="margin-top:8px">{c.text(model["pinned_interviews_note"])}</p>')


def _unsent_panel(model, entry, now, c):
    rows = [
        f'<tr>{_td(c.ident(r.get("role_id")), "mono")}{_td(c.name(r.get("employer_canonical")))}{_td(c.name(r.get("title_canonical")))}'
        f'{_td(c.text(r.get("send_state")))}{_td(c.text(r.get("next_action")), "brk")}{_td(c.text(r.get("next_action_date")), "nw")}</tr>'
        for r in model["unsent_applications"]
    ]
    table = _rows_table(["Role", "Employer", "Title", "Send state", "Next action", "Next date"], rows,
                        "Scroll sideways for the next-action columns.", "No unsent applications in this export.")
    return P._panel("Jobs: unsent applications", _src(entry, now), table + f'\n<p class="quiet" style="margin-top:8px">{c.text(model["unsent_applications_note"])}</p>')


def _deadline_panel(deadlines, export_entry, doc, now):
    title = "Jobs: deadline"
    if len(deadlines) > 1:
        return P._panel(title, "Source: the manifest names more than one deadline feed.", P._refused_body("deadline feed"))
    entry = deadlines[0]
    if entry.state != "ok":
        return _state_panel(title, entry, "deadline.json")
    if doc is None:
        return P._panel(title, f"Source: {P.e(P._file(entry))}.",
                        '<p class="quiet">Not shown: the deadline needs a readable export, and the export is not readable.</p>')
    try:
        v = build_deadline(entry.rows[0], doc)
    except Refusal as err:
        return P._panel(title, f"Source: {P.e(P._file(entry))}. Refused.", P._refused_body(err.rule))
    c = _Cells()  # the view already holds its own nulls; nothing to guard again, only to dash
    d, t = v["deadline"], v["targetOfferDate"]
    rows = [
        ("Deadline date", _keyed("deadline.date", d["date"]) if d["date"] else _td(DASH, "nw")),
        ("Deadline meaning", _td(c.text(d["label"]), "brk")),
        ("Deadline source", _td(c.text(d["source"]))),
        ("Target offer date", _keyed("deadline.target_date", t["date"]) if t["date"] else _td(DASH, "nw")),
        ("Target kind", _td(c.text(t["kind"]))),
        ("Target meaning", _td(c.text(t["label"]), "brk")),
        ("Offers", _keyed("deadline.offers", v["offers"]["count"])),
        ("Owner", _td(c.text(v["owner"]))),
        ("Withheld as amount-shaped text", _keyed("deadline.redacted", v["redacted"])),
    ]
    return _kv_panel(title, _src(entry, now, f" Deadline as of {P.e(d['asOf'])}."), rows,
                     f"A dash is a value the export left empty or the Desk withheld.",
                     hint="Scroll sideways for the rest of each value.")


def jobs_panels(entries, now):
    """Panels for the Jobs section, in page order. Never a number for a feed that did not read."""
    exports = [x for x in entries if x.schema == EXPORT_SCHEMA]
    deadlines = [x for x in entries if x.schema == DEADLINE_SCHEMA]
    if len(exports) > 1:
        parts = [P._panel("Jobs", "Source: the manifest names more than one export feed.", P._refused_body("export feed"))]
        entry = doc = None
    else:
        entry = exports[0] if exports else None
        doc = model = entry_failed = None
        if entry is not None and entry.state == "ok":
            doc = entry.rows[0]
            try:
                model = view_model(doc)
            except Refusal as err:
                entry_failed = P._panel("Jobs", f"Source: {P.e(P._file(entry))}. Refused.", P._refused_body(err.rule))
                doc = None
        if model is None:
            parts = [entry_failed or _state_panel("Jobs", entry, "export.json")]
        else:
            c = _Cells()
            parts = [f(model, entry, now, c) for f in (_counts_panel, _rail_panel, _chart_panel, _funnel_panel,
                                                       _offer_panel, _work_panel, _pinned_panel, _unsent_panel)]
            parts.append(_withheld(c))
    if deadlines:
        parts.append(_deadline_panel(deadlines, entry, doc, now))
    return parts


def _withheld(c):
    return P._panel("Jobs: withheld text", "Source: the cells above.",
                    f'<p class="quiet">Free-text cells withheld as amount-shaped: <span data-key="page.redacted">{c.guard.count}</span>. '
                    "A withheld cell shows a dash; neither the value nor its field is named.</p>")
