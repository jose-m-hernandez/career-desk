"""The first slice: Due, application order and words, sources, the render clock, counts and unmatched rows.

Invented data only (fixtures/export-steps/ and fixtures/export-disagree/).
"""

import datetime
import json
import os
import re
import shutil
import time
import unittest
import zoneinfo
from unittest import mock

import support
from support import ExportCase, panel

from career_desk.page import build_page
from career_desk.words import stage_word

NOW = datetime.datetime(2099, 3, 12, 12, 0)
WORK = "Weekly work-search action"
UNDATED_WORK = f"no date · {WORK}"  # the shipped exports' work_search.due is not a date
RAW_CODE = re.compile(r"\b(?:pursue|recruiter_screen|hm_screen|resume_to_recruiter|onsite|ghosted|declined_by_owner|"
                      r"exception_needed|closed_[a-z_]+|completed_no_further_action|dropped_from_marketplace)\b")


def words_of(page):
    """What a reader sees: no style, no drawing, no tags."""
    return re.sub(r"<[^>]+>", " ", re.sub(r"<style>.*?</style>|<svg.*?</svg>", " ", page, flags=re.S))


class DeskCase(ExportCase):
    def setUp(self):
        super().setUp()
        support.use_fixture(self.export, "export-steps")

    def page(self, now=NOW):
        return build_page(self.env(), support.SCHEMA_DIR, now)[0]

    def change(self, change, name="export.json"):
        path = self.export / name
        doc = json.loads(path.read_text(encoding="utf-8"))
        change(doc)
        path.write_text(json.dumps(doc), encoding="utf-8")

    def index(self, rows):
        head = "id,company,role,stage,last_change,link\n"
        body = "".join(f"{i},Company {i},Role,{stage},2099-03-01,https://example.invalid/{i}\n" for i, stage in rows)
        (self.export / "applications-index.csv").write_text(head + body, encoding="utf-8")


def set_apps(doc, dates, closed=()):
    """One application per date ("" for none), named Company 0, 1, ...; unsent list emptied."""
    base = doc["applications"][0]
    apps = []
    for n, date in enumerate(dates):
        app = dict(base, application_id=f"A100{n}", role_id=f"R100{n}", employer_canonical=f"Company {n}",
                   next_action=f"Act {n}", next_action_date=date)
        if n in closed:
            app.update(bucket="closed", closed_as="rejected")
        apps.append(app)
    doc["applications"] = apps
    doc["unsent_applications"] = []
    doc["funnel"]["applied"] = {"count": len(apps), "direct": len(apps), "via_recruiter": 0}
    doc["funnel"]["rejections"] = {"count": len(closed)}


class TestAtAGlance(DeskCase):
    """The first panel. fixtures/export-jobs-deadline has every feed it reads and no applications index."""

    def setUp(self):
        super().setUp()
        support.use_fixture(self.export, "export-jobs-deadline")
        self.quiet()

    def quiet(self):
        """Two live applications waiting on someone else's reply: no action, no date, no interview."""
        def change(d):
            set_apps(d, ["", ""])
            for app in d["applications"]:
                app["next_action"] = ""
            d["pinned_interviews"] = []
            d["work_search"]["due"] = ""
        self.change(change)
        self.dates("2099-03-31", "2099-03-20")

    def dates(self, hard, target):
        self.change(lambda d: d.update(hard_date=hard, working_target=target), "deadline.json")

    def lines(self, now=NOW):
        items = re.findall(r"<li>(.*?)</li>", panel(self.page(now), "At a glance"))
        return [" ".join(words_of(x).split()).replace(" ,", ",") for x in items]

    def interviews(self, *rows):
        base = {"kind": "", "status": "", "medium": "", "company": "Example Co"}
        self.change(lambda d: d.update(pinned_interviews=[dict(base, **row) for row in rows]))

    def test_with_no_interview_and_nothing_due(self):
        self.assertEqual(self.lines(), [
            "Nothing is overdue or due today. No next date is on record.",
            "No upcoming interview in this export.",
            "Deadline: 2099-03-31, 19 days left. Target offer date: 2099-03-20, 8 days left.",
            "Live applications: 2. With no next step: 2. Offers: 1."])
        self.assertIn("Nothing due, and no next date on record.", panel(self.page(), "Due"))

    def test_it_counts_what_is_late_and_due_and_names_the_next(self):
        def change(d):
            set_apps(d, ["2099-03-01", "2099-03-11", "2099-03-12", "2099-03-15", ""])
            d["work_search"]["due"] = "2099-03-13"
        self.change(change)
        self.assertEqual(self.lines()[0], "2 overdue, 1 due today. Next: Weekly work-search action, 2099-03-13 (in 1 day). "
                                          "1 open item has no date.")
        self.assertIn('<span class="fail">2 overdue', panel(self.page(), "At a glance"))
        self.change(lambda d: (set_apps(d, ["2099-04-20", "", ""]), d["work_search"].update(due="")))
        self.assertEqual(self.lines()[0], "Nothing is overdue or due today. Next: Company 0, 2099-04-20 (in 39 days). "
                                          "2 open items have no date.")
        self.assertNotIn('class="fail"', panel(self.page(), "At a glance"))

    def test_a_live_application_with_no_next_step_is_said(self):
        def change(d):  # the third is closed: it is not live, and nobody waits for its next step
            set_apps(d, ["", "2099-04-20", ""], closed=(2,))
            for n in (0, 2):
                d["applications"][n]["next_action"] = ""
        self.change(change)
        self.assertEqual(self.lines()[3], "Live applications: 2. With no next step: 1. Offers: 1.")

    def test_the_soonest_interview_still_to_come(self):
        """NOW is noon UTC: 04:00 in the sender's zone."""
        self.interviews({"date": "2099-03-20", "start_time_pt": "09:00", "company": "Later Co"},
                        {"date": "2099-03-12", "start_time_pt": "03:00", "company": "Over Co"},
                        {"date": "2099-03-12", "start_time_pt": "10:00", "kind": "hm_screen", "status": "scheduled",
                         "medium": "video"})
        self.assertEqual(self.lines()[1], "Next interview: 2099-03-12 17:00 UTC (today) · Example Co · Hiring manager call "
                                          "· Video · 1 more after it")
        self.interviews({"date": "2099-03-13", "start_time_pt": ""})
        self.assertEqual(self.lines()[1], "Next interview: 2099-03-13 (in 1 day) · Example Co")
        self.interviews({"date": "2099-03-12", "start_time_pt": ""})
        self.assertEqual(self.lines()[1], "Next interview: 2099-03-12 (today) · Example Co")

    def test_past_interviews_are_not_the_next_one(self):
        self.interviews({"date": "2099-03-12", "start_time_pt": "03:00"}, {"date": "2099-03-11", "start_time_pt": ""})
        self.assertEqual(self.lines()[1], "No upcoming interview in this export. 2 listed are past.")
        self.interviews({"date": "2099-03-11", "start_time_pt": ""})
        self.assertEqual(self.lines()[1], "No upcoming interview in this export. 1 listed is past.")

    def test_interviews_at_the_same_time_are_more_upcoming_not_after(self):
        self.interviews({"date": "2099-03-12", "start_time_pt": "10:00", "company": "Tie A"},
                        {"date": "2099-03-12", "start_time_pt": "10:00", "company": "Tie B"})
        self.assertEqual(self.lines()[1], "Next interview: 2099-03-12 17:00 UTC (today) · Tie A · 1 more upcoming")

    def test_a_pacific_time_that_cannot_be_converted_is_not_called_past(self):
        """With no Pacific zone data, 19:30 PT on the 12th is still ahead at 02:00 UTC on the 13th, so it keeps
        its date and time and says the zone was not converted. On the 11th it cannot be ahead in any zone."""
        self.interviews({"date": "2099-03-12", "start_time_pt": "19:30", "company": "Zone Co"})
        with mock.patch("zoneinfo.ZoneInfo", side_effect=zoneinfo.ZoneInfoNotFoundError("no zone data")):
            now = datetime.datetime(2099, 3, 13, 2, 0)
            self.assertEqual(self.lines(now)[1],
                             "Next interview: 2099-03-12 19:30 PT, time zone could not be converted · Zone Co")
            self.interviews({"date": "2099-03-11", "start_time_pt": "19:30"})
            self.assertEqual(self.lines(now)[1], "No upcoming interview in this export. 1 listed is past.")

    def test_the_days_left(self):
        for hard, target, said in (
                ("2099-03-12", "2099-03-11", "Deadline: 2099-03-12, today. Target offer date: 2099-03-11, passed 1 day ago."),
                ("2099-03-13", "2099-03-02", "Deadline: 2099-03-13, 1 day left. Target offer date: 2099-03-02, passed 10 days ago.")):
            self.dates(hard, target)
            self.assertEqual(self.lines()[2], said)
        self.change(lambda d: d.update(working_target=None, working_target_kind="", working_target_meaning=""), "deadline.json")
        self.assertTrue(self.lines()[2].endswith("Target offer date: no date set."), self.lines()[2])

    def test_the_days_left_count_from_the_local_day(self):
        """At 02:00 UTC on the 13th it is still the 12th in the sender's zone."""
        now = datetime.datetime(2099, 3, 13, 2, 0)
        self.assertIn("18 days left", self.lines(now)[2])
        with mock.patch.dict(os.environ, {"TZ": "America/Los_Angeles"}):
            time.tzset()
            try:
                self.assertIn("19 days left", self.lines(now)[2])
            finally:
                os.environ["TZ"] = "UTC"
                time.tzset()

    def test_a_deadline_feed_that_did_not_read_is_never_a_number(self):
        (self.export / "deadline.json").write_text("{", encoding="utf-8")
        self.assertEqual(self.lines()[2], "Deadline: not known, no deadline feed was read.")
        self.assertIn("deadline is refused", panel(self.page(), "At a glance"))

    def test_no_export_read_says_not_known(self):
        (self.export / "export.json").write_text("{", encoding="utf-8")
        shown = panel(self.page(), "At a glance")
        self.assertIn("Not known: no jobs export was read.", shown)
        self.assertNotIn("Nothing is overdue", shown)


class TestApplicationsWithNoIndex(DeskCase):
    """The table drawn from the export when the manifest lists no applications index."""

    def setUp(self):
        super().setUp()
        support.use_fixture(self.export, "export-jobs-deadline")

    def rows(self, text):
        return [[" ".join(words_of(c).split()) for c in re.findall(r"<td.*?</td>", r)] for r in re.findall(r"<tr>(<td.*?)</tr>", text, re.S)]

    def test_open_ones_by_next_date_and_closed_ones_folded(self):
        self.change(lambda d: set_apps(d, ["", "2099-03-20", "2099-03-12", "2099-03-02"], closed=(3,)))
        self.change(lambda d: d["applications"][0].update(next_action=""))
        opened, closed = panel(self.page(), "Applications").split("<details>")
        self.assertEqual([r[1] for r in self.rows(opened)], ["Company 2", "Company 1", "Company 0"])
        self.assertEqual([r[3] for r in self.rows(opened)][:2], ["2099-03-12 · Act 2", "2099-03-20 · Act 1"])
        self.assertIn("<summary>Closed (1)</summary>", closed)
        self.assertEqual([(r[1], r[3]) for r in self.rows(closed)], [("Company 3", "none")])
        self.assertIn("No applications index is delivered", opened)
        self.assertNotIn("No feed found", opened)

    def test_the_sent_date_and_a_priority_only_when_one_is_named(self):
        self.change(lambda d: set_apps(d, ["2099-03-12"]))
        self.assertNotIn("<th>Priority</th>", panel(self.page(), "Applications"))
        self.change(lambda d: d["applications"][0].update(priority="P1", sent_at="2099-02-03"))
        shown = panel(self.page(), "Applications")
        self.assertIn("<th>Priority</th>", shown)
        self.assertEqual(self.rows(shown)[0][5:7], ["P1", "2099-02-03"])

    def test_an_empty_priority_names_no_column(self):
        self.change(lambda d: (set_apps(d, ["2099-03-12"]), d["applications"][0].update(priority="")))
        self.assertNotIn("<th>Priority</th>", panel(self.page(), "Applications"))

    def test_every_name_is_escaped_and_isolated(self):
        support.unruled(self)  # intake refuses this name first: the page's own escaping is what is tested
        self.change(lambda d: (set_apps(d, ["2099-03-12"]), d["applications"][0].update(employer_canonical="<b>Co</b>")))
        shown = panel(self.page(), "Applications")
        self.assertIn("<bdi>&lt;b&gt;Co&lt;/b&gt;</bdi>", shown)
        self.assertNotIn("<b>Co", shown)

    def test_a_version_2_id_is_not_shown_without_an_index(self):
        support.use_fixture(self.export, "export-v2")
        path = self.export / "manifest.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["feeds"] = [f for f in doc["feeds"] if f["schema"] not in ("applications-index", "trail", "application-steps")]
        path.write_text(json.dumps(doc), encoding="utf-8")
        listed = {f["file"] for f in doc["feeds"]} | {"manifest.json"}
        for extra in [p for p in self.export.iterdir() if p.name not in listed]:
            support.move_out(self.export, extra.name)
        shown = panel(self.page(), "Applications")
        self.assertEqual({r[0] for r in self.rows(shown)}, {"not checked"})
        self.assertNotRegex(self.page(), r"A4071|A0382|R4071|R2915")

    def test_an_index_that_is_listed_and_refused_is_not_papered_over(self):
        support.use_fixture(self.export, "export-steps")
        (self.export / "applications-index.csv").write_text("id\nA1\n", encoding="utf-8")
        shown = panel(self.page(), "Applications")
        self.assertIn("Refused.", shown)
        self.assertNotIn("<table", shown)

    def test_an_index_that_is_listed_and_missing_is_not_papered_over(self):
        """The manifest lists the index and the export is there: the export's rows must not stand in for it."""
        support.use_fixture(self.export, "export-steps")
        (self.export / "applications-index.csv").unlink()
        shown = panel(self.page(), "Applications")
        self.assertIn("No feed found.", shown)
        self.assertNotIn("<table", shown)


class TestDue(DeskCase):
    def due(self):
        return panel(self.page(), "Due")

    def rows(self):
        return [" ".join(words_of(x).split()) for x in re.findall(r"<li>(.*?)</li>", self.due())]

    def test_the_page_opens_on_the_top_lines_then_due_then_interviews(self):
        self.assertEqual(re.findall(r"<h3>(.*?)</h3>", self.page())[:4],
                         ["At a glance", "Due", "Jobs: pinned interviews", "Applications"])

    def test_overdue_today_and_undated_in_that_order_and_closed_left_out(self):
        self.change(lambda d: set_apps(d, ["", "2099-03-12", "2099-03-01", "2099-03-02"], closed=(3,)))
        self.assertEqual(self.rows(), ["Overdue · Company 2 · Act 2", "Today · Company 1 · Act 1",
                                       "no date · Company 0 · Act 0", UNDATED_WORK])
        self.assertIn("Who acts next is not in this export.", self.due())
        self.assertNotIn("needs you", self.due())

    def test_five_rows_open_and_the_rest_folded(self):
        self.change(lambda d: set_apps(d, [f"2099-03-1{n}" for n in range(6)]))  # seven with the work-search row
        shown, fold = self.due().split("<details>")
        self.assertEqual((shown.count("<li>"), fold.count("<li>")), (5, 2))
        self.assertIn("<summary>2 more</summary>", fold)
        self.assertEqual(self.rows()[5:], ["2099-03-15 · Company 5 · Act 5", UNDATED_WORK])
        self.change(lambda d: set_apps(d, [f"2099-03-1{n}" for n in range(4)]))  # five in all
        self.assertEqual(len(self.rows()), 5)
        self.assertNotIn("<details>", self.due())

    def test_only_the_next_seven_days(self):
        self.change(lambda d: set_apps(d, ["2099-03-19", "2099-03-20"]))
        self.assertEqual(self.rows(), ["2099-03-19 · Company 0 · Act 0", UNDATED_WORK])

    def test_the_work_search_row_takes_its_place_by_its_date(self):
        self.change(lambda d: set_apps(d, ["2099-03-12"]))
        app = "Today · Company 0 · Act 0"
        for due, expected in (("2099-03-15", [app, f"2099-03-15 · {WORK}"]),
                              ("2099-03-01", [f"Overdue · {WORK}", app]),
                              ("", [app, UNDATED_WORK]),
                              ("Friday", [app, UNDATED_WORK]),
                              ("2099-W11", [app, UNDATED_WORK]),  # newer Pythons read these two as days
                              ("20990312", [app, UNDATED_WORK])):
            with self.subTest(due=due):
                self.change(lambda d: d["work_search"].update(due=due))
                self.assertEqual(self.rows(), expected)
        for words in ("Example action", "Example due_note", "Example note"):  # the export's own, never here
            self.assertNotIn(words, self.due())

    def test_a_work_search_date_past_seven_days_is_only_the_next_date(self):
        self.change(lambda d: set_apps(d, ["2099-04-01"]))
        self.change(lambda d: d["work_search"].update(due="2099-03-20"))
        self.assertEqual(self.rows(), [])
        self.assertIn(f"Nothing due. Next: {WORK}, 2099-03-20.", re.sub(r"<[^>]+>", "", self.due()))

    def test_a_version_1_row_that_names_who_acts_says_so(self):
        for actor, word in (("you", "you"), ("them", "them"), ("career", "career seat"), ("unknown", "unknown")):
            with self.subTest(actor):
                self.change(lambda d: d["applications"][0].update(next_actor=actor))
                said = [row for row in self.rows() if "who acts" in row]
                self.assertEqual(len(said), 1, self.rows())  # the other rows name nobody
                self.assertIn(f"Acme Widgets · Send a follow-up note · who acts: {word} ", said[0])
                self.assertNotIn("written", said[0])
                self.assertNotIn("Who acts next is not in this export.", self.due())
                self.assertEqual(panel(self.page(), "Applications").count(f"who acts: {word}"), 1)

    def test_nothing_due_names_the_next_date_or_says_there_is_none(self):
        self.change(lambda d: set_apps(d, ["2099-04-01"]))
        self.assertIn("Nothing due. Next: Company 0, 2099-04-01.", re.sub(r"<[^>]+>", "", self.due()))
        self.change(lambda d: d["applications"][0].update(next_action="", next_action_date=""))
        self.assertIn("Nothing due, and no next date on record.", self.due())

    def test_closed_in_the_index_and_dated_in_the_export_says_so(self):
        self.change(lambda d: set_apps(d, ["2099-03-12", ""]))
        self.index([("A1000", "rejected"), ("A1001", "withdrawn")])
        self.assertEqual(self.rows(), [
            "Today · Company 0 · Act 0 · closed in the index https://example.invalid/A1000",
            "no date · Company 1 · Act 1 · closed in the index https://example.invalid/A1001",
            UNDATED_WORK])

    def test_open_in_both_says_nothing_new(self):
        self.change(lambda d: set_apps(d, ["2099-03-12"]))
        self.index([("A1000", "applied")])
        self.assertEqual(self.rows(), ["Today · Company 0 · Act 0 https://example.invalid/A1000", UNDATED_WORK])

    def test_closed_in_both_is_not_in_due(self):
        self.change(lambda d: set_apps(d, ["2099-03-12"], closed=(0,)))
        self.index([("A1000", "rejected")])
        self.assertEqual(self.rows(), [UNDATED_WORK])
        self.assertNotIn("closed in the index", self.due())

    def test_the_next_date_line_says_a_later_row_is_closed_in_the_index(self):
        self.change(lambda d: set_apps(d, ["2099-04-01"]))
        self.index([("A1000", "rejected")])
        self.assertIn("Nothing due. Next: Company 0, 2099-04-01 (closed in the index).",
                      re.sub(r"<[^>]+>", "", self.due()))

    def test_a_link_only_where_the_index_has_the_application(self):
        due = self.due()
        self.assertIn("https://example.invalid/acme/1", due)
        self.assertNotIn("https://example.invalid/initech/3", due)  # unsent rows carry a role id only


class TestApplications(DeskCase):
    def test_open_by_next_date_then_no_next_step_then_closed_folded(self):
        self.index([("A1000", "applied"), ("A1001", "rejected"), ("A1002", "pursue"), ("A1003", "technical")])

        def change(doc):
            set_apps(doc, ["2099-03-20", "", "", "2099-03-10"])
            doc["applications"][2].update(next_action="")

        self.change(change)
        text = panel(self.page(), "Applications")
        self.assertEqual(re.findall(r'<td class="mono">(A\d+)</td>', text), ["A1003", "A1000", "A1002", "A1001"])
        self.assertIn("no next step", text)
        self.assertLess(text.index("no next step"), text.index("<summary>Closed (1)</summary>"))

    def test_no_rendered_page_holds_a_raw_stage_code(self):
        for fixture in sorted(x.name for x in (support.ROOT / "fixtures").glob("export*") if x.is_dir()):
            with self.subTest(fixture):
                support.use_fixture(self.export, fixture)
                # "pursue" is also an English verb, in the funnel's own sentence
                self.assertEqual(RAW_CODE.findall(words_of(self.page()).replace("marked to pursue", "")), [])

    def test_the_index_path_shows_sent_and_a_priority_only_when_one_is_named(self):
        self.index([("A4071", "applied"), ("A0382", "technical")])

        def cells_of(app_id):
            shown = panel(self.page(), "Applications")
            heads = re.findall(r"<th>(.*?)</th>", shown)
            row = re.search(rf'<tr[^>]*>(<td class="mono">{app_id}</td>.*?)</tr>', shown, re.S).group(1)
            return dict(zip(heads, [re.sub(r"<[^>]+>", "", c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]))

        self.assertNotIn("Priority", cells_of("A4071"))  # control: no row names a priority
        self.assertEqual(cells_of("A4071")["Sent"], "2099-02-22")
        self.change(lambda d: d["applications"][0].update(priority="P1", sent_at="2099-02-03"))
        self.assertEqual(cells_of("A4071")["Priority"], "P1")
        self.assertEqual(cells_of("A4071")["Sent"], "2099-02-03")
        support.unruled(self)  # intake allows only the priority words: the page's own withholding is what is tested
        self.change(lambda d: d["applications"][0].update(priority="$5,000"))
        self.assertNotIn("$5,000", panel(self.page(), "Applications"))  # money-shaped text is withheld, as on the desk path
        self.change(lambda d: d["applications"][0].update(priority="P1"))
        self.assertEqual(cells_of("A0382")["Priority"], "\u2013")  # a row that names none shows a dash

    def test_last_event_is_the_stage_date_and_never_the_change_date(self):
        def cells():
            shown = panel(self.page(), "Applications")
            heads = re.findall(r"<th>(.*?)</th>", shown)
            rows = [re.findall(r"<td[^>]*>(.*?)</td>", r, re.S) for r in re.findall(r"<tr[^>]*>(<td.*?)</tr>", shown, re.S)]
            return {r[0]: dict(zip(heads, [re.sub(r"<[^>]+>", "", c) for c in r])) for r in rows}

        def differ(doc):
            doc["applications"][0].update(latest_stage_at="2099-01-05", last_changed="2099-03-09")

        self.index([("A4071", "applied"), ("A9999", "applied")])  # the export has no A9999; change date 2099-03-01
        self.change(differ)
        self.assertEqual(cells()["A4071"]["Last event"], "2099-01-05")
        self.assertEqual(cells()["A9999"]["Last event"], "\u2013")
        support.use_fixture(self.export, "export-jobs-deadline")  # no index: the table drawn from the export
        self.change(lambda d: (set_apps(d, [""]), differ(d)))
        self.assertEqual(cells()["A1000"]["Last event"], "2099-01-05")

    def next_cells(self):
        row = '<td class="mono">([AR][0-9]+)</td><td>.*?</td><td>.*?</td><td[^>]*>(.*?)</td>'
        return dict(re.findall(row, panel(self.page(), "Applications")))

    def test_of_two_unsent_rows_for_one_role_the_earlier_date_is_shown(self):
        support.use_fixture(self.export, "export-v2")
        for dates in (("2099-03-13", "2099-03-25"), ("2099-03-25", "2099-03-13")):
            with self.subTest(dates=dates):
                def two(doc, dates=dates):
                    base = doc["unsent_applications"][0]
                    doc["unsent_applications"] = [dict(base, next_action_date=date) for date in dates]
                    doc["counts"]["not_sent"] = 2

                self.change(two)
                self.assertTrue(self.next_cells()["R2915"].startswith("2099-03-13 · "), self.next_cells()["R2915"])

    def test_an_unsent_application_the_export_has_no_row_for_is_not_known(self):
        self.assertEqual(self.next_cells()["A2915"], "next step not known")  # Initech

    def test_a_row_the_export_names_by_another_id_is_not_known(self):
        self.change(lambda d: d["applications"][1].update(application_id="Z999999"))
        self.assertEqual(self.next_cells()["A0382"], "next step not known")  # Globex

    def test_no_next_step_only_where_the_export_row_is_empty(self):
        self.change(lambda d: d["applications"][0].update(next_action="", next_action_date=""))
        cells = self.next_cells()
        self.assertEqual((cells["A4071"], cells["A2915"]), ("no next step", "next step not known"))

    def test_a_version_1_row_that_only_names_who_acts_says_so_among_the_undated(self):
        self.index([("A1000", "applied"), ("A1001", "applied")])

        def change(doc, actor):
            set_apps(doc, ["", ""])
            for app in doc["applications"]:
                app["next_action"] = ""
            doc["applications"][1]["next_actor"] = actor

        def order():
            return re.findall(r'<td class="mono">(A\d+)</td>', panel(self.page(), "Applications"))

        self.change(lambda d: change(d, "you"))
        cells = self.next_cells()
        self.assertEqual((cells["A1000"], cells["A1001"]), ("no next step", "no next step · who acts: you"))
        self.assertEqual(order(), ["A1001", "A1000"])
        self.change(lambda d: change(d, ""))  # control: nobody named
        self.assertEqual(self.next_cells()["A1001"], "no next step")
        self.assertEqual(order(), ["A1000", "A1001"])

    def test_a_code_with_no_word_shows_the_code_itself(self):
        self.change(lambda d: d["applications"][0].update(latest_stage="some_new_code"))
        self.change(lambda v: v["STAGE_VOCAB"].append("some_new_code"), "vocab.json")
        text = panel(self.page(), "Jobs: funnel and live applications")
        self.assertIn("<td>some_new_code</td>", text)
        self.assertNotIn("stage not known", text)

    def test_the_words_for_stage_codes(self):
        words = {
            "accepted": "Accepted", "discovered": "On the bench", "watchlist": "Watchlist",
            "exception_needed": "Currently ineligible", "interviewing": "Interviewing",
            "interviewed": "Interviewed", "offered": "Offered", "closed_no_response": "No reply",
            "closed_posting_gone": "Posting gone", "dropped_from_marketplace": "Posting gone",
            "completed_no_further_action": "Nothing left to do",
        }
        self.assertEqual({code: stage_word(code) for code in words}, words)


    def test_the_table_wraps_to_fit_its_panel_at_every_width(self):
        # Eight columns held on one line each are wider than the panel at 1280 px.
        self.index([("A4071", "applied"), ("A0382", "rejected")])
        page = self.page()
        self.assertEqual(panel(page, "Applications").count('<table class="apps">'), 2)  # open and closed
        for rule in ("table.apps th, table.apps td { white-space: normal; vertical-align: top; }",
                     "table.apps td.nw, table.apps td.mono { white-space: nowrap; }",
                     "table.apps td.brk { overflow-wrap: anywhere; }",
                     "@media (min-width: 1024px) { table.apps td.linkish { width: 24%; } }"):
            self.assertIn(rule, page)


class TestFunnelSample(DeskCase):
    def test_the_sample_funnel_agrees_with_its_rail(self):
        support.use_fixture(self.export, "export-jobs-funnel")
        page = self.page()

        def figure(key):
            return int(re.search(rf'data-key="{key}">([0-9]+)<', page).group(1))

        above = [figure(f"funnel.roles.{n}") for n in range(3)]
        self.assertEqual((above[0], above[-1]), (figure("rail.sighted"), figure("rail.pursuing")))
        self.assertEqual(above, sorted(above, reverse=True))
        self.assertGreaterEqual(above[-1], figure("funnel.roles.3"))


class TestHisWord(DeskCase):
    def test_the_jobs_panels_say_currently_ineligible(self):
        support.use_fixture(self.export, "export-jobs-page")
        page = self.page()
        for title in ("Jobs: counts", "Jobs: rail", "Jobs: funnel and live applications"):
            self.assertIn("Currently ineligible", panel(page, title))
        self.assertNotRegex(words_of(page), r"(?i)exception needed")


class TestNothingOpen(DeskCase):
    def test_a_table_with_every_row_closed_says_there_is_nothing_open(self):
        self.assertNotIn("Nothing open.", self.page())  # control
        self.index([("A4071", "rejected"), ("A0382", "withdrawn")])
        text = panel(self.page(), "Applications")
        self.assertIn("Nothing open.", text)
        self.assertIn("<summary>Closed (2)</summary>", text)
        self.assertEqual(text.count("<table"), 1)  # the closed one; no empty open table


class TestSources(DeskCase):
    def setUp(self):
        super().setUp()
        self.every_feed()

    def every_feed(self):
        """The shipped steps export plus a trail and a deadline, listed last: one of each feed the page draws from."""
        support.use_fixture(self.export, "export-steps")
        rows = [{"name": "trail", "file": "trail-A4071.csv", "schema": "trail", "application_id": "A4071"},
                {"name": "deadline", "file": "deadline.json", "schema": "deadline"}]
        for row, source in zip(rows, ("export", "export-jobs-page")):
            shutil.copy(support.ROOT / "fixtures" / source / row["file"], self.export / row["file"])
        path = self.export / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["feeds"] += [dict(row, freshness="2099-03-10T09:00:00Z") for row in rows]
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_a_feed_the_manifest_does_not_list_is_never_all_fresh(self):
        support.use_fixture(self.export, "export-steps")
        page = self.page()
        self.assertEqual(self.summary(page), "Sources: 4 of 6 fresh, missing: trail, deadline")
        self.assertIn("Check the sources. trail is missing; deadline is missing.", page)

    def test_the_line_counts_fresh_feeds_and_names_the_rest(self):
        cases = {
            "5 of 6 fresh, missing: jobs export": lambda: (self.export / "export.json").unlink(),
            "5 of 6 fresh, stale: application steps":
                lambda: support.edit_row(self.export, 3, freshness="2099-01-01T00:00:00Z"),
            "5 of 6 fresh, refused: application steps":
                lambda: (self.export / "application-steps.json").write_text("{", encoding="utf-8"),
        }
        for words, spoil in cases.items():
            with self.subTest(words):
                self.every_feed()
                spoil()
                self.assertEqual(self.summary(self.page()), f"Sources: {words}")

    def test_the_open_fold_cannot_widen_the_page(self):
        rules = re.findall("[.]sources [{](.*?)[}]", self.page())
        self.assertTrue(any("min-width: 0;" in rule for rule in rules), rules)

    def summary(self, page):
        return re.search(r'<details class="sources">\n<summary>(.*?)</summary>', page).group(1)

    def test_all_fresh_is_one_line_with_the_table_folded(self):
        page = self.page()
        self.assertEqual(self.summary(page), "Sources: all fresh")
        self.assertNotIn('class="warn', page.split("</style>")[1])
        self.assertGreater(page.index("<h3>Feeds</h3>"), page.index('<details class="sources">'))

    def test_a_stale_missing_or_refused_feed_is_named_at_the_top_and_marks_its_section(self):
        cases = {
            "application-steps is stale": lambda: support.edit_row(self.export, 3, freshness="2099-01-01T00:00:00Z"),
            "application-steps is missing": lambda: (self.export / "application-steps.json").unlink(),
            "application-steps is refused": lambda: (self.export / "application-steps.json").write_text("{", encoding="utf-8"),
        }
        for words, spoil in cases.items():
            with self.subTest(words):
                self.every_feed()
                spoil()
                page = self.page()
                self.assertIn(f"Check the sources. {words}.", page)
                self.assertLess(page.index("Check the sources."), page.index("<h3>Due</h3>"))
                self.assertIn(f"Source problem. {words}.", panel(page, "Application steps"))
                self.assertNotIn("Source problem.", panel(page, "Due"))

    def assert_view_refused(self, page, label, name):
        """The top line, the header count, the table row, the Sources line and the marks all say refused."""
        words = f"{label} is refused"
        self.assertIn(f"Check the sources. {words}.", page)
        self.assertIn("Source: the export, 5 feeds read, 1 refused. Checked", page)
        row = re.search(rf"<tr><td[^>]*>{label}</td>(.*?)</tr>", panel(page, "Feeds")).group(1)
        self.assertIn('<td class="fail">refused</td>', row)
        self.assertNotIn("fresh", row)
        self.assertEqual(self.summary(page), f"Sources: 5 of 6 fresh, refused: {name}")
        for title in ("Applications", "Due"):
            self.assertIn(f"Source problem. {words}.", panel(page, title))

    def test_an_export_its_view_refuses_is_refused_everywhere(self):
        self.assertNotIn("Source problem.", self.page())  # control
        self.change(lambda d: d["funnel"]["applied"].update(count=d["funnel"]["applied"]["count"] + 1))
        page = self.page()
        self.assert_view_refused(page, "export", "jobs export")
        for title in ("Jobs", "Jobs: deadline"):
            self.assertIn("Source problem. export is refused.", panel(page, title))
        self.assertIn('<span class="mono">count mismatch</span>', panel(page, "Jobs"))

    def test_a_deadline_its_view_refuses_is_refused_everywhere(self):
        support.unruled(self)  # intake refuses an export without this count first: the view's refusal is what is tested
        self.change(lambda d: d["funnel"].pop("offered"))
        page = self.page()
        self.assert_view_refused(page, "deadline", "deadline")
        deadline = panel(page, "Jobs: deadline")
        self.assertIn("Source problem. deadline is refused.", deadline)
        self.assertIn('<span class="mono">funnel count</span>', deadline)

    def test_the_plain_read_refuses_what_a_view_refuses(self):
        def plain():
            return support.run_desk(self.export, command=support.DESK_UNRULED)

        self.assertEqual(plain().returncode, 0)  # control
        for name, change, rule in (
                ("export", lambda d: d["funnel"]["applied"].update(count=d["funnel"]["applied"]["count"] + 1), "count mismatch"),
                ("deadline", lambda d: d["funnel"].pop("offered"), "funnel count")):
            with self.subTest(name):
                self.every_feed()
                self.change(change)
                run = plain()
                self.assertEqual((run.returncode, run.stdout), (2, ""), run.stderr)
                self.assertTrue(run.stderr.startswith(f"refused: {name}: {rule}: "), run.stderr)

    def test_a_stale_or_refused_export_or_vocab_marks_applications(self):
        cases = {
            "export is stale": lambda: support.edit_row(self.export, 1, freshness="2099-01-01T00:00:00Z"),
            "export is refused": lambda: (self.export / "export.json").write_text("{", encoding="utf-8"),
            "vocab is stale": lambda: support.edit_row(self.export, 2, freshness="2099-01-01T00:00:00Z"),
        }
        for words, spoil in cases.items():
            with self.subTest(words):
                support.use_fixture(self.export, "export-steps")
                self.assertNotIn("Source problem.", panel(self.page(), "Applications"))
                spoil()
                marked = panel(self.page(), "Applications")
                self.assertIn("Source problem.", marked)
                self.assertIn(words, marked)

    def test_a_trail_panel_is_marked_by_its_own_trail_feed_only(self):
        support.use_fixture(self.export, "export")
        now = datetime.datetime(2099, 5, 8, 12, 0)
        support.edit_row(self.export, 0, freshness="2099-05-07T09:00:00Z")
        first, second = "Trail: A4071, <bdi>Acme Widgets</bdi>", "Trail: A0382, <bdi>Globex Gadgets</bdi>"

        def trail(title, select):
            return panel(build_page(self.env(), support.SCHEMA_DIR, now, select)[0], title)

        self.assertNotIn("Source problem.", trail(first, "A4071"))  # control
        support.edit_row(self.export, 2, freshness="2099-01-01T00:00:00Z")
        self.assertNotIn("Source problem.", trail(first, "A4071"))
        self.assertIn("Source problem. feed 3 is stale.", trail(second, "A0382"))
        support.edit_row(self.export, 0, freshness="2099-01-01T00:00:00Z")
        self.assertIn("applications-index is stale", trail(first, "A4071"))

    def test_a_stale_or_refused_index_marks_due_and_application_steps(self):
        path = self.export / "applications-index.csv"
        cases = {
            "applications-index is stale":
                lambda: support.edit_row(self.export, 0, freshness="2099-01-01T00:00:00Z"),
            "applications-index is refused":
                lambda: path.write_text(path.read_text(encoding="utf-8").replace("2099-03-01", "soon"), encoding="utf-8"),
        }
        for words, spoil in cases.items():
            with self.subTest(words):
                support.use_fixture(self.export, "export-steps")
                for title in ("Due", "Application steps"):
                    self.assertNotIn("Source problem.", panel(self.page(), title))  # control
                spoil()
                for title in ("Due", "Application steps"):
                    self.assertIn(f"Source problem. {words}.", panel(self.page(), title))

    def test_a_stale_index_marks_the_jobs_funnel_panel(self):
        title = "Jobs: funnel and live applications"
        self.assertNotIn("Source problem.", panel(self.page(), title))  # control
        support.edit_row(self.export, 0, freshness="2099-01-01T00:00:00Z")
        page = self.page()
        self.assertEqual(panel(page, title).count("Source problem. applications-index is stale."), 1)
        self.assertNotIn("Source problem.", panel(page, "Jobs: counts"))  # it draws nothing from the index

    def test_a_feed_dated_after_the_render_time_is_never_fresh(self):
        page = self.page(datetime.datetime(2099, 3, 1, 12, 0))
        self.assertIn("export: date is in the future", page)
        self.assertNotIn('<td class="ok">fresh</td>', page)
        self.assertNotIn("all fresh", page)

    def test_a_day_ahead_is_allowed(self):
        self.assertEqual(self.summary(self.page(datetime.datetime(2099, 3, 9, 9, 0))), "Sources: all fresh")

    def test_times_are_in_the_machine_zone_and_name_it(self):
        with mock.patch.dict(os.environ, {"TZ": "America/Los_Angeles"}):
            run = support.run_desk(self.export, "render", "--out", str(self.tmp / "out"))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("2099-03-10 02:00 PDT", (self.tmp / "out" / "index.html").read_text(encoding="utf-8"))

    def test_the_jobs_panels_show_the_exports_own_time_in_the_local_zone(self):
        support.use_fixture(self.export, "export-steps")
        path = self.export / "export.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["generated_at"] = "2099-03-10T03:00:00Z"  # the evening before in Los Angeles
        path.write_text(json.dumps(doc), encoding="utf-8")
        with mock.patch.dict(os.environ, {"TZ": "America/Los_Angeles"}):
            run = support.run_desk(self.export, "render", "--out", str(self.tmp / "out"))
        self.assertEqual(run.returncode, 0, run.stderr)
        page = (self.tmp / "out" / "index.html").read_text(encoding="utf-8")
        self.assertIn("As of 2099-03-09 20:00 PDT.", panel(page, "Jobs: funnel and live applications"))
        self.assertIn("the export was generated 2099-03-09 20:00 PDT.", panel(page, "Jobs: counts"))


class TestTimesPastTheCalendar(ExportCase):
    """A time the local zone pushes past the first or last year is shown as given, and the page still renders."""

    def rendered(self):
        with mock.patch.dict(os.environ, {"TZ": "America/Los_Angeles"}):
            run = support.run_desk(self.export, "render", "--out", str(self.tmp / "out"))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn("Traceback", run.stderr)
        return (self.tmp / "out" / "index.html").read_text(encoding="utf-8")

    def test_the_first_year_in_a_freshness_time(self):
        support.edit_row(self.export, 0, freshness="0001-01-01T00:00:00Z")
        self.assertIn("As of 0001-01-01T00:00:00Z", panel(self.rendered(), "Applications"))

    def test_the_first_year_in_a_trail_time(self):
        path = self.export / "trail-A4071.csv"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("2099-05-06T10:01:00Z", "0001-01-01T00:00:00Z"), encoding="utf-8")
        self.assertIn('<td class="nw">0001-01-01T00:00:00Z</td>', self.rendered())

    def test_the_last_year_in_a_pinned_interview(self):
        support.use_fixture(self.export, "export-jobs-page")
        path = self.export / "export.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["pinned_interviews"][0].update(date="9999-12-31", start_time_pt="23:00")
        path.write_text(json.dumps(doc), encoding="utf-8")
        text = panel(self.rendered(), "Jobs: pinned interviews")
        self.assertIn('<td class="nw">–</td><td class="nw">23:00 PT</td>', text)


class TestCounts(DeskCase):
    def test_counts_that_disagree_are_named_and_neither_is_picked(self):
        self.assertNotIn("Counts disagree", self.page())
        support.use_fixture(self.export, "export-disagree")
        page = self.page()
        self.assertIn("Counts disagree (applied roles): the rail says 2, the funnel says 3.", page)
        self.assertNotIn("Counts disagree (unsent)", page)

    def test_two_applications_to_one_role_are_compared_as_one_role(self):
        def change(doc):
            set_apps(doc, ["", ""])
            doc["applications"][1]["role_id"] = doc["applications"][0]["role_id"]
            doc["roles_funnel"] = [{"stage": "", "key": "applied", "count": 1}]

        self.change(change)
        self.assertNotIn("Counts disagree", self.page())

    def test_an_application_dropped_before_sending_is_not_a_disagreement(self):
        self.index([("A4071", "applied"), ("A0382", "technical"), ("A2915", "closed_by_owner")])
        self.change(lambda d: d.update(unsent_applications=[]))
        self.assertNotIn("Counts disagree", self.page())

    def test_a_funnel_with_no_live_application_is_one_line(self):
        def change(doc):
            for app in doc["applications"]:
                app.update(bucket="closed", closed_as="rejected")
            doc["funnel"]["rejections"] = {"count": 2}

        self.change(change)
        text = panel(self.page(), "Jobs: stage funnel")
        self.assertIn("Stage funnel not drawn: it has no live application to plot.", text)
        self.assertNotIn("fx-wide", text)

    def test_live_applications_that_cannot_be_placed_are_not_called_none(self):
        support.use_fixture(self.export, "export-jobs-core")
        text = panel(self.page(), "Jobs: stage funnel")
        self.assertIn("Stage funnel not drawn: no live application can be placed on it.", text)
        self.assertNotIn("it has no live application", text)

    def test_resume_to_recruiter_counted_in_applied_is_said(self):
        self.assertNotIn("includes resume to recruiter", self.page())
        self.change(lambda d: d["applications"][0].update(latest_stage="resume_to_recruiter", reached_stage="resume_to_recruiter"))
        self.assertIn("count includes resume to recruiter", panel(self.page(), "Jobs: rail"))
        rows = re.findall(r"<tr>(.*?)</tr>", panel(self.page(), "Jobs: funnel and live applications"))
        said = [" ".join(words_of(x).split()) for x in rows if "includes resume to recruiter" in x]
        self.assertEqual(said, ["Applied · includes resume to recruiter 2"])  # beside the Applied row, nowhere else

    def test_an_applied_row_listed_twice_says_resume_to_recruiter_once(self):
        def change(doc):
            doc["applications"][0].update(latest_stage="resume_to_recruiter", reached_stage="resume_to_recruiter")
            doc["roles_funnel"].insert(0, dict(doc["roles_funnel"][0]))

        self.change(change)
        text = words_of(panel(self.page(), "Jobs: funnel and live applications"))
        self.assertEqual(text.count("includes resume to recruiter"), 1)

    def test_the_word_signed_is_not_on_the_page(self):
        self.assertNotRegex(words_of(self.page()), r"(?i)\bsigned\b")


class TestUnmatched(DeskCase):
    def test_a_planted_id_is_counted_by_feed_and_printed_nowhere(self):
        self.change(lambda d: d["applications"][1].update(application_id="Z999999"))
        self.change(lambda d: d["applications"][2].update(id="Z888888"), "application-steps.json")
        page = self.page()
        self.assertIn("application-steps: 1 row matches no application", page)
        self.assertIn("export: 1 row matches no application", page)
        self.assertNotIn("Z999999", page)
        self.assertNotIn("Z888888", page)


if __name__ == "__main__":
    unittest.main()
