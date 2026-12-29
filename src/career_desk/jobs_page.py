"""The Jobs section of the one page. Pure: manifest entries in, panel HTML out.

Reads only what the loader and the view model already hold. Same page rules as
page.py: every cell escaped, no script, no link, no image; a missing or refused
feed shows its own state and never a zero; a feed older than STALE_DAYS says so.

Amount-shaped text: a free-text cell that matches the deadline view's own test is
shown as a dash and counted (the count is printed, the value and its field are
not). Cells that hold only a count, a date or a fixed label are not tested.

A string the view model withheld for a hidden character (contract.Withheld) is a
dash too, counted apart from the amounts; that count is printed only above 0.

A version 2 model (known by its counts block) adds who acts next and when that
was written to two tables, and the sender's counts as a panel of their own.
"""

import datetime
import re
import zoneinfo

from . import page as P
from .contract import Refusal, Withheld, index_ids
from .deadline import Redactions, build_deadline
from .dump import DEADLINE_SCHEMA
from .funnel import stage_label
from .funnel_page import stage_funnel_panel
from .jobs_core import view_model
from .loader import EXPORT_SCHEMA, INDEX_SCHEMA
from .words import (ABOUT, ACTOR_WORDS, INTERVIEW_KIND_WORDS, INTERVIEW_STATUS_WORDS, MEDIUM_WORDS, SEND_STATE_WORDS,
                    stage_name, stage_word)

DASH = "\u2013"
_PLAIN_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class _Cells:
    """Escapes cells; an amount-shaped free-text value becomes a dash and is counted."""

    def __init__(self):
        self.guard = Redactions()
        self.hidden = 0  # withheld for a character: not an amount, so not in guard.count

    def text(self, value):
        if isinstance(value, Withheld):
            self.hidden += 1
            return DASH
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

    def figure(self, value):
        """A value bound for _keyed. The export may send a word where a count goes; _keyed cannot
        count a withheld one, so it is counted here."""
        if isinstance(value, Withheld):
            self.hidden += 1
        return value


def _td(inner, cls=""):
    return f'<td class="{cls}">{inner}</td>' if cls else f"<td>{inner}</td>"


def _keyed(key, value):
    """A number the read-back test finds by key."""
    return f'<td class="nw" data-key="{P.e(key)}">{P.e(value)}</td>'


def _pairs(c, d):
    """key value, key value: scalars only, in the order given."""
    return ", ".join(f"{c.text(k)} {c.text(v)}" for k, v in d.items() if not isinstance(v, (dict, list)))


def _src(entry, now, extra=""):
    return f"Source: {P.e(P._file(entry))}. As of {P.e(P._shown(entry.freshness))}{P._stale_mark(entry, now)}.{extra}"


def _generated_local(entry):
    """The export's generated_at in local time, or "" when it is not a full UTC stamp.

    The view model holds only its UTC day, so that dump is the same on any machine; drawn as it
    is, that day reads as tomorrow on a US evening.
    """
    return P._shown(entry.rows[0].get("generated_at"))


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
    note, local = c.text(s["note"]), _generated_local(entry)
    if local:  # after the amount test: a date with a time on it would fail that test and dash the note
        # TODO(generated-note): tied to jobs_core's words for the note; reword the two together.
        note = note.replace(f"the export was generated {model['jobs_funnel']['as_of']}.",
                            f"the export was generated {P.e(local)}.")
    return _kv_panel("Jobs: counts", _src(entry, now), rows, note)


def _sender_counts_panel(model, entry, now, c):
    """Version 2's counts block as sent. desk.faults says at the top of the page where it does not add up."""
    counts = model["counts"]
    applied, reached = counts["applied"], counts["reached"]
    figures = [("Applied", "applied.total", applied["total"])]
    figures += [(f"Applied: {word}", f"applied.{key}", applied[key])
                for key, word in (("direct", "direct"), ("via_recruiter", "via recruiter"), ("other", "other"))]
    figures.append(("Interviews (not applications)", "interviews", counts["interviews"]))
    figures += [(f"Reached: {stage_word(stage)}", f"reached.{stage}", reached[stage])
                for stage in ("applied", "resume_to_recruiter", "recruiter_screen", "hm_screen", "technical", "onsite")]
    figures += [(word, key, counts[key]) for word, key in
                (("Offered", "offered"), ("Accepted", "accepted"), ("Live", "live"), ("Not sent", "not_sent"))]
    rows = [(word, _keyed("counts." + key, value)) for word, key, value in figures]
    return _kv_panel("Jobs: sender's counts", _src(entry, now, " Counted by the sender."), rows)


def _resume_counted(model):
    """Whether an application the Applied figure counts went as a resume to a recruiter."""
    return any("resume_to_recruiter" in (a.get("latest_stage"), a.get("reached_stage"))
               for a in model["applications"] if a.get("counts_as_application") is not False)


def _rail_panel(model, entry, now, c):
    body = []
    for col in model["rail"]:
        detail = _pairs(c, {k: v for k, v in col.items() if k in ("direct", "via_recruiter", "other", "sightings")})
        if isinstance(col.get("parts"), dict):
            detail = (detail + "; " if detail else "") + _pairs(c, col["parts"])
        exits = "; ".join(f"{c.text(x['label'])} {c.num(x['count'])}" for x in col["exits"])
        count = _keyed("rail." + col["key"], col["count"])
        if col["key"] == "applied" and _resume_counted(model):
            detail = (detail + "; " if detail else "") + "count includes resume to recruiter"
        body.append(
            f'<tr>{_td(c.text(col["label"]), "nw")}{_td(c.text(col["unit"]), "nw")}'
            f'{count}{_td(detail or DASH, "brk")}{_td(exits or DASH, "brk")}</tr>'
        )
    table = P._table(["Column", "Unit", "Count", "Detail", "Exits"], body, "Scroll sideways for the detail and exits columns.")
    return P._panel("Jobs: rail", _src(entry, now, " Six columns, left to right; exits count what stopped there."), table)


def _chart_panel(model, entry, now, c):
    # Its own _Cells, not c: the panel below draws the same stage labels and counts any it withholds,
    # so counting them here too would raise the page's withheld-text figure twice for one label.
    return stage_funnel_panel(model["jobs_funnel"], _src(entry, now), _Cells(), _resume_counted(model))


_WHO_HEAD = ["Who acts", "Action written"]


def _who_cells(c, row, second):
    """Version 2's two cells under _WHO_HEAD; nothing in version 1."""
    if not second:
        return ""
    actor = row.get("next_actor")
    return _td(c.text(ACTOR_WORDS.get(actor, actor)), "nw") + _td(c.text(row.get("next_action_written")), "nw")


def _worded(c, words, code):
    """A cell for one of the fixed words (words.py). A withheld or empty value reads as a dash."""
    return _td(c.text(words.get(code, code)))


def _funnel_panel(model, entry, now, c, app_ids=None, unlisted="not in the index"):
    """app_ids is the application ids the index has, or None: show the export's own (version 1, no index)."""
    f = model["jobs_funnel"]
    # A row with no stage or count key reads as None rather than stopping the render.
    note_due = _resume_counted(model)  # said once: an export may list its Applied row more than once
    stages = []
    for i, r in enumerate(f["roles_funnel"]):
        name, cls = c.text(stage_name(stage_label(r))), "nw"
        if note_due and "applied" in (r.get("key"), r.get("stage")):
            name, cls = f'{name} <span class="quiet">· includes resume to recruiter</span>', ""
            note_due = False
        stages.append(f'<tr>{_td(name, cls)}{_keyed("funnel.roles." + str(i), c.figure(r.get("count")))}</tr>')
    by_word = {}
    for stage, n in f["live_by_stage"].items():
        word = stage_word(stage)
        key = stage if word is stage else word  # a withheld stage stays apart and reads as a dash
        by_word[key] = by_word.get(key, 0) + n
    summary = [
        ("Pursue now", _keyed("funnel.pursue_now", c.figure(f["pursue_now"]))),
        ("Currently ineligible", _keyed("funnel.exception_needed", c.figure(f["exception_needed"]))),
        ("Live applications", _keyed("funnel.live_count", f["live_count"])),
        ("Live by stage", _td(_pairs(c, by_word) if by_word else DASH)),
    ]
    second = "counts" in model
    ranked = any("priority" in r for r in f["live"])  # no column when the export names no priority
    live = []
    for r in f["live"]:
        ident = r.get("application_id")
        shown = unlisted if app_ids is not None and ident not in app_ids else c.ident(ident)
        stage = c.text(stage_word(r["stage"])) if r.get("stage") else DASH
        live.append(
            f'<tr>{_td(shown, "mono")}{_td(c.name(r["company"]))}{_td(c.name(r["role"]))}'
            f'{_td(c.text(r.get("priority")), "nw") if ranked else ""}'
            f'{_td(stage)}{_td(c.text(r["last_event_at"]), "nw")}{_td(c.num(r["days_since_last_event"]), "nw")}'
            f'{_td(c.text(r["next_action"]), "brk")}{_td(c.text(r["next_action_date"]), "nw")}{_who_cells(c, r, second)}</tr>'
        )
    head = ["Application", "Company", "Role", *(["Priority"] if ranked else []), "Stage", "Last event", "Days",
            "Next action", "Next date"]
    head += _WHO_HEAD if second else []
    live_table = _rows_table(head, live, "Scroll sideways for the days and next-action columns.",
                             "No live applications in this export.")
    top = "".join(f"<tr>{_td(P.e(k), 'nw')}{v}</tr>" for k, v in summary)
    stage_table = _rows_table(["Stage", "Roles"], stages, "", "No role funnel in this export.")
    note = c.text(f["roles_funnel_note"]) if f.get("roles_funnel_note") else ""
    inner = (f'<div class="scroll"><table><tbody>\n{top}\n</tbody></table></div>\n{stage_table}\n'
             f'<p class="quiet" style="margin-top:8px">{note}</p>\n{live_table}')
    as_of = _generated_local(entry) or f["as_of"]
    return P._panel("Jobs: funnel and live applications", _src(entry, now, f" As of {P.e(as_of)}."), inner)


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


def interview_start(date, time):
    """The sender's Pacific date and time as one moment in the local zone, or None without both."""
    try:
        given = datetime.datetime.strptime(f"{date} {time}", "%Y-%m-%d %H:%M")
        return given.replace(tzinfo=zoneinfo.ZoneInfo("America/Los_Angeles")).astimezone()
    except (ValueError, OverflowError, zoneinfo.ZoneInfoNotFoundError):  # overflow: past the first or last year
        return None


def _local_interview(date, time):
    """The date and time cells of an interview, in the local zone. Without both, as given and marked PT."""
    local = interview_start(date, time)
    if local is None:
        return date, f"{time} PT" if isinstance(time, str) and time and not isinstance(time, Withheld) else time
    return f"{local:%Y-%m-%d}", f"{local:%H:%M} {local.tzname()}"


def _pinned_panel(model, entry, now, c):
    rows = []
    for r in model["pinned_interviews"]:
        date, time = _local_interview(r.get("date"), r.get("start_time_pt"))
        rows.append(f'<tr>{_td(c.text(date), "nw")}{_td(c.text(time), "nw")}{_worded(c, INTERVIEW_KIND_WORDS, r.get("kind"))}'
                    f'{_worded(c, INTERVIEW_STATUS_WORDS, r.get("status"))}{_td(c.name(r.get("company")))}'
                    f'{_worded(c, MEDIUM_WORDS, r.get("medium"))}</tr>')
    table = _rows_table(["Date", "Time", "Kind", "Status", "Company", "Medium"], rows,
                        "Scroll sideways for the company and medium columns.", "No pinned interviews in this export.")
    return P._panel("Jobs: pinned interviews", _src(entry, now), table + f'\n<p class="quiet" style="margin-top:8px">{c.text(model["pinned_interviews_note"])}</p>')


def _unsent_panel(model, entry, now, c, index_roles=None, unlisted="not in the index"):
    """index_roles is the role ids a version 2 index has (none with no index read), or None in version 1."""
    second = "counts" in model

    def role(r):
        ident = r.get("role_id")
        return unlisted if index_roles is not None and ident not in index_roles else c.ident(ident)

    rows = [
        f'<tr>{_td(role(r), "mono")}{_td(c.name(r.get("employer_canonical")))}{_td(c.name(r.get("title_canonical")))}'
        f'{_worded(c, SEND_STATE_WORDS, r.get("send_state"))}{_td(c.text(r.get("next_action")), "brk")}{_td(c.text(r.get("next_action_date")), "nw")}'
        f'{_who_cells(c, r, second)}</tr>'
        for r in model["unsent_applications"]
    ]
    head = ["Role", "Employer", "Title", "Send state", "Next action", "Next date"] + (_WHO_HEAD if second else [])
    table = _rows_table(head, rows, "Scroll sideways for the next-action columns.", "No unsent applications in this export.")
    return P._panel("Jobs: unsent applications", _src(entry, now), table + f'\n<p class="quiet" style="margin-top:8px">{c.text(model["unsent_applications_note"])}</p>')


def _ineligible_panel(model, entry, now, c):
    """The live roles the view model marks Currently ineligible, folded, with their count on the fold.

    Listed from the model's rows and not from the sender's exception_needed figure, so the number is
    the number of rows in the table. A name the export does not give is a dash.
    """
    rows = [f'<tr>{_td(c.name(r.get("company")))}{_td(c.name(r.get("role")))}</tr>'
            for r in model["buckets"]["live"] if r["constraints"] == ["exception_needed"]]
    table = _rows_table(["Company", "Role"], rows, "", "No role in this export is marked Currently ineligible.")
    body = f"<details>\n<summary>Currently ineligible ({len(rows)})</summary>\n{table}\n</details>"
    return P._panel("Jobs: currently ineligible", _src(entry, now), body)


def _about_panel():
    """The Desk's definitions of its headings, folded. Fixed text: nothing from a feed is in it."""
    lists = []
    for heading, pairs in ABOUT:
        terms = "\n".join(f"<dt>{P.e(term)}:</dt><dd>{P.e(meaning)}</dd>" for term, meaning in pairs)
        lists.append(f"<h4>{P.e(heading)}</h4>\n<dl>\n{terms}\n</dl>")
    body = "<details>\n<summary>About this data</summary>\n" + "\n".join(lists) + "\n</details>"
    return P._panel("Jobs: about this data", "Source: the Desk's own definitions.", body)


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
    if c.hidden:  # read after the rows above: they are what count
        rows.append(("Withheld for a character not shown", _keyed("deadline.hidden", c.hidden)))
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
            index = next((x for x in entries if x.schema == INDEX_SCHEMA), None)
            rows = index.rows if index is not None and index.state == "ok" else None
            second = "counts" in model
            by_app, by_role = index_ids(rows)  # by kind: an application id is never looked up as a role id
            # Version 2 shows no id that no index was asked about; version 1 shows the export's own.
            ids = set(by_app) if second or rows is not None else None
            roles = set(by_role) if second else None
            unlisted = "not checked" if rows is None else "not in the index"
            parts = [f(model, entry, now, c) for f in (_counts_panel, _rail_panel, _chart_panel)]
            if second:
                parts.insert(1, _sender_counts_panel(model, entry, now, c))
            parts.append(_funnel_panel(model, entry, now, c, ids, unlisted))
            parts.extend(f(model, entry, now, c) for f in (_offer_panel, _work_panel, _pinned_panel))
            parts.append(_unsent_panel(model, entry, now, c, roles, unlisted))
            parts.append(_ineligible_panel(model, entry, now, c))  # before _withheld, which prints c's counts
            parts.append(_about_panel())
            parts.append(_withheld(c))
    if deadlines:
        parts.append(_deadline_panel(deadlines, entry, doc, now))
    return parts


def _withheld(c):
    hidden = (f' Values withheld for a character the Desk does not show: <span data-key="page.hidden">{c.hidden}</span>.'
              if c.hidden else "")
    return P._panel("Jobs: withheld text", "Source: the cells above.",
                    f'<p class="quiet">Free-text cells withheld as amount-shaped: <span data-key="page.redacted">{c.guard.count}</span>. '
                    f"A withheld cell shows a dash; neither the value nor its field is named.{hidden}</p>")
