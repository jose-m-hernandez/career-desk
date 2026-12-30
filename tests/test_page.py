import csv
import datetime
import html
import json
import os
import re
import shutil
import subprocess
import sys
from unittest import mock

import support
from support import ExportCase, move_out

from career_desk.contract import Refusal
from career_desk.loader import ENV_VAR
from career_desk.page import _link_cell, build_page, render

NOW = datetime.datetime(2099, 6, 1, 12, 0)  # fixture stamps are in 2099


class TestPage(ExportCase):
    def page(self, now=NOW, select=None):
        text, _ = build_page(self.env(), support.SCHEMA_DIR, now, select)
        return text

    def edit_manifest(self, edit):
        path = self.export / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        edit(data["feeds"])
        path.write_text(json.dumps(data), encoding="utf-8")

    # state 1: normal; two feeds render
    def test_normal_two_trail_feeds_render_and_first_with_trail_is_selected(self):
        text = self.page()
        self.assertIn("Trail: A4071, <bdi>Acme Widgets</bdi>", text)
        self.assertIn("selected", text)
        self.assertIn("14 rows", text)
        self.assertIn("4 rows", text)  # the second trail's count in the Applications column
        other = self.page(select="A0382")
        self.assertIn("Trail: A0382, <bdi>Globex Gadgets</bdi>", other)
        self.assertIn("T0104", other)
        self.assertNotIn("T0014", other)

    def test_order_is_file_order_and_nothing_is_counted_by_stage_or_kind(self):
        text = self.page()
        self.assertLess(text.index("Acme Widgets"), text.index("Globex Gadgets"))
        self.assertLess(text.index("Globex Gadgets"), text.index("Vandelay Bolts"))
        self.assertLess(text.index("T0001"), text.index("T0014"))

    def test_the_page_says_it_is_a_working_view_and_not_a_record_once_normal_or_empty(self):
        line = '<p class="src">Working view. Not a record.</p>'
        self.assertEqual(self.page().count(line), 1)
        (self.export / "manifest.json").unlink()
        empty = self.page()
        self.assertIn("No feed found", empty)  # control: this is the empty page
        self.assertEqual(empty.count(line), 1)

    # state 2: no trail yet
    def test_no_trail_yet(self):
        text = self.page(select="A2915")
        self.assertIn("No trail yet", text)
        self.assertIn("Trail: A2915, <bdi>Initech Sprockets</bdi>", text)
        self.assertIn("no trail yet", text)  # the column cell

    # state 3: trail without its application
    def test_orphan_trail_refused_with_rule_name_only(self):
        self.edit_manifest(lambda f: f[2].__setitem__("application_id", "A9999"))
        text = self.page()
        self.assertIn("unknown application_id", text)
        self.assertIn("Refused.", text)
        self.assertNotIn("A9999", text)  # an id the index does not have is not drawn
        self.assertIn("not in the index", text)
        self.assertIn("trail: 4 rows match no application", text)
        self.assertNotIn("T0101", text)  # no row of the refused file
        self.assertIn("Trail: A4071, <bdi>Acme Widgets</bdi>", text)  # the other feeds still show

    def test_an_orphan_trail_refused_for_another_rule_draws_no_id_and_is_counted(self):
        def orphan(f):
            f[2].update(application_id="A9999", file="trail-A9999.csv")

        path = self.export / "trail-A9999.csv"
        (self.export / "trail-A0382.csv").rename(path)
        self.edit_manifest(orphan)
        shipped = path.read_text(encoding="utf-8")
        unread = "trail: 1 unread file matches no application"
        cases = {
            "a bad time": (lambda: path.write_text(shipped.replace("2099-03-02T09:00:00Z", "soon"), encoding="utf-8"),
                           "trail: 4 rows match no application"),
            "not UTF-8": (lambda: path.write_bytes(bytes([255, 254])), unread),
            "no file": (path.unlink, unread),
        }
        for label, (spoil, counted) in cases.items():
            with self.subTest(label):
                path.write_text(shipped, encoding="utf-8")
                spoil()
                text = self.page()
                self.assertNotIn("A9999", text)
                self.assertIn("not in the index", text)
                self.assertIn(counted, text)

    # state 4: index refused
    def test_index_refused_shows_no_list_and_no_trail(self):
        path = self.export / "applications-index.csv"
        path.write_text(path.read_text(encoding="utf-8").replace("2099-01-03", "03/01/2099", 1), encoding="utf-8")
        text = self.page()
        self.assertIn("Refused.", text)
        self.assertIn("No application list, no trail shown", text)
        self.assertNotIn("Acme Widgets", text)
        self.assertNotIn("T0001", text)
        self.assertNotIn("03/01/2099", text)  # never a cell value

    # state 5: stale
    def test_stale_is_fourteen_days_from_the_stamp(self):
        stamp = datetime.datetime(2099, 1, 15, 9, 0)
        fresh = self.page(now=stamp + datetime.timedelta(days=14))
        self.assertNotIn("stale, ", fresh)
        late = self.page(now=stamp + datetime.timedelta(days=18))
        self.assertIn("stale, 18 d", late)
        self.assertIn("Acme Widgets", late)  # rows stay

    # state 6: empty export
    def test_empty_export_names_the_variable(self):
        (self.export / "manifest.json").unlink()
        text = self.page()
        self.assertIn("No feed found", text)
        self.assertIn(ENV_VAR, text)
        for name in ("applications-index.csv", "trail-A4071.csv", "trail-A0382.csv"):
            move_out(self.export, name)  # an empty manifest names none of them
        (self.export / "manifest.json").write_text('{"feeds": []}', encoding="utf-8")
        self.assertIn("No feed found", self.page())

    def test_one_feed_missing(self):
        (self.export / "trail-A0382.csv").unlink()
        text = self.page(select="A0382")
        self.assertIn("missing", text)
        self.assertIn("no data", text)
        self.assertIn("No feed found", text)
        (self.export / "applications-index.csv").unlink()
        text = self.page()
        self.assertIn("No feed found", text)
        self.assertNotIn("Acme Widgets", text)

    # escaping
    def test_every_cell_is_escaped(self):
        # The index types refuse markup, so the cell carries the allowed characters
        # HTML cares about. Markup in a manifest field is not drawn at all.
        path = self.export / "applications-index.csv"
        path.write_text(path.read_text(encoding="utf-8").replace("Acme Widgets", "O'Acme & Widgets", 1), encoding="utf-8")
        self.edit_manifest(lambda f: f[1].__setitem__("name", "<b>feed</b>"))
        text = self.page()
        self.assertNotIn("O'Acme", text)
        self.assertIn("O&#x27;Acme &amp; Widgets", text)
        self.assertNotIn("<b>", text)
        self.assertNotIn("&lt;b&gt;", text)
        self.assertIn("<td>feed 2</td>", text)

    def test_right_to_left_names_and_evidence_are_isolated(self):
        support.use_fixture(self.export, "export-steps")  # an index and a steps feed
        company = "\u05d3\u05d5\u05d2\u05de\u05d4"  # invented: the Hebrew word for "example"
        path = self.export / "applications-index.csv"
        path.write_text(path.read_text(encoding="utf-8").replace("Acme Widgets", company, 1), encoding="utf-8")
        text = self.page(select="A4071")
        apps = support.panel(text, "Applications")
        self.assertIn(f"<td><bdi>{company}</bdi> <span", apps)
        self.assertIn("<td><bdi>Widget Analyst</bdi></td>", apps)
        self.assertIn(f"<h3>Trail: A4071, <bdi>{company}</bdi></h3>", text)
        self.assertIn(f"<h4><bdi>{company}</bdi>, <bdi>Widget Analyst</bdi></h4>", text)

    def test_the_evidence_cell_is_isolated(self):
        path = self.export / "trail-A4071.csv"
        shipped = path.read_text(encoding="utf-8").splitlines()
        cells = shipped[1].split(",")
        cells[3] = "\u05d3\u05d5\u05d2\u05de\u05d4"
        path.write_text("\n".join([shipped[0], ",".join(cells), *shipped[2:]]) + "\n", encoding="utf-8")
        self.assertIn(f'<td class="brk"><bdi>{cells[3]}</bdi></td>', self.page(select="A4071"))

    def test_no_href_no_script_no_remote(self):
        # The only href is one posting anchor per index row, each with its rel; nothing else is a link.
        text = self.page()
        with (self.export / "applications-index.csv").open(encoding="utf-8", newline="") as handle:
            links = [row["link"] for row in csv.DictReader(handle) if row["link"]]
        anchors = re.findall(r'<a href="([^"]*)" rel="noopener noreferrer">([^<]*)</a>', text)
        self.assertEqual(text.count("href="), len(anchors))
        self.assertEqual(len(anchors), len(links))
        for href, label in anchors:
            self.assertEqual(href, label)  # the link text is the URL itself
        self.assertEqual({href for href, _ in anchors}, {html.escape(link, quote=True) for link in links})
        for banned in ("<script", "src=", "http://", "@import", "url("):
            self.assertNotIn(banned, text)

    def test_a_link_that_fails_the_url_rule_is_drawn_as_text(self):
        long = "https://example.invalid/" + "a" * (301 - len("https://example.invalid/"))
        self.assertEqual(len(long), 301)
        cases = {
            "http": "http://example.invalid/acme/1",
            "javascript": "javascript:alert(1)",
            "query": "https://example.invalid/acme/1?ref=1",
            "fragment": "https://example.invalid/acme/1#top",
            "user": "https://user@example.invalid/acme/1",
            "port": "https://example.invalid:8443/acme/1",
            "backslash": "https://example.invalid/acme\\1",
            "301 characters": long,
        }
        for label, value in cases.items():
            with self.subTest(label):
                self.assertEqual(_link_cell(value), f'<td class="linkish brk">{html.escape(value, quote=True)}</td>')

    def test_a_quote_in_the_path_is_escaped_in_the_attribute(self):
        value = 'https://example.invalid/acme"1'
        self.assertEqual(
            _link_cell(value),
            '<td class="linkish brk"><a href="https://example.invalid/acme&quot;1" rel="noopener noreferrer">'
            "https://example.invalid/acme&quot;1</a></td>")

    # a planted extra file is not read
    def test_planted_file_is_not_read(self):
        stray = self.export / "stray.csv"
        stray.write_text("id,company\nZ1,Planted Co\n", encoding="utf-8")
        (self.export / "unlisted.md").write_text("Planted Words\n", encoding="utf-8")
        stray.chmod(0o000)
        try:
            with self.assertRaises(Refusal) as ctx:
                self.page()
        finally:
            stray.chmod(0o644)
        self.assertEqual(ctx.exception.rule, "unlisted")
        text = str(ctx.exception)
        self.assertNotIn("Planted", text)
        self.assertNotIn("stray", text)


class TestManifestWords(ExportCase):
    """A manifest field is drawn only in its closed shape."""

    def three(self, *render_args):
        return support.three_commands(self, self.export, self.tmp / "out", *render_args)

    def fresh(self):
        support.use_fixture(self.export, "export")

    def test_control_unplanted_pages_show_the_manifest_words(self):
        _, page = self.three()
        for shown in ('<td class="mono brk">applications-index.csv</td>', '<td class="mono brk">trail-A4071.csv</td>',
                      '<td class="mono brk">trail-A0382.csv</td>', '<td class="mono">trail</td>', '<td class="mono">A4071</td>',
                      "Source: applications-index.csv, 6 rows", "Source: trail-A4071.csv, 14 rows",
                      "<td>applications-index</td>", "<td>trail</td>", "<td>feed 3</td>"):
            self.assertIn(shown, page)
        self.assertNotIn("not shown", page)

    def test_one_planted_field_at_a_time_on_the_index_and_a_trail(self):
        shown = {"file": '<td class="mono brk">not shown</td>', "schema": '<td class="mono">not shown</td>',
                 "freshness": '<td class="nw"></td>'}
        for row in (0, 1):
            for field in ("name", "file", "schema", "application_id", "freshness"):
                with self.subTest(row=row, field=field):
                    self.fresh()
                    if field == "file":  # the row's own file, named by nothing after the edit
                        move_out(self.export, ("applications-index.csv", "trail-A4071.csv")[row])
                    support.edit_row(self.export, row, **{field: support.PLANT})
                    _, page = self.three()
                    feeds = support.panel(page, "Feeds")
                    if field == "name":
                        self.assertIn(f"<td>feed {row + 1}</td>", feeds)
                    elif field == "application_id":
                        if row:
                            self.assertIn('<td class="mono">not shown</td>', feeds)
                    else:
                        self.assertIn(shown[field], feeds)

    def test_a_planted_file_name_in_every_panel_that_names_a_file(self):
        planted = f"{support.PLANT}.csv"
        # A file that is there under a planted name refuses the whole run. The panels are
        # reached with a name the folder may hold that is not the feed's own.
        wrong = "trail-A9999.csv"

        def rename(old, row, new):
            (self.export / old).rename(self.export / new)
            support.edit_row(self.export, row, file=new)

        def spoil(name):
            with (self.export / name).open("a", encoding="utf-8") as fh:
                fh.write("x\n")

        def index_read(new):
            rename("applications-index.csv", 0, new)

        def index_refused(new):
            rename("applications-index.csv", 0, new)
            spoil(new)

        def trail_missing(new):
            move_out(self.export, "trail-A4071.csv")
            support.edit_row(self.export, 1, file=planted)

        def trail_refused(new):
            rename("trail-A4071.csv", 1, new)

        cases = [
            (index_read, (), "Applications", "Source: not shown, 6 rows."),
            (index_refused, (), "Applications", "Source: not shown. Refused at"),
            (trail_missing, ("--select", "A4071"), "Trail: A4071, <bdi>Acme Widgets</bdi>", "Source: not shown. No feed found."),
            (trail_refused, ("--select", "A4071"), "Trail: A4071, <bdi>Acme Widgets</bdi>", "Source: not shown. Refused."),
            (trail_refused, ("--select", "A0382"), "Trail: A4071", "Source: not shown. Refused at"),
        ]
        for plant, args, title, line in cases:
            with self.subTest(plant=plant.__name__, args=args):
                if plant is not trail_missing:  # that one plants no file
                    self.fresh()
                    plant(planted)
                    support.all_refuse(self, self.export, self.tmp / "out", support.unlisted_line(1))
                self.fresh()
                plant(wrong)
                _, page = self.three(*args)
                self.assertIn(line, support.panel(page, title))
                self.assertIn('<td class="mono brk">not shown</td>', support.panel(page, "Feeds"))
                self.assertNotIn(wrong, page)

    def test_a_trail_named_for_an_id_that_is_not_one_shows_neither(self):
        (self.export / "trail-A4071.csv").rename(self.export / f"trail-{support.PLANT}.csv")
        support.edit_row(self.export, 1, file=f"trail-{support.PLANT}.csv", application_id=support.PLANT)
        support.all_refuse(self, self.export, self.tmp / "out", support.unlisted_line(1))
        # under a trail name the folder may hold, the id is still not one and neither is shown
        (self.export / f"trail-{support.PLANT}.csv").rename(self.export / "trail-A9999.csv")
        support.edit_row(self.export, 1, file="trail-A9999.csv")
        _, page = self.three()
        self.assertIn("Source: not shown. Refused at", support.panel(page, "Trail: not shown"))
        feeds = support.panel(page, "Feeds")
        self.assertIn('<td class="mono">not shown</td><td class="mono brk">not shown</td>', feeds)

    def test_the_application_id_shape_and_the_file_name_it_allows(self):
        cell = '<td class="mono">{}</td>'
        for value, shown in (("A123", "not shown"), ("A1234567", "not shown"), ("a4071", "not shown"),
                             ("A4071\n", "not shown"), ("A4071 x", "not shown"), ("Z123456", "not in the index"),
                             ("A9999", "not in the index")):
            with self.subTest(value=value):
                self.fresh()
                (self.export / "trail-A4071.csv").rename(self.export / f"trail-{value}.csv")
                support.edit_row(self.export, 1, application_id=value, file=f"trail-{value}.csv")
                if shown == "not shown":  # a file named for no id is not one the folder may hold
                    with self.assertRaises(Refusal) as ctx:
                        build_page(self.env(), support.SCHEMA_DIR, NOW)
                    self.assertEqual(ctx.exception.rule, "unlisted")
                    # named but not there: nothing is counted, and the name is not drawn
                    move_out(self.export, f"trail-{value}.csv")
                    text, _ = build_page(self.env(), support.SCHEMA_DIR, NOW)
                    self.assertIn(cell.format(shown), support.panel(text, "Feeds"))
                    self.assertNotIn(f"trail-{value}.csv", text)
                    # there under a name the folder may hold: the row is refused and headed
                    (self.tmp / f"moved-out-trail-{value}.csv").rename(self.export / "trail-A4071.csv")
                    support.edit_row(self.export, 1, file="trail-A4071.csv")
                text, _ = build_page(self.env(), support.SCHEMA_DIR, NOW)
                self.assertIn(cell.format(shown), support.panel(text, "Feeds"))
                self.assertIn(f"<h3>Trail: {shown}</h3>", text)
                self.assertNotIn(f"trail-{value}.csv", text)
                if shown == "not in the index":
                    self.assertNotIn(value, text)
        self.fresh()  # a good id, another application's file
        move_out(self.export, "trail-A4071.csv")
        support.edit_row(self.export, 1, file="trail-A9999.csv")
        text, _ = build_page(self.env(), support.SCHEMA_DIR, NOW)
        self.assertNotIn("trail-A9999.csv", text)

    def test_a_file_that_is_not_the_schema_id_and_its_format_is_not_shown(self):
        def renamed(name):
            self.fresh()
            (self.export / "applications-index.csv").rename(self.export / name)
            support.edit_row(self.export, 0, file=name)

        for name in ("applications-index.json", "trail.csv", "other.csv"):
            with self.subTest(refused=name):  # not a name the folder may hold
                renamed(name)
                with self.assertRaises(Refusal) as ctx:
                    build_page(self.env(), support.SCHEMA_DIR, NOW)
                self.assertEqual(ctx.exception.rule, "unlisted")
                self.assertNotIn(name, str(ctx.exception))
        for name, line in (("vocab.json", "Source: not shown. Refused at"),  # a ruled file under a CSV schema
                           ("application-steps.json", "Source: not shown. Refused at"),
                           ("trail-A9999.csv", "Source: not shown, 6 rows.")):
            with self.subTest(name=name):  # held by the folder, and not this feed's name
                renamed(name)
                text, _ = build_page(self.env(), support.SCHEMA_DIR, NOW)
                self.assertIn(line, support.panel(text, "Applications"))
                self.assertNotIn(name, text)


class TestRender(ExportCase):
    def run_cli(self, *args, env=True):
        environ = {k: v for k, v in os.environ.items() if k != ENV_VAR}
        environ["PYTHONPATH"] = str(support.ROOT / "src")
        if env:
            environ[ENV_VAR] = str(self.export)
        return subprocess.run([sys.executable, "-m", "career_desk", "render", *args],
                              env=environ, capture_output=True, text=True)

    def test_unset_variable_fails_loudly_and_writes_nothing(self):
        out = self.tmp / "out"
        run = self.run_cli("--out", str(out), env=False)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn(ENV_VAR, run.stderr)
        self.assertFalse(out.exists())

    def test_writes_exactly_one_file_and_leaves_the_export_alone(self):
        before = {p.name: support.sha256(p) for p in self.export.rglob("*") if p.is_file()}
        out = self.tmp / "out"
        run = self.run_cli("--out", str(out))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual([p.name for p in out.iterdir()], ["index.html"])
        after = {p.name: support.sha256(p) for p in self.export.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertIn("Career Desk", (out / "index.html").read_text(encoding="utf-8"))

    def test_a_refused_manifest_gets_its_empty_page_and_exit_2(self):
        out = self.tmp / "out"
        manifest = self.export / "manifest.json"
        doc = json.loads(manifest.read_text(encoding="utf-8"))
        cases = (
            ("unknown version", lambda: manifest.write_text(json.dumps(dict(doc, schema_version=3)), encoding="utf-8"),
             "manifest.json has a schema_version the Desk does not know; ask for a fresh export",
             'rule <span class="mono">schema_version</span>'),
            ("missing", manifest.unlink,
             "manifest.json is missing from the export; ask the sender for a fresh export", "No feed found"),
        )
        for label, spoil, line, shown in cases:
            with self.subTest(label):
                spoil()
                run = self.run_cli("--out", str(out))
                self.assertEqual((run.returncode, run.stderr), (2, f"refused: {line}\n"))
                self.assertIn(shown, (out / "index.html").read_text(encoding="utf-8"))

    def test_out_inside_the_export_is_refused(self):
        run = self.run_cli("--out", str(self.export / "sub"))
        self.assertEqual(run.returncode, 2)
        self.assertFalse((self.export / "sub").exists())

    def test_index_html_that_is_a_symlink_is_refused_and_not_written_through(self):
        outside = self.tmp / "outside.txt"
        outside.write_text("keep\n", encoding="utf-8")
        targets = {"export file": self.export / "trail-A4071.csv", "outside file": outside,
                   "dangling": self.export / "not-there.csv"}
        for label, link_to in targets.items():
            with self.subTest(label):
                out = self.tmp / f"out {label}"
                out.mkdir()
                (out / "index.html").symlink_to(link_to)
                before = support.sha256(link_to) if link_to.exists() else None
                run = self.run_cli("--out", str(out))
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertIn("index.html", run.stderr)
                self.assertEqual(support.sha256(link_to) if link_to.exists() else None, before)
                self.assertTrue((out / "index.html").is_symlink())

    def test_a_plain_existing_index_html_is_overwritten(self):
        out = self.tmp / "out"
        out.mkdir()
        (out / "index.html").write_text("an earlier page\n", encoding="utf-8")
        run = self.run_cli("--out", str(out))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Career Desk", (out / "index.html").read_text(encoding="utf-8"))

    def test_index_html_hard_linked_to_an_export_file_leaves_that_file_alone(self):
        out = self.tmp / "out"
        out.mkdir()
        os.link(self.export / "trail-A4071.csv", out / "index.html")
        before = support.sha256(self.export / "trail-A4071.csv")
        run = self.run_cli("--out", str(out))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(support.sha256(self.export / "trail-A4071.csv"), before)
        self.assertIn("Career Desk", (out / "index.html").read_text(encoding="utf-8"))
        self.assertEqual([p.name for p in out.iterdir()], ["index.html"])

    def test_a_failed_replace_leaves_no_temporary_file(self):
        out = self.tmp / "out"
        (out / "index.html").mkdir(parents=True)  # a folder cannot be replaced by a file
        with self.assertRaises(OSError):
            render(out, self.env(), support.SCHEMA_DIR, NOW)
        self.assertEqual([p.name for p in out.iterdir()], ["index.html"])

    def test_a_failed_write_keeps_the_earlier_page_and_leaves_no_temporary_file(self):
        out = self.tmp / "out"
        out.mkdir()
        (out / "index.html").write_text("an earlier page\n", encoding="utf-8")
        unencodable = chr(0xD800)  # a lone surrogate has no UTF-8 form
        with mock.patch("career_desk.page.build_page", return_value=(unencodable, self.export)):
            with self.assertRaises(UnicodeEncodeError):
                render(out)
        self.assertEqual((out / "index.html").read_text(encoding="utf-8"), "an earlier page\n")
        self.assertEqual([p.name for p in out.iterdir()], ["index.html"])

    def test_out_with_a_missing_parent_is_refused_without_the_path(self):
        run = self.run_cli("--out", str(self.tmp / "nowhere" / "out"))
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertEqual(run.stderr, "refused: --out has a missing parent folder; create it first or name another folder.\n")
        self.assertFalse((self.tmp / "nowhere").exists())
        (self.tmp / "nowhere").mkdir()  # control: the same folder with its parent
        self.assertEqual(self.run_cli("--out", str(self.tmp / "nowhere" / "out")).returncode, 0)

    def test_header_counts_refused_feeds_apart_from_read_ones(self):
        text, _ = build_page(self.env(), support.SCHEMA_DIR, NOW)
        self.assertIn("Source: the export, 3 feeds read. Checked", text)  # control
        path = self.export / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["feeds"][2]["application_id"] = "A9999"
        path.write_text(json.dumps(data), encoding="utf-8")
        text, _ = build_page(self.env(), support.SCHEMA_DIR, NOW)
        self.assertIn("Source: the export, 2 feeds read, 1 refused. Checked", text)

    def test_clock_times_are_labelled_utc(self):
        text, _ = build_page(self.env(), support.SCHEMA_DIR, NOW)
        self.assertIn("Checked 2099-06-01 12:00 UTC.", text)
        self.assertIn("<th>As of</th>", text)
        self.assertNotRegex(text, r"(?:Checked|As of|Refused at) [0-9-]{10} [0-9:]{5}(?! UTC)")

    def test_unknown_select_is_refused(self):
        run = self.run_cli("--out", str(self.tmp / "out"), "--select", "NOPE")
        self.assertEqual(run.returncode, 2)

    def test_phone_rules_are_in_the_page(self):
        out = self.tmp / "out"
        render(out, self.env(), support.SCHEMA_DIR, NOW)
        text = (out / "index.html").read_text(encoding="utf-8")
        feeds = text[text.index("<h3>Feeds</h3>"):]
        self.assertLess(feeds.index("<th>Feed</th>"), feeds.index("<th>State</th>"))
        self.assertEqual(feeds.index("<th>State</th>") - feeds.index("<th>Feed</th>"), len("<th>Feed</th>"))
        apps = text[text.index("<h3>Applications</h3>"):]
        self.assertEqual(apps.index("<th>Stage</th>") - apps.index("<th>Company</th>"), len("<th>Company</th>"))
        self.assertIn("max-width: 640px", text)
        self.assertIn("overflow-x: auto", text)
        self.assertEqual(text.count('class="hint"'), 3)


if __name__ == "__main__":
    import unittest
    unittest.main()
