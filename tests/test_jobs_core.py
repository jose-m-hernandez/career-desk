"""The Jobs core view model. Every refusal test names the RULE and has a control that passes."""

import copy
import json
import os
import subprocess
import sys
import unittest

import support
from support import ROOT

from career_desk.contract import Refusal
from career_desk.jobs_core import build, clock_from, view_model
from career_desk.loader import ENV_VAR

CORE = support.UNRULED / "export-jobs-core"  # read straight by the view, and dumped past the intake checks
PLANT = "PLANTED-VALUE-9f3a"


def doc():
    return json.loads((CORE / "export.json").read_text(encoding="utf-8"))


def rule_of(d):
    with unittest.TestCase().assertRaises(Refusal) as ctx:
        view_model(d)
    assert PLANT not in str(ctx.exception)
    return ctx.exception.rule


def row(model, bucket, rid):
    found = [r for r in model["buckets"][bucket] if r["id"] == rid]
    assert len(found) == 1, (bucket, rid, found)
    return found[0]


class TestJobsCore(unittest.TestCase):
    def test_shape_and_counts(self):
        m = view_model(doc())
        self.assertEqual(list(m), ["buckets", "summary", "lastUpdated", "funnel", "applications", "rail", "jobs_funnel",
                                "offer_target", "work_search", "pinned_interviews", "pinned_interviews_note", "next_actor_note",
                                "unsent_applications", "unsent_applications_note", "display"])
        self.assertEqual({b: len(v) for b, v in m["buckets"].items()}, {"live": 5, "bench": 1, "watchlist": 1, "closed": 1})
        self.assertEqual({k: m["summary"][k] for k in ("total", "live", "bench", "applications")}, {"total": 8, "live": 5, "bench": 1, "applications": 5})
        self.assertEqual(len(m["applications"]), 5)

    def test_newest_application_per_role_wins(self):
        r = row(view_model(doc()), "live", "R-NEWEST")
        self.assertEqual((r["stage"], r["stage_at"], r["applied_date"]), ("technical", "2099-02-20", "2099-02-01"))
        self.assertEqual(r["status"], "technical 2099-02-20")
        # control: make the other row newer and it wins
        d = doc()
        d["applications"][0]["latest_stage_at"] = "2099-03-01"
        r = row(view_model(d), "live", "R-NEWEST")
        self.assertEqual((r["stage"], r["stage_at"]), ("applied", "2099-03-01"))

    def test_tie_goes_to_the_later_row(self):
        m = view_model(doc())
        self.assertEqual(row(m, "live", "R-TIE")["stage"], "hm_screen")  # app-4, later in file
        self.assertEqual([r["id"] for r in m["buckets"]["closed"]], ["R-GONE"])  # app-3 lost: not in closed
        # control: swap the two rows and the other one wins
        d = doc()
        d["applications"][2], d["applications"][3] = d["applications"][3], d["applications"][2]
        m = view_model(d)
        self.assertEqual([r["id"] for r in m["buckets"]["closed"]], ["R-TIE", "R-GONE"])
        self.assertEqual(row(m, "closed", "R-TIE")["stage"], "ghosted")

    def test_role_with_no_application_takes_bucket_from_state(self):
        m = view_model(doc())
        pursue = row(m, "live", "R-PURSUE")
        self.assertEqual((pursue["stage"], pursue["stage_at"], pursue["applied_date"], pursue["status"]), ("", "", "", "pursue"))
        self.assertEqual(row(m, "bench", "R-BENCH")["status"], "discovered")
        self.assertEqual(row(m, "watchlist", "R-WATCH")["status"], "watchlist")
        self.assertEqual(row(m, "closed", "R-GONE")["status"], "closed_posting_gone")

    def test_exception_needed_is_marked_and_only_that_one(self):
        m = view_model(doc())
        r = row(m, "live", "R-EXCEPTION")
        self.assertTrue(r["status"].endswith("exception_needed"))
        self.assertEqual(r["constraints"], ["exception_needed"])
        self.assertEqual(row(m, "live", "R-PURSUE")["constraints"], [])  # control
        self.assertIn("Live includes 1 role(s) marked Currently ineligible", m["summary"]["note"])

    def test_bad_bucket_refused_by_rule(self):
        view_model(doc())  # control
        d = doc()
        d["applications"][0]["bucket"] = PLANT
        self.assertEqual(rule_of(d), "bad bucket")

    def test_bad_pipeline_state_refused_by_rule(self):
        d = doc()
        d["roles_without_application"][0]["pipeline_state"] = PLANT
        self.assertEqual(rule_of(d), "bad pipeline_state")

    def test_bad_date_refused_by_rule(self):
        d = doc()
        d["applications"][0]["latest_stage_at"] = "2099-02-30"  # not a real day
        self.assertEqual(rule_of(d), "bad date")
        d = doc()
        d["roles_without_application"][0]["last_changed"] = PLANT
        self.assertEqual(rule_of(d), "bad date")
        d = doc()
        d["generated_at"] = PLANT
        self.assertEqual(rule_of(d), "bad date")
        d = doc()
        d["applications"][0]["latest_stage_at"] = "2099-02-10T09:30:00Z"  # control: a timed value is fine
        view_model(d)

    def test_count_mismatch_is_loud_not_a_quiet_number(self):
        d = doc()
        d["funnel"]["applied"]["count"] = 4  # five counted rows, the funnel says four
        self.assertEqual(rule_of(d), "count mismatch")
        d["funnel"]["applied"]["count"] = 5  # control: they agree
        self.assertEqual(view_model(d)["summary"]["applications"], 5)

    def test_an_uncounted_application_is_refused(self):
        # The summary count must equal the application row count:
        # refused by rule name, with no value in the message.
        d = doc()
        d["applications"][4]["counts_as_application"] = False
        d["funnel"]["applied"]["count"] = 4  # the funnel agrees with the counted rows: only the summary check can fire
        self.assertEqual(rule_of(d), "summary count")
        with self.assertRaises(Refusal) as ctx:
            view_model(d)
        self.assertNotIn(PLANT, str(ctx.exception))
        self.assertNotIn("4", str(ctx.exception))
        self.assertNotIn("5", str(ctx.exception))
        # control: all counted passes, and summary.applications equals the row count
        m = view_model(doc())
        self.assertEqual((m["summary"]["applications"], len(m["applications"])), (5, 5))

    def test_missing_key_refused_by_rule_name(self):
        for key in ("stage_buckets", "applications", "roles_without_application", "funnel", "generated_at"):
            d = doc()
            del d[key]
            self.assertEqual(rule_of(d), "missing key", key)
        d = doc()
        del d["funnel"]["applied"]
        self.assertEqual(rule_of(d), "missing key")
        d = doc()
        d["schema_version"] = 3
        self.assertEqual(rule_of(d), "schema_version")

    def test_nested_object_in_a_scalar_slot_refused(self):
        d = doc()
        d["applications"][0]["next_action"] = {"x": PLANT}
        self.assertEqual(rule_of(d), "scalar field")

    def test_declared_fields_only_and_absent_fields_stay_absent(self):
        d = doc()
        d["applications"][0]["undeclared_extra"] = PLANT
        del d["roles_without_application"][0]["priority"]
        m = view_model(d)
        self.assertNotIn("undeclared_extra", m["applications"][0])
        self.assertNotIn(PLANT, json.dumps(m))
        self.assertNotIn("priority", row(m, "live", "R-PURSUE"))  # absent in, absent out
        self.assertIn("priority", row(m, "live", "R-EXCEPTION"))

    def test_clock_is_the_exports_own_generated_at(self):
        m = view_model(doc())
        self.assertEqual(view_model(doc()), m)  # a rerun is identical
        self.assertEqual(m["lastUpdated"], "2099-02-20")  # the 2099-12-31 interview is after generated_at: skipped
        self.assertIn("the export was generated 2099-03-10.", m["summary"]["note"])
        d = doc()
        d["generated_at"] = "2099-12-31T23:00:00Z"  # move the clock: the future interview now counts
        self.assertEqual(view_model(d)["lastUpdated"], "2099-12-31")

    def test_no_record_dated_at_all_refused(self):
        d = doc()
        d["generated_at"] = "2099-01-01T00:00:00Z"  # before every record
        self.assertEqual(rule_of(d), "no dated record")

    def test_build_takes_the_clock_as_a_value(self):
        now = clock_from(doc())
        self.assertEqual(build(doc(), now), view_model(doc()))


class TestDump(unittest.TestCase):
    def run_dump(self, folder, extra_env=None):
        env = {k: v for k, v in os.environ.items() if k != ENV_VAR}
        env["PYTHONPATH"] = str(ROOT / "src")
        env.update(extra_env or {})
        return subprocess.run([*support.DESK_UNRULED, "dump"], capture_output=True, text=True, env=env, cwd=str(ROOT))

    def test_dump_prints_the_view_model_as_json_and_nothing_else(self):
        r = self.run_dump(CORE, {ENV_VAR: str(CORE)})
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertEqual(json.loads(r.stdout), view_model(doc()))
        self.assertNotIn("<html", r.stdout.lower())
        self.assertEqual(self.run_dump(CORE, {ENV_VAR: str(CORE)}).stdout, r.stdout)  # rerun identical

    def test_dump_refuses_without_the_variable_and_prints_no_json(self):
        r = self.run_dump(CORE)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")
        self.assertIn(ENV_VAR, r.stderr)

    def test_dump_refuses_a_refused_export_by_rule_without_a_value(self):
        import shutil
        import tempfile
        from pathlib import Path
        tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        shutil.copytree(CORE, tmp / "e")
        bad = doc()
        bad["applications"][0]["bucket"] = PLANT
        (tmp / "e" / "export.json").write_text(json.dumps(bad), encoding="utf-8")
        r = self.run_dump(CORE, {ENV_VAR: str(tmp / "e")})
        self.assertEqual((r.returncode, r.stdout), (2, ""))
        self.assertNotIn(PLANT, r.stderr)

    def test_dump_refuses_an_unreadable_stamp_on_any_feed_as_the_plain_read_does(self):
        import shutil
        import tempfile
        from pathlib import Path
        tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        env = {ENV_VAR: str(tmp / "e")}
        for i, name in enumerate(("export", "vocab")):
            with self.subTest(feed=name):
                shutil.copytree(CORE, tmp / "e", dirs_exist_ok=True)
                path = tmp / "e" / "manifest.json"
                manifest = json.loads(path.read_text(encoding="utf-8"))
                manifest["feeds"][i]["freshness"] = "2099-03-11T09:00:00Z"  # control: a valid stamp passes
                path.write_text(json.dumps(manifest), encoding="utf-8")
                self.assertEqual(self.run_dump(CORE, env).returncode, 0)
                manifest["feeds"][i]["freshness"] = "yesterday"
                path.write_text(json.dumps(manifest), encoding="utf-8")
                r = self.run_dump(CORE, env)
                line = f"refused: {name}: freshness\n"
                self.assertEqual((r.returncode, r.stdout, r.stderr), (2, "", line))
                plain = subprocess.run(support.DESK_UNRULED, capture_output=True, text=True,
                                       env=dict(os.environ, PYTHONPATH=str(ROOT / "src"), **env), cwd=str(ROOT))
                self.assertEqual((plain.returncode, plain.stderr), (2, line))

    def test_dump_refuses_a_missing_or_empty_stamp_as_the_plain_read_does(self):
        import shutil
        import tempfile
        from pathlib import Path
        tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        env = {ENV_VAR: str(tmp / "e")}
        shutil.copytree(CORE, tmp / "e")
        (tmp / "e" / "trail-A0001.csv").write_text("", encoding="utf-8")
        path = tmp / "e" / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        row = {"name": "trail", "file": "trail-A0001.csv", "schema": "trail", "application_id": "A0001",
               "freshness": "2099-03-10T09:00:00Z"}
        manifest["feeds"].append(row)
        path.write_text(json.dumps(manifest), encoding="utf-8")
        r = self.run_dump(CORE, env)
        self.assertEqual(r.returncode, 0, r.stderr)  # control: a valid stamp passes
        def both_refuse(line):
            path.write_text(json.dumps(manifest), encoding="utf-8")
            r = self.run_dump(CORE, env)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (2, "", line))
            plain = subprocess.run(support.DESK_UNRULED, capture_output=True, text=True,
                                   env=dict(os.environ, PYTHONPATH=str(ROOT / "src"), **env), cwd=str(ROOT))
            self.assertEqual((plain.returncode, plain.stderr), (2, line))

        for case in ("empty", "absent"):
            with self.subTest(stamp=case):
                if case == "empty":
                    row["freshness"] = ""
                else:
                    del row["freshness"]
                both_refuse("refused: trail: freshness\n")
        with self.subTest(feed="vocab"):  # an empty stamp there refuses the export feed too
            row["freshness"] = "2099-03-10T09:00:00Z"
            manifest["feeds"][1]["freshness"] = ""
            both_refuse("refused: export: vocab feed\n")

    def test_fixture_folder_passes_the_name_scan(self):
        self.assertEqual(support.name_scan(CORE), [])
        self.assertEqual(support.name_scan(ROOT / "fixtures" / "export-jobs-core"), [])


if __name__ == "__main__":
    unittest.main()
