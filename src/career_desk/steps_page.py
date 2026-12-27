"""The Application steps panel. Pure: manifest entries in, panel HTML out.

Same page rules as page.py: every cell escaped, no script, no link, no image. No
id from the steps feed is drawn, as text or in an attribute, and the panel names
no file.
"""

from . import page as P
from .loader import INDEX_SCHEMA
from .steps import STEPS_SCHEMA, applications_view

TITLE = "Application steps"
_WORDS = {"resume": "résumé", "letter": "letter"}
# shown words; the feed keeps its own. not_needed and unknown are version 2's.
_STATE_WORDS = {"done": "done", "left": "to do", "not_needed": "not needed", "unknown": "unknown"}
_SENT_STATE_WORDS = dict(_STATE_WORDS, left="not done")  # a sent application's left step is gone, not to do


def _quiet(text):
    return f'<p class="quiet">{P.e(text)}</p>'


def _number(key, value):
    """A number the read-back test finds by key."""
    return f'<span data-key="{P.e(key)}">{P.e(value)}</span>'


def _heading(view, row):
    """The card's heading, as HTML: company and role are escaped and isolated, each."""
    plain = f"Application {view['n']}"
    if view["in_index"] is None:  # no index was read, so nothing is known about it
        return plain
    if not view["in_index"]:
        return f"{plain}, not in the index"
    return ", ".join(P.isolate(x) for x in (row["company"], row["role"]) if x) or plain


def _step(key, step, sent):
    state = step["state"]
    note = ""
    count = step.get("unapproved", 0)
    if count > 0:
        noun = "line" if count == 1 else "lines"
        note = f' <span class="quiet">· {_number(f"{key}.unapproved", count)} {noun} not approved</span>'
    name = step["name"].replace("resume", _WORDS["resume"])
    words = _SENT_STATE_WORDS if sent else _STATE_WORDS
    return f'<li><span class="mark {P.e(state)}">{words[state]}</span> {P.e(name)}{note}</li>'


def _version(key, kind, one):
    word = _WORDS[kind]
    if one["count"] == 0:
        return f"no {word} yet"
    day = f", dated {P.e(one['day'])}" if one["day"] else ""
    noun = "version" if one["count"] == 1 else "versions"
    return f"{word}: {_number(f'{key}.{kind}.count', one['count'])} {noun}, latest {P.e(one['latest'])}{day}"


def _card(view, row):
    key = f"steps.{view['n']}"
    send = view["send"]
    sent = send["state"] == "sent"
    steps = "\n".join(_step(f"{key}.{i}", step, sent) for i, step in enumerate(view["steps"], start=1))
    listed = f'<ul class="steps">\n{steps}\n</ul>\n' if view["steps"] else ""
    versions = "; ".join(_version(key, kind, one) for kind, one in view["versions"].items())
    on = f", {P.e(send['on'])}" if send["on"] else ""
    if "of" in view:  # version 2: "N of M" leaves not needed out of M and says how many are unknown
        unknown = f' · {_number(f"{key}.unknown", view["unknown"])} unknown' if view["unknown"] else ""
        counted = f'{_number(f"{key}.done", view["done"])} of {_number(f"{key}.of", view["of"])} steps done{unknown}'
        listed = f'<p class="quiet">{counted}</p>\n{listed}'
        if sent:
            on += f"; résumé version sent: {P.e(send['resume_version'])}"
    return (
        f'<div class="app">\n<h4>{_heading(view, row)}</h4>\n{listed.rstrip()}\n'
        f'<p class="quiet">Versions: {versions}</p>\n<p class="quiet">Send: {P.e(send["state"])}{on}</p>\n</div>'
    )


def steps_panel(entries, now):
    """The one panel, whatever the state of the steps feed."""
    feeds = [x for x in entries if x.schema == STEPS_SCHEMA]
    if not feeds:
        return P._panel(TITLE, "Source: the manifest.", _quiet("No application steps feed delivered."))
    if len(feeds) > 1:
        return P._panel(TITLE, "Source: the manifest names more than one steps feed.", P._refused_body("steps feed"))
    entry = feeds[0]
    if entry.state == "missing":
        return P._panel(TITLE, "Source: the steps feed. No feed found.", _quiet("No feed found."))
    if entry.state == "refused":
        return P._panel(TITLE, "Source: the steps feed. Refused.", P._refused_body(entry.rule))
    index = next((x for x in entries if x.schema == INDEX_SCHEMA), None)
    readable = index is not None and index.state == "ok"
    cards = [_card(view, row) for view, row in applications_view(entry.rows[0], index.rows if readable else None)]
    unread = "" if readable else " No applications index was read, so no company or role is shown."
    src = f"Source: the steps feed. As of {P.e(P._shown(entry.freshness))}{P._stale_mark(entry, now)}.{unread}"
    return P._panel(TITLE, src, "\n".join(cards) if cards else _quiet("There are no applications in this feed."))
