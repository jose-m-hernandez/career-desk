"""The page's words for stage codes. Pure. A code with no word here is shown as the code itself."""

import re

from .contract import Withheld

_CODE = re.compile(r"[a-z0-9_]+")

NOT_KNOWN = "stage not known"
NOT_NAMED = "stage not named in the export"

STAGE_WORDS = {
    "pursue": "Decided to apply",
    "applied": "Applied",
    "resume_to_recruiter": "Resume to recruiter",
    "recruiter_screen": "Recruiter call",
    "hm_screen": "Hiring manager call",
    "technical": "Technical interview",
    "onsite": "Final round",
    "offer": "Offer",
    "accepted": "Accepted",
    "signed": "Accepted",  # the roles funnel's older key for the same column
    "closed_by_owner": "Closed by me",
    "ghosted": "No reply",
    "rejected": "Rejected",
    "withdrawn": "Withdrawn",
    "declined": "Declined by me",
    "declined_by_owner": "Declined by me",
    "discovered": "On the bench",
    "watchlist": "Watchlist",
    "exception_needed": "Currently ineligible",
    "interviewing": "Interviewing",
    "interviewed": "Interviewed",  # a funnel key
    "offered": "Offered",  # a funnel key
    "closed_no_response": "No reply",
    "closed_posting_gone": "Posting gone",
    "dropped_from_marketplace": "Posting gone",
    "completed_no_further_action": "Nothing left to do",
}


def stage_word(code):
    """The word shown for a stage code. A withheld value stays itself, so it reads as a dash."""
    if isinstance(code, Withheld):
        return code
    if code is None or code == "":
        return NOT_NAMED
    return STAGE_WORDS.get(code, code) if isinstance(code, str) else NOT_KNOWN


def stage_name(label):
    """What a roles-funnel row is called. A name the sender wrote is kept; a code is shown by its word."""
    if isinstance(label, str) and label and not _CODE.fullmatch(label):
        return label  # a Withheld value is a str too, and stays itself
    return stage_word(label)
