"""The Application steps panel. Invented fixtures only (fixtures/export-steps/).

A refusal of one entry names a rule and the entry's ordinal, never a value; a
refusal of the whole feed has no ordinal to name.
"""

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import unittest

import support
from support import ExportCase

from career_desk.page import build_page

NOW = datetime.datetime(2099, 3, 12, 12, 0)
STEPS = support.ROOT / "fixtures" / "export-steps"
NAMES = [
    "posting saved", "employer research", "requirement map", "apply-or-drop verdict", "resume",
    "resume lines approved", "letter", "letter lines approved", "letter structure", "reader test", "files to send",
]
APPROVALS = ["resume lines approved", "letter lines approved"]
SENTENCE = "the invented badger kept a secret"


class StepsCase(ExportCase):
    def setUp(self):
        super().setUp()
        shutil.rmtree(self.export)
        shutil.copytree(STEPS, self.export)

    def page(self, now=NOW):
        text, _ = build_page(self.env(), support.SCHEMA_DIR, now)
        return text

    def panel(self, text=None):
        text = self.page() if text is None else text
        start = text.index("<h3>Application steps</h3>")
        return text[start:text.index("</section>", start)]

    def feed(self):
        return json.loads((self.export / "application-steps.json").read_text(encoding="utf-8"))

    def write(self, doc):
        (self.export / "application-steps.json").write_text(json.dumps(doc), encoding="utf-8")

    def edit(self, change):
        """Start from the shipped feed, apply change(applications), write it."""
        doc = json.loads((STEPS / "application-steps.json").read_text(encoding="utf-8"))
        change(doc["applications"])
        self.write(doc)

    def edit_manifest(self, change):
        path = self.export / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        change(data["feeds"])
        path.write_text(json.dumps(data), encoding="utf-8")

    def cli(self, *args):
        env = dict(os.environ, DESK_EXPORT_DIR=str(self.export), PYTHONPATH=str(support.ROOT / "src"),
                   PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
        return subprocess.run([sys.executable, "-m", "career_desk", *args], env=env,
                              capture_output=True, text=True, encoding="utf-8")

    def assert_refused(self, change, rule, number=2):
        self.edit(change)
        panel = self.panel()
        self.assertIn(f'<span class="mono">{rule}</span>', panel)
        self.assertNotIn('class="app"', panel)
        run = self.cli("dump")
        self.assertEqual(run.returncode, 2, run.stdout)
        self.assertEqual(run.stdout, "")
        self.assertIn(f"refused: application-steps: application {number}: {rule}: ", run.stderr)
        return run.stderr

    def assert_accepted(self, change):
        self.edit(change)
        self.assertNotIn("Refused.", self.panel())
        run = self.cli("dump")
        self.assertEqual(run.returncode, 0, run.stderr)


def step(app, name):
    return next(s for s in app["steps"] if s["name"] == name)


class TestCards(StepsCase):
    def test_three_cards_and_dump_numbers_equal_page_numbers(self):
        panel = self.panel()
        self.assertEqual(panel.count('class="app"'), 3)
        self.assertIn("<h4><bdi>Acme Widgets</bdi>, <bdi>Widget Analyst</bdi></h4>", panel)
        self.assertIn("<h4><bdi>Globex Gadgets</bdi>, <bdi>Gadget Lead</bdi></h4>", panel)
        run = self.cli("dump")
        self.assertEqual(run.returncode, 0, run.stderr)
        model = json.loads(run.stdout)
        rows = model["application_steps"]
        self.assertEqual([r["n"] for r in rows], [1, 2, 3])
        self.assertEqual([r["in_index"] for r in rows], [True, True, True])
        expected = {}
        for r in rows:
            self.assertEqual(sorted(r), ["in_index", "n", "send", "steps", "versions"])
            for i, s in enumerate(r["steps"], 1):
                if s.get("unapproved"):
                    expected[f"steps.{r['n']}.{i}.unapproved"] = str(s["unapproved"])
            for kind in ("resume", "letter"):
                if r["versions"][kind]["count"]:  # a zero is written in words, not as a number
                    expected[f"steps.{r['n']}.{kind}.count"] = str(r["versions"][kind]["count"])
        self.assertEqual(dict(re.findall(r'data-key="(steps\.[^"]+)">([^<]*)<', panel)), expected)
        self.assertEqual(expected["steps.2.4.unapproved"], "4")  # control: the numbers are the feed's
        self.assertEqual(panel.count("<li>"), sum(len(r["steps"]) for r in rows))

    def test_state_is_a_word_and_the_lines_read_as_written(self):
        panel = self.panel()
        self.assertIn('<span class="mark done">done</span> posting saved', panel)
        self.assertIn('<span class="mark left">to do</span> posting saved', panel)
        self.assertIn('</span> résumé lines approved', panel)
        text = re.sub(r"<[^>]+>", "", panel)
        self.assertIn("4 lines not approved", text)
        self.assertIn("1 line not approved", text)
        self.assertNotIn("0 lines not approved", text)
        self.assertIn("Versions: résumé: 2 versions, latest v2, dated 2099-03-02; letter: 1 version, latest v1, dated 2099-03-04", text)
        self.assertIn("Versions: no résumé yet; no letter yet", text)
        self.assertIn("Send: sent, 2099-02-22", text)
        self.assertIn("Send: not sent", text)
        self.assertNotRegex(text, r"\bresume\b|\bleft\b")

    def test_a_sent_application_says_not_done_not_to_do(self):
        self.edit(lambda a: a[0].__setitem__("send", {"state": "sent", "on": "2099-03-01"}))
        card = self.panel().split('<div class="app">')[1]
        self.assertIn('<span class="mark left">not done</span> posting saved', card)
        self.assertNotIn("to do", card)
        self.assertIn("Send: sent, 2099-03-01", card)

    def test_an_unsent_application_still_says_to_do(self):
        card = self.panel().split('<div class="app">')[1]
        self.assertIn('<span class="mark left">to do</span> posting saved', card)
        self.assertNotIn("not done", card)

    def test_the_feed_keeps_its_own_step_state_when_sent(self):
        self.edit(lambda a: a[0].__setitem__("send", {"state": "sent", "on": "2099-03-01"}))
        run = self.cli("dump")
        self.assertEqual(run.returncode, 0, run.stderr)
        first = json.loads(run.stdout)["application_steps"][0]
        self.assertEqual(first["send"]["state"], "sent")
        self.assertEqual({s["state"] for s in first["steps"]}, {"left"})

    def test_no_card_states_a_step_total(self):
        self.assertNotIn("steps listed", self.page())  # the shipped feed has two short cards
        self.edit(lambda a: a[0].__setitem__("steps", []))
        self.assertNotIn("steps listed", self.page())

    def test_the_versions_line_says_what_it_counts(self):
        for count, words in ((0, "no résumé yet"), (1, "résumé: 1 version, latest v1"), (2, "résumé: 2 versions, latest v2")):
            with self.subTest(count=count):
                one = {"count": count, "latest": f"v{count}" if count else "", "day": ""}
                self.edit(lambda a, v=one: a[0]["versions"].__setitem__("resume", v))
                card = re.sub(r"<[^>]+>", "", self.panel().split('class="app"')[1])
                self.assertIn(f"Versions: {words}; no letter yet", card)

    def test_the_panel_follows_the_jobs_panels(self):
        text = self.page()
        self.assertLess(text.index("<h3>Jobs: withheld text</h3>"), text.index("<h3>Application steps</h3>"))

    def test_an_id_absent_from_the_index_shows_the_ordinal_and_no_id(self):
        self.edit(lambda a: a[2].__setitem__("id", "A7390"))  # planted: the index has no such row
        panel = self.panel()
        self.assertIn("<h4>Application 3, not in the index</h4>", panel)
        for ident in ("A2915", "A4071", "A0382", "A7390"):
            self.assertNotIn(ident, panel)
        run = self.cli("dump")
        rows = json.dumps(json.loads(run.stdout)["application_steps"])
        for ident in ("A2915", "A4071", "A0382", "A7390"):
            self.assertNotIn(ident, rows)
        self.assertNotIn("A7390", self.page())
        self.assertIn("application-steps: 1 row matches no application", self.page())

    def test_index_heading_is_escaped(self):
        path = self.export / "applications-index.csv"
        path.write_text(path.read_text(encoding="utf-8").replace("Acme Widgets", "O'Acme & Widgets"), encoding="utf-8")
        panel = self.panel()
        self.assertNotIn("O'Acme", panel)
        self.assertIn("<h4><bdi>O&#x27;Acme &amp; Widgets</bdi>, <bdi>Widget Analyst</bdi></h4>", panel)

    def test_an_index_not_read_claims_nothing_about_an_application(self):
        path = self.export / "applications-index.csv"
        shipped = path.read_text(encoding="utf-8")
        def no_entry():
            self.edit_manifest(lambda f: f.pop(0))
            support.move_out(self.export, path.name)  # no row names it now

        cases = {
            "no entry": no_entry,
            "file gone": path.unlink,
            "refused": lambda: path.write_text(shipped.replace("2099-03-01", "soon"), encoding="utf-8"),
        }
        for label, unread in cases.items():
            with self.subTest(label):
                shutil.copy(STEPS / "manifest.json", self.export / "manifest.json")
                path.write_text(shipped, encoding="utf-8")
                unread()
                panel = self.panel()
                self.assertEqual(re.findall(r"<h4>(.*?)</h4>", panel), ["Application 1", "Application 2", "Application 3"])
                self.assertNotIn("not in the index", panel)
                self.assertIn("No applications index was read", panel)
                if label == "no entry":  # a listed index that was not read refuses dump (TestStates)
                    run = self.cli("dump")
                    self.assertEqual(run.returncode, 0, run.stderr)
                    self.assertEqual([r["in_index"] for r in json.loads(run.stdout)["application_steps"]], [None] * 3)

    def test_an_index_that_was_read_and_is_empty_says_not_in_the_index(self):
        path = self.export / "applications-index.csv"
        path.write_text(path.read_text(encoding="utf-8").splitlines()[0] + "\n", encoding="utf-8")
        self.assertEqual(self.panel().count("not in the index"), 3)
        run = self.cli("dump")
        self.assertEqual([r["in_index"] for r in json.loads(run.stdout)["application_steps"]], [False] * 3)

    def test_same_feed_and_clock_give_the_same_bytes(self):
        self.assertEqual(self.page().encode("utf-8"), self.page().encode("utf-8"))

    def test_no_card_label_uses_a_private_word(self):
        # planted beside the three indexed cards, so the "not in the index" label is scanned too
        self.edit(lambda a: a.append(dict(a[2], id="A7390")))
        panel = self.panel()
        self.assertIn("Application 4, not in the index", panel)
        self.assertEqual(panel.count("<h4><bdi>"), 3)
        text = re.sub(r"<[^>]+>", " ", re.sub(r"</?bdi>", "", panel))  # a wrapper, not a word break
        for known in sorted(NAMES, key=len, reverse=True) + ["Acme Widgets, Widget Analyst", "Globex Gadgets, Gadget Lead",
                                                              "Initech Sprockets, Sprocket Planner"]:
            text = text.replace(known.replace("resume", "résumé"), " ")
        words = set(re.findall(r"[^\W\d_]{2,}", text))
        allowed = set("Application steps Source the feed As of UTC done to do lines line not approved Versions "
                      "no yet résumé letter latest dated version versions Send sent in index".split())
        self.assertEqual(words - allowed, set())

    def test_fixture_folder_passes_the_name_scan(self):
        self.assertEqual(support.name_scan(STEPS), [])


class TestStates(StepsCase):
    def test_no_steps_feed(self):
        self.edit_manifest(lambda f: f.pop())
        support.move_out(self.export, "application-steps.json")
        panel = self.panel()
        self.assertIn("No application steps feed delivered.", panel)
        self.assertNotIn('class="hint"', panel)
        self.assertNotIn("stale", self.panel(self.page(NOW + datetime.timedelta(days=60))))
        run = self.cli("dump")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn("application_steps", json.loads(run.stdout))

    def test_dump_without_the_feed_is_the_dump_with_it_less_the_one_key(self):
        with_feed = json.loads(self.cli("dump").stdout)
        self.edit_manifest(lambda f: f.pop())
        support.move_out(self.export, "application-steps.json")
        without = json.loads(self.cli("dump").stdout)
        del with_feed["application_steps"]
        self.assertEqual(with_feed, without)

    def test_zero_applications(self):
        self.write({"schema_version": 1, "applications": []})
        self.assertIn("There are no applications in this feed.", self.panel())
        run = self.cli("dump")
        self.assertEqual((run.returncode, run.stdout), (2, ""))
        self.assertIn("no applications", run.stderr)

    def test_one_application(self):
        self.edit(lambda apps: apps.__delitem__(slice(1, None)))
        self.assertEqual(self.panel().count('class="app"'), 1)

    def test_stale_feed_is_marked_and_keeps_its_cards(self):
        self.assertNotIn("stale", self.panel())
        panel = self.panel(self.page(datetime.datetime(2099, 4, 9, 9, 0)))
        self.assertIn("stale, 30 d", panel)
        self.assertEqual(panel.count('class="app"'), 3)

    def test_two_steps_feeds_are_refused_by_rule_name(self):
        self.edit_manifest(lambda f: f.append(dict(f[-1], name="second")))
        panel = self.panel()
        self.assertIn('<span class="mono">steps feed</span>', panel)
        self.assertNotIn('class="app"', panel)
        run = self.cli("dump")
        self.assertEqual((run.returncode, run.stdout), (2, ""))
        self.assertIn("more than one steps feed", run.stderr)

    def test_dump_refuses_an_index_that_is_listed_and_not_read(self):
        path = self.export / "applications-index.csv"
        shipped = path.read_text(encoding="utf-8")
        self.assertEqual(self.cli("dump").returncode, 0)  # control
        for label, spoil, line in (
                ("refused", lambda: path.write_text(shipped.replace("2099-03-01", "soon"), encoding="utf-8"),
                 "refused: applications-index: line 2: date\n"),
                ("file gone", path.unlink, "refused: applications-index: file missing\n")):
            with self.subTest(label):
                spoil()
                run = self.cli("dump")
                self.assertEqual((run.returncode, run.stdout, run.stderr), (2, "", line))

    def test_missing_file(self):
        (self.export / "application-steps.json").unlink()
        self.assertIn("No feed found.", self.panel())
        self.assertEqual(self.cli("dump").returncode, 2)

    def test_a_manifest_entry_needs_a_freshness_stamp(self):
        for change in (lambda f: f[-1].pop("freshness"), lambda f: f[-1].__setitem__("freshness", "lately")):
            shutil.copy(STEPS / "manifest.json", self.export / "manifest.json")
            self.edit_manifest(change)
            self.assertIn('<span class="mono">freshness</span>', self.panel())
            self.assertEqual(self.cli("dump").returncode, 2)

    def test_top_level_shape(self):
        for doc, rule in (
            ({"schema_version": 1}, "missing key"),
            ({"schema_version": 1, "applications": [], "trail": []}, "unexpected key"),
            ({"schema_version": 2, "applications": []}, "schema_version"),
            ({"schema_version": 1, "applications": {}}, "type"),
        ):
            with self.subTest(rule):
                self.write(doc)
                self.assertIn(f'<span class="mono">{rule}</span>', self.panel())
                self.assertEqual(self.cli("dump").returncode, 2)


class TestRefusals(StepsCase):
    def test_a_step_name_outside_the_list_is_refused(self):
        err = self.assert_refused(lambda a: a[1]["steps"][0].__setitem__("name", "cover note"), "step name")
        self.assertNotIn("cover note", err)
        self.assertNotIn("cover note", self.page())

    def test_each_of_the_eleven_names_passes(self):
        schema = json.loads((support.SCHEMA_DIR / "application-steps.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["step_names"], NAMES)
        self.assertEqual(schema["approval_step_names"], APPROVALS)
        self.assert_accepted(lambda a: a[1].__setitem__("steps", [{"name": n, "state": "done"} for n in NAMES]))
        panel = self.panel()
        for name in NAMES:
            self.assertIn(f"</span> {name.replace('resume', 'résumé')}", panel)

    def test_a_repeated_step_name_is_refused(self):
        self.assert_refused(lambda a: a[1]["steps"].append(dict(a[1]["steps"][0])), "repeated step")

    def test_step_state(self):
        for bad in ("blocked", "", None, ["done"]):
            with self.subTest(bad=bad):
                self.assert_refused(lambda a, b=bad: a[1]["steps"][0].__setitem__("state", b), "step state")

    def test_id_length_and_charset(self):
        self.assert_accepted(lambda a: a[1].__setitem__("id", "A1234"))
        self.assert_accepted(lambda a: a[1].__setitem__("id", "Z123456"))
        for bad in ("a" * 64, "A.b_c:d-9", "A123", "A1234567", "a1234", "a" * 65, "", "A 1", "A/1", "A1234\n", "é1234",
                    7, None, ["A1"], {"id": 1}):
            with self.subTest(bad=bad):
                self.assert_refused(lambda a, b=bad: a[1].__setitem__("id", b), "id")

    def test_a_repeated_id_is_refused(self):
        err = self.assert_refused(lambda a: a[1].__setitem__("id", a[0]["id"]), "repeated id")
        self.assertNotIn("A2915", err)

    def test_extra_keys_are_refused_at_every_level(self):
        places = {
            "application": lambda a: a[1],
            "step": lambda a: a[1]["steps"][0],
            "versions": lambda a: a[1]["versions"],
            "resume": lambda a: a[1]["versions"]["resume"],
            "send": lambda a: a[1]["send"],
        }
        for key in ("detail", "latest_change", "trail"):
            for where, pick in places.items():
                with self.subTest(key=key, where=where):
                    err = self.assert_refused(lambda a, p=pick, k=key: p(a).__setitem__(k, "x"), "unexpected key")
                    self.assertNotIn(key, err)
        self.assert_accepted(lambda a: None)  # the schema's own keys

    def test_missing_keys_are_refused_at_every_level(self):
        for label, change in {
            "id": lambda a: a[1].pop("id"),
            "steps": lambda a: a[1].pop("steps"),
            "name": lambda a: a[1]["steps"][0].pop("name"),
            "state": lambda a: a[1]["steps"][0].pop("state"),
            "letter": lambda a: a[1]["versions"].pop("letter"),
            "day": lambda a: a[1]["versions"]["resume"].pop("day"),
            "on": lambda a: a[1]["send"].pop("on"),
        }.items():
            with self.subTest(label):
                self.assert_refused(change, "missing key")

    def test_wrong_container_types(self):
        for label, change in {
            "application": lambda a: a.__setitem__(1, "A0382"),
            "steps": lambda a: a[1].__setitem__("steps", {}),
            "step": lambda a: a[1]["steps"].__setitem__(0, "resume"),
            "versions": lambda a: a[1].__setitem__("versions", []),
            "resume": lambda a: a[1]["versions"].__setitem__("resume", 2),
            "send": lambda a: a[1].__setitem__("send", None),
        }.items():
            with self.subTest(label):
                self.assert_refused(change, "type")

    def test_step_name_of_a_wrong_type(self):
        for bad in (["resume"], {"a": 1}, None, 3):
            with self.subTest(bad=bad):
                self.assert_refused(lambda a, b=bad: a[1]["steps"][0].__setitem__("name", b), "step name")

    def test_unapproved_on_another_row_or_out_of_range_is_refused(self):
        self.assert_refused(lambda a: step(a[1], "resume").__setitem__("unapproved", 0), "unapproved")
        for bad in (-1, 1000, True, 1.0, "4", None):
            with self.subTest(bad=bad):
                self.assert_refused(lambda a, b=bad: step(a[1], APPROVALS[0]).__setitem__("unapproved", b), "unapproved")

    def test_unapproved_passes_on_both_approval_rows(self):
        for name in APPROVALS:
            for good in (0, 999):
                with self.subTest(name=name, good=good):
                    self.assert_accepted(lambda a, n=name, g=good: step(a[1], n).__setitem__("unapproved", g))

    def test_versions(self):
        cases = [
            ("count", -1, "version count"), ("count", True, "version count"), ("count", "2", "version count"),
            ("count", 0, "latest version"),  # latest is v2: must be empty when the count is 0
            ("latest", "", "latest version"), ("latest", "v0", "latest version"), ("latest", "2", "latest version"),
            ("latest", "v2\n", "latest version"), ("latest", 2, "latest version"),
            ("day", "2099-02-30", "version day"), ("day", "20990302", "version day"), ("day", None, "version day"),
        ]
        for key, bad, rule in cases:
            with self.subTest(key=key, bad=bad):
                self.assert_refused(lambda a, k=key, b=bad: a[1]["versions"]["resume"].__setitem__(k, b), rule)
        self.assert_accepted(lambda a: a[1]["versions"]["resume"].__setitem__("day", ""))

    def test_send(self):
        for key, bad, rule in (("state", "queued", "send state"), ("state", "", "send state"),
                               ("on", "soon", "send day"), ("on", "2099-13-01", "send day"), ("on", 5, "send day")):
            with self.subTest(key=key, bad=bad):
                self.assert_refused(lambda a, k=key, b=bad: a[1]["send"].__setitem__(k, b), rule)

    def test_a_planted_sentence_is_refused_and_printed_nowhere(self):
        places = {
            "id": lambda a, v: a[1].__setitem__("id", v),
            "name": lambda a, v: a[1]["steps"][0].__setitem__("name", v),
            "latest": lambda a, v: a[1]["versions"]["resume"].__setitem__("latest", v),
            "on": lambda a, v: a[1]["send"].__setitem__("on", v),
        }
        rules = {"id": "id", "name": "step name", "latest": "latest version", "on": "send day"}
        for field, put in places.items():
            for planted in (SENTENCE, "draft: " + SENTENCE):
                with self.subTest(field=field, planted=planted):
                    err = self.assert_refused(lambda a, p=put, v=planted: p(a, v), rules[field])
                    runs = [self.cli(), self.cli("render", "--out", str(self.tmp / "out"))]
                    said = [err, self.page()] + [r.stdout + r.stderr for r in runs]
                    for output in said:
                        self.assertNotIn("badger", output)
                        self.assertNotIn("draft:", output)

    def test_a_draft_id_is_refused_and_printed_nowhere(self):
        # the id is opaque now ([A-Z] and 4 to 6 digits): a draft-shaped one is refused, and still printed nowhere
        self.edit(lambda a: a[1].__setitem__("id", "draft:invented-badger"))
        runs = [self.cli(), self.cli("dump"), self.cli("render", "--out", str(self.tmp / "out"))]
        self.assertEqual([r.returncode for r in runs], [2, 2, 0], [r.stderr for r in runs])
        written = (self.tmp / "out" / "index.html").read_text(encoding="utf-8")
        for output in [self.page(), written] + [r.stdout + r.stderr for r in runs]:
            self.assertNotIn("draft:", output)
        self.assertIn('<span class="mono">id</span>', self.panel())

    def test_the_panel_holds_no_path_and_no_web_address(self):
        for now in (NOW, NOW + datetime.timedelta(days=60)):
            text = re.sub(r"<[^>]+>", " ", self.panel(self.page(now)))
            for banned in ("http", "/", ".json", ".csv"):
                self.assertNotIn(banned, text)


if __name__ == "__main__":
    unittest.main()
