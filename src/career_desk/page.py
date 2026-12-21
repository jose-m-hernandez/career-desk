"""Render the first page: one static index.html from the export, nothing else.

Read-only on the export. Writes one file, <out>/index.html. No script, no
remote file, no href: a link is drawn as text. Every cell is escaped. Stage
and kind are printed as given: never counted, grouped, coloured or sorted.
"""

import argparse
import datetime
import html
import os
import secrets
import sys
from pathlib import Path

from .contract import Refusal
from .loader import ENV_VAR, EXPORT_SCHEMA, INDEX_SCHEMA, TRAIL_SCHEMA, VOCAB_SCHEMA, export_dir, read_export

STALE_DAYS = 14
_STAMP = "%Y-%m-%dT%H:%M:%SZ"

_CSS = """
:root { color-scheme: light; --background: oklch(0.992 0 0); --foreground: #222222; --subtle: #6d6d6d; --rule: oklch(0.922 0 0); --muted: oklch(0.97 0 0); --stale: oklch(0.46 0.17 300); --late: #b42318; --ok: #1a7f37; }
body { font: 14px/21px system-ui, sans-serif; color: var(--foreground); background: var(--background); margin: 0; padding: 32px 16px; }
main { max-width: 1152px; margin: 0 auto; }
h1 { font-size: 20px; line-height: 28px; font-weight: 500; margin: 0 0 4px; }
h3 { font-size: 15px; line-height: 22px; font-weight: 500; margin: 0 0 2px; }
.quiet { font-size: 13px; line-height: 20px; color: var(--subtle); margin: 0; }
.src { font-size: 13px; line-height: 20px; color: var(--subtle); margin: 0 0 10px; }
.stale { color: var(--stale); font-weight: 500; }
.fail { color: var(--late); font-weight: 500; }
.ok { color: var(--ok); }
.stack { display: grid; gap: 16px; margin-top: 16px; }
.panel { border: 1px solid var(--rule); border-radius: 8px; padding: 16px; min-width: 0; }
.scroll { overflow-x: auto; background:
  linear-gradient(to right, var(--background) 30%, transparent) left center / 24px 100% no-repeat local,
  linear-gradient(to left, var(--background) 30%, transparent) right center / 24px 100% no-repeat local,
  linear-gradient(to right, oklch(0.8 0 0 / 55%), transparent) left center / 10px 100% no-repeat scroll,
  linear-gradient(to left, oklch(0.8 0 0 / 55%), transparent) right center / 10px 100% no-repeat scroll; }
.hint { display: none; font-size: 12px; line-height: 18px; color: var(--subtle); margin: 8px 0 0; }
table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
th, td { text-align: left; padding: 6px 12px 6px 0; border-bottom: 1px solid var(--rule); font-weight: 400; white-space: nowrap; }
th { color: var(--subtle); font-size: 13px; }
tr:last-child td { border-bottom: 0; }
tr.sel td { background: var(--muted); font-weight: 500; }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 13px; }
.dim { color: var(--subtle); }
.tag { display: inline-block; border: 1px solid var(--rule); border-radius: 4px; padding: 0 6px; font-size: 12px; color: var(--subtle); }
.tag.corr, .tag.pick { color: var(--foreground); border-color: var(--foreground); }
.linkish { text-decoration: underline; text-underline-offset: 2px; }
.empty { border: 1px solid var(--rule); border-radius: 8px; padding: 16px; margin-top: 16px; }
@media (max-width: 640px) {
  body { padding: 24px 12px; }
  .panel { padding: 12px; }
  th, td { white-space: normal; padding-right: 10px; vertical-align: top; }
  td.nw, th.nw, td.mono { white-space: nowrap; }
  td.brk { white-space: normal; overflow-wrap: anywhere; min-width: 120px; }
  .hint { display: block; }
}
"""


def e(value):
    """Escape one cell. Every value that reaches the page goes through here."""
    return html.escape("" if value is None else str(value), quote=True)


def _parse_stamp(stamp):
    try:
        return datetime.datetime.strptime(stamp, _STAMP)
    except (TypeError, ValueError):
        return None


def _shown(stamp):
    """2099-01-15T09:00:00Z -> 2099-01-15 09:00 (UTC, as given)."""
    when = _parse_stamp(stamp)
    return when.strftime("%Y-%m-%d %H:%M") if when else ""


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
            entry.fail("refused", Refusal(f"feed {entry.name!r}: freshness stamp is not UTC ISO-8601", "freshness"))


def _refuse_unchecked_words(entries):
    """An export whose words were checked against a vocab feed since refused is refused too."""
    if any(x.schema == VOCAB_SCHEMA and x.state == "ok" for x in entries):
        return
    for entry in entries:
        if entry.schema == EXPORT_SCHEMA and entry.state == "ok" and entry.schema_doc.get("vocab_refs"):
            entry.fail("refused", Refusal(f"feed {entry.name!r}: its vocab feed has no readable freshness stamp", "freshness"))


def _td(value, cls=""):
    return f'<td class="{cls}">{e(value)}</td>' if cls else f"<td>{e(value)}</td>"


def _table(head, body_rows, hint):
    heads = "".join(f"<th>{e(h)}</th>" for h in head)
    return (
        f'<div class="scroll"><table><thead><tr>{heads}</tr></thead><tbody>\n'
        + "\n".join(body_rows)
        + f'\n</tbody></table></div>\n<p class="hint">{e(hint)}</p>'
    )


def _panel(title, src_html, body_html):
    return f'<section class="panel">\n<h3>{title}</h3>\n<p class="src">{src_html}</p>\n{body_html}\n</section>'


def _stale_mark(entry, now):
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
        elif days is not None:
            state = f'<td class="stale nw">stale, {days} d</td>'
            as_of = f'<td class="nw">{e(_shown(entry.freshness))}</td>'
        else:
            state = '<td class="ok">fresh</td>'
            as_of = f'<td class="nw">{e(_shown(entry.freshness))}</td>'
        app = f'<td class="mono">{e(entry.application_id)}</td>' if entry.schema == TRAIL_SCHEMA and entry.application_id else '<td class="dim">none</td>'
        rows.append(
            f"<tr>{_td(entry.name)}{state}{app}"
            f"{_td(entry.file, 'mono brk')}{_td(entry.schema, 'mono')}{as_of}</tr>"
        )
    table = _table(["Feed", "State", "Application", "File", "Schema", "As of (UTC)"], rows,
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


def _apps_panel(index, trail_by_app, selected, now):
    rows = []
    for row in index.rows:
        trail = trail_by_app.get(row["id"])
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
        rows.append(
            f'{tr_open}{_td(row["id"], "mono")}<td>{e(row["company"])}{tag}</td>'
            f'{_td(row["stage"])}{_td(row["role"])}{_td(row["last_change"], "nw")}{cell}'
            f'{_td(row["link"], "linkish brk")}</tr>'
        )
    table = _table(["Id", "Company", "Stage", "Role", "Last change", "Trail", "Link"], rows,
                   "Scroll sideways for the trail and link columns.")
    src = (f"Source: {e(index.file)}, {len(index.rows)} rows. As of {e(_shown(index.freshness))} UTC"
           f"{_stale_mark(index, now)}. Stage is printed as the file gives it. One row is selected; its trail is below.")
    return _panel("Applications", src, table)


def _trail_panel(entry, selected, now):
    title = f'Trail: {e(selected["id"])}, {e(selected["company"])}'
    if entry is None:
        return _panel(title, f'Source: no trail feed names {e(selected["id"])}.',
                      '<p class="quiet">No trail yet. This is a normal state, not an error: the manifest holds no trail file for this application.</p>')
    if entry.state == "missing":
        return _panel(title, f"Source: {e(entry.file)}. No feed found.", '<p class="quiet">No feed found.</p>')
    if entry.state == "refused":
        return _panel(title, f"Source: {e(entry.file)}. Refused.", _refused_body(entry.rule))
    body_rows = []
    for row in entry.rows:
        kind = e(row["kind"])
        kind_cell = f'<td><span class="tag corr">{kind}</span></td>' if row["corrects"] else f"<td>{kind}</td>"
        corrects = f'<td class="mono">{e(row["corrects"])}</td>' if row["corrects"] else '<td class="dim">none</td>'
        sha = row["sha256"]
        check = f'<td class="mono" title="{e(sha)}">{e(sha[:12])}</td>' if sha else '<td class="dim">none</td>'
        body_rows.append(
            f'<tr>{_td(row["id"], "mono")}{kind_cell}{corrects}{_td(_shown(row["when"]), "nw")}'
            f'{_td(row["evidence"], "brk")}{check}</tr>'
        )
    table = _table(["Id", "Kind", "Corrects", "When (UTC)", "Evidence", "Checksum"], body_rows,
                   "Scroll sideways for the time, evidence and checksum columns.")
    src = (f"Source: {e(entry.file)}, {len(entry.rows)} rows, in file order. As of {e(_shown(entry.freshness))} UTC"
           f"{_stale_mark(entry, now)}. Structure only: the trail holds ids, kinds, times and checksums; free text is not part of this feed.")
    note = ('<p class="quiet" style="margin-top:8px">Checksum shows its first 12 characters; the full 64 is the cell\'s tooltip. '
            "A row that corrects another names the earlier id in the same file. Evidence is a label; the Desk never opens what it names.</p>")
    return _panel(title, src, table + "\n" + note)


def _extra_refusals(entries, selected_id, now_text):
    """A refused trail feed that is not the selected application's (an orphan, say)."""
    panels = []
    for entry in entries:
        if entry.schema != TRAIL_SCHEMA or entry.state != "refused" or entry.application_id == selected_id:
            continue
        who = f": {e(entry.application_id)}" if isinstance(entry.application_id, str) and entry.application_id else ""
        body = _refused_body(entry.rule) + '\n<p class="quiet">The other feeds still show. Fix the export and render again.</p>'
        panels.append(_panel(f"Trail{who}", f"Source: {e(entry.file)}. Refused at {e(now_text)} UTC.", body))
    return panels


def _page(inner):
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>Career Desk</title>\n<style>{_CSS}</style>\n</head>\n<body>\n<main>\n{inner}\n</main>\n</body>\n</html>\n"
    )


def _empty_page(note):
    return _page(
        '<h1>Career Desk</h1>\n<p class="src">Source: the export. No feed found.</p>\n'
        f'<div class="empty">No feed found. Set <code>{ENV_VAR}</code> to the folder holding the export, then render again. '
        f"The page never shows zeros for a missing feed.{note}</div>"
    )


def build_page(env=None, schema_dir=None, now=None, select=None):
    """Return (html text, export root). Raises Refusal for the variable or --select."""
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) if now is None else now
    now_text = now.strftime("%Y-%m-%d %H:%M")
    try:
        root, entries = read_export(env, schema_dir)
    except Refusal as err:
        if err.rule == "variable":
            raise
        if err.rule == "manifest missing":
            return _empty_page(""), export_dir(env)
        return _empty_page(f' The manifest was refused, rule <span class="mono">{e(err.rule)}</span>.'), export_dir(env)
    if not entries:
        return _empty_page(""), root
    _apply_freshness(entries)
    _refuse_unchecked_words(entries)
    index = next((x for x in entries if x.schema == INDEX_SCHEMA), None)
    read_n = sum(x.state == "ok" for x in entries)  # a missing feed is neither read nor refused
    refused_n = sum(x.state == "refused" for x in entries)
    refused_text = f", {refused_n} refused" if refused_n else ""
    head = (f'<h1>Career Desk</h1>\n<p class="src">Source: the export, {read_n} feeds read{refused_text}. Checked {e(now_text)} UTC.</p>')
    parts = [_feeds_panel(entries, now)]
    if index is None or index.state == "missing":
        parts.append(_no_feed_panel("Applications", "applications-index.csv"))
        parts.append(_panel("Trail", "Source: the manifest's trail files. Not shown.",
                            '<p class="quiet">No application list, no trail shown: a trail can only be placed against the index.</p>'))
        parts.extend(_extra_refusals(entries, None, now_text))
    elif index.state == "refused":
        parts.append(_panel("Applications", f"Source: {e(index.file)}. Refused at {e(now_text)} UTC.", _refused_body(index.rule)))
        parts.append(_panel("Trail", "Source: the manifest's trail files. Not shown.",
                            '<p class="quiet">No application list, no trail shown: a trail can only be placed against the index.</p>'))
    else:
        ids = {row["id"] for row in index.rows}
        trail_by_app = {x.application_id: x for x in entries
                        if x.schema == TRAIL_SCHEMA and x.application_id in ids}
        selected = _pick(index.rows, trail_by_app, select)
        parts.append(_apps_panel(index, trail_by_app, selected, now))
        if selected is None:
            parts.append(_panel("Trail", "Source: the manifest's trail files.", '<p class="quiet">No application rows, so no trail is shown.</p>'))
        else:
            parts.append(_trail_panel(trail_by_app.get(selected["id"]), selected, now))
        parts.extend(_extra_refusals(entries, selected["id"] if selected else None, now_text))
    from .jobs_page import jobs_panels  # imported here: jobs_page imports this module's helpers
    parts.extend(jobs_panels(entries, now))
    return _page(head + '\n<div class="stack">\n' + "\n".join(parts) + "\n</div>"), root


def render(out, env=None, schema_dir=None, now=None, select=None):
    """Write <out>/index.html and nothing else. Returns the file's path."""
    text, root = build_page(env, schema_dir, now, select)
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
                                     description=f"Write one static index.html from the export named by {ENV_VAR}.")
    parser.add_argument("--out", required=True, help="folder to write index.html into (created if missing, one level)")
    parser.add_argument("--select", default=None, help="application id to show the trail for (default: the first with a trail)")
    args = parser.parse_args(argv)
    try:
        target = render(args.out, select=args.select)
    except Refusal as err:
        print(f"refused: {err}", file=sys.stderr)
        return 2
    print(f"wrote {target}")
    return 0
