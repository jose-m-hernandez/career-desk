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
import unittest
from html.parser import HTMLParser
from pathlib import Path

import support
from support import ROOT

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
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.export = self.tmp / "export"
        shutil.copytree(PAGE, self.export)

    def page(self, now=FRESH):
        text, _ = build_page({ENV_VAR: str(self.export)}, support.SCHEMA_DIR, now)
        return text

    def manifest(self, edit):
        path = self.export / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        edit(data["feeds"])
        path.write_text(json.dumps(data), encoding="utf-8")

    def dump(self):
        env = {k: v for k, v in os.environ.items() if k != ENV_VAR}
        env.update({ENV_VAR: str(self.export), "PYTHONPATH": str(ROOT / "src")})
        run = subprocess.run([sys.executable, "-B", "-m", "career_desk", "dump"], capture_output=True, text=True, env=env, cwd=str(ROOT))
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
        doc["source"] = "PLANTED-VALUE-9f3a"
        path.write_text(json.dumps(doc), encoding="utf-8")
        text = self.page()
        self.assertIn("count mismatch", text)
        self.assertNotIn("PLANTED-VALUE-9f3a", text)
        self.assertEqual({k for k in keys_of(text).keys if k.startswith(("summary.", "rail."))}, set())

    def test_no_export_feed_in_the_manifest_is_a_no_feed_panel_not_zeros(self):
        self.manifest(lambda f: [f.pop(i) for i in (2, 0)])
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
                    support.edit_row(self.export, row, **{field: support.PLANT})
                    _, page = self.three()
                    feeds = support.panel(page, "Feeds")
                    if field == "name":
                        self.assertIn(f"<td>feed {row + 1}</td>", feeds)
                    elif field in shown:
                        self.assertIn(shown[field], feeds)

    def test_a_planted_file_name_in_every_jobs_panel_that_names_a_file(self):
        def rename(old, row):
            new = f"{support.PLANT}.json"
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
            support.edit_row(self.export, 0, file=f"{support.PLANT}.json")

        def export_refused():
            rename("export.json", 0)
            (self.export / f"{support.PLANT}.json").write_text("{}", encoding="utf-8")

        def view_model_refused():
            document("export.json", lambda d: d["funnel"]["applied"].update(count=d["funnel"]["applied"]["count"] + 1))
            rename("export.json", 0)

        def deadline_read():
            rename("deadline.json", 2)

        def deadline_missing():
            support.edit_row(self.export, 2, file=f"{support.PLANT}.json")

        def deadline_view_refused():
            document("export.json", lambda d: d["funnel"].pop("offered"))
            rename("deadline.json", 2)

        def deadline_without_export():
            (self.export / "export.json").unlink()
            rename("deadline.json", 2)

        cases = [
            (export_read, "Jobs: counts", "Source: not shown. As of"),
            (export_missing, "Jobs", "Source: not shown. No feed found."),
            (export_refused, "Jobs", "Source: not shown. Refused."),
            (view_model_refused, "Jobs", "Source: not shown. Refused."),
            (deadline_read, "Jobs: deadline", "Source: not shown. As of"),
            (deadline_missing, "Jobs: deadline", "Source: not shown. No feed found."),
            (deadline_view_refused, "Jobs: deadline", "Source: not shown. Refused."),
            (deadline_without_export, "Jobs: deadline", "Source: not shown.</p>"),
        ]
        for plant, title, line in cases:
            with self.subTest(plant.__name__):
                self.fresh()
                plant()
                _, page = self.three()
                self.assertIn(line, support.panel(page, title))


class TestFixture(unittest.TestCase):
    def test_new_fixture_folder_passes_the_name_scan_and_keeps_its_plants(self):
        self.assertEqual([f for f in support.name_scan(PAGE) if f[2] != "barred name"], [])
        joined = "".join(p.read_text(encoding="utf-8") for p in PAGE.iterdir())
        # Deliberate test input: a script string and an amount-shaped value, to prove the page escapes and withholds them.
        self.assertIn("<script>alert(1)</script>", joined)
        self.assertIn("$1,000", joined)

    def test_the_deadline_fixtures_hold_no_script(self):
        deadline = ROOT / "fixtures" / "export-jobs-deadline"
        self.assertNotIn("<script", "".join(p.read_text(encoding="utf-8") for p in deadline.iterdir()))


if __name__ == "__main__":
    unittest.main()
