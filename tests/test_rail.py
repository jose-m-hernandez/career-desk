"""The rail and the jobs_funnel view model. Every refusal names the RULE, never a value, and has a control."""

import copy
import json
import os
import subprocess
import sys
import unittest

import support
from support import ROOT

from career_desk.contract import Refusal
from career_desk.jobs_core import view_model
from career_desk.loader import ENV_VAR

RAIL = support.UNRULED / "export-jobs-rail"  # read straight by the view, and dumped past the intake checks
SHIPPED = ROOT / "fixtures" / "export-jobs-rail"
PLANT = "PLANTED-VALUE-9f3a"


def doc():
    return json.loads((RAIL / "export.json").read_text(encoding="utf-8"))


def rail(d):
    return {c["key"]: c for c in view_model(d)["rail"]}


def exits(col):
    return {e["key"]: e["count"] for e in col["exits"]}


def rule_of(d):
    with unittest.TestCase().assertRaises(Refusal) as ctx:
        view_model(d)
    assert PLANT not in str(ctx.exception)
    return ctx.exception.rule


def older_form(d):
    """An export from before reached_stage, closed_as and the split funnel counts."""
    for a in d["applications"]:
        a.pop("reached_stage")
        a.pop("closed_as")
    for k in ("sighted", "offered", "accepted"):
        d["funnel"].pop(k)
    return d


class TestRail(unittest.TestCase):
    def test_six_columns_in_order_with_their_counts(self):
        m = view_model(doc())
        self.assertEqual([c["key"] for c in m["rail"]], ["sighted", "pursuing", "applied", "interviewed", "offered", "signed"])
        c = rail(doc())
        # Sighted, Applied, Interviewed, Offered, Signed: the export's funnel verbatim
        self.assertEqual([c[k]["count"] for k in ("sighted", "applied", "interviewed", "offered", "signed")], [3, 8, 2, 1, 1])
        self.assertEqual(c["sighted"]["sightings"], 5)
        # Pursuing: 3 roles in a pursue state + 7 distinct roles with an application (the all-counted fixture has eight application rows; one role has two)
        self.assertEqual((c["pursuing"]["count"], c["pursuing"]["parts"]), (10, {"ready": 2, "blocked": 1, "applied_roles": 7}))

    def test_exits_left_of_applied_come_from_roles_with_no_application(self):
        c = rail(doc())
        self.assertEqual(exits(c["sighted"]), {"parked": 2, "closed": 3})
        self.assertEqual(c["sighted"]["exits"][0]["parts"], {"bench": 1, "watchlist": 1})
        self.assertEqual(exits(c["pursuing"]), {"blocked": 1})

    def test_one_exit_lands_under_each_column_by_furthest_stage_reached(self):
        c = rail(doc())
        self.assertEqual(exits(c["applied"]), {"open": 3, "ghosted": 1, "rejected": 0, "withdrawn": 0, "declined_by_owner": 0})  # resume_to_recruiter folds into applied
        self.assertEqual(exits(c["interviewed"]), {"rejected": 2})  # hm_screen and onsite
        self.assertEqual(exits(c["offered"]), {"withdrawn": 1})
        self.assertEqual(exits(c["signed"]), {"declined_by_owner": 1})

    def test_ghosted_is_its_own_exit_with_its_own_note(self):
        g = rail(doc())["applied"]["exits"][1]
        self.assertEqual((g["key"], g["label"], g["kind"]), ("ghosted", "No reply", "closed"))
        self.assertIn("not a rejection", g["note"])

    def test_column_follows_the_stage_map_not_the_stage_name(self):
        d = doc()
        # control above: onsite sits under interviewed. Move that application's furthest stage to offer and it moves.
        for a in d["applications"]:
            if a["application_id"] == "app-7":
                a["reached_stage"] = "offer"
        c = rail(d)
        self.assertEqual(exits(c["interviewed"]), {"rejected": 1})
        self.assertEqual(exits(c["offered"]), {"withdrawn": 1, "rejected": 1})

    def test_older_form_without_reached_stage_uses_the_caveated_exits(self):
        c = rail(older_form(doc()))
        self.assertEqual(list(exits(c["applied"])), ["open", "ghosted", "rejected", "withdrawn", "declined_by_owner"])
        # counts come from latest_stage here, and rejected from the funnel's own rejections count
        self.assertEqual(exits(c["applied"]), {"open": 3, "ghosted": 1, "rejected": 2, "withdrawn": 1, "declined_by_owner": 1})
        self.assertEqual(c["interviewed"]["exits"], [])
        self.assertIn("needs", c["interviewed"])
        self.assertEqual(c["sighted"]["sightings"], None)
        self.assertIn("needs", c["sighted"])
        # offered and accepted unsplit: the count is funnel.offers, signed is unknown unless zero
        self.assertEqual((c["offered"]["count"], c["signed"]["count"]), (2, None))
        d = older_form(doc())
        d["funnel"]["offers"]["count"] = 0
        self.assertEqual(rail(d)["signed"]["count"], 0)

    def test_one_application_missing_reached_stage_drops_the_whole_rail_to_the_older_form(self):
        d = doc()
        del d["applications"][0]["reached_stage"]  # an open one, so the funnel does not refuse
        self.assertIn("needs", rail(d)["interviewed"])

    def test_funnel_counts_must_be_whole_numbers_not_quiet_zeros(self):
        self.assertEqual(rail(doc())["interviewed"]["count"], 2)  # control
        d = doc()
        d["funnel"]["interviews"]["count"] = -1
        self.assertEqual(rule_of(d), "funnel count")
        d = doc()
        del d["funnel"]["rejections"]
        self.assertEqual(rule_of(d), "funnel count")

    def test_unknown_reached_stage_fails_loudly_by_rule(self):
        view_model(doc())  # control
        d = doc()
        d["applications"][2]["reached_stage"] = PLANT
        self.assertEqual(rule_of(d), "unknown reached_stage")

    def test_unknown_closed_as_fails_loudly_by_rule(self):
        d = doc()
        d["applications"][2]["closed_as"] = PLANT
        self.assertEqual(rule_of(d), "unknown closed_as")


class TestJobsFunnel(unittest.TestCase):
    def jf(self, d=None):
        return view_model(d or doc())["jobs_funnel"]

    def test_shape_and_sender_figures_pass_through(self):
        j = self.jf()
        self.assertEqual(list(j), ["as_of", "days_since_basis", "roles_funnel", "roles_funnel_note", "pursue_now", "exception_needed",
                                   "live_applications", "eligible_live", "summary_note", "live_count", "live_by_stage", "live", "exits", "needs"])
        self.assertEqual((j["as_of"], j["days_since_basis"], j["needs"]), ("2099-03-10", "export generated_at date", []))
        self.assertEqual([j[k] for k in ("pursue_now", "exception_needed", "live_applications", "eligible_live")], [2, 1, 2, 2])
        self.assertEqual((j["live_count"], j["live_by_stage"]), (3, {"applied": 2, "technical": 1}))

    def test_age_is_calendar_days_from_the_exports_own_generated_at(self):
        j = self.jf()
        self.assertEqual({x["application_id"]: x["days_since_last_event"] for x in j["live"]}, {"app-1": 2, "app-2": 0, "app-8": 9})
        self.assertEqual(j["live"][0]["last_event_at"], "2099-03-08")
        # the clock is the export: move generated_at 10 days on and every age moves 10
        d = doc()
        d["generated_at"] = "2099-03-20T09:00:00Z"
        self.assertEqual([x["days_since_last_event"] for x in self.jf(d)["live"]], [12, 10, 19])

    def test_age_counts_the_written_day_not_elapsed_hours(self):
        d = doc()
        d["generated_at"] = "2099-03-10T00:30:00Z"
        d["applications"][0]["latest_stage_at"] = "2099-03-09T23:00:00Z"
        d["applications"][1]["latest_stage_at"] = "2099-03-10T00:10:00Z"
        self.assertEqual([x["days_since_last_event"] for x in self.jf(d)["live"]], [1, 0, 9])

    def test_age_is_stable_on_rerun(self):
        a, b = json.dumps(view_model(doc()), sort_keys=True), json.dumps(view_model(doc()), sort_keys=True)
        self.assertEqual(a, b)
        # and the run date is not an input: the dump of the same folder, run twice, prints the same bytes
        env = {k: v for k, v in os.environ.items() if k != ENV_VAR}
        env.update(PYTHONPATH=str(ROOT / "src"), **{ENV_VAR: str(RAIL)})
        runs = [subprocess.run([*support.DESK_UNRULED, "dump"], capture_output=True, text=True, env=env, cwd=str(ROOT)) for _ in range(2)]
        self.assertEqual([r.returncode for r in runs], [0, 0])
        self.assertEqual(runs[0].stdout, runs[1].stdout)
        self.assertEqual(json.loads(runs[0].stdout), view_model(doc()))

    def test_exits_by_outcome_and_furthest_stage(self):
        self.assertEqual(self.jf()["exits"], {"ghosted": {"resume_to_recruiter": 1}, "rejected": {"hm_screen": 1, "onsite": 1},
                                              "withdrawn": {"offer": 1}, "declined_by_owner": {"accepted": 1}})

    def test_closed_application_without_reached_stage_fails_loudly_by_rule(self):
        self.jf()  # control
        d = doc()
        del d["applications"][2]["reached_stage"]  # the rail drops to its older form; the funnel refuses
        self.assertEqual(rule_of(d), "no reached_stage")
        d = doc()
        d["applications"][2]["reached_stage"] = ""  # present but empty: the rail's stage map refuses it first
        self.assertEqual(rule_of(d), "unknown reached_stage")

    def test_an_open_application_may_lack_reached_stage(self):
        d = doc()
        del d["applications"][0]["reached_stage"]
        self.assertEqual(self.jf(d)["live_count"], 3)

    def test_live_application_refusals_by_rule(self):
        for key, value, rule in (("latest_stage_at", "2099-04-01", "live event after export date"),
                                 ("latest_stage_at", "", "bad date"),
                                 ("channel_group", PLANT, "bad channel_group"),
                                 ("next_actor", None, "no next_actor")):
            d = doc()
            d["applications"][0][key] = value
            self.assertEqual(rule_of(d), rule, key)

    def test_missing_generated_at_or_summary_figure_refused_by_rule(self):
        d = doc()
        del d["generated_at"]
        self.assertEqual(rule_of(d), "missing key")
        d = doc()
        d["summary"]["eligible_live"] = None
        self.assertEqual(rule_of(d), "missing key")
        d = doc()
        del d["roles_funnel"]
        self.assertEqual(rule_of(d), "missing key")

    def test_absent_fields_stay_absent_and_channel_is_null(self):
        d = doc()
        del d["applications"][0]["channel"]
        del d["applications"][0]["next_action"]
        row = self.jf(d)["live"][0]
        self.assertIsNone(row["channel"])
        self.assertNotIn("next_action", row)


class TestFixture(unittest.TestCase):
    def test_fixture_folder_passes_the_name_scan(self):
        self.assertEqual(support.name_scan(RAIL), [])
        self.assertEqual(support.name_scan(SHIPPED), [])

    def test_fixture_folder_is_a_valid_export(self):
        from career_desk.loader import read_export
        os.environ[ENV_VAR] = str(SHIPPED)
        self.addCleanup(os.environ.pop, ENV_VAR, None)
        _, entries = read_export()
        self.assertEqual([e.state for e in entries], ["ok", "ok"])


if __name__ == "__main__":
    unittest.main()
