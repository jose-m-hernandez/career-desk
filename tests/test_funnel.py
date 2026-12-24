"""The stage funnel: funnel.py's numbers, then the panel on fixtures/export-jobs-funnel/ (invented).
"""

import datetime
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

import support
from support import ROOT
from test_jobs_page import keys_of

from career_desk import funnel
from career_desk.contract import Withheld
from career_desk.loader import ENV_VAR
from career_desk.page import build_page

# Stage labels, a sixth-column key outside the list and label text the row refuses: past the intake checks.
FIXTURE = support.UNRULED / "export-jobs-funnel"
FRESH = datetime.datetime(2099, 3, 12, 12, 0)
TITLE = "Jobs: stage funnel"


class TestNumbers(unittest.TestCase):
    def test_thickness(self):
        for count, px in ((2000, "260.000"), (640, "221.063"), (150, "171.612"), (60, "140.609"),
                          (8, "75.154"), (4, "55.050"), (3, "47.417")):
            self.assertEqual(f"{funnel.thickness(count, 2000):.3f}", px, count)
        self.assertEqual(funnel.thickness(0, 2000), 0)

    def test_start_slots(self):
        ids = ("app-a01", "app-a02", "app-a03", "app-a04", "app-r01", "app-h01", "app-t01")
        self.assertEqual([funnel.start_slot(i) for i in ids], [5, 4, 2, 6, 3, 6, 2])

    def test_a_colliding_mark_takes_the_next_slot(self):
        rows = [{"id": "app-h01", "days": 45}, {"id": "app-a04", "days": 45}]  # given out of id order
        first, second = funnel.place_marks(rows, 140, 140, 45, 128)
        self.assertEqual((first["id"], first["slot"], first["x"], first["y"]), ("app-a04", 6, 92.0, 165.5))
        self.assertEqual((second["id"], second["slot"], second["x"], second["y"]), ("app-h01", 0, 92.0, 150.0))

    def test_marks_with_nowhere_to_go_keep_their_own_slot(self):
        rows = [{"id": "app-a04", "days": 1}, {"id": "app-h01", "days": 1}]  # no height, so every slot is y 150
        self.assertEqual([m["slot"] for m in funnel.place_marks(rows, 0, 0, 1, 128)], [6, 6])

    def test_percent(self):
        for count, shown in ((2000, "100"), (640, "32"), (150, "7.5"), (60, "3.0"), (8, "0.40"), (3, "0.15"), (4, "0.20")):
            self.assertEqual(funnel.percent(count, 2000), shown, count)
        for base in (0, None, True, "2000"):
            self.assertIsNone(funnel.percent(5, base), base)

    def test_a_row_without_a_count_is_pending_and_a_row_without_a_key_matches_nothing(self):
        chart = funnel.build_chart({
            "roles_funnel": [{"stage": "Alpha", "count": 5}, {"stage": "Beta", "key": "b"}],
            "live": [{"application_id": "app-a01", "days_since_last_event": 1, "channel_group": "direct"}],
            "exits": {},
        })
        self.assertEqual([c["label"] for c in chart["columns"]], ["Alpha"])
        self.assertEqual(chart["pending"], ["Beta"])
        self.assertEqual((chart["unplotted"], chart["columns"][0]["marks"]), (1, []))


class TestStageLabels(unittest.TestCase):
    def test_an_empty_or_missing_stage_shows_its_key_and_a_row_with_neither_shows_a_dash(self):
        chart = funnel.build_chart({
            "roles_funnel": [{"stage": "", "key": "applied", "count": 5}, {"stage": "Beta", "key": "recruiter_screen", "count": 4},
                             {"stage": "", "key": "", "count": 3}, {"key": "onsite", "count": 2}, {"count": 1}],
            "live": [], "exits": {},
        })
        self.assertEqual([c["label"] for c in chart["columns"]], ["applied", "Beta", "", "onsite", None])
        self.assertEqual([funnel.stage_label(r) for r in ({"stage": "", "key": "offer"}, {"stage": "", "key": None})],
                         ["offer", None])  # the page reads None and "" as the dash
        pending = funnel.build_chart({"roles_funnel": [{"stage": "", "key": "offer"}, {"stage": "Gamma", "key": "x"}], "live": [], "exits": {}})
        self.assertEqual(pending["pending"], ["offer", "Gamma"])  # a pending row takes the same label


class TestWithheldWords(unittest.TestCase):
    def test_a_withheld_word_matches_no_column_even_beside_a_real_dash(self):
        dash = "\u2013"  # what a withheld word reads as, and also a word an export may send
        row = {"days_since_last_event": 1, "channel_group": "direct"}
        chart = funnel.build_chart({
            "roles_funnel": [{"stage": "Alpha", "key": Withheld(), "count": 5}, {"stage": "Beta", "key": dash, "count": 4}],
            "live": [dict(row, application_id="app-a01", stage=Withheld()), dict(row, application_id="app-a02", stage=dash)],
            "exits": {},
        })
        self.assertEqual([len(c["marks"]) for c in chart["columns"]], [0, 1])  # the real dash, in the real column
        self.assertEqual(chart["unplotted"], 1)


class FunnelPageCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.export = self.tmp / "export"
        shutil.copytree(FIXTURE, self.export)
        support.unruled(self)

    def edit(self, change):
        path = self.export / "export.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        change(doc)
        path.write_text(json.dumps(doc), encoding="utf-8")

    def page(self, folder=None):
        text, _ = build_page({ENV_VAR: str(folder or self.export)}, support.SCHEMA_DIR, FRESH)
        return text

    def panel(self, text=None):
        return support.panel(self.page() if text is None else text, TITLE)

    @staticmethod
    def marks(panel):
        """[(column, group, x percent)] for the plotted marks; the legend's shapes are not marks."""
        return [(int(col), group, x)
                for col, cell in re.findall(r'data-band="(\d+)">(.*?)</div>', panel, re.S)
                for group, x in re.findall(r'data-mark="([a-z]+)"[^>]*style="left:([0-9.]+)%', cell)]

    @staticmethod
    def chips(panel):
        cells = re.split(r'data-exits="\d+">', panel)[1:]
        return [re.findall(r'<span>([^<]+)</span> <span class="fx-chip-n">(\d+)</span>',
                           cell.split('<div class="fx-side">')[0]) for cell in cells]

    @staticmethod
    def column_figures(text, what):
        keys = keys_of(text).keys
        return [keys[k] for k in keys if k.startswith("funnel.chart.col.") and k.endswith("." + what)]


class TestPanel(FunnelPageCase):
    def test_columns_counts_and_percents(self):
        text = self.page()
        self.assertEqual(self.column_figures(text, "count"), ["2000", "640", "150", "60", "8", "3", "4"])
        self.assertEqual(self.column_figures(text, "percent"), ["100", "32", "7.5", "3.0", "0.40", "0.15", "0.20"])
        self.assertEqual(keys_of(text).keys["funnel.chart.live_count"], "7")
        every_key = re.findall(r'data-key="([^"]+)"', text)
        self.assertEqual(len(every_key), len(set(every_key)))
        self.assertLess(text.index(f"<h3>{TITLE}</h3>"), text.index("<h3>Jobs: funnel and live applications</h3>"))
        panel = self.panel(text)
        self.assertIn("32% of Seen", panel)
        self.assertIn("now: 4 live. Left here: No reply 4, Rejected 2", panel)  # the narrow row

    def test_marks_sit_in_their_columns(self):
        marks = self.marks(self.panel())
        self.assertEqual([col for col, _, _ in marks], [3, 3, 3, 3, 4, 5, 6])  # column 3 is Applied
        self.assertEqual([m for m in marks if m[1] == "marketplace"], [(3, "marketplace", "92.00")])  # app-a04

    def test_exit_chips_and_the_exit_with_no_column(self):
        panel = self.panel()
        self.assertEqual(self.chips(panel), [[], [], [], [("No reply", "4"), ("Rejected", "2")], [], [("Withdrawn", "1")], []])
        self.assertIn("1 exit at a stage with no column is left out.", panel)
        self.assertNotIn("not plotted", panel)

    def test_a_live_stage_with_no_column_is_said_not_dropped(self):
        def move(doc, ids):
            for app in doc["applications"]:
                if app["application_id"] in ids:
                    app["latest_stage"] = app["reached_stage"] = "onsite"

        self.edit(lambda d: move(d, {"app-t01"}))
        panel = self.panel()
        self.assertIn("1 live application is not plotted: its stage has no column here.", panel)
        self.assertEqual(len(self.marks(panel)), 6)
        self.edit(lambda d: move(d, {"app-h01"}))
        self.assertIn("2 live applications are not plotted: their stage has no column here.", self.panel())

    def test_a_count_that_is_not_one_is_pending_never_zero(self):
        for bad in (None, "many", True, -1):
            with self.subTest(bad=bad):
                self.edit(lambda d: d["roles_funnel"][1].__setitem__("count", bad))
                run = support.run_desk(self.export, "render", "--out", str(self.tmp / "out"), command=support.DESK_UNRULED)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertNotIn("Traceback", run.stderr)
                text = self.page()
                self.assertEqual(self.column_figures(text, "count"), ["2000", "150", "60", "8", "3", "4"])
                panel = self.panel(text)
                self.assertIn("Pending (Career export): Triaged</p>", panel)
                self.assertEqual(panel.count("Triaged"), 1)  # no column of it, in either form

    def test_a_funnel_row_missing_its_count_or_stage_key_still_renders(self):
        # A row with a key absent must not stop render. The count case pins its pending line below; the stage case pins only the exit code and no Traceback on stderr.
        self.edit(lambda d: d["roles_funnel"][1].pop("count"))
        run = support.run_desk(self.export, "render", "--out", str(self.tmp / "out"), command=support.DESK_UNRULED)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn("Traceback", run.stderr)
        text = self.page()
        self.assertEqual(self.column_figures(text, "count"), ["2000", "150", "60", "8", "3", "4"])
        panel = self.panel(text)
        self.assertIn("Pending (Career export): Triaged</p>", panel)
        self.assertEqual(panel.count("Triaged"), 1)
        shutil.rmtree(self.export)
        shutil.copytree(FIXTURE, self.export)
        self.edit(lambda d: d["roles_funnel"][1].pop("stage"))
        run = support.run_desk(self.export, "render", "--out", str(self.tmp / "out"), command=support.DESK_UNRULED)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn("Traceback", run.stderr)

    def test_no_percent_without_a_first_count_and_no_chart_without_columns(self):
        self.edit(lambda d: d["roles_funnel"][0].__setitem__("count", None))
        text = self.page()
        self.assertEqual(self.column_figures(text, "count")[0], "640")
        self.assertEqual(self.column_figures(text, "percent"), [])
        self.assertNotIn("% of", self.panel(text))
        self.edit(lambda d: [row.__setitem__("count", 0) for row in d["roles_funnel"]])
        panel = self.panel()
        self.assertIn("No role funnel in this export.", panel)
        self.assertNotIn("fx-wide", panel)
        self.assertIn("7 live applications are not plotted", panel)

    def test_a_label_is_escaped_or_withheld(self):
        # Deliberate test inputs: markup and an amount-shaped string in a label.
        self.edit(lambda d: d["roles_funnel"][1].__setitem__("stage", "<b>x</b>"))
        text = self.page()
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", self.panel(text))
        self.assertNotIn("<b>", text)
        self.edit(lambda d: d["roles_funnel"][1].__setitem__("stage", "Band $1,000"))
        text = self.page()
        self.assertNotIn("1,000", text)
        self.assertNotIn("$", text)
        self.assertIn('<div class="fx-label">\u2013</div>', self.panel(text))
        # The unsent title and, in the older table, this label: the chart adds nothing to the count.
        self.assertEqual(keys_of(text).keys["page.redacted"], "2")
        self.assertEqual(keys_of(self.page(support.UNRULED / "export-jobs-page")).keys["page.redacted"], "1")

    def test_the_panel_does_not_say_where_the_funnel_starts(self):
        self.assertIn('<p class="quiet">Roles that ever reached each stage.</p>', self.panel())
        self.assertNotIn("starts at applied", self.page())

    def test_a_long_stage_name_has_a_break_point_after_each_underscore_in_both_forms(self):
        self.edit(lambda d: d["roles_funnel"][1].update(stage="Resume_to_recruiter"))
        panel = self.panel()
        self.assertIn('<div class="fx-label">Resume_<wbr>to_<wbr>recruiter</div>', panel)  # the wide form
        self.assertIn('<span class="fx-label">Resume_<wbr>to_<wbr>recruiter</span>', panel)  # the narrow form

    def test_an_unnamed_stage_key_is_shown_by_its_word_never_as_the_code(self):
        self.edit(lambda d: d["roles_funnel"][1].update(stage="", key="resume_to_recruiter"))
        panel = self.panel()
        self.assertIn('<div class="fx-label">Resume to recruiter</div>', panel)
        self.assertNotIn("resume_", panel)
        self.edit(lambda d: d["roles_funnel"][1].update(stage="", key="some_new_code"))
        panel = self.panel()
        self.assertIn('<div class="fx-label">some_<wbr>new_<wbr>code</div>', panel)  # no word: the code itself
        self.assertNotIn("stage not known", panel)

    def test_a_withheld_key_stage_or_id_matches_nothing_and_stays_counted(self):
        mark = chr(0x2069)
        vocab = self.export / "vocab.json"
        words = json.loads(vocab.read_text(encoding="utf-8"))
        words["STAGE_VOCAB"].append("applied" + mark)
        vocab.write_text(json.dumps(words), encoding="utf-8")

        def plant(d):
            d["roles_funnel"][1]["key"] = "triaged" + mark  # the Triaged column
            d["applications"][0]["latest_stage"] = "applied" + mark  # both become the dash: they must not meet
            d["applications"][1]["application_id"] = "app-a02" + mark

        self.edit(plant)
        text = self.page()
        self.assertNotIn(mark, text)
        panel = self.panel(text)
        self.assertEqual([col for col, _, _ in self.marks(panel)], [3, 3, 3, 4, 5, 6])  # app-a02 keeps its mark
        self.assertIn("1 live application is not plotted: its stage has no column here.", panel)
        self.assertEqual(keys_of(text).keys["funnel.chart.live_count"], "7")  # 6 marks and the 1 said
        self.assertEqual(self.column_figures(text, "count"), ["2000", "640", "150", "60", "8", "3", "4"])
        run = support.run_desk(self.export, "dump", command=support.DESK_UNRULED)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["jobs_funnel"]["roles_funnel"][1]["key"], "\u2013")

    def test_no_link_image_script_or_external_reference(self):
        text = self.page()
        p = keys_of(text)
        self.assertFalse(p.tags & {"a", "img", "script", "iframe", "link", "object", "embed", "form", "video", "audio", "source"})
        self.assertFalse({a for a in p.attrs if a in ("href", "src", "srcset", "action")} | {a for a in p.attrs if a.startswith("on")})
        self.assertNotRegex(text, r"https?://|url\(|@import")
        self.assertIn("<svg", text)  # control: the drawing is on the page


if __name__ == "__main__":
    unittest.main()
