"""`dump`: print the Jobs view model (core, pass-through panels, deadline view when the manifest names one, application steps when it names that feed) as JSON on stdout. No HTML, no files written.

The view model of one export, as JSON, for checking the numbers behind the
page. Output holds the export's record text, so it goes to stdout only, for
the person who ran it.
"""

import json
import sys

from .contract import Refusal
from .deadline import build_deadline
from .jobs_core import view_model
from .loader import EXPORT_SCHEMA, INDEX_SCHEMA, read_export
from .page import _apply_freshness
from .steps import STEPS_SCHEMA, applications_view

DEADLINE_SCHEMA = "deadline"


def main(argv):
    try:
        if argv:
            raise Refusal("dump takes no arguments; set DESK_EXPORT_DIR and run: python3 -m career_desk dump", "usage")
        _, entries = read_export()
        good = [e for e in entries if e.state == "ok"]
        _apply_freshness(entries)
        for e in good:  # any feed this call has just refused: an unreadable stamp
            if e.state != "ok":
                raise Refusal(e.reason, e.rule)
        feeds = [e for e in entries if e.schema == EXPORT_SCHEMA]
        if len(feeds) != 1:
            raise Refusal("the manifest must name exactly one feed with the export schema; ask for a fresh export", "export feed")
        if feeds[0].state != "ok":
            raise Refusal(feeds[0].reason, feeds[0].rule)
        doc = feeds[0].rows[0]
        model = view_model(doc)
        deadlines = [e for e in entries if e.schema == DEADLINE_SCHEMA]
        if len(deadlines) > 1:
            raise Refusal("the manifest names more than one deadline feed; ask for a fresh export", "deadline feed")
        if deadlines:
            if deadlines[0].state != "ok":
                raise Refusal(deadlines[0].reason, deadlines[0].rule)
            model["deadline_view"] = build_deadline(deadlines[0].rows[0], doc)
        steps = [e for e in entries if e.schema == STEPS_SCHEMA]
        if len(steps) > 1:
            raise Refusal("the manifest names more than one steps feed; ask for a fresh export", "steps feed")
        if steps:
            if steps[0].state != "ok":
                raise Refusal(steps[0].reason, steps[0].rule)
            if not steps[0].rows[0]["applications"]:
                raise Refusal(f"{steps[0].label}: no applications", "no applications")
            index = next((e for e in entries if e.schema == INDEX_SCHEMA), None)
            index_rows = index.rows if index is not None and index.state == "ok" else None
            model["application_steps"] = [view for view, _ in applications_view(steps[0].rows[0], index_rows)]
    except Refusal as err:
        print(f"refused: {err}", file=sys.stderr)
        return 2
    print(json.dumps(model, indent=2, ensure_ascii=False))
    return 0
