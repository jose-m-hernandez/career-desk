"""The page's words for stage codes, who acts and the other fixed words, and its definitions of its own headings. Pure. A stage code with no word here is shown as the code itself."""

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


# The stages before applied, names only a version 2 roles funnel may use. Apart from STAGE_WORDS:
# these are funnel rows, not stages an application or a role can be in.
PRE_APPLIED_WORDS = {"sighted": "Sighted", "eligible": "Eligible"}

# Who acts next (version 2's next_actor, a closed list).
ACTOR_WORDS = {"you": "you", "them": "them", "career": "career seat", "unknown": "unknown"}

# The fixed words of a pinned interview and an unsent application (closed lists in intake.py).
INTERVIEW_KIND_WORDS = {
    "recruiter_screen": "Recruiter call",
    "hm_screen": "Hiring manager call",
    "technical": "Technical interview",
    "onsite": "Final round",
    "company_call": "Company call",
    "take_home": "Take-home exercise",
    "online_assessment": "Online assessment",
}
INTERVIEW_STATUS_WORDS = {"scheduled": "Scheduled"}
MEDIUM_WORDS = {"phone": "Phone", "video": "Video", "in_person": "In person"}
SEND_STATE_WORDS = {"prepared": "Ready to send", "held": "On hold"}

# The "About this data" text: prose for a reader, under its two subheadings. Pairs and not a dict
# on purpose: no feed value is looked up here (STAGE_WORDS is for that).
# The 21 under "No reply" is the figure in the "ghosted" exit notes of jobs_core.build_rail. The
# Desk computes no silence rule of its own, so if those notes change, that line changes with them.
ABOUT = (
    ("Columns", (
        ("Sighted", "roles I have seen."),
        ("Pursuing", "roles I chose to go after, including ones already applied to."),
        ("Applied", "applications sent, including a resume handed to a recruiter."),
        ("Interviewed", "interviews held. It counts interviews, not applications; its endings count applications."),
        ("Offered", "applications that reached an offer."),
        ("Accepted", "offers I accepted."),
    )),
    ("Where things stop", (
        ("Parked", "set aside for now, on the bench or the watchlist."),
        ("Closed", "the role ended, for example the posting went away or I dropped it."),
        ("Currently ineligible", "a role I cannot apply to as it stands."),
        ("Open", "an application still in play."),
        ("No reply", "21 or more days of silence. It is not a rejection."),
        ("Rejected", "the employer said no, or filled the role."),
        ("Withdrawn", "the employer pulled the role."),
        ("Declined by me", "I turned it down or stopped."),
    )),
)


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
    return PRE_APPLIED_WORDS.get(label) or stage_word(label)
