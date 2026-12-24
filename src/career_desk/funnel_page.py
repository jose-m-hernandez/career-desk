"""The "Jobs: stage funnel" panel. funnel.py's numbers in, HTML out.

Same page rules as page.py: every cell escaped, no script, no link, no image. The
chart is drawn twice, wide and narrow; the stylesheet in page.py shows one. The
SVG carries no xmlns: inline SVG in HTML needs none.
"""

from . import page as P
from .funnel import BAND_H, PLOT_H, build_chart, thickness
from .jobs_core import CHANNEL_GROUPS
from .words import stage_name


def _plural(n, one, many):
    return one if n == 1 else many


def _cell(column_class, i, last, inner, attr):
    edge = " fx-last" if i == last else ""
    return f'<div class="fx-col {column_class}{edge}" data-{attr}="{i}">{inner}</div>'


def _band(column, ticks):
    # Grid lines on both sides of the centre, at the same positions as the ruler. The lines below the
    # centre are drawn lighter (fx-lines-low, half opacity), so the upper ones read as the ruler's.
    mid = PLOT_H / 2
    upper = "".join(f"M0 {y:.2f}H100" for _, y in ticks if y < mid)
    lower = "".join(f"M0 {y:.2f}H100" for _, y in ticks if y >= mid)
    left, right = column["left"] / 2, column["right"] / 2
    top0, top1, bottom1, bottom0 = (f"{y:.2f}" for y in (mid - left, mid - right, mid + right, mid + left))
    svg = (
        f'<svg viewBox="0 0 100 {PLOT_H}" preserveAspectRatio="none" aria-hidden="true">'
        f'<path class="fx-lines" d="{upper}" vector-effect="non-scaling-stroke"/>'
        f'<path class="fx-lines fx-lines-low" d="{lower}" vector-effect="non-scaling-stroke"/>'
        f'<polygon class="fx-band" points="0,{top0} 100,{top1} 100,{bottom1} 0,{bottom0}"/>'
        # top and bottom only: an outlined polygon would draw a seam between two columns
        f'<path class="fx-edge" d="M0 {top0}L100 {top1}M0 {bottom0}L100 {bottom1}" vector-effect="non-scaling-stroke"/>'
        "</svg>"
    )
    marks = "".join(
        f'<i class="fx-mark fx-s{m["shape"]}" data-mark="{P.e(CHANNEL_GROUPS[m["shape"]])}" aria-hidden="true"'
        f' style="left:{m["x"]:.2f}%;top:{m["y"]:.2f}px"></i>'
        for m in column["marks"]
    )
    return svg + marks


def _wide(chart, labels, percents):
    columns, ticks = chart["columns"], chart["ticks"]
    last = len(columns) - 1
    out = ['<div class="fx-side fx-head">roles<br>(log)</div>']
    for i, (column, label) in enumerate(zip(columns, labels)):
        now = f'<div class="fx-note">now: {P.e(column["live"])} live</div>' if column["live"] else ""
        out.append(
            f'<div class="fx-cell"><div class="fx-card"><div class="fx-label">{label.replace("_", "_<wbr>")}</div>'
            f'<div class="fx-n" data-key="funnel.chart.col.{i}.count">{P.e(column["count"])}</div>'
            f'<div class="fx-note">ever reached</div>{now}</div></div>'
        )
    # Labels only above the centre: build_chart gives each value a tick on both sides, and the ruler names
    # each once. The lower grid lines in _band are unlabelled, so no value appears twice.
    values = "".join(f'<span class="fx-tick" style="top:{y:.2f}px">{P.e(v)}</span>'
                     for v, y in ticks if y < PLOT_H / 2)
    out.append(f'<div class="fx-ruler">{values}</div>')
    out += [_cell("fx-plot", i, last, _band(column, ticks), "band") for i, column in enumerate(columns)]
    out.append('<div class="fx-side">left here</div>')
    for i, column in enumerate(columns):
        chips = "".join(f'<div class="fx-chip"><span>{P.e(name)}</span> <span class="fx-chip-n">{P.e(n)}</span></div>'
                        for name, n in column["exits"])
        out.append(_cell("fx-exits", i, last, chips, "exits"))
    out.append('<div class="fx-side">reached</div>')
    for i, column in enumerate(columns):
        share = ""
        if percents[i]:
            value, base = percents[i]
            share = f'<div class="fx-note"><span data-key="funnel.chart.col.{i}.percent">{value}</span>% of {base}</div>'
        out.append(f'<div class="fx-total"><div class="fx-n">{P.e(column["count"])}</div>{share}</div>')
    return (f'<div class="fx-wide" style="grid-template-columns:56px repeat({len(columns)},minmax(0,1fr))">\n'
            + "\n".join(out) + "\n</div>")


def _narrow(chart, labels, percents):
    top = max(column["count"] for column in chart["columns"])
    rows = []
    for column, label, share in zip(chart["columns"], labels, percents):
        note = []
        if column["live"]:
            note.append(f'now: {P.e(column["live"])} live')
        if column["exits"]:
            note.append("Left here: " + ", ".join(f"{P.e(name)} {P.e(n)}" for name, n in column["exits"]))
        of = f' <span class="fx-note">{share[0]}% of {share[1]}</span>' if share else ""
        width = max(2, thickness(column["count"], top) / BAND_H * 100)
        rows.append(
            f'<div class="fx-row"><div class="fx-line"><span class="fx-label">{label.replace("_", "_<wbr>")}</span>'
            f'<span><span class="fx-n">{P.e(column["count"])}</span>{of}</span></div>'
            f'<div class="fx-bar" style="width:{width:.2f}%"></div>'
            f'<div class="fx-note">{". ".join(note)}</div></div>'
        )
    return '<div class="fx-narrow">\n' + "\n".join(rows) + "\n</div>"


def _mark_key(chart):
    """The legend and what a mark means. Wide only: the narrow form draws no marks."""
    items = "".join(f'<span class="fx-item"><span class="fx-swatch"><i class="fx-dot fx-s{i}"></i></span>{P.e(name)}</span>'
                    for i, name in enumerate(CHANNEL_GROUPS))
    return (f'<div class="fx-wideonly"><div class="fx-legend">{items}</div>'
            '<p class="quiet">Each mark is a live application. Further right means more days since its last event '
            f'(up to {P.e(chart["max_days"])}). A mark\'s height is a fixed offset from a hash of its application id '
            "and means nothing.</p></div>")


def stage_funnel_panel(f, src, c, resume_counted=False):
    """The panel. f is the view model's jobs_funnel, src the source line, c a cell escaper for the labels."""
    chart = build_chart(f)
    columns = chart["columns"]
    n = f["live_count"]
    src += f' <span data-key="funnel.chart.live_count">{P.e(n)}</span> live {_plural(n, "application", "applications")}.'
    body = []
    if columns and not any(column["marks"] for column in columns):
        why = "no live application can be placed on it" if n else "it has no live application to plot"
        body.append(f'<p class="quiet">Stage funnel not drawn: {why}.</p>')
        return P._panel("Jobs: stage funnel", src, "\n".join(body))
    if columns:
        # c.text once per value: it counts what it withholds, and both forms must show the same string.
        labels = [c.text(stage_name(column["label"])) for column in columns]
        # A percent exists only when the export's first stage has a positive count, so it is then column 0.
        percents = [(P.e(column["percent"]), labels[0]) if column["percent"] else None for column in columns]
        body.append('<p class="quiet">Roles that ever reached each stage.</p>')
        body.append(_wide(chart, labels, percents))
        body.append(_narrow(chart, labels, percents))
        keys = [column["key"] for column in columns]
        if resume_counted and "applied" in keys and "resume_to_recruiter" not in keys:
            at = keys.index("applied")
            body.append(f'<p class="quiet">Applied {P.e(columns[at]["count"])} includes resume to recruiter.</p>')
        if any(column["marks"] for column in columns):
            body.append(_mark_key(chart))  # with no mark there is no "up to" figure to state
        # Both words are in the paragraph and the stylesheet shows one (page.py): narrow rows draw bar widths,
        # the grid draws band heights. The sentence after them is the same in both forms.
        body.append('<p class="quiet"><span class="fx-barword">Bar width</span><span class="fx-bandword">Band height</span>'
                    " is on a log scale; the counts are the figures. A later stage can be "
                    "larger than the one before it, because a role can skip a stage.</p>")
    else:
        body.append('<p class="quiet">No role funnel in this export.</p>')
    if chart["pending"]:
        body.append(f'<p class="quiet">Pending (Career export): {", ".join(c.text(stage_name(x)) for x in chart["pending"])}</p>')
    n = chart["unplotted"]
    if n:
        body.append(f'<p class="quiet">{P.e(n)} live {_plural(n, "application is", "applications are")} not plotted: '
                    f'{_plural(n, "its", "their")} stage has no column here.</p>')
    n = chart["exits_unshown"]
    if n:
        body.append(f'<p class="quiet">{P.e(n)} {_plural(n, "exit at a stage", "exits at stages")} with no column '
                    f'{_plural(n, "is", "are")} left out.</p>')
    return P._panel("Jobs: stage funnel", src, "\n".join(body))
