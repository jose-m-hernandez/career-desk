"""Render the first page: one static index.html from the export, nothing else.

Read-only on the export. Writes one file, <out>/index.html. No script, no
remote file. The one href is a posting link from the applications index that
passes the url rule (contract.url_ok); any other link is drawn as text. Every
cell is escaped. A stage is shown by its word (words.py) and kind as given.
Times are shown in the
rendering machine's local zone.
Names (company, role, employer, title) and evidence are each isolated in <bdi>,
so a right-to-left value cannot reorder the text around it.
"""

import argparse
import datetime
import html
import os
import secrets
import sys
from pathlib import Path

from .contract import _OPAQUE_ID, Refusal, url_ok
from .loader import (ENV_VAR, EXPORT_SCHEMA, INDEX_SCHEMA, TRAIL_SCHEMA, VOCAB_SCHEMA, export_dir, read_export,
                     second_feeds, trails_by_row)
from .steps import STEPS_SCHEMA
from .words import stage_word

STALE_DAYS = 14
FUTURE_DAYS = 1
FUTURE = "date is in the future"
DEADLINE_SCHEMA = "deadline"
# Index stage words that fold under Closed.
CLOSED_STAGES = frozenset((
    "closed_posting_gone", "closed_no_response", "closed_by_owner", "completed_no_further_action",
    "dropped_from_marketplace", "declined_by_owner", "rejected", "withdrawn", "ghosted",
))
_STAMP = "%Y-%m-%dT%H:%M:%SZ"
_NOT_SHOWN = "not shown"  # what a cell says when a manifest word is not in its closed shape
_NOT_IN_INDEX = "not in the index"  # in place of an application id the index does not have

_CSS = """
:root { color-scheme: light dark; --background: oklch(0.992 0 0); --foreground: #222222; --subtle: #6d6d6d; --rule: oklch(0.922 0 0); --muted: oklch(0.97 0 0); --stale: oklch(0.46 0.17 300); --late: #b42318; --ok: #1a7f37; --card: oklch(1 0 0); --diagram-edge: oklch(0.556 0 0); }
body { font: 14px/21px system-ui, sans-serif; color: var(--foreground); background: var(--background); margin: 0; padding: 32px 16px; }
main { max-width: 1152px; margin: 0 auto; }
h1 { font-size: 20px; line-height: 28px; font-weight: 500; margin: 0 0 4px; }
h3 { font-size: 15px; line-height: 22px; font-weight: 500; margin: 0 0 2px; }
.quiet { font-size: 13px; line-height: 20px; color: var(--subtle); margin: 0; }
.src { font-size: 13px; line-height: 20px; color: var(--subtle); margin: 0 0 10px; }
.stale { color: var(--stale); font-weight: 500; }
.warn, .warnmark { color: var(--late); font-weight: 500; margin: 8px 0 0; }
.warnmark { font-size: 13px; line-height: 20px; margin: 0 0 4px; }
summary { cursor: pointer; font-size: 13px; line-height: 20px; margin: 8px 0; }
.sources { margin-top: 16px; min-width: 0; }
.fail { color: var(--late); font-weight: 500; }
.ok { color: var(--ok); }
.stack { display: grid; gap: 16px; margin-top: 16px; }
.panel { border: 1px solid var(--rule); border-radius: 8px; padding: 16px; min-width: 0; }
.scroll { overflow-x: auto; background:
  linear-gradient(to right, var(--background) 30%, transparent) left center / 24px 100% no-repeat local,
  linear-gradient(to left, var(--background) 30%, transparent) right center / 24px 100% no-repeat local,
  linear-gradient(to right, oklch(0.8 0 0 / 55%), transparent) left center / 10px 100% no-repeat scroll,
  linear-gradient(to left, oklch(0.8 0 0 / 55%), transparent) right center / 10px 100% no-repeat scroll; }
@media (prefers-color-scheme: dark) {
  :root { --background: oklch(0.145 0 0); --foreground: oklch(0.985 0 0); --subtle: #909090; --rule: oklch(1 0 0 / 15%); --muted: oklch(0.269 0 0); --stale: oklch(0.72 0.17 300); --late: #e86747; --ok: #3fb950; --card: oklch(0.205 0 0); --diagram-edge: oklch(0.556 0 0); }
  .scroll { background:
    linear-gradient(to right, var(--background) 30%, transparent) left center / 24px 100% no-repeat local,
    linear-gradient(to left, var(--background) 30%, transparent) right center / 24px 100% no-repeat local,
    linear-gradient(to right, var(--muted), transparent) left center / 10px 100% no-repeat scroll,
    linear-gradient(to left, var(--muted), transparent) right center / 10px 100% no-repeat scroll; }
}
.hint { display: none; font-size: 12px; line-height: 18px; color: var(--subtle); margin: 8px 0 0; }
table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
th, td { text-align: left; padding: 6px 12px 6px 0; border-bottom: 1px solid var(--rule); font-weight: 400; white-space: nowrap; }
th { color: var(--subtle); font-size: 13px; }
tr:last-child td { border-bottom: 0; }
tr.sel td { background: var(--muted); font-weight: 500; }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 13px; }
.dim { color: var(--subtle); }
/* Applications has the most columns: its words and links wrap, and on a narrow screen (390 px) the table scrolls inside its panel. */
table.apps th, table.apps td { white-space: normal; vertical-align: top; }
table.apps td.nw, table.apps td.mono { white-space: nowrap; }
table.apps td.brk { overflow-wrap: anywhere; }
@media (min-width: 1024px) { table.apps td.linkish { width: 24%; } }
.tag { display: inline-block; border: 1px solid var(--rule); border-radius: 4px; padding: 0 6px; font-size: 12px; color: var(--subtle); }
.tag.corr, .tag.pick { color: var(--foreground); border-color: var(--foreground); }
.linkish { text-decoration: underline; text-underline-offset: 2px; }
.empty { border: 1px solid var(--rule); border-radius: 8px; padding: 16px; margin-top: 16px; }
.app { border-top: 1px solid var(--rule); padding-top: 12px; margin-top: 12px; min-width: 0; overflow-wrap: anywhere; }
h4 { font-size: 14px; line-height: 21px; font-weight: 500; margin: 0 0 4px; }
.steps { list-style: none; margin: 0 0 8px; padding: 0; }
.steps li { margin: 0 0 6px; }
.mark { display: inline-block; min-width: 34px; border: 1px solid; border-radius: 4px; padding: 0 6px; font-size: 12px; text-align: center; }
.mark.done { color: var(--ok); }
.mark.left { color: var(--subtle); border-style: dashed; }
/* Stage funnel (funnel_page.py): narrow rows by default, the grid from 1024px up. */
.fx-wide, .fx-wideonly { display: none; }
/* The note's words: narrow rows say bar width; the grid from 1024px up says band height (funnel_page.py). */
.fx-bandword { display: none; }
.fx-wide { margin-top: 8px; }
.fx-cell { display: flex; min-width: 0; padding: 0 8px 4px 0; }
.fx-card { flex: 1; min-width: 0; background: var(--card); border: 1px solid var(--rule); border-radius: 8px; padding: 10px; }
.fx-label { min-width: 0; font-size: 12px; line-height: 20px; font-weight: 500; overflow-wrap: anywhere; }
.fx-n { font-size: 20px; line-height: 28px; font-weight: 500; font-variant-numeric: tabular-nums; }
.fx-note { font-size: 11px; line-height: 16px; color: var(--subtle); overflow-wrap: anywhere; }
.fx-side { font-size: 11px; line-height: 16px; color: var(--subtle); text-align: right; padding: 6px 8px 0 0; }
.fx-head { align-self: end; text-align: left; }
.fx-ruler { position: relative; height: 300px; font-size: 11px; line-height: 16px; color: var(--subtle); }
.fx-tick { position: absolute; right: 8px; transform: translateY(-50%); }
.fx-col { position: relative; min-width: 0; border-left: 1px solid var(--rule); }
.fx-last { border-right: 1px solid var(--rule); }
.fx-plot { height: 300px; }
.fx-plot svg { position: absolute; inset: 0; width: 100%; height: 100%; }
.fx-lines { fill: none; stroke: var(--rule); stroke-width: 1px; }
/* Grid lines below the centre: the same ink at half opacity, so the upper ones read as the ruler's. */
.fx-lines-low { stroke-opacity: 0.5; }
.fx-band { fill: color-mix(in oklab, var(--foreground) 10%, var(--card)); }
.fx-edge { fill: none; stroke: var(--diagram-edge); stroke-width: 1.5px; }
.fx-mark, .fx-dot { position: absolute; display: block; background: var(--foreground); }
/* One ink, four shapes, numbered by the channel group's position. Each is centred on its point. */
.fx-s0 { width: 9px; height: 9px; margin: -4.5px 0 0 -4.5px; border-radius: 50%; }
.fx-s1 { width: 9px; height: 9px; margin: -4.5px 0 0 -4.5px; }
.fx-s2 { width: 11px; height: 10px; margin: -5px 0 0 -5.5px; clip-path: polygon(50% 0, 100% 100%, 0 100%); }
.fx-s3 { width: 8px; height: 8px; margin: -4px 0 0 -4px; transform: rotate(45deg); }
.fx-exits { min-height: 48px; padding: 4px 8px 8px 6px; }
.fx-chip { display: flex; flex-wrap: wrap; justify-content: space-between; column-gap: 4px; margin-bottom: 3px; border: 1px solid var(--diagram-edge); border-radius: 4px; padding: 0 5px; font-size: 11px; line-height: 18px; color: var(--subtle); }
.fx-chip-n { font-weight: 500; color: var(--foreground); }
.fx-total { min-width: 0; border-top: 1px solid var(--foreground); padding: 6px 8px 0 6px; }
.fx-row { border-top: 1px solid var(--rule); padding: 10px 0; }
.fx-line { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }
.fx-bar { box-sizing: border-box; height: 14px; margin: 4px auto; border: 1.5px solid var(--diagram-edge); background: color-mix(in oklab, var(--foreground) 10%, var(--card)); }
.fx-legend { display: flex; flex-wrap: wrap; gap: 4px 20px; margin: 8px 0; font-size: 13px; line-height: 20px; color: var(--subtle); }
.fx-item { display: inline-flex; align-items: center; gap: 8px; }
.fx-swatch { position: relative; display: inline-block; width: 12px; height: 12px; }
.fx-swatch .fx-dot { left: 50%; top: 50%; }
@media (min-width: 1024px) {
  .fx-wide { display: grid; }
  .fx-wideonly { display: block; }
  .fx-narrow { display: none; }
  .fx-barword { display: none; }
  .fx-bandword { display: inline; }
}
@media (max-width: 640px) {
  body { padding: 24px 12px; }
  .panel { padding: 12px; }
  th, td { white-space: normal; padding-right: 10px; vertical-align: top; }
  td.nw, th.nw, td.mono { white-space: nowrap; }
  td.brk { white-space: normal; overflow-wrap: anywhere; min-width: 120px; }
  /* the longest label in the deadline table: unwrapped, it pushes the values past the right edge */
  td:has(+ td[data-key="deadline.hidden"]) { white-space: normal; }
  .hint { display: block; }
}
"""
# Version 2's two other step states. Apart from _CSS so that a version 1 page is unchanged.
_CSS_V2 = """.mark.not_needed { color: var(--subtle); border-style: dotted; }
.mark.unknown { color: var(--stale); border-style: dashed; }
"""


def e(value):
    """Escape one cell. Every value that reaches the page goes through here."""
    return html.escape("" if value is None else str(value), quote=True)


def isolate(value):
    """Escape a name or evidence value, then isolate its writing direction."""
    return f"<bdi>{e(value)}</bdi>"


def _app_id(entry):
    """The manifest's application_id, shown only when it is id-shaped and in the index.

    Version 1 also shows it when no index was read; version 2 does not (Entry.unchecked).
    """
    value = entry.application_id
    if entry.unchecked or not (value and _OPAQUE_ID.fullmatch(value)):
        return _NOT_SHOWN
    return _NOT_IN_INDEX if entry.orphan else value


def _schema_id(entry):
    """The manifest's schema id, shown only when that schema loaded."""
    return entry.schema if entry.schema_doc is not None else _NOT_SHOWN


def _file(entry):
    """The manifest's file name, shown only when it is the one name its feed may have."""
    if entry.orphan:  # its file name holds the unmatched id
        return _NOT_SHOWN
    if entry.schema == TRAIL_SCHEMA:
        app = _app_id(entry)
        ok = app not in (_NOT_SHOWN, _NOT_IN_INDEX) and entry.file == f"trail-{app}.csv"
    else:
        ok = entry.schema_doc is not None and entry.file == f"{entry.schema}.{entry.schema_doc.get('format')}"
    return entry.file if ok else _NOT_SHOWN


def _parse_stamp(stamp):
    try:
        return datetime.datetime.strptime(stamp, _STAMP)
    except (TypeError, ValueError):
        return None


def _in_zone(when):
    """A naive UTC time in the rendering machine's local zone."""
    return when.replace(tzinfo=datetime.timezone.utc).astimezone()


def _local_text(when):
    local = _in_zone(when)
    return f"{local:%Y-%m-%d %H:%M} {local.tzname()}"


def _shown(stamp):
    """2099-01-15T09:00:00Z -> 2099-01-15 01:00 PST (on a machine in that zone).

    A time the local zone pushes past the first or last year is shown as given.
    """
    when = _parse_stamp(stamp)
    if when is None:
        return ""
    try:
        return _local_text(when)
    except OverflowError:
        return stamp


def _future(stamp, now):
    """Whether the stamp is more than FUTURE_DAYS after the render time."""
    when = _parse_stamp(stamp)
    return when is not None and when - now > datetime.timedelta(days=FUTURE_DAYS)


def _stale_days(stamp, now):
    """Whole days past the stamp when it is more than STALE_DAYS old, else None."""
    when = _parse_stamp(stamp)
    if when is None:
        return None
    age = now - when
    if age > datetime.timedelta(days=STALE_DAYS):
        return age.days
    return None


def _apply_freshness(entries):
    for entry in entries:
        if entry.state == "ok" and _parse_stamp(entry.freshness) is None:
            entry.fail("refused", Refusal(f"{entry.label}: freshness", "freshness"))


def _refuse_unchecked_words(entries):
    """An export whose words were checked against a vocab feed since refused is refused too."""
    if any(x.schema == VOCAB_SCHEMA and x.state == "ok" for x in entries):
        return
    for entry in entries:
        if entry.schema == EXPORT_SCHEMA and entry.state == "ok":
            entry.fail("refused", Refusal(f"{entry.label}: freshness", "freshness"))


def _td_html(inner, cls=""):
    return f'<td class="{cls}">{inner}</td>' if cls else f"<td>{inner}</td>"


def _td(value, cls=""):
    return f'<td class="{cls}">{e(value)}</td>' if cls else f"<td>{e(value)}</td>"


def _link_cell(link):
    """The posting link cell: an anchor only when the url rule passes, else the value as plain text."""
    if not url_ok(link):
        return _td(link, "linkish brk")
    value = e(link)
    return f'<td class="linkish brk"><a href="{value}" rel="noopener noreferrer">{value}</a></td>'


def _table(head, body_rows, hint, cls=""):
    attr = f' class="{cls}"' if cls else ""
    heads = "".join(f"<th>{e(h)}</th>" for h in head)
    return (
        f'<div class="scroll"><table{attr}><thead><tr>{heads}</tr></thead><tbody>\n'
        + "\n".join(body_rows)
        + "\n</tbody></table></div>"
        + (f'\n<p class="hint">{e(hint)}</p>' if hint else "")
    )


def _panel(title, src_html, body_html):
    return f'<section class="panel">\n<h3>{title}</h3>\n<p class="src">{src_html}</p>\n{body_html}\n</section>'


def _stale_mark(entry, now):
    if _future(entry.freshness, now):
        return f' <span class="stale">· {FUTURE}</span>'
    days = _stale_days(entry.freshness, now)
    return f' <span class="stale">· stale, {days} d</span>' if days is not None else ""


def _refused_body(rule):
    return (
        f'<p><span class="fail">Refused.</span> The file failed the check, rule <span class="mono">{e(rule)}</span>. '
        "No row is shown. The reason names the rule only, never a cell.</p>"
    )


def _feeds_panel(entries, now):
    rows = []
    for entry in entries:
        days = _stale_days(entry.freshness, now) if entry.state == "ok" else None
        if entry.state == "missing":
            state = '<td class="fail">missing</td>'
            as_of = '<td class="nw dim">no data</td>'
        elif entry.state == "refused":
            state = '<td class="fail">refused</td>'
            as_of = f'<td class="nw">{e(_shown(entry.freshness))}</td>'
        elif _future(entry.freshness, now):
            state = f'<td class="stale">{FUTURE}</td>'
            as_of = f'<td class="nw">{e(_shown(entry.freshness))}</td>'
        elif days is not None:
            state = f'<td class="stale nw">stale, {days} d</td>'
            as_of = f'<td class="nw">{e(_shown(entry.freshness))}</td>'
        else:
            state = '<td class="ok">fresh</td>'
            as_of = f'<td class="nw">{e(_shown(entry.freshness))}</td>'
        app = f'<td class="mono">{e(_app_id(entry))}</td>' if entry.schema == TRAIL_SCHEMA and entry.application_id else '<td class="dim">none</td>'
        rows.append(
            f"<tr>{_td(entry.label)}{state}{app}"
            f"{_td(_file(entry), 'mono brk')}{_td(_schema_id(entry), 'mono')}{as_of}</tr>"
        )
    table = _table(["Feed", "State", "Application", "File", "Schema", "As of"], rows,
                   "Scroll sideways for the file, schema and as-of columns.")
    return _panel("Feeds", "Source: the manifest, one row per feed; a trail row names its application.", table)


def _no_feed_panel(title, what):
    return _panel(title, f"Source: {e(what)}. No feed found.",
                  '<p class="quiet">No feed found. The manifest has no readable file for this feed.</p>')


def _pick(index_rows, trail_by_app, select):
    if not index_rows:
        return None
    if select is not None:
        for row in index_rows:
            if row["id"] == select:
                return row
        raise Refusal("--select names no application in the index; use an id from the Applications panel", "select")
    for row in index_rows:
        if row["id"] in trail_by_app and trail_by_app[row["id"]].state == "ok":
            return row
    return index_rows[0]


def _apps_panel(index, trail_by_app, selected, now, steps_by_id, export_by_id):
    from .jobs_page import _Cells  # imported here: jobs_page imports this module's helpers
    cells = _Cells()  # a priority is free text from the export: withheld the same way as on the desk's table
    ranked_by_priority = any(export_by_id[row["id"]].get("priority") for row in index.rows if row["id"] in export_by_id)
    ranked, closed = [], []
    for position, row in enumerate(index.rows):
        trail = trail_by_app.get(row["id"])
        app = export_by_id.get(row["id"], {})
        if trail is None:
            cell = '<td class="dim nw">no trail yet</td>'
        elif trail.state == "ok":
            cell = f'<td class="nw">{len(trail.rows)} rows</td>'
        elif trail.state == "missing":
            cell = '<td class="fail nw">missing</td>'
        else:
            cell = '<td class="fail nw">refused</td>'
        is_sel = row is selected
        tag = ' <span class="tag pick">selected</span>' if is_sel else ""
        tr_open = '<tr class="sel">' if is_sel else "<tr>"
        is_closed = row["stage"] in CLOSED_STAGES
        step = None if is_closed else steps_by_id.get(row["id"])
        if step is not None:
            next_cell = _td_html(step[1], "brk")
        elif is_closed:
            next_cell = '<td class="dim">none</td>'
        elif row["id"] in export_by_id:  # the export has the row, and it is empty
            next_cell = '<td class="dim nw">no next step</td>'
        else:
            next_cell = '<td class="dim">next step not known</td>'
        priority = _td_html(cells.text(app.get("priority")), "nw") if ranked_by_priority else ""
        html_row = (
            f'{tr_open}{_td(row["id"], "mono")}<td>{isolate(row["company"])}{tag}</td>'
            f'{_td(stage_word(row["stage"]))}{next_cell}<td>{isolate(row["role"])}</td>{priority}'
            f'{_td_html(cells.text(app.get("sent_at")), "nw")}{_td_html(cells.text(app.get("latest_stage_at")), "nw")}{cell}'
            f'{_link_cell(row["link"])}</tr>'
        )
        if is_closed:
            closed.append(html_row)
        else:
            key = (0, *step[0], position) if step is not None else (1, False, datetime.date.max, position)
            ranked.append((key, html_row))
    head = ["Id", "Company", "Stage", "Next step", "Role", *(["Priority"] if ranked_by_priority else []),
            "Sent", "Last event", "Trail", "Posting link"]
    if ranked:
        body = _table(head, [html_row for _, html_row in sorted(ranked)], "Scroll sideways for the trail and link columns.", "apps")
    else:
        body = '<p class="quiet">Nothing open.</p>'
    if closed:
        body += f"\n<details>\n<summary>Closed ({len(closed)})</summary>\n{_table(head, closed, '', 'apps')}\n</details>"
    src = (f"Source: {e(_file(index))}, {len(index.rows)} rows. As of {e(_shown(index.freshness))}"
           f"{_stale_mark(index, now)}. Open ones first, by next date. One row is selected; its trail is below.")
    return _panel("Applications", src, body)


def _trail_panel(entry, selected, now):
    title = f'Trail: {e(selected["id"])}, {isolate(selected["company"])}'
    if entry is None:
        return _panel(title, f'Source: no trail feed names {e(selected["id"])}.',
                      '<p class="quiet">No trail yet. This is a normal state, not an error: the manifest holds no trail file for this application.</p>')
    if entry.state == "missing":
        return _panel(title, f"Source: {e(_file(entry))}. No feed found.", '<p class="quiet">No feed found.</p>')
    if entry.state == "refused":
        return _panel(title, f"Source: {e(_file(entry))}. Refused.", _refused_body(entry.rule))
    body_rows = []
    for row in entry.rows:
        kind = e(row["kind"])
        kind_cell = f'<td><span class="tag corr">{kind}</span></td>' if row["corrects"] else f"<td>{kind}</td>"
        corrects = f'<td class="mono">{e(row["corrects"])}</td>' if row["corrects"] else '<td class="dim">none</td>'
        sha = row["sha256"]
        check = f'<td class="mono" title="{e(sha)}">{e(sha[:12])}</td>' if sha else '<td class="dim">none</td>'
        body_rows.append(
            f'<tr>{_td(row["id"], "mono")}{kind_cell}{corrects}{_td(_shown(row["when"]), "nw")}'
            f'<td class="brk">{isolate(row["evidence"])}</td>{check}</tr>'
        )
    table = _table(["Id", "Kind", "Corrects", "When", "Evidence", "Checksum"], body_rows,
                   "Scroll sideways for the time, evidence and checksum columns.")
    src = (f"Source: {e(_file(entry))}, {len(entry.rows)} rows, in file order. As of {e(_shown(entry.freshness))}"
           f"{_stale_mark(entry, now)}. Structure only: the trail holds ids, kinds, times and checksums; free text is not part of this feed.")
    note = ('<p class="quiet" style="margin-top:8px">Checksum shows its first 12 characters; the full 64 is the cell\'s tooltip. '
            "A row that corrects another names the earlier id in the same file. Evidence is a label; the Desk never opens what it names.</p>")
    return _panel(title, src, table + "\n" + note)


def _extra_refusals(entries, selected_id, now_text, own=None):
    """(entry, panel) for a refused trail feed that is not the selected application's (an orphan, say).

    own is the selected row's trail, which in version 2 may name its role and not its id.
    """
    panels = []
    for entry in entries:
        if entry.schema != TRAIL_SCHEMA or entry.state != "refused" or entry.application_id == selected_id or entry is own:
            continue
        who = f": {e(_app_id(entry))}" if entry.application_id else ""
        body = _refused_body(entry.rule) + '\n<p class="quiet">The other feeds still show. Fix the export and render again.</p>'
        panels.append((entry, _panel(f"Trail{who}", f"Source: {e(_file(entry))}. Refused at {e(now_text)}.", body)))
    return panels


def _page(inner, more_css=""):
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>Career Desk</title>\n<style>{_CSS}{more_css}</style>\n</head>\n<body>\n<main>\n{inner}\n</main>\n</body>\n</html>\n"
    )


def _empty_page(note):
    return _page(
        '<h1>Career Desk</h1>\n<p class="src">Source: the export. No feed found.</p>\n'
        '<p class="src">Working view. Not a record.</p>\n'
        f'<div class="empty">No feed found. Set <code>{ENV_VAR}</code> to the folder holding the export, then render again. '
        f"The page never shows zeros for a missing feed.{note}</div>"
    )


def build_page(env=None, schema_dir=None, now=None, select=None, incomplete=None):
    """Return (html text, export root). Raises Refusal for the variable, an unlisted item or --select.

    incomplete, when a list, gets the refusal line of each fault that the page is still written
    with but that must not exit 0: a refused or missing manifest, an export feed that lacks a
    required key, or a second export or deadline feed.
    """
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) if now is None else now
    now_text = _local_text(now)
    try:
        root, entries = read_export(env, schema_dir)
    except Refusal as err:
        if err.rule in ("variable", "unlisted"):  # no page at all; one already in --out stays as it is
            raise
        if incomplete is not None:  # the empty page is written; the plain read and dump exit 2 on this line
            incomplete.append(str(err))
        if err.rule == "manifest missing":
            return _empty_page(""), export_dir(env)
        return _empty_page(f' The manifest was refused, rule <span class="mono">{e(err.rule)}</span>.'), export_dir(env)
    if not entries:
        return _empty_page(""), root
    if incomplete is not None:
        incomplete.extend(x.reason for x in entries if x.lacks_key)
        incomplete.extend(str(err) for err in second_feeds(entries))
    _apply_freshness(entries)
    _refuse_unchecked_words(entries)
    from . import desk  # imported here: desk imports this module's helpers

    def trail_mark(panel_html, entry=None):
        """A trail panel is marked by the index and by its own trail feed, never by another's."""
        own = [x for x in entries if x.schema == INDEX_SCHEMA] + ([entry] if entry is not None else [])
        return desk.mark(panel_html, own, (INDEX_SCHEMA, TRAIL_SCHEMA), now)

    model = desk.read_model(entries)  # first: it refuses a feed whose view cannot be built
    second = any(x.version == 2 for x in entries)
    index = next((x for x in entries if x.schema == INDEX_SCHEMA), None)
    read_n = sum(x.state == "ok" for x in entries)  # a missing feed is neither read nor refused
    refused_n = sum(x.state == "refused" for x in entries)
    refused_text = f", {refused_n} refused" if refused_n else ""
    head = (f'<h1>Career Desk</h1>\n<p class="src">Source: the export, {read_n} feeds read{refused_text}. Checked {e(now_text)}.</p>\n'
            '<p class="src">Working view. Not a record.</p>')
    # Applications draws and orders "Next step" from the export, so the export and its vocab mark it too.
    apps_schemas = (INDEX_SCHEMA, EXPORT_SCHEMA, VOCAB_SCHEMA) + desk.refused_deadline(entries)

    def apps_mark(panel_html):
        return desk.mark(panel_html, entries, apps_schemas, now)

    def unindexed_trail(reason):
        """The Trail panel, and each other feed's refusal, when no index can place a trail: it is absent or missing."""
        trail = _panel("Trail", "Source: the manifest's trail files. Not shown.", f'<p class="quiet">{reason}</p>')
        return [trail_mark(trail)] + [trail_mark(html_, x) for x, html_ in _extra_refusals(entries, None, now_text)]

    parts = []
    if index is None and model is not None:
        export = next(x for x in entries if x.schema == EXPORT_SCHEMA)
        parts.append(apps_mark(desk.applications_panel(export, model, now)))
        parts.extend(unindexed_trail("No applications index, no trail shown: a trail can only be placed against the index."))
    elif index is None or index.state == "missing":
        parts.append(apps_mark(_no_feed_panel("Applications", "applications-index.csv")))
        parts.extend(unindexed_trail("No application list, no trail shown: a trail can only be placed against the index."))
    elif index.state == "refused":
        parts.append(apps_mark(_panel("Applications", f"Source: {e(_file(index))}. Refused at {e(now_text)}.", _refused_body(index.rule))))
        parts.append(trail_mark(_panel("Trail", "Source: the manifest's trail files. Not shown.",
                                       '<p class="quiet">No application list, no trail shown: a trail can only be placed against the index.</p>')))
    else:
        trail_by_app = trails_by_row(entries, index.rows)
        selected = _pick(index.rows, trail_by_app, select)
        export_by_id = {}  # each index id -> the first export row it matches, in file order
        for ident, app in (desk.export_rows(index.rows, model) if model is not None else ()):
            export_by_id.setdefault(ident, app)
        parts.append(apps_mark(_apps_panel(index, trail_by_app, selected, now, desk.next_steps(index.rows, model), export_by_id)))
        if selected is None:
            parts.append(trail_mark(_panel("Trail", "Source: the manifest's trail files.", '<p class="quiet">No application rows, so no trail is shown.</p>')))
        else:
            own = trail_by_app.get(selected["id"])
            parts.append(trail_mark(_trail_panel(own, selected, now), own))
        own = trail_by_app.get(selected["id"]) if selected else None
        parts.extend(trail_mark(html_, x) for x, html_ in _extra_refusals(entries, selected["id"] if selected else None, now_text, own))
    from .jobs_page import jobs_panels  # imported here: jobs_page imports this module's helpers
    jobs = jobs_panels(entries, now)

    def jobs_mark(panel_html):
        """Every Jobs panel that draws a feed draws the export and its vocab; two also draw a second one.

        "About this data" is the Desk's own fixed text, so no feed's problem marks it.
        """
        if "<h3>Jobs: about this data</h3>" in panel_html:
            return panel_html
        schemas = (EXPORT_SCHEMA, VOCAB_SCHEMA)
        if "<h3>Jobs: deadline</h3>" in panel_html:
            schemas += (DEADLINE_SCHEMA,)
        if "<h3>Jobs: funnel and live applications</h3>" in panel_html:  # an id the index lacks is said from it
            schemas += (INDEX_SCHEMA,)
        elif second and "<h3>Jobs: unsent applications</h3>" in panel_html:  # version 2: there too
            schemas += (INDEX_SCHEMA,)
        return desk.mark(panel_html, entries, schemas, now)

    interviews = [x for x in jobs if "<h3>Jobs: pinned interviews</h3>" in x]  # near the top, after Due
    parts.extend(jobs_mark(x) for x in jobs if x not in interviews)
    from .steps_page import steps_panel  # imported here: steps_page imports this module's helpers
    # A card's company and role are the index's, so the index marks a panel that draws cards.
    feeds = [x for x in entries if x.schema == STEPS_SCHEMA]
    cards = len(feeds) == 1 and feeds[0].state == "ok" and bool(feeds[0].rows[0]["applications"])
    schemas = (STEPS_SCHEMA, INDEX_SCHEMA) if cards else (STEPS_SCHEMA,)
    parts.append(desk.mark(steps_panel(entries, now), entries, schemas, now))
    top = "\n".join(x for x in (desk.warning(entries, now), desk.faults(model)) if x)
    parts[:0] = [desk.glance(entries, model, now), desk.due(entries, model, now), *(jobs_mark(x) for x in interviews)]
    parts.append(desk.sources(entries, model, now, _feeds_panel(entries, now)))
    body = head + ("\n" + top if top else "") + '\n<div class="stack">\n' + "\n".join(parts) + "\n</div>"
    return _page(body, _CSS_V2 if second else ""), root


def render(out, env=None, schema_dir=None, now=None, select=None, incomplete=None):
    """Write <out>/index.html and nothing else. Returns the file's path."""
    text, root = build_page(env, schema_dir, now, select, incomplete)
    out = Path(out).resolve()
    if out == root or root in out.parents:
        raise Refusal("--out is inside the export folder; the Desk never writes there. Name another folder.", "out")
    try:
        out.mkdir(exist_ok=True)
    except FileNotFoundError:
        raise Refusal("--out has a missing parent folder; create it first or name another folder.", "out")
    target = out / "index.html"
    if target.is_symlink():  # a write would land wherever the link points, the export included
        raise Refusal("index.html in --out is a symbolic link; the Desk does not write through it. Remove it or name another folder.", "out")
    _replace_file(target, text)
    return target


def _replace_file(target, text):
    """Put text at target as a new file; a file already there is never written into.

    It may be a hard link to a file elsewhere, the export included.
    """
    tmp = target.with_name(f".{target.name}.{secrets.token_hex(8)}.tmp")
    try:
        with tmp.open("x", encoding="utf-8") as fh:  # "x": only ever a new file; the usual file mode
            fh.write(text)
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)  # already gone after a successful replace


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m career_desk render", allow_abbrev=False,
                                     description=f"Write one static index.html from the export named by {ENV_VAR}, "
                                                 "contract version 1 or 2 (the manifest says which). A version 2 page "
                                                 "also states rows that match no application and counts that do not "
                                                 "add up; neither changes the exit. A refused feed is shown on the "
                                                 "page and does not by itself change the exit. "
                                                 "Exits 2, with a page that says what it can, when the manifest is "
                                                 "refused or missing or the export is incomplete (a required export "
                                                 "key missing, or two export or deadline feeds). Exits 2 with no page "
                                                 "when the variable, the export folder's contents, --out or --select "
                                                 "is refused.")
    parser.add_argument("--out", required=True, help="folder to write index.html into (created if missing, one level)")
    parser.add_argument("--select", default=None, help="application id to show the trail for (default: the first with a trail)")
    args = parser.parse_args(argv)
    incomplete = []
    try:
        target = render(args.out, select=args.select, incomplete=incomplete)
    except Refusal as err:
        print(f"refused: {err}", file=sys.stderr)
        return 2
    print(f"wrote {target}")
    if incomplete:  # the page is written; the exit says the export is refused or incomplete
        print(f"refused: {incomplete[0]}", file=sys.stderr)
        return 2
    return 0
