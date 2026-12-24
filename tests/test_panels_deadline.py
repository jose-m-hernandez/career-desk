"""The pass-through panels and the deadline view.

Invented fixtures only (fixtures/export-jobs-deadline/). Every refusal names a RULE, never a value, and has a
control beside it. Modules are imported inside the helpers so each test fails on its own when a module is absent.
"""

import copy
import json
import os
import subprocess
import sys
import unittest

import support
from support import ROOT

from career_desk.contract import Refusal
from career_desk.loader import ENV_VAR

# Read straight by the views, and dumped past the intake checks (support.UNRULED).
DEAD = support.UNRULED / "export-jobs-deadline"
RAIL = support.UNRULED / "export-jobs-rail"
PLANT = "PLANTED-VALUE-9f3a"
# Deliberate test input: an invented amount-shaped value that the guard must withhold.
PAY = "$1,000"


def doc():
    return json.loads((DEAD / "export.json").read_text(encoding="utf-8"))


def deadline_doc():
    """An invented deadline fixture: clean, no amount-shaped text."""
    return json.loads((support.UNRULED / "export-jobs" / "deadline.json").read_text(encoding="utf-8"))


def panels(d):
    from career_desk.panels import build_panels
    return build_panels(d)


def deadline_view(dl, d=None):
    from career_desk.deadline import build_deadline
    return build_deadline(dl, d if d is not None else doc())


def rule_of(fn, *args):
    with unittest.TestCase().assertRaises(Refusal) as ctx:
        fn(*args)
    assert PLANT not in str(ctx.exception)
    return ctx.exception.rule


def run_dump(folder):
    env = {k: v for k, v in os.environ.items() if k != ENV_VAR}
    env.update({ENV_VAR: str(folder), "PYTHONPATH": str(ROOT / "src")})
    return subprocess.run([*support.DESK_UNRULED, "dump"], capture_output=True, text=True, env=env, cwd=str(ROOT))


class TestPanels(unittest.TestCase):
    def test_each_panel_projects_declared_fields_only(self):
        p = panels(doc())
        self.assertEqual(set(p["pinned_interviews"][0]), set("conversation_id date start_time_pt kind status company role_id application_id medium evidence_tier".split()))
        self.assertEqual(set(p["unsent_applications"][0]), set("role_id employer_canonical title_canonical send_state send_state_at pipeline_state next_action next_action_date req_id_or_url".split()))
        self.assertEqual(set(p["offer_target"]), set("target unit offered accepted hard_date hard_date_rule hard_date_status working_target_date working_target_rule working_target_status as_of source".split()))
        self.assertEqual(set(p["work_search"]), set("action due due_owner due_note weeks as_of note".split()))
        self.assertNotIn("PLANTED-UNDECLARED", json.dumps(p))
        # control: the planted undeclared keys are in the input
        self.assertIn("undeclared_extra", doc()["pinned_interviews"][0])
        self.assertIn("undeclared_extra", doc()["unsent_applications"][0])

    def test_an_undeclared_top_level_key_in_a_panel_is_dropped(self):
        d = doc()
        d["offer_target"]["undeclared_extra"] = PLANT
        d["work_search"]["undeclared_extra"] = PLANT
        self.assertNotIn(PLANT, json.dumps(panels(d)))

    def test_week_log_rows_never_pass_through(self):
        # No such figure goes on the page. Control: the input carries it.
        self.assertEqual(doc()["work_search"]["weeks"][0]["week_log_rows"], 4242)
        p = panels(doc())
        self.assertNotIn("4242", json.dumps(p))
        self.assertEqual(set(p["work_search"]["weeks"][0]), {"week_start", "week_end"})

    def test_a_nested_value_in_a_scalar_slot_is_refused_by_rule_beside_a_control(self):
        spots = [
            ("offer_target", None, "target"),
            ("work_search", None, "action"),
            ("work_search", "weeks", "week_start"),
            ("pinned_interviews", 0, "kind"),
            ("unsent_applications", 0, "next_action"),
            ("display", "roles", "stage"),
        ]
        for panel, sub, field in spots:
            for bad in ({"x": PLANT}, [PLANT]):
                d = doc()
                node = d[panel]
                if sub is not None:
                    node = node[sub][0] if sub == "roles" or sub == "weeks" else node[sub]
                node[field] = bad
                self.assertEqual(rule_of(panels, d), "scalar field", (panel, field))
            panels(doc())  # control: the unmodified document passes

    def test_a_note_slot_holding_an_object_or_the_wrong_kind_is_refused(self):
        for key in ("pinned_interviews_note", "next_actor_note", "unsent_applications_note"):
            for bad in ({"x": PLANT}, [PLANT], 7):
                d = doc()
                d[key] = bad
                self.assertEqual(rule_of(panels, d), "scalar field", key)
        d = doc()
        del d["next_actor_note"]
        self.assertEqual(rule_of(panels, d), "missing key")

    def test_the_withheld_record_is_kept(self):
        disp = panels(doc())["display"]
        self.assertEqual(disp["withheld"], doc()["display"]["withheld"])
        self.assertEqual(disp["excluded_fields"], doc()["display"]["excluded_fields"])
        self.assertEqual(disp["note"], doc()["display"]["note"])
        self.assertEqual(len(disp["roles"]), len(doc()["display"]["roles"]))
        d = doc()
        d["display"]["excluded_fields"] = [{"x": PLANT}]
        self.assertEqual(rule_of(panels, d), "scalar field")

    def test_panels_ride_in_the_view_model(self):
        from career_desk.jobs_core import view_model
        m = view_model(doc())
        for key in ("offer_target", "work_search", "pinned_interviews", "unsent_applications", "display"):
            self.assertIn(key, m)


class TestDeadline(unittest.TestCase):
    def test_the_view_combines_the_deadline_feed_and_the_export(self):
        v = deadline_view(deadline_doc())
        self.assertEqual(v["owner"], "Example owner")
        self.assertEqual(v["deadline"]["date"], "2099-01-15")
        self.assertEqual(v["deadline"]["label"], "Example hard_date_meaning")
        self.assertEqual(v["targetOfferDate"]["kind"], "Example working_target_kind")
        self.assertEqual(v["offers"]["count"], doc()["funnel"]["offered"]["count"])
        self.assertEqual(v["offers"]["asOf"], doc()["generated_at"][:10])
        self.assertEqual(v["deadline"]["asOf"], "2099-01-15")

    def test_the_view_holds_only_its_named_keys(self):
        v = deadline_view(deadline_doc())
        self.assertEqual(set(v), {"owner", "deadline", "targetOfferDate", "offers", "processes", "redacted"})
        self.assertNotIn("workSearchPeriods", json.dumps(v))

    def test_pay_shaped_text_is_nulled_and_counted_beside_a_control(self):
        # Deliberate test inputs: amount-shaped strings that the guard must catch.
        pay = ["$1,000", "\u20ac5 a week", "95.50", "1,200", "85000", "120k", "120 K", "120 usd", "30 dollars", "2 m"]
        for text in pay:
            dl = deadline_doc()
            dl["owner"] = text
            v = deadline_view(dl)
            self.assertIsNone(v["owner"], text)
            self.assertEqual(v["redacted"], 1, text)
            self.assertNotIn(text, json.dumps(v))
        for text in ["P1", "2099-01-15 review", "20990115 review", "role_p1", "Example owner", "round 2 of 3", "pursue_now"]:
            dl = deadline_doc()
            dl["owner"] = text
            v = deadline_view(dl)
            self.assertEqual(v["owner"], text)
            self.assertEqual(v["redacted"], 0, text)
        # an edge of the rule, kept on purpose: a bare year is a 3+ digit run, so it is nulled and counted
        dl = deadline_doc()
        dl["owner"] = "FY 2099"
        self.assertEqual((deadline_view(dl)["owner"], deadline_view(dl)["redacted"]), (None, 1))

    def test_a_thousands_comma_with_no_other_pay_shape_is_nulled_beside_a_control(self):
        # "1,000 per year" would still be caught by the 3+ digit run; a trailing letter hides the run
        # (no word boundary), so only the thousands-comma alternative can catch these.
        for text in ["1,000th visitor", "12,345abc", "1,000,000x"]:
            dl = deadline_doc()
            dl["owner"] = text
            v = deadline_view(dl)
            self.assertIsNone(v["owner"], text)
            self.assertEqual(v["redacted"], 1, text)
        for text in ["red, green, blue", "alpha,beta and 1,23", "a,b,c 12,34 items"]:
            dl = deadline_doc()
            dl["owner"] = text
            v = deadline_view(dl)
            self.assertEqual((v["owner"], v["redacted"]), (text, 0), text)

    def test_every_displayed_text_field_is_guarded_and_each_hit_is_counted(self):
        dl = deadline_doc()
        for key in ("owner", "hard_date_meaning", "working_target_kind", "working_target_meaning"):
            dl[key] = f"bonus {PAY}"
        dl["hard_date_source"] = "see Record-$1,000.md"
        dl["working_target_source"] = "see Record-$1,000.md"
        v = deadline_view(dl)
        self.assertEqual(v["redacted"], 6)
        self.assertNotIn("1,000", json.dumps(v))

    def test_source_is_a_record_name_never_prose_or_a_path(self):
        dl = deadline_doc()
        dl["hard_date_source"] = "per /some/folder/Example-record.md section 2"
        dl["working_target_source"] = "prose with no record token"
        v = deadline_view(dl)
        self.assertEqual(v["deadline"]["source"], "Example-record")
        self.assertIsNone(v["targetOfferDate"]["source"])  # no .md token: null, never the prose
        self.assertEqual(v["redacted"], 0)

    def test_empty_dates_are_null_and_bad_ones_are_refused_by_rule(self):
        dl = deadline_doc()
        dl["hard_date"] = ""
        self.assertIsNone(deadline_view(dl)["deadline"]["date"])
        dl["hard_date"] = "2099-02-30"
        self.assertEqual(rule_of(deadline_view, dl), "bad date")
        dl = deadline_doc()
        dl["updated"] = "2099-01-15T09:00:00Z"
        self.assertEqual(rule_of(deadline_view, dl), "bad date")

    def test_a_nested_value_missing_key_or_wrong_version_is_refused_by_rule(self):
        for key in ("owner", "note", "hard_date_meaning", "working_target_kind", "hard_date", "working_target"):
            for bad in ({"x": PLANT}, [PLANT]):
                dl = deadline_doc()
                dl[key] = bad
                self.assertEqual(rule_of(deadline_view, dl), "scalar field", key)
        dl = deadline_doc()
        del dl["owner"]
        self.assertEqual(rule_of(deadline_view, dl), "missing key")
        dl = deadline_doc()
        dl["schema_version"] = 2
        self.assertEqual(rule_of(deadline_view, dl), "schema_version")
        d = doc()
        d["funnel"]["offered"]["count"] = -1
        self.assertEqual(rule_of(deadline_view, deadline_doc(), d), "funnel count")


class TestDump(unittest.TestCase):
    def test_the_planted_pay_value_is_never_dumped_or_printed(self):
        self.assertIn(PAY, (DEAD / "deadline.json").read_text(encoding="utf-8"))  # control: it is in the input
        r = run_dump(DEAD)
        self.assertEqual(r.returncode, 0, r.stderr)
        m = json.loads(r.stdout)
        self.assertEqual(m["deadline_view"]["redacted"], 1)
        self.assertIsNone(m["deadline_view"]["targetOfferDate"]["label"])
        self.assertNotIn("1,000", r.stdout + r.stderr)
        self.assertNotIn("PLANTED-ROW-77", r.stdout)
        self.assertNotIn("PLANTED-UNDECLARED", r.stdout)

    def test_the_dump_carries_the_panels_and_the_deadline_view(self):
        m = json.loads(run_dump(DEAD).stdout)
        self.assertEqual(m["display"]["withheld"], doc()["display"]["withheld"])
        self.assertEqual(m["deadline_view"]["owner"], "Example owner")
        self.assertNotIn("offer_target", m["deadline_view"])
        self.assertIn("offer_target", m)

    def test_a_manifest_without_a_deadline_feed_dumps_no_deadline_view(self):
        r = run_dump(RAIL)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("deadline_view", json.loads(r.stdout))

    def test_a_refused_deadline_feed_refuses_the_dump_by_rule(self):
        import shutil
        import tempfile
        from pathlib import Path
        tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        shutil.copytree(DEAD, tmp / "e")
        bad = deadline_doc()
        bad["owner"] = {"x": PLANT}
        (tmp / "e" / "deadline.json").write_text(json.dumps(bad), encoding="utf-8")
        r = run_dump(tmp / "e")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")
        self.assertNotIn(PLANT, r.stderr)


class TestFixtureFolder(unittest.TestCase):
    def test_the_new_fixture_folder_holds_no_real_looking_name_or_year(self):
        # the planted values are marked, and the only year is 2099
        found = [f for f in support.name_scan(DEAD) if f[2] != "barred name"]
        self.assertEqual(found, [])
        shipped = support.name_scan(ROOT / "fixtures" / "export-jobs-deadline")
        self.assertEqual([f for f in shipped if f[2] != "barred name"], [])


if __name__ == "__main__":
    unittest.main()
