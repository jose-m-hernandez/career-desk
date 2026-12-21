"""`dump`: print the Jobs view model (core, pass-through panels, deadline view when the manifest names one) as JSON on stdout. No HTML, no files written.

The view model of one export, as JSON, for checking the numbers behind the
page. Output holds the export's record text, so it goes to stdout only, for
the person who ran it.
"""

import json
import sys

from .contract import Refusal
from .deadline import build_deadline
from .jobs_core import view_model
from .loader import EXPORT_SCHEMA, read_export
from .page import _apply_freshness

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
    except Refusal as err:
        print(f"refused: {err}", file=sys.stderr)
        return 2
    print(json.dumps(model, indent=2, ensure_ascii=False))
    return 0
