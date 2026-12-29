"""The Jobs section of the one page. Invented fixtures only (fixtures/export-jobs-page/).

Each rule has a control beside it. The read-back test parses index.html and compares its numbers with `dump`.
"""

import datetime
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

import support
from support import ROOT

from career_desk.jobs_page import DASH, _local_interview
from career_desk.loader import ENV_VAR
from career_desk.page import build_page, render

PAGE = ROOT / "fixtures" / "export-jobs-page"
FRESH = datetime.datetime(2099, 3, 12, 12, 0)   # two days after the fixture stamps
STALE = datetime.datetime(2099, 6, 1, 12, 0)    # 83 days after


class Keys(HTMLParser):
    """Collects every data-key cell's text, and every tag name and attribute seen."""

    def __init__(self):
        super().__init__()
        self.keys, self.tags, self.attrs, self._open = {}, set(), set(), None

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        self.attrs.update(k for k, _ in attrs)
        key = dict(attrs).get("data-key")
        if key:
            self._open = key
            self.keys[key] = ""

    def handle_data(self, data):
        if self._open:
            self.keys[self._open] += data

    def handle_endtag(self, tag):
        self._open = None


def keys_of(text):
    p = Keys()
    p.feed(text)
    return p


class JobsPageCase(unittest.TestCase):
    RULED = True  # False: rich or hostile input, fed past the intake checks (support.UNRULED)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.export = self.tmp / "export"
        shutil.copytree(PAGE if self.RULED else support.UNRULED / PAGE.name, self.export)
        if not self.RULED:
            support.unruled(self)

    def page(self, now=FRESH):
        text, _ = build_page({ENV_VAR: str(self.export)}, support.SCHEMA_DIR, now)
        return text

    def desk(self):
        return [sys.executable, "-B", "-m", "career_desk"] if self.RULED else support.DESK_UNRULED

    def manifest(self, edit):
        path = self.export / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        edit(data["feeds"])
        path.write_text(json.dumps(data), encoding="utf-8")

    def dump(self):
        env = {k: v for k, v in os.environ.items() if k != ENV_VAR}
        env.update({ENV_VAR: str(self.export), "PYTHONPATH": str(ROOT / "src")})
        run = subprocess.run([*self.desk(), "dump"], capture_output=True, text=True, env=env, cwd=str(ROOT))
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)


class TestSections(JobsPageCase):
    def test_every_section_is_present_and_fresh(self):
        text = self.page()
        for title in ("Jobs: counts", "Jobs: rail", "Jobs: funnel and live applications", "Jobs: offer target",
                      "Jobs: work search", "Jobs: pinned interviews", "Jobs: unsent applications", "Jobs: deadline"):
            self.assertIn(f"<h3>{title}</h3>", text)
        self.assertNotIn("Jobs: counts</h3>\n<p class=\"src\">Source: export.json. As of 2099-03-10 09:00 UTC · stale", text)
        self.assertNotIn("· stale", text)

    def test_about_this_data_defines_no_reply(self):
        about = support.panel(self.page(), "Jobs: about this data")
        self.assertIn("<summary>About this data</summary>", about)
        self.assertIn("<dt>No reply:</dt><dd>21 or more days of silence. It is not a rejection.</dd>", about)

    def test_deadline_panel_has_the_scroll_line_and_the_counts_panel_does_not(self):
        text = self.page()

        def panel(title):
            return text[text.index(f"<h3>{title}</h3>"):].split("</section>")[0]

        line = '<p class="hint">Scroll sideways for the rest of each value.</p>'
        self.assertIn(line, panel("Jobs: deadline"))
        self.assertNotIn('class="hint"', panel("Jobs: counts"))  # control: a table that fits
        self.assertIn("As of 2099-03-10 09:00 UTC.", panel("Jobs: counts"))

    def test_stale_feed_is_marked_stale_and_its_numbers_still_show(self):
        text = self.page(STALE)
        self.assertIn("· stale, 83 d", text)
        self.assertEqual(keys_of(text).keys["summary.live"], "5")

    def test_stale_boundary_is_the_pages_rule(self):
        stamp = datetime.datetime(2099, 3, 10, 9, 0)
        self.assertNotIn("· stale", self.page(stamp + datetime.timedelta(days=14)))
        self.assertIn("· stale", self.page(stamp + datetime.timedelta(days=15)))

    def test_missing_export_shows_its_state_and_no_number(self):
        (self.export / "export.json").unlink()
        text = self.page()
        self.assertIn("<h3>Jobs</h3>", text)
        self.assertIn("No feed found.", text)
        self.assertNotIn("Jobs: counts", text)
        self.assertEqual({k for k in keys_of(text).keys if k.startswith(("summary.", "rail.", "funnel."))}, set())
        self.assertNotIn("Jobs: deadline</h3>\n<p class=\"src\">Source: deadline.json. As of", text.replace("Not shown", "Not shown"))
        self.assertIn("Not shown: the deadline needs a readable export", text)
        self.assertEqual(keys_of(text).keys.get("deadline.date"), None)

    def test_refused_export_shows_the_rule_and_no_number(self):
        path = self.export / "export.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        del doc["generated_at"]
        path.write_text(json.dumps(doc), encoding="utf-8")
        text = self.page()
        self.assertIn("Refused.", text)
        self.assertEqual({k for k in keys_of(text).keys if k.startswith(("summary.", "rail.", "funnel."))}, set())

    def test_refused_view_model_shows_the_rule_never_a_value(self):
        path = self.export / "export.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["funnel"]["applied"]["count"] += 1  # passes the file's schema, fails the view model's own count rule
        doc["roles_funnel_note"] = "PLANTED-VALUE-9f3a"
        path.write_text(json.dumps(doc), encoding="utf-8")
        text = self.page()
        self.assertIn("count mismatch", text)
        self.assertNotIn("PLANTED-VALUE-9f3a", text)
        self.assertEqual({k for k in keys_of(text).keys if k.startswith(("summary.", "rail."))}, set())

    def test_no_export_feed_in_the_manifest_is_a_no_feed_panel_not_zeros(self):
        self.manifest(lambda f: [f.pop(i) for i in (2, 0)])
        for name in ("export.json", "deadline.json"):
            support.move_out(self.export, name)
        text = self.page()
        self.assertIn("<h3>Jobs</h3>", text)
        self.assertIn("No feed found.", text)
        self.assertEqual(keys_of(text).keys, {})

    def test_a_vocab_feed_with_an_unreadable_stamp_draws_no_jobs_figure(self):
        for fixture in ("export-jobs-core", "export-jobs-deadline"):
            with self.subTest(fixture):
                shutil.rmtree(self.export)
                shutil.copytree(ROOT / "fixtures" / fixture, self.export)
                self.assertIn('data-key="summary.live"', self.page())  # control: the unchanged copy
                self.manifest(lambda f: [x.__setitem__("freshness", "yesterday") for x in f if x["schema"] == "vocab"])
                text = self.page()
                self.assertEqual(keys_of(text).keys, {})
                jobs = text[text.index("<h3>Jobs</h3>"):].split("</section>")[0]
                self.assertIn('rule <span class="mono">freshness</span>', jobs)
                env = dict(os.environ, **{ENV_VAR: str(self.export), "PYTHONPATH": str(ROOT / "src")})
                for args in ((), ("dump",)):
                    run = subprocess.run([sys.executable, "-B", "-m", "career_desk", *args], capture_output=True, text=True, env=env)
                    self.assertEqual(run.returncode, 2, run.stderr)
                    self.assertEqual(run.stderr, "refused: vocab: freshness\n")

    def test_two_export_feeds_are_refused(self):
        self.manifest(lambda f: f.append(dict(f[0], name="export2")))
        text = self.page()
        self.assertIn("export feed", text)
        self.assertNotIn("summary.live", text)

    def test_no_deadline_feed_means_no_deadline_panel(self):
        self.manifest(lambda f: f.pop(2))
        support.move_out(self.export, "deadline.json")
        text = self.page()
        self.assertNotIn("Jobs: deadline", text)
        self.assertIn("Jobs: counts", text)  # control: the rest still shows

    def test_missing_and_refused_deadline_show_their_own_state(self):
        (self.export / "deadline.json").unlink()
        text = self.page()
        self.assertIn("<h3>Jobs: deadline</h3>", text)
        self.assertIn("No feed found.", text)
        self.assertNotIn("deadline.date", text)
        self.assertEqual(keys_of(text).keys["summary.live"], "5")  # the export part is unaffected
        (self.export / "deadline.json").write_text("{}", encoding="utf-8")
        refused = self.page()
        self.assertIn("Refused.", refused)
        self.assertNotIn("deadline.date", refused)

    def test_the_old_fixture_without_an_export_feed_still_renders(self):
        text, _ = build_page({ENV_VAR: str(support.FIXTURE_EXPORT)}, support.SCHEMA_DIR, FRESH)
        self.assertIn("Trail: A4071", text)
        self.assertIn("<h3>Jobs</h3>", text)


class TestPageRules(JobsPageCase):
    RULED = False

    def test_planted_script_never_appears_but_its_escaped_text_does(self):
        text = self.page()
        self.assertNotIn("<script", text.lower())
        self.assertNotIn("<b>", text)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", text)   # control: the planted text reached the page, escaped
        self.assertIn("&lt;script&gt;alert(2)&lt;/script&gt;", text)   # and the deadline feed's
        self.assertIn("Example &amp; &lt;b&gt;company&lt;/b&gt;", text)

    def test_each_company_role_employer_and_title_is_isolated(self):
        path = self.export / "export.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        model = self.dump()
        text = self.page()
        tables = (("Jobs: funnel and live applications", model["jobs_funnel"]["live"], ("company", "role")),
                  ("Jobs: pinned interviews", doc["pinned_interviews"], ("company",)),
                  ("Jobs: unsent applications", doc["unsent_applications"], ("employer_canonical", "title_canonical")))
        for title, rows, keys in tables:
            values = [r[k] for r in rows for k in keys if r.get(k)]
            wrapped = re.findall(r"<td><bdi>(.*?)</bdi></td>", support.panel(text, title))
            with self.subTest(title):
                self.assertTrue(values)  # control: there is something to wrap
                shown = [html.escape(v, quote=True) for v in values if "$" not in v]  # a withheld value is a bare dash
                self.assertEqual(sorted(wrapped), sorted(shown))
        self.assertNotIn("<bdi>\u2013</bdi>", text)

    def test_no_link_image_script_or_external_reference(self):
        text = self.page()
        p = keys_of(text)
        self.assertFalse(p.tags & {"a", "img", "script", "iframe", "link", "object", "embed", "form", "video", "audio", "source"})
        self.assertFalse({a for a in p.attrs if a in ("href", "src", "srcset", "action")} | {a for a in p.attrs if a.startswith("on")})
        self.assertNotRegex(text, r"https?://|url\(|@import")

    def test_pay_shaped_text_is_not_shown_and_the_cell_is_a_dash(self):
        text = self.page()
        self.assertNotIn("1,000", text)
        self.assertNotIn("$", text)
        self.assertNotIn("Example title_canonical", text)           # the whole cell is withheld, not trimmed
        self.assertEqual(keys_of(text).keys["page.redacted"], "1")  # counted, no field named
        self.assertEqual(keys_of(text).keys["deadline.redacted"], "1")
        self.assertIn("Example employer_canonical", text)           # control: its neighbour cell shows

    def test_a_clean_export_withholds_nothing(self):
        (self.export / "export.json").write_text(
            (self.export / "export.json").read_text(encoding="utf-8").replace(", up to $1,000", ""), encoding="utf-8")
        text = self.page()
        self.assertEqual(keys_of(text).keys["page.redacted"], "0")
        self.assertIn("Example title_canonical", text)

    def test_deadline_null_is_a_dash_with_the_count(self):
        k = keys_of(self.page()).keys
        self.assertEqual(k["deadline.date"], "2099-01-15")
        self.assertEqual(k["deadline.redacted"], "1")

    def test_render_writes_one_file_only(self):
        out = self.tmp / "out"
        target = render(out, {ENV_VAR: str(self.export)}, support.SCHEMA_DIR, FRESH)
        self.assertEqual([p.name for p in out.iterdir()], ["index.html"])
        self.assertIn("Jobs: rail", target.read_text(encoding="utf-8"))


class TestReadBack(JobsPageCase):
    def test_numbers_on_the_page_equal_numbers_in_dump(self):
        k = keys_of(self.page()).keys
        d = self.dump()
        for name in ("live", "bench", "applications", "total"):
            self.assertEqual(k[f"summary.{name}"], str(d["summary"][name]), name)
        self.assertEqual(len(d["rail"]), 6)
        for col in d["rail"]:
            self.assertEqual(k[f"rail.{col['key']}"], str(col["count"]), col["key"])
        self.assertEqual({x for x in k if x.startswith("rail.")}, {f"rail.{c['key']}" for c in d["rail"]})
        self.assertEqual(k["deadline.date"], d["deadline_view"]["deadline"]["date"])
        self.assertEqual(k["deadline.target_date"], d["deadline_view"]["targetOfferDate"]["date"])
        self.assertEqual(k["deadline.offers"], str(d["deadline_view"]["offers"]["count"]))
        self.assertEqual(k["funnel.live_count"], str(d["jobs_funnel"]["live_count"]))

    def test_a_changed_export_changes_the_page_and_dump_together(self):
        path = self.export / "export.json"
        before = keys_of(self.page()).keys["summary.live"]
        text = path.read_text(encoding="utf-8")
        doc = json.loads(text)
        doc["roles_without_application"].pop(0)  # a live role leaves the export
        path.write_text(json.dumps(doc), encoding="utf-8")
        after = keys_of(self.page()).keys
        d = self.dump()
        self.assertEqual((before, after["summary.live"]), ("5", "4"))
        self.assertEqual(after["summary.live"], str(d["summary"]["live"]))
        self.assertEqual(after["summary.total"], str(d["summary"]["total"]))
        for col in d["rail"]:
            self.assertEqual(after[f"rail.{col['key']}"], str(col["count"]), col["key"])


class TestManifestWords(JobsPageCase):
    """The export, deadline and steps rows: a manifest field is drawn only in its closed shape."""

    def fresh(self, fixture="export-jobs-page"):
        support.use_fixture(self.export, fixture)

    def three(self):
        return support.three_commands(self, self.export, self.tmp / "out")

    def test_control_unplanted_pages_show_the_file_names(self):
        for fixture, names in (("export-jobs-page", ("export", "vocab", "deadline")),
                               ("export-steps", ("export", "vocab", "application-steps"))):
            with self.subTest(fixture):
                self.fresh(fixture)
                runs, page = self.three()
                self.assertEqual([r.returncode for r in runs], [0, 0, 0], [r.stderr for r in runs])
                for name in names:
                    self.assertIn(f'<td class="mono brk">{name}.json</td><td class="mono">{name}</td>', page)
                self.assertIn("Source: export.json. As of", page)
                self.assertNotIn("not shown", page)

    def test_one_planted_field_at_a_time_on_the_export_deadline_and_steps_rows(self):
        shown = {"file": '<td class="mono brk">not shown</td>', "schema": '<td class="mono">not shown</td>',
                 "freshness": '<td class="nw"></td>'}
        for fixture, row in (("export-jobs-page", 0), ("export-jobs-page", 2), ("export-steps", 3)):
            for field in ("name", "file", "schema", "application_id", "freshness"):
                with self.subTest(fixture=fixture, row=row, field=field):
                    self.fresh(fixture)
                    if field == "file":  # the row's own file, named by nothing after the edit
                        manifest = json.loads((self.export / "manifest.json").read_text(encoding="utf-8"))
                        support.move_out(self.export, manifest["feeds"][row]["file"])
                    support.edit_row(self.export, row, **{field: support.PLANT})
                    _, page = self.three()
                    feeds = support.panel(page, "Feeds")
                    if field == "name":
                        self.assertIn(f"<td>feed {row + 1}</td>", feeds)
                    elif field in shown:
                        self.assertIn(shown[field], feeds)

    def test_a_planted_file_name_in_every_jobs_panel_that_names_a_file(self):
        planted = f"{support.PLANT}.json"
        # A file that is there under a planted name refuses the whole run. The panels are
        # reached with a name the folder may hold that is not the feed's own.
        wrong = "application-steps.json"
        new = planted

        def rename(old, row):
            (self.export / old).rename(self.export / new)
            support.edit_row(self.export, row, file=new)

        def document(name, change):
            path = self.export / name
            doc = json.loads(path.read_text(encoding="utf-8"))
            change(doc)
            path.write_text(json.dumps(doc), encoding="utf-8")

        def export_read():
            rename("export.json", 0)

        def export_missing():
            support.move_out(self.export, "export.json")
            support.edit_row(self.export, 0, file=planted)

        def export_refused():
            rename("export.json", 0)
            (self.export / new).write_text("{}", encoding="utf-8")

        def view_model_refused():
            document("export.json", lambda d: d["funnel"]["applied"].update(count=d["funnel"]["applied"]["count"] + 1))
            rename("export.json", 0)

        def deadline_read():
            rename("deadline.json", 2)

        def deadline_missing():
            support.move_out(self.export, "deadline.json")
            support.edit_row(self.export, 2, file=planted)

        def deadline_view_refused():
            document("export.json", lambda d: d["funnel"].pop("offered"))
            rename("deadline.json", 2)

        def deadline_without_export():
            (self.export / "export.json").unlink()
            rename("deadline.json", 2)

        cases = [  # title, source line, and the refusal's rule where the panel is a refused one
            (export_read, "Jobs: counts", "Source: not shown. As of", None),
            (export_missing, "Jobs", "Source: not shown. No feed found.", None),
            (export_refused, "Jobs", "Source: not shown. Refused.", "missing key"),
            (view_model_refused, "Jobs", "Source: not shown. Refused.", "count mismatch"),
            (deadline_read, "Jobs: deadline", "Source: not shown. As of", None),
            (deadline_missing, "Jobs: deadline", "Source: not shown. No feed found.", None),
            (deadline_view_refused, "Jobs: deadline", "Source: not shown. Refused.", "funnel count"),
            (deadline_without_export, "Jobs: deadline", "Source: not shown.</p>", None),
        ]
        for plant, title, line, rule in cases:
            with self.subTest(plant.__name__):
                if plant not in (export_missing, deadline_missing):  # those two plant no file
                    self.fresh()
                    new = planted
                    plant()
                    support.all_refuse(self, self.export, self.tmp / "out", support.unlisted_line(1))
                self.fresh()
                new = wrong
                plant()
                # past intake binding, which would refuse the name first: the panel code is what is tested
                _, page = support.three_commands(self, self.export, self.tmp / "out", command=support.DESK_UNRULED)
                panel = support.panel(page, title)
                self.assertIn(line, panel)
                if rule:
                    self.assertIn(f'<span class="mono">{rule}</span>', panel)
                self.assertNotIn(wrong, page)

    def test_the_real_loader_refuses_a_panel_feed_under_another_name_and_never_prints_it(self):
        wrong = "application-steps.json"
        for old, row, title in (("export.json", 0, "Jobs"), ("deadline.json", 2, "Jobs: deadline")):
            with self.subTest(old):
                self.fresh()
                (self.export / old).rename(self.export / wrong)
                support.edit_row(self.export, row, file=wrong)
                runs, page = self.three()
                panel = support.panel(page, title)
                self.assertIn("Source: not shown. Refused.", panel)
                self.assertIn('<span class="mono">intake binding</span>', panel)
                for output in [page] + [run.stdout + run.stderr for run in runs]:
                    self.assertNotIn(wrong, output)


class TestStageLabels(JobsPageCase):
    """The ruled export writes stage as "" (intake's written-empty rule) and sends the key. The chart and the
    stage table show the word for the key; a row with neither says the stage is not named. A non-empty stage is tested in test_funnel."""

    def test_an_empty_stage_shows_the_word_for_its_key_and_an_empty_key_says_not_named(self):
        path = self.export / "export.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["roles_funnel"] = [{"stage": "", "key": "applied", "count": 3}, {"stage": "", "key": "", "count": 2}]
        path.write_text(json.dumps(doc), encoding="utf-8")
        text = self.page()
        chart = support.panel(text, "Jobs: stage funnel")
        self.assertEqual(re.findall(r'<div class="fx-label">([^<]*)</div>', chart), ["Applied", "stage not named in the export"])
        table = support.panel(text, "Jobs: funnel and live applications")
        self.assertEqual(re.findall(r'<tr><td(?: class="nw")?>([^<]*)(?: <span class="quiet">[^<]*</span>)?</td><td class="nw" data-key="funnel\.roles\.\d+">',
                                    table), ["Applied", "stage not named in the export"])
        self.assertIn('data-key="funnel.roles.0">3<', table)  # control: the count beside the key is the row's own


def strings_of(tree):
    """Every string in a parsed dump, keys included."""
    if isinstance(tree, dict):
        for key, value in tree.items():
            yield from strings_of(key)
            yield from strings_of(value)
    elif isinstance(tree, list):
        for value in tree:
            yield from strings_of(value)
    elif isinstance(tree, str):
        yield tree


def said(n):
    return f"withheld: {n} values hold a character the Desk does not show\n"


class HiddenCase(JobsPageCase):
    """Plant a character, then read both outputs. Characters are built with chr(): none is typed here."""

    RULED = False  # the loader refuses every one of these now; this is the page's and dump's own rule

    def edit_feed(self, name, change, ascii_only=False):
        path = self.export / name
        doc = json.loads(path.read_text(encoding="utf-8"))
        change(doc)
        path.write_text(json.dumps(doc, ensure_ascii=ascii_only), encoding="utf-8")

    def written(self):
        """The page as `render` writes it: a surrogate that reached the page would fail the write."""
        target = render(self.tmp / "out", {ENV_VAR: str(self.export)}, support.SCHEMA_DIR, FRESH)
        text = target.read_text(encoding="utf-8")
        self.assertNotIn("Refused.", text)
        return text

    def dumped(self):
        """(model, stderr). The model is parsed: in the JSON text a control character is only an escape."""
        run = support.run_desk(self.export, "dump", command=self.desk())
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout), run.stderr

    def assert_absent(self, char, text, model):
        self.assertNotIn(char, text)
        self.assertEqual([s for s in strings_of(model) if char in s], [])


class TestHiddenCharacters(HiddenCase):
    def planted(self, code, ascii_only=False):
        """One character of a barred class in one unsent row's next action, which the page draws once."""
        value = "Example next" + chr(code) + " step"
        self.edit_feed("export.json", lambda d: d["unsent_applications"][0].__setitem__("next_action", value), ascii_only)
        if not ascii_only and code >= 0x20:  # JSON always escapes a C0 control
            self.assertIn(chr(code), (self.export / "export.json").read_text(encoding="utf-8"))
        text = self.written()
        model, err = self.dumped()
        self.assert_absent(chr(code), text, model)
        panel = support.panel(text, "Jobs: unsent applications")
        self.assertIn('<td class="brk">\u2013</td>', panel)
        self.assertIn("<bdi>Example employer_canonical</bdi>", panel)  # its neighbour still shows
        keys = keys_of(text).keys
        self.assertEqual((keys["page.hidden"], keys["page.redacted"]), ("1", "1"))  # two counts, not one
        row = model["unsent_applications"][0]
        self.assertEqual((row["next_action"], row["employer_canonical"]), ("\u2013", "Example employer_canonical"))
        self.assertEqual(err, said(1))

    def test_control_character(self):
        self.planted(0x0007)

    def test_format_character(self):
        self.planted(0x2069)

    def test_lone_surrogate(self):
        self.planted(0xD800, ascii_only=True)

    def test_private_use(self):
        self.planted(0xE000)

    def test_unassigned(self):
        self.planted(0xFDD0)

    def test_line_separator(self):
        self.planted(0x2028)

    def test_paragraph_separator(self):
        self.planted(0x2029)

    def test_invisible_letter(self):
        self.planted(0x3164)

    def test_a_lookalike_letter_is_withheld_from_names(self):
        wide = chr(0xFF21)

        def plant(d):
            d["applications"][0]["employer_canonical"] = "Example " + wide + " Co"
            d["applications"][0]["title_canonical"] = "Example " + wide + " Title"
            d["display"]["roles"][0]["title_display"] = "Example " + wide
            d["pinned_interviews"][0]["company"] = "Example " + wide

        self.edit_feed("export.json", plant)
        text = self.written()
        model, err = self.dumped()
        self.assert_absent(wide, text, model)
        dash = "\u2013"
        app, live = model["applications"][0], model["jobs_funnel"]["live"][0]
        process = model["deadline_view"]["processes"][0]
        self.assertEqual((app["employer_canonical"], app["title_canonical"]), (dash, dash))
        self.assertEqual((live["company"], live["role"]), (dash, dash))
        self.assertEqual((process["employer"], process["title"]), (dash, dash))
        self.assertEqual(model["display"]["roles"][0]["title_display"], dash)
        self.assertEqual(model["pinned_interviews"][0]["company"], dash)
        self.assertIn(dash, [row["company"] for row in model["buckets"]["live"]])
        self.assertEqual(live["next_action"], "Example next")  # the rest of the row still shows
        self.assertIn(f'<td class="mono">app-1</td><td>{dash}</td><td>{dash}</td>', text)
        self.assertEqual(keys_of(text).keys["page.hidden"], "3")  # the live row's two names and the pinned company
        self.assertEqual(err, said(10))  # every place in the model, drawn or not

    def test_keys_are_withheld_and_none_overwrites_another(self):
        bell, dash = chr(7), "\u2013"
        planted = {"phone" + bell: 1, "video" + bell: 2, dash: 4}  # the last is a real key that looks withheld
        self.edit_feed("export.json", lambda d: d["funnel"]["spoken_with"].__setitem__("by_medium", planted))
        text = self.written()
        model, err = self.dumped()
        self.assert_absent(bell, text, model)
        self.assertEqual(model["funnel"]["spoken_with"]["by_medium"], {f"{dash} 2": 1, f"{dash} 3": 2, dash: 4})
        self.assertEqual(err, said(2))

    def test_a_key_the_page_draws_is_withheld_there(self):
        mark = chr(0x2069)
        self.edit_feed("vocab.json", lambda d: d["STAGE_VOCAB"].append("technical" + mark))
        self.edit_feed("export.json", lambda d: d["applications"][1].__setitem__("latest_stage", "technical" + mark))
        text = self.written()
        model, _ = self.dumped()
        self.assert_absent(mark, text, model)
        self.assertEqual(model["jobs_funnel"]["live_by_stage"], {"applied": 2, "\u2013": 1})
        self.assertIn("\u2013 1", support.panel(text, "Jobs: funnel and live applications"))
        self.assertEqual(keys_of(text).keys["page.hidden"], "2")  # the live-by-stage key and the row's stage

    def test_a_withheld_figure_is_counted(self):
        bell = chr(7)

        def plant(d):
            d["summary"]["pursue_now"] = d["summary"]["exception_needed"] = "Example" + bell
            d["roles_funnel"][0]["count"] = "Example" + bell

        self.edit_feed("export.json", plant)
        text = self.written()
        model, err = self.dumped()
        self.assert_absent(bell, text, model)
        keys = keys_of(text).keys
        self.assertEqual([keys[k] for k in ("funnel.pursue_now", "funnel.exception_needed", "funnel.roles.0")], ["\u2013"] * 3)
        self.assertEqual(keys["page.hidden"], "3")
        self.assertEqual(err, said(3))

    def test_the_deadline_feed_too(self):
        separator = chr(0x2028)
        value = "Example" + separator + "meaning"
        self.edit_feed("deadline.json", lambda d: d.__setitem__("hard_date_meaning", value))
        text = self.written()
        model, err = self.dumped()
        self.assert_absent(separator, text, model)
        panel = support.panel(text, "Jobs: deadline")
        self.assertIn('<td class="nw">Deadline meaning</td><td class="brk">\u2013</td>', panel)
        self.assertIn('<td class="nw">Withheld for a character not shown</td><td class="nw" data-key="deadline.hidden">1</td>', panel)
        keys = keys_of(text).keys
        self.assertEqual((keys["deadline.redacted"], keys.get("page.hidden")), ("1", None))
        self.assertEqual(model["deadline_view"]["deadline"]["label"], "\u2013")
        self.assertEqual(model["deadline_view"]["deadline"]["source"], "Example-record")  # its neighbour
        self.assertEqual(err, said(1))

    # (field, the view's key, whether the page draws it): the page has no row for the target's source
    SOURCES = (("hard_date_source", "deadline", True), ("working_target_source", "targetOfferDate", False))

    def sources(self, hard, working):
        """Set both source strings, then read both outputs."""
        self.edit_feed("deadline.json", lambda d: d.update(hard_date_source=hard, working_target_source=working))
        text = self.written()
        model, err = self.dumped()
        return text, model, err

    def test_a_hidden_character_anywhere_in_a_source_withholds_it(self):
        """A record name is cut out of its source string, so the whole string is what gets judged."""
        planted = (  # (the string, the record name a cut would show)
            ("see notes/Exam" + chr(0x200B) + "ple-record.md", "ple-record"),
            ("notes/Other-record.md\nsecond line", "Other-record"),
            ("see" + chr(0x202E) + " notes/Example-record.md", "Example-record"),
            (chr(0x200B), None),
        )
        clean = "see notes/Neighbor-record.md"
        for field, key, drawn in self.SOURCES:
            for value, token in planted:
                with self.subTest(field=field, value=ascii(value)):
                    hard, working = (value, clean) if field == "hard_date_source" else (clean, value)
                    text, model, err = self.sources(hard, working)
                    view = model["deadline_view"]
                    if token:
                        self.assertNotIn(token, text)
                        self.assertEqual([s for s in strings_of(model) if token in s], [])
                    self.assertEqual(view[key]["source"], "\u2013")
                    other = "targetOfferDate" if key == "deadline" else "deadline"
                    self.assertEqual(view[other]["source"], "Neighbor-record")  # its neighbour
                    keys = keys_of(text).keys
                    self.assertEqual((keys.get("deadline.hidden"), keys["deadline.redacted"]), ("1" if drawn else None, "1"))
                    self.assertEqual(err, said(1))

    def test_two_barred_sources_are_counted_one_each(self):
        barred = chr(0x200B) + "see notes/Example-record.md"
        text, model, err = self.sources(barred, barred)
        panel = support.panel(text, "Jobs: deadline")
        self.assertIn('<td class="nw">Deadline source</td><td>\u2013</td>', panel)
        self.assertNotIn("Example-record", panel)
        self.assertEqual(keys_of(text).keys.get("deadline.hidden"), "1")  # the one source the page draws
        self.assertEqual([model["deadline_view"][key]["source"] for _, key, _ in self.SOURCES], ["\u2013"] * 2)
        self.assertEqual(err, said(2))

    def test_a_clean_source_still_shows_its_record_name(self):
        text, model, err = self.sources("see notes/Example-record.md", "see notes/Example-record.md")
        self.assertIn('<td class="nw">Deadline source</td><td>Example-record</td>', support.panel(text, "Jobs: deadline"))
        self.assertEqual([model["deadline_view"][key]["source"] for _, key, _ in self.SOURCES], ["Example-record"] * 2)
        self.assertEqual(keys_of(text).keys.get("deadline.hidden"), None)
        self.assertEqual(err, "")


class TestShownCharacters(HiddenCase):
    """The controls: what the rule must leave alone."""

    def shown(self, key, value):
        self.edit_feed("export.json", lambda d: d["unsent_applications"][0].__setitem__(key, value))
        text = self.written()
        model, err = self.dumped()
        self.assertIn(value, support.panel(text, "Jobs: unsent applications"))
        self.assertEqual(model["unsent_applications"][0][key], value)
        keys = keys_of(text).keys
        self.assertEqual((keys.get("page.hidden"), keys.get("deadline.hidden")), (None, None))
        self.assertNotIn("a character the Desk does not show", text)
        self.assertEqual(err, "")

    def test_a_lookalike_letter_outside_a_name_is_shown(self):
        self.shown("next_action", "Example " + chr(0xFF21) + " step")

    def test_an_accented_title_is_shown(self):
        self.shown("title_canonical", "Example Titl" + chr(0xE9))


class TestFixture(unittest.TestCase):
    def test_new_fixture_folder_passes_the_name_scan_and_keeps_its_plants(self):
        rich = support.UNRULED / PAGE.name
        for folder in (PAGE, rich):
            self.assertEqual([f for f in support.name_scan(folder) if f[2] != "barred name"], [])
        joined = "".join(p.read_text(encoding="utf-8") for p in rich.iterdir())
        # Deliberate test input: a script string and an amount-shaped value, to prove the page escapes and withholds them.
        self.assertIn("<script>alert(1)</script>", joined)
        self.assertIn("$1,000", joined)

    def test_the_deadline_fixtures_hold_no_script(self):
        deadline = ROOT / "fixtures" / "export-jobs-deadline"
        self.assertNotIn("<script", "".join(p.read_text(encoding="utf-8") for p in deadline.iterdir()))


class TestPinnedInterviewZone(unittest.TestCase):
    """The sender's time is America/Los_Angeles; the page shows the machine's zone. This test sets its own."""

    def setUp(self):
        self.addCleanup(time.tzset)  # runs after the patch below is undone
        patcher = mock.patch.dict(os.environ, {"TZ": "America/New_York"})
        patcher.start()
        self.addCleanup(patcher.stop)
        time.tzset()

    def test_a_pacific_time_is_converted_to_the_machine_zone(self):
        self.assertEqual(_local_interview("2099-01-15", "09:00"), ("2099-01-15", "12:00 EST"))
        self.assertEqual(_local_interview("2099-07-15", "22:30"), ("2099-07-16", "01:30 EDT"))


class TestNullWorkingTarget(JobsPageCase):
    """A null working target (DEV-20261221-22): its three cells show the dash, the page still renders."""

    def edit_deadline(self, **changes):
        path = self.export / "deadline.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc.update(changes)
        path.write_text(json.dumps(doc), encoding="utf-8")

    def cell(self, text, label):
        found = re.search(r'<td class="nw">%s</td><td[^>]*>([^<]*)</td>' % re.escape(label), text)
        self.assertIsNotNone(found, label)
        return found.group(1)

    def test_a_null_working_target_shows_three_dashes(self):
        self.edit_deadline(working_target=None, working_target_kind="", working_target_meaning="")
        text = self.page()
        self.assertEqual(self.cell(text, "Target offer date"), DASH)
        self.assertEqual(self.cell(text, "Target kind"), DASH)
        self.assertEqual(self.cell(text, "Target meaning"), DASH)
        self.assertNotIn('data-key="deadline.target_date"', text)
        self.assertEqual(self.cell(text, "Deadline date"), "2099-01-15")

    def test_a_dated_working_target_still_shows_its_date(self):
        self.edit_deadline(working_target="2099-01-20", working_target_kind="", working_target_meaning="")
        self.assertEqual(keys_of(self.page()).keys["deadline.target_date"], "2099-01-20")


if __name__ == "__main__":
    unittest.main()
