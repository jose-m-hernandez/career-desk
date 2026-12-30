"""Contract version 2 (career_desk: intake.py, loader.py, desk.py). Invented data only.

fixtures/export-v2 is the sample whose feeds agree; export-v2-faults is the same with a
steps entry and a pinned interview that match no index row and a counts block whose parts
do not make its total. Each refusal starts from a copy of the agreeing sample and changes
one thing.
"""

import datetime
import json
import re
import unittest

import support
from support import PLANT, ROOT, ExportCase, run_desk

from career_desk import intake, words
from career_desk.loader import read_export
from career_desk.page import build_page

NOW = datetime.datetime(2099, 3, 12, 12, 0)

AGREES = ROOT / "fixtures" / "export-v2"
APP = ("applications", 0)
UNSENT = ("unsent_applications", 0)


class V2Case(ExportCase):
    def setUp(self):
        super().setUp()
        support.use_fixture(self.export, "export-v2")

    def change(self, file, path, value):
        """doc[path[0]]...[path[-1]] = value in one JSON file of the copy."""
        target = self.export / file
        doc = json.loads(target.read_text(encoding="utf-8"))
        node = doc
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value
        target.write_text(json.dumps(doc), encoding="utf-8")

    def rule(self, file):
        """The broken rule of the feed read from this file, or None when it reads."""
        _, entries = read_export(self.env())
        return next(e for e in entries if e.file == file).rule

    def refused(self, file, path, value, rule):
        with self.subTest(file=file, path=path, value=value):
            shipped = (self.export / file).read_text(encoding="utf-8")
            self.change(file, path, value)
            self.assertEqual(self.rule(file), rule)
            (self.export / file).write_text(shipped, encoding="utf-8")


class TestAgreeingAndFaults(unittest.TestCase):
    def test_the_agreeing_sample_has_no_fault(self):
        run = run_desk(AGREES)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        self.assertNotIn("fault:", run.stdout)
        self.assertEqual(json.loads(run_desk(AGREES, "dump").stdout)["faults"], [])

    def test_both_faults_are_stated_and_nothing_is_refused(self):
        run = run_desk(ROOT / "fixtures" / "export-v2-faults")
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        self.assertEqual([x for x in run.stdout.splitlines() if x.startswith("fault:")], [
            "fault: application-steps: 1 row matches no application",
            "fault: export: 1 row matches no application",
            "fault: counts do not add up: direct + via recruiter + other is 4, applied total is 3",
        ])
        for unmatched_id in ("A7390", "R5150"):
            self.assertNotIn(unmatched_id, run.stdout)


class TestVersionOne(ExportCase):
    def test_a_version_1_export_says_nothing_of_version_2(self):
        support.use_fixture(self.export, "export-steps")
        run = run_desk(self.export, "dump")
        self.assertEqual(run.returncode, 0, run.stderr)
        model = json.loads(run.stdout)
        self.assertNotIn("counts", model)
        self.assertNotIn("faults", model)
        self.assertNotIn("of", model["application_steps"][0])

    def test_a_version_2_field_in_a_version_1_export_is_refused(self):
        support.use_fixture(self.export, "export-steps")
        path = self.export / "export.json"
        shipped = path.read_text(encoding="utf-8")
        for key, value, rule in (("counts", {}, "unexpected key"), ("schema_version", 2, "schema_version")):
            with self.subTest(key):
                path.write_text(json.dumps(dict(json.loads(shipped), **{key: value})), encoding="utf-8")
                _, entries = read_export(self.env())
                self.assertEqual(next(e for e in entries if e.name == "export").rule, rule)


class TestManifest(V2Case):
    def test_an_unknown_version_refuses_the_manifest(self):
        for bad in (3, 0, True, "2", 2.0, PLANT):
            with self.subTest(bad=bad):
                self.change("manifest.json", ("schema_version",), bad)
                run = run_desk(self.export)
                # the whole line: any other refusal of this folder also exits 2
                self.assertEqual((run.returncode, run.stderr), (2, "refused: manifest.json has a schema_version the "
                                                                   "Desk does not know; ask for a fresh export\n"))

    def test_a_trail_row_names_one_id(self):
        self.change("manifest.json", ("feeds", 6, "application_id"), "A4071")  # beside its role_id
        self.assertEqual(self.rule("trail-R2915.csv"), "manifest row")


class TestMissingKeyBehindAnotherFault(V2Case):
    def test_a_version_2_key_is_still_named(self):
        path = self.export / "export.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        del doc["counts"]  # only version 2's key list has it
        path.write_text(json.dumps(doc), encoding="utf-8")
        support.edit_row(self.export, 1, freshness="")  # row 1 is the export
        run = run_desk(self.export, "render", "--out", str(self.tmp / "out"))
        self.assertEqual((run.returncode, run.stderr), (2, "refused: export: counts: missing key in export.json\n"))

    def test_a_long_integer_does_not_hide_it(self):
        # It can fail only on a Python that limits the digits of an integer.
        path = self.export / "export.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        del doc["counts"]
        doc["summary"]["pursue_now"] = "LONG"
        # Put in as text: the same limit stops json.dumps writing an int this long.
        path.write_text(json.dumps(doc).replace('"LONG"', "9" * 5000), encoding="utf-8")
        run = run_desk(self.export, "render", "--out", str(self.tmp / "out"))
        self.assertEqual((run.returncode, run.stderr), (2, "refused: export: counts: missing key in export.json\n"))


class TestClosedValues(V2Case):
    def test_next_actor(self):
        for path in (APP + ("next_actor",), UNSENT + ("next_actor",)):
            for bad in ("", "me", "Them", None):
                self.refused("export.json", path, bad, "enum")

    def test_the_date_written(self):
        self.refused("export.json", APP + ("next_action_written",), "", "written date")
        self.refused("export.json", APP + ("next_action_written",), "soon", "date")
        self.refused("export.json", ("applications", 2, "next_action_written"), "2099-03-01", "written date")

    def test_funnel_stage_names(self):
        row = ("roles_funnel", 0, "key")
        for bad in ("", "signed", "found"):
            self.refused("export.json", row, bad, "enum")
        self.refused("export.json", row, "applied", "repeated stage")

    def test_references(self):
        self.refused("export.json", ("interviews", 0, "role_id"), "R0382", "one id")
        self.refused("export.json", ("pinned_interviews", 0, "application_id"), "", "one id")
        self.refused("export.json", UNSENT + ("role_id",), "", "id")

    def test_counts(self):
        self.refused("export.json", ("counts", "applied", "other"), -1, "range")
        self.refused("export.json", ("counts", "live"), "2", "type")
        self.refused("export.json", ("counts", "extra"), 1, "unexpected key")

    def test_steps(self):
        entry = ("applications", 1)
        self.refused("application-steps.json", entry + ("steps", 0, "state"), "blocked", "step state")
        self.refused("application-steps.json", entry + ("send", "resume_version"), "", "sent version")
        self.refused("application-steps.json", entry + ("send", "resume_version"), "v0", "sent version")
        self.refused("application-steps.json", entry + ("send", "resume_version"), "v1000", "sent version")
        self.refused("application-steps.json", entry + ("send", "resume_version"), "v999", None)  # the last accepted
        self.refused("application-steps.json", ("applications", 0, "send", "resume_version"), "v1", "sent version")
        doc = json.loads((self.export / "application-steps.json").read_text(encoding="utf-8"))
        self.refused("application-steps.json", entry + ("steps",), doc["applications"][1]["steps"][1:], "missing step")

    def test_steps_one_id_and_a_sent_entry(self):
        doc = json.loads((self.export / "application-steps.json").read_text(encoding="utf-8"))
        apps = doc["applications"]
        sent = next(a for a in apps if a["application_id"] == "A0382")
        unsent = dict(sent, application_id="", role_id="A0382",
                      send={"state": "not sent", "on": "", "resume_version": ""})
        self.refused("application-steps.json", ("applications",), apps + [unsent], "repeated id")
        by_role = dict(sent, application_id="", role_id="R0382")
        self.refused("application-steps.json", ("applications", apps.index(sent)), by_role, "sent id")

    def test_a_latest_version_stops_at_v999(self):
        for kind in ("resume", "letter"):
            path = ("applications", 1, "versions", kind, "latest")
            self.refused("application-steps.json", path, "v1000", "latest version")
            self.refused("application-steps.json", path, "v999", None)  # the last accepted
        support.use_fixture(self.export, "export-steps")  # version 1 takes any length, as before
        self.refused("application-steps.json", ("applications", 1, "versions", "resume", "latest"), "v1000", None)

    def test_an_entry_by_role_cannot_name_a_sent_role(self):
        self.assertIsNone(self.rule("application-steps.json"))  # control: R2915 is not sent
        self.change("application-steps.json", ("applications", 0, "role_id"), "R0382")  # both its rows are sent
        line = "refused: application-steps: entry 1: applications[].role_id: sent role\n"  # no id in it
        for args in ((), ("dump",)):
            with self.subTest(args=args):
                run = run_desk(self.export, *args)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (2, "", line))

    def test_the_index(self):
        path = self.export / "applications-index.csv"
        shipped = path.read_text(encoding="utf-8")
        for old, new, rule in (("R2915,,", "R0382,,", "unsent role"), ("R4071,A4071", "R4071,A0382", "id"),
                               ("R4071,A4071", "R4071,R2915", "id"), ("R4071,A4071", ",A4071", "id")):
            with self.subTest(new=new):
                path.write_text(shipped.replace(old, new, 1), encoding="utf-8")
                self.assertEqual(self.rule("applications-index.csv"), rule)


class TestCurrentlyIneligible(V2Case):
    """The names a role with no application may carry, in either version, and the folded list that shows them."""

    ROW = ("roles_without_application", 0)

    def listed(self):
        runs, page = support.three_commands(self, self.export, self.tmp / "out")
        self.assertEqual([r.returncode for r in runs], [0, 0, 0], [r.stderr for r in runs])
        return support.panel(page, "Jobs: currently ineligible")

    def test_a_named_role_is_listed(self):
        """Red if version 2 refuses company or role on such a row, the view model drops either, or no list is drawn."""
        self.change("export.json", self.ROW, {"pipeline_state": "exception_needed", "last_changed": "2099-03-07",
                                              "company": "Example Instruments", "role": "Calibration Planner"})
        text = self.listed()
        self.assertIn("<summary>Currently ineligible (1)</summary>", text)
        fold = text[text.index("<details>"):text.index("</details>")]
        self.assertIn("<td><bdi>Example Instruments</bdi></td><td><bdi>Calibration Planner</bdi></td>", fold)

    def test_none_reads_as_zero(self):
        """Red if a role in another state is listed, or the empty list loses its count or its sentence."""
        text = self.listed()  # the sample's one role with no application is to pursue
        self.assertIn("<summary>Currently ineligible (0)</summary>", text)
        self.assertIn('<p class="quiet">No role in this export is marked Currently ineligible.</p>', text)
        self.assertNotIn("<table", text)

    def test_a_named_role_is_listed_from_version_1(self):
        """Red if version 1 refuses company or role on such a row, or the view model drops either there."""
        support.use_fixture(self.export, "export-steps")  # its one role with no application is to pursue
        self.change("export.json", self.ROW, {"pipeline_state": "exception_needed", "last_changed": "2099-03-07",
                                              "company": "Example Instruments", "role": "Calibration Planner"})
        text = self.listed()
        self.assertIn("<summary>Currently ineligible (1)</summary>", text)
        self.assertIn("<td><bdi>Example Instruments</bdi></td><td><bdi>Calibration Planner</bdi></td>", text)

    def test_a_third_key_is_refused(self):
        """Red if either version's row stops being closed."""
        for fixture in ("export-v2", "export-steps"):
            support.use_fixture(self.export, fixture)
            self.assertIsNone(self.rule("export.json"))  # control
            self.refused("export.json", self.ROW + ("location",), "Example City", "unexpected key")

    def test_a_value_that_is_not_a_name_is_refused(self):
        """Red if company or role is taken unchecked, or checked as anything looser than a name."""
        for fixture in ("export-v2", "export-steps"):
            support.use_fixture(self.export, fixture)
            for key in ("company", "role"):
                for bad in (7, None, ["Example Instruments"], "Example: Instruments"):
                    self.refused("export.json", self.ROW + (key,), bad, "name label")


class TestFixedWords(V2Case):
    """Interview kind, status and medium, send state and priority: one word of a list, or empty."""

    def page(self):
        runs, page = support.three_commands(self, self.export, self.tmp / "out")
        self.assertEqual([r.returncode for r in runs], [0, 0, 0])
        return page

    def panel(self, page, title):
        """The text of the cells of one panel's last table, row by row, its head first."""
        section = next(s for s in page.split("<section")[1:] if title in s)
        return [re.sub(r"<[^>]+>", "|", row) for row in section.split("<tr")[1:]]

    def test_the_page_shows_the_words(self):
        page = self.page()
        interview = self.panel(page, "Jobs: pinned interviews")[-1]
        for shown in ("Hiring manager call", "Scheduled", "Video"):
            self.assertIn("|%s|" % shown, interview)
        self.assertIn("|Ready to send|", self.panel(page, "Jobs: unsent applications")[-1])
        live = self.panel(page, "Jobs: funnel and live applications")
        self.assertTrue(any("|Priority|" in row for row in live))
        self.assertEqual([sum("|%s|" % rank in row for row in live) for rank in ("P1", "P2", "P3")], [1, 1, 0])  # P3 is closed

    def test_every_word_of_every_list_has_page_words(self):
        for names, shown in ((intake._INTERVIEW_KINDS, words.INTERVIEW_KIND_WORDS),
                             (intake._INTERVIEW_STATUSES, words.INTERVIEW_STATUS_WORDS),
                             (intake._MEDIA, words.MEDIUM_WORDS), (intake._SEND_STATES, words.SEND_STATE_WORDS)):
            self.assertEqual(names.split("|"), list(shown))

    def test_empty_words_read_as_a_dash_and_no_priority_means_no_column(self):
        """What a sender that leaves the five fields shut writes: the page it had before they opened."""
        for name in ("kind", "status", "medium"):
            self.change("export.json", ("pinned_interviews", 0, name), "")
        self.change("export.json", UNSENT + ("send_state",), "")
        target = self.export / "export.json"
        doc = json.loads(target.read_text(encoding="utf-8"))
        for app in doc["applications"]:
            del app["priority"]
        target.write_text(json.dumps(doc), encoding="utf-8")
        page = self.page()
        self.assertNotIn(">Priority<", page)
        for shown in ("Hiring manager call", "Video", "Ready to send"):
            self.assertNotIn(shown, "".join(self.panel(page, "Jobs: pinned interviews")
                                           + self.panel(page, "Jobs: unsent applications")))

    def test_version_2_refuses_a_word_off_the_list(self):
        for path, near in ((("pinned_interviews", 0, "kind"), "offer"), (("pinned_interviews", 0, "status"), "held"),
                           (("pinned_interviews", 0, "medium"), "email"), (UNSENT + ("send_state",), "sent"),
                           (APP + ("priority",), "P4")):
            for bad in (near, "Example Person", None):
                self.refused("export.json", path, bad, "enum")


class TestFaults(V2Case):
    def test_a_row_with_no_match_is_counted_and_not_named(self):
        self.change("export.json", UNSENT + ("role_id",), "R9999")
        run = run_desk(self.export)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("fault: export: 1 row matches no application", run.stdout)
        self.assertNotIn("R9999", run.stdout)

    def orphan_trail(self, old, new, key):
        """Rename the trail of this id to an id the index does not have."""
        (self.export / f"trail-{old}.csv").rename(self.export / f"trail-{new}.csv")
        path = self.export / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        next(f for f in data["feeds"] if f.get(key) == old).update({key: new, "file": f"trail-{new}.csv"})
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_an_unmatched_trail_is_a_fault_not_a_refusal(self):
        for old, new, key, words in (("A0382", "A9999", "application_id", "trail: 2 rows match no application"),
                                     ("R2915", "R9999", "role_id", "trail: 1 row matches no application")):
            with self.subTest(key=key):
                support.use_fixture(self.export, "export-v2")
                self.orphan_trail(old, new, key)
                runs, page = support.three_commands(self, self.export, self.tmp / "out")
                self.assertEqual([r.returncode for r in runs], [0, 0, 0])
                self.assertIn(f"fault: {words}", runs[0].stdout)
                for text in (page, *(r.stdout + r.stderr for r in runs)):
                    self.assertNotIn(new, text)

    def test_an_unmatched_trail_with_no_row_is_still_said(self):
        self.orphan_trail("A0382", "A9999", "application_id")
        path = self.export / "trail-A9999.csv"
        path.write_text(path.read_text(encoding="utf-8").splitlines()[0] + "\n", encoding="utf-8")
        run = run_desk(self.export)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("fault: trail: 1 empty file matches no application", run.stdout)

    def test_an_unmatched_id_is_in_no_output(self):
        support.use_fixture(self.export, "export-v2-faults")
        runs, page = support.three_commands(self, self.export, self.tmp / "out")
        self.assertEqual([r.returncode for r in runs], [0, 0, 0])
        self.assertEqual(json.loads(runs[2].stdout)["pinned_interviews"][1]["role_id"], "not in the index")
        for text in (page, *(r.stdout + r.stderr for r in runs)):
            for unmatched_id in ("A7390", "R5150"):
                self.assertNotIn(unmatched_id, text)

    def test_with_no_index_read_no_id_is_shown(self):
        support.use_fixture(self.export, "export-v2-faults")
        path = self.export / "applications-index.csv"
        path.write_text(path.read_text(encoding="utf-8").replace("2099-03-01", "soon"), encoding="utf-8")

        def no_id(runs, page):
            for text in (page, *(r.stdout + r.stderr for r in runs)):
                for any_id in ("R5150", "A4071", "R4071", "A0382", "R0382", "R2915"):
                    self.assertNotIn(any_id, text)

        runs, page = support.three_commands(self, self.export, self.tmp / "out")
        self.assertIn("not checked", page)
        self.assertEqual((runs[2].returncode, runs[2].stdout), (2, ""))
        no_id(runs, page)

        manifest = self.export / "manifest.json"  # with no index listed, dump prints and shows no id
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["feeds"] = [f for f in data["feeds"] if f["file"] != path.name]
        manifest.write_text(json.dumps(data), encoding="utf-8")
        support.move_out(self.export, path.name)
        runs, page = support.three_commands(self, self.export, self.tmp / "out")
        self.assertIn('"not checked"', runs[2].stdout)
        no_id(runs, page)

    def test_each_id_matches_its_own_kind(self):
        export = self.export / "export.json"
        shipped = export.read_text(encoding="utf-8")
        doc = json.loads(shipped)
        doc["applications"][0]["application_id"] = "R2915"  # the unsent row's role id
        doc["unsent_applications"][0].update(next_action="", next_action_date="", next_action_written="")
        export.write_text(json.dumps(doc), encoding="utf-8")
        runs, page = support.three_commands(self, self.export, self.tmp / "out")
        self.assertEqual([r.returncode for r in runs], [0, 0, 0])
        # R2915's row has nothing of its own to say, so it must not take the other application's action.
        row = next(x for x in support.panel(page, "Applications").split("<tr")
                   if 'class="mono">R2915<' in x)
        self.assertIn("no next step", row)
        self.assertNotIn("Send a follow-up note", row)
        live = next(x for x in support.panel(page, "Jobs: funnel and live applications").split("<tr")
                    if "Send a follow-up note" in x)
        self.assertIn("not in the index", live)

        doc = json.loads(shipped)
        doc["unsent_applications"][0]["role_id"] = "A4071"  # an application id
        export.write_text(json.dumps(doc), encoding="utf-8")
        _, page = support.three_commands(self, self.export, self.tmp / "out")
        row = next(x for x in support.panel(page, "Applications").split("<tr")
                   if 'class="mono">A4071<' in x)
        self.assertNotIn("Send the application", row)

    def test_each_sum_that_fails_is_said(self):
        for path, value, words in (
                (("counts", "reached", "onsite"), 4, "reached final round is 4, above applied total (3)"),
                (("counts", "accepted"), 1, "accepted is 1, above offered (0)"),
                (("counts", "not_sent"), 2, "not sent is 2, unsent application rows is 1")):
            with self.subTest(path=path):
                shipped = (self.export / "export.json").read_text(encoding="utf-8")
                self.change("export.json", path, value)
                self.assertIn(words, run_desk(self.export).stdout)
                (self.export / "export.json").write_text(shipped, encoding="utf-8")


class TestAnIndexWhoseStampDoesNotRead(V2Case):
    """Fault (a): an index the page refuses for its stamp is not read by the join either.

    The shipped stamp is the control: the index reads, so an empty trail for an id it does not
    list is counted in Sources. With the stamp unreadable, the trail is refused as unknown, as it
    is with no index at all, and Sources does not count it.
    """

    def setUp(self):
        super().setUp()
        path = self.export / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["feeds"].append({"name": "trail-A9999", "file": "trail-A9999.csv", "schema": "trail",
                              "application_id": "A9999", "freshness": "2099-03-10T09:00:00Z"})
        path.write_text(json.dumps(data), encoding="utf-8")
        (self.export / "trail-A9999.csv").write_text("id,when,kind,evidence,sha256,corrects\n", encoding="utf-8")

    def page(self):
        return build_page(self.env(), support.SCHEMA_DIR, NOW)[0]

    def test_a_refused_stamp_joins_no_index_row(self):
        self.assertIsNone(self.rule("trail-A9999.csv"))  # control: the index reads, so the trail is an orphan
        self.assertIn("trail: 1 empty file matches no application", self.page())
        support.edit_row(self.export, 0, freshness="yesterday")  # row 0 is the index
        self.assertIn('rule <span class="mono">freshness</span>', self.page())  # control: the index is refused
        self.assertNotIn("empty file matches", self.page())
        self.assertEqual(self.rule("trail-A9999.csv"), "unknown application_id")


class TestTwoIndexFeeds(V2Case):
    """Fault (b): a view takes one applications index. With two named, both are refused and the page says so."""

    def test_both_index_entries_are_refused_and_named(self):
        path = self.export / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["feeds"].append(dict(data["feeds"][0], name="applications-index-again"))
        path.write_text(json.dumps(data), encoding="utf-8")
        line = "refused: the manifest names more than one applications-index feed; ask for a fresh export\n"
        run = run_desk(self.export, "render", "--out", str(self.tmp / "out"))
        self.assertEqual((run.returncode, run.stderr), (2, line))
        _, entries = read_export(self.env())
        index = [e for e in entries if e.schema == "applications-index"]
        self.assertEqual([(e.state, e.rule) for e in index], [("refused", "applications-index feed")] * 2)
        shown = support.panel(build_page(self.env(), support.SCHEMA_DIR, NOW)[0], "Applications")
        self.assertIn("Refused.", shown)
        self.assertNotIn("<table", shown)


if __name__ == "__main__":
    unittest.main()
