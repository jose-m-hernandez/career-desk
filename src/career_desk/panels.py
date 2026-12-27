"""Pass-through panels. Pure: parsed export document in, panels out.

Each panel projects its DECLARED fields only. An undeclared key is dropped; an
object or a list in a scalar slot is refused by rule name ("scalar field"),
never with its value.

`display` is the export's withheld-fields record (roles, withheld,
excluded_fields, note), kept so the page can say what the sender held back.

work_search.weeks keeps week_start and week_end only: `week_log_rows` is
dropped, so no such figure goes on the page.
"""

from .jobs_core import _need, _names, _project, _rows

OFFER_TARGET_FIELDS = (
    "target unit offered accepted hard_date hard_date_rule hard_date_status "
    "working_target_date working_target_rule working_target_status as_of source"
)
WORK_SEARCH_FIELDS = "action due due_owner due_note weeks as_of note"
WEEK_FIELDS = "week_start week_end"  # week_log_rows is dropped on purpose
PINNED_FIELDS = "conversation_id date start_time_pt kind status company role_id application_id medium evidence_tier"
UNSENT_FIELDS = (
    "role_id employer_canonical title_canonical send_state send_state_at pipeline_state "
    "next_action next_action_date req_id_or_url next_actor next_action_written"  # the last two are version 2's
)
DISPLAY_FIELDS = "roles withheld excluded_fields note"
DISPLAY_ROW_FIELDS = "role_id employer_canonical title_display pipeline_state priority next_action_date last_changed stage"
# panel -> the JSON type its slot must hold
PANEL_TYPES = {
    "offer_target": dict, "work_search": dict, "pinned_interviews": list, "pinned_interviews_note": str,
    "next_actor_note": str, "unsent_applications": list, "unsent_applications_note": str,
}


def _object(panel, doc):
    v = doc.get(panel)
    _need(isinstance(v, dict), "scalar field", f"the {panel} panel is not an object")
    return v


def offer_target(doc):
    return _project(_object("offer_target", doc), OFFER_TARGET_FIELDS)


def build_panels(doc):
    """The pass-through panels of one export document, by their export key."""
    _need(isinstance(doc, dict), "missing key", "the export is not an object")
    for key, kind in PANEL_TYPES.items():
        _need(key in doc, "missing key", f'the export is missing "{key}"')
        _need(isinstance(doc[key], kind), "scalar field", f"the {key} slot holds the wrong kind of value")
    _need("display" in doc, "missing key", 'the export is missing "display"')
    out = {
        "offer_target": offer_target(doc),
        "work_search": _project(doc["work_search"], WORK_SEARCH_FIELDS, {"weeks": _rows(WEEK_FIELDS)}),
        "pinned_interviews": _rows(PINNED_FIELDS)(doc["pinned_interviews"]),
        "pinned_interviews_note": doc["pinned_interviews_note"],
        "next_actor_note": doc["next_actor_note"],
        "unsent_applications": _rows(UNSENT_FIELDS)(doc["unsent_applications"]),
        "unsent_applications_note": doc["unsent_applications_note"],
    }
    _need(isinstance(doc["display"], dict), "scalar field", "the display record is not an object")
    out["display"] = _project(doc["display"], DISPLAY_FIELDS, {"roles": _rows(DISPLAY_ROW_FIELDS), "excluded_fields": _names})
    return out
