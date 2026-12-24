"""Stage funnel: numbers and geometry. Pure: the Jobs funnel view in, plain data out.

No HTML and no escaping (funnel_page.py does both), and no stage name: the columns
and their labels are the export's own rows. Column counts are the export's own;
percents, positions and the live, left-here and left-out tallies are derived.
"""

import math
from decimal import Decimal

from .contract import Withheld
from .jobs_core import CHANNEL_GROUPS, CLOSED_AS, STAGE_COLUMN, _is_int

PLOT_H = 300
CENTRE = PLOT_H / 2
BAND_H = 260  # the band of the largest column, in px
# The plot area of the narrowest wide layout (a 1024px viewport). The page has no script, so it cannot be
# measured: marks are spaced for this width and only spread further on a wider one. Revisit if the page's
# padding, the 56px ruler column or the 1024px breakpoint changes.
PLOT_W = 902
SLOTS = (0, -0.5, 0.5, -0.8, 0.8, -0.25, 0.25)
MARK_GAP = 10
TICKS = (1, 10, 100, 1000)


def thickness(n, top):
    """Band height in px for a count, on a log scale where the largest count (top) takes BAND_H."""
    if n <= 0 or top <= 0:
        return 0.0
    return BAND_H * math.log10(1 + n) / math.log10(1 + top)


def percent(count, base):
    """100 * count / base as text: whole from 99.5 up, else two significant figures. None without a base."""
    if not _is_int(base) or base <= 0:
        return None
    p = 100 * count / base
    if p >= 99.5:
        return str(int(p + 0.5))
    # Through Decimal because ".2g" drops a trailing zero ("3", not "3.0") and can print an exponent.
    return format(Decimal(f"{p:.1e}"), "f")


def fnv1a32(text):
    h = 0x811C9DC5
    for ch in text:
        h = ((h ^ ord(ch)) * 0x01000193) % (1 << 32)
    return h


def start_slot(app_id):
    return fnv1a32(app_id) % len(SLOTS)


def place_marks(rows, left, right, max_days, col_px):
    """Marks of one column: x in percent of its width, y in px.

    rows hold "id" and "days". The height is a slot picked by a hash of the id, so it follows neither age
    nor rank. A mark within MARK_GAP px of one already placed takes the next slot; after a full turn it
    stays on its own.
    """
    placed = []
    for row in sorted(rows, key=lambda r: r["id"]):
        x = 8 + 84 * row["days"] / max_days
        reach = max(0, (left + (right - left) * x / 100) / 2 - 8)
        first = start_slot(row["id"])
        slot = first
        for step in range(len(SLOTS)):
            candidate = (first + step) % len(SLOTS)
            y = CENTRE + SLOTS[candidate] * reach
            if all(math.hypot((x - p["x"]) / 100 * col_px, y - p["y"]) >= MARK_GAP for p in placed):
                slot = candidate
                break
        placed.append(dict(row, slot=slot, x=x, y=CENTRE + SLOTS[slot] * reach))
    return placed


def _column_of(stage, index):
    """The column for a live or exit stage, or None. index maps a column's key to its position."""
    if not isinstance(stage, str) or not stage or isinstance(stage, Withheld):
        return None  # a row with no stage must not match a column with no key; a withheld one reads as a dash
    if stage in index:
        return index[stage]
    return index.get(STAGE_COLUMN.get(stage))


def stage_label(row):
    """What a roles-funnel row is called on the page: its stage, or its key where the stage is empty or missing.
    A withheld stage is not empty, so it stays as it is and reads as a dash."""
    stage = row.get("stage")
    if stage is None or (type(stage) is str and stage == ""):
        return row.get("key")
    return stage


def build_chart(f):
    """Everything the panel draws, from jobs_core's jobs_funnel dict. Labels come back unescaped."""
    rows = f.get("roles_funnel") or []
    columns, pending = [], []
    for row in rows:
        count = row.get("count")
        if not _is_int(count) or count < 0:
            pending.append(stage_label(row))  # never drawn as 0: the export did not give a count
        elif count > 0:
            columns.append({"label": stage_label(row), "key": row.get("key"), "count": count})

    index = {}
    for i, column in enumerate(columns):
        # Withheld words all read as one dash, so none may match. The rows of a column whose key was
        # withheld fall to the "not plotted" and "left out" sentences, which count them.
        if isinstance(column["key"], str) and column["key"] and not isinstance(column["key"], Withheld):
            index.setdefault(column["key"], i)

    live = [[] for _ in columns]
    unplotted = 0
    for row in f.get("live") or []:
        at = _column_of(row.get("stage"), index)
        if at is None or row.get("channel_group") not in CHANNEL_GROUPS:
            unplotted += 1
            continue
        live[at].append({"id": str(row.get("application_id") or ""), "days": row["days_since_last_event"],
                         "shape": CHANNEL_GROUPS.index(row["channel_group"])})

    exits = [{} for _ in columns]
    exits_unshown = 0
    for closed_as, by_stage in (f.get("exits") or {}).items():
        for stage, count in by_stage.items():
            at = _column_of(stage, index)
            if at is None:
                exits_unshown += count
            else:
                exits[at][closed_as] = exits[at].get(closed_as, 0) + count

    top = max((c["count"] for c in columns), default=0)
    max_days = max([1] + [m["days"] for marks in live for m in marks])
    first = rows[0].get("count") if rows else None  # the export's first stage, drawn or not
    col_px = PLOT_W / len(columns) if columns else PLOT_W
    for i, column in enumerate(columns):
        left = thickness(column["count"], top)
        right = thickness(columns[i + 1]["count"], top) if i + 1 < len(columns) else left
        column.update(
            percent=percent(column["count"], first),
            live=len(live[i]),
            exits=[(label, exits[i][key]) for key, label in CLOSED_AS if exits[i].get(key, 0) > 0],
            left=left,
            right=right,
            marks=place_marks(live[i], left, right, max_days, col_px),
        )
    ticks = [(v, CENTRE + sign * thickness(v, top) / 2) for v in TICKS if v <= top for sign in (-1, 1)]
    return {"columns": columns, "pending": pending, "unplotted": unplotted, "exits_unshown": exits_unshown,
            "max_days": max_days, "ticks": ticks}
