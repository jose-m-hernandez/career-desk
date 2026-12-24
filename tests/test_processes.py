"""The processes rows in the deadline view, and the deadline view without `note` and a duplicate `offer_target`.

Invented fixtures only (fixtures/export-jobs-processes/). `sheetState` is the application's bucket.
Every amount refusal has a control beside it.
"""

import json
import os
import subprocess
import sys
import unittest

import support
from support import ROOT

from career_desk.contract import Refusal
from career_desk.loader import ENV_VAR

PROC = support.UNRULED / "export-jobs-processes"  # read straight by the view, and dumped past the intake checks
PLANT_NOTE = "PLANTED-NOTE-4c2e"
# Deliberate test input: an invented amount-shaped value that the guard must withhold.
PAY = "$12,345"
ROW_KEYS = {"roleId", "employer", "title", "stage", "state", "lastContact", "nextAction", "nextActionDate", "priority", "sheetState", "asOf"}


def doc():
    return json.loads((PROC / "export.json").read_text(encoding="utf-8"))


def deadline_doc():
    return json.loads((PROC / "deadline.json").read_text(encoding="utf-8"))


def view(d=None, dl=None):
    from career_desk.deadline import build_deadline
    return build_deadline(dl if dl is not None else deadline_doc(), d if d is not None else doc())


def rule_of(d=None, dl=None):
    with unittest.TestCase().assertRaises(Refusal) as ctx:
        view(d, dl)
    return ctx.exception.rule


def run_dump(folder):
    env = {k: v for k, v in os.environ.items() if k != ENV_VAR}
    env.update({ENV_VAR: str(folder), "PYTHONPATH": str(ROOT / "src")})
    return subprocess.run([*support.DESK_UNRULED, "dump"], capture_output=True, text=True, env=env, cwd=str(ROOT))


class TestProcesses(unittest.TestCase):
    def test_one_row_per_live_application_with_every_field(self):
        rows = view()["processes"]
        self.assertEqual([r["roleId"] for r in rows], ["R-1", "R-2", "R-1"])
        self.assertEqual(sum(1 for a in doc()["applications"] if a["bucket"] == "live"), len(rows))  # control: closed ones are in the input
        self.assertGreater(len(doc()["applications"]), len(rows))
        r = rows[0]
        self.assertEqual(set(r), ROW_KEYS)
        self.assertEqual(r, {"roleId": "R-1", "employer": "Example Co R-1", "title": "Example Title R-1", "stage": "applied",
                             "state": "applied", "lastContact": "2099-03-08", "nextAction": "Send follow-up note",
                             "nextActionDate": "2099-04-01", "priority": "P0", "sheetState": "live", "asOf": "2099-01-10"})
        for row in rows:
            self.assertEqual(set(row), ROW_KEYS)
        self.assertEqual([r["sheetState"] for r in rows], ["live", "live", "live"])  # the application's bucket
        self.assertEqual(list(r)[-3:], ["priority", "sheetState", "asOf"])  # the row's key order

    def test_a_live_application_without_a_next_action_has_nulls(self):
        r = view()["processes"][1]
        self.assertEqual((r["roleId"], r["stage"], r["priority"]), ("R-2", "technical", "P1"))
        self.assertIsNone(r["nextAction"])
        self.assertIsNone(r["nextActionDate"])
        self.assertEqual(view()["redacted"], 1)  # only the pay row below; an empty next action is not a redaction

    def test_pay_shaped_text_in_next_action_is_nulled_and_counted_beside_a_control(self):
        self.assertIn(PAY, json.dumps(doc()))  # control: the planted value is in the input
        v = view()
        self.assertIsNone(v["processes"][2]["nextAction"])
        self.assertEqual(v["redacted"], 1)
        self.assertNotIn("12,345", json.dumps(v))
        self.assertEqual(v["processes"][0]["nextAction"], "Send follow-up note")  # control: the clean row keeps its text
        d = doc()
        d["applications"][7]["next_action"] = "Discuss base"
        self.assertEqual((view(d)["processes"][2]["nextAction"], view(d)["redacted"]), ("Discuss base", 0))

    def test_the_other_text_fields_are_guarded_too(self):
        for field, key in (("employer_canonical", "employer"), ("title_canonical", "title"), ("latest_stage", "stage"),
                           ("pipeline_state", "state"), ("priority", "priority")):
            d = doc()
            d["applications"][7]["next_action"] = ""
            d["applications"][0][field] = f"bonus {PAY}"
            v = view(d)
            self.assertIsNone(v["processes"][0][key], field)
            self.assertEqual(v["redacted"], 1, field)
        d = doc()
        d["applications"][7]["next_action"] = ""
        d["applications"][0]["role_id"] = f"R-{PAY}"
        v = view(d)
        self.assertEqual((v["processes"][0]["roleId"], v["redacted"]), ("[redacted]", 1))

    def test_the_fallback_fields_are_used(self):
        d = doc()
        a = d["applications"][0]
        a["role_id"] = ""
        a["id"] = "legacy-1"
        del a["employer_canonical"]
        a["company"] = "Legacy Co"
        a["last_event_at"] = "2099-03-09T10:00:00Z"
        r = view(d)["processes"][0]
        self.assertEqual((r["roleId"], r["employer"], r["lastContact"]), ("legacy-1", "Legacy Co", "2099-03-09"))

    def test_sheet_state_is_the_applications_bucket_and_a_missing_bucket_is_refused(self):
        # the value is the bucket itself; the schema and the live filter leave only "live" reachable
        self.assertTrue(any(a["bucket"] != "live" for a in doc()["applications"]))  # control: other buckets are in the input
        self.assertTrue(all(r["sheetState"] == "live" for r in view()["processes"]))
        d = doc()
        del d["applications"][0]["bucket"]  # a missing bucket cannot become null: it is refused
        self.assertEqual(rule_of(d), "bad bucket")
        d = doc()
        d["applications"][0]["bucket"] = 5  # a non-string bucket likewise
        self.assertEqual(rule_of(d), "bad bucket")

    def test_a_pay_shaped_bucket_is_refused_by_rule_not_carried(self):
        d = doc()
        d["applications"][0]["bucket"] = f"live {PAY}"  # the guard cannot be reached: the bucket schema refuses it first
        self.assertEqual(rule_of(d), "bad bucket")
        self.assertEqual(view()["redacted"], 1)  # control: only the planted next_action counts

    def test_bad_input_is_refused_by_rule_never_by_value(self):
        d = doc()
        d["applications"][0]["role_id"] = ""
        self.assertEqual(rule_of(d), "missing key")
        d = doc()
        d["applications"][0]["last_changed"] = "2099-02-30"
        self.assertEqual(rule_of(d), "bad date")
        d = doc()
        d["applications"][0]["next_action_date"] = "soon"
        self.assertEqual(rule_of(d), "bad date")
        d = doc()
        d["applications"][0]["bucket"] = "limbo"
        self.assertEqual(rule_of(d), "bad bucket")
        self.assertEqual(len(view()["processes"]), 3)  # control: the unmodified document passes


class TestDeadlineViewTrim(unittest.TestCase):
    def test_note_and_the_duplicate_offer_target_are_absent_beside_a_control(self):
        self.assertEqual(deadline_doc()["note"], PLANT_NOTE)  # control: the note is in the input
        self.assertIn("offer_target", doc())
        v = view()
        self.assertNotIn("note", v)
        self.assertNotIn("offer_target", v)
        self.assertNotIn(PLANT_NOTE, json.dumps(v))

    def test_a_note_that_is_not_a_scalar_is_still_refused(self):
        dl = deadline_doc()
        dl["note"] = {"x": 1}
        self.assertEqual(rule_of(dl=dl), "scalar field")

    def test_the_dump_never_carries_the_note_or_the_planted_pay(self):
        r = run_dump(PROC)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(PLANT_NOTE, r.stdout + r.stderr)
        m = json.loads(r.stdout)
        # Scoped to the deadline view: the rest of the dump (buckets, applications, jobs_funnel) carries
        # free text as the sender wrote it; the page guards those cells. Control: the planted value is there.
        self.assertIn("12,345", r.stdout)
        self.assertNotIn("12,345", json.dumps(m["deadline_view"]))
        self.assertNotIn("12,345", r.stderr)
        self.assertEqual(len(m["deadline_view"]["processes"]), 3)
        self.assertIn("offer_target", m)


if __name__ == "__main__":
    unittest.main()
