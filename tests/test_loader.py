import json
import datetime
import os
import pathlib
import shutil
import subprocess
import sys
from unittest import mock

import support
from support import ExportCase, move_out, sha256

from career_desk.contract import Refusal, check_csv
from career_desk.loader import ENV_VAR, _safe_path, load_export, read_export


class TestLoader(ExportCase):
    def load(self):
        return load_export(self.env(), schema_dir=support.SCHEMA_DIR)

    def test_clean_fixture_loads_six_rows_and_stamp(self):
        feeds = self.load()
        feed = feeds["applications-index"]
        self.assertEqual(len(feed.rows), 6)
        self.assertEqual(feed.freshness, "2099-01-15T09:00:00Z")

    def test_a_null_working_target_loads_through_read_export(self):
        # fixtures/export has no deadline feed; the jobs fixture is the invented one that does
        self.export = self.tmp / "jobs"
        shutil.copytree(support.ROOT / "fixtures" / "export-jobs", self.export)
        path = self.export / "deadline.json"
        doc = json.loads(path.read_text(encoding="utf-8"))

        def deadline():
            _, entries = read_export({ENV_VAR: str(self.export)}, support.SCHEMA_DIR)
            return next(e for e in entries if e.name == "deadline")

        self.assertEqual(deadline().state, "ok")  # control: the dated fixture loads
        doc.update(working_target=None, working_target_kind="", working_target_meaning="")
        path.write_text(json.dumps(doc), encoding="utf-8")
        entry = deadline()
        self.assertEqual((entry.state, entry.reason), ("ok", None))

    # (a) path refusals
    def test_a_refuses_dotdot_absolute_and_symlink_escape(self):
        outside = self.tmp / "outside.csv"
        outside.write_text(
            (self.export / "applications-index.csv").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        (self.export / "escape.csv").symlink_to(outside)
        cases = {
            "dotdot": "../outside.csv",
            "dotdot staying inside": "sub/../applications-index.csv",
            "absolute": str(outside),
            "symlink": "escape.csv",
        }
        for label, rel in cases.items():
            with self.subTest(case=label):
                self.assertEqual(self.path_rule(rel), "path")
                self.set_manifest_file(rel)
                self.assertEqual(self.load_rule(), "unlisted")  # escape.csv is in the folder
        move_out(self.export, "escape.csv")
        move_out(self.export, "applications-index.csv")  # no row names it now
        for label in ("dotdot", "dotdot staying inside", "absolute"):
            with self.subTest(through_load=label):
                self.set_manifest_file(cases[label])
                self.assertEqual(self.load_rule(), "path")

    def path_rule(self, rel):
        """The rule _safe_path gives rel: through a load, the folder check now answers first."""
        with self.assertRaises(Refusal) as ctx:
            _safe_path(self.export, rel, "applications-index")
        self.assertNotIn(support.PLANT, str(ctx.exception))
        return ctx.exception.rule

    def load_rule(self):
        with self.assertRaises(Refusal) as ctx:
            self.load()
        return ctx.exception.rule

    def test_a_looping_symlink_is_refused_without_its_name(self):
        name = f"{support.PLANT}.csv"
        (self.export / name).symlink_to(name)
        self.set_manifest_file(name)
        # the link, and the index no row names now
        support.all_refuse(self, self.export, self.tmp / "out", support.unlisted_line(2))
        # 3.9 resolve() raises on the loop, so the rule is path; newer Pythons read it as missing
        self.assertIn(self.path_rule(name), ("path", "file missing"))

    def assert_manifest_refused(self, run):
        self.assertEqual((run.returncode, run.stdout), (2, ""))
        self.assertTrue(run.stderr.startswith("refused: "), run.stderr)
        self.assertIn("unreadable", run.stderr)

    def test_an_unreadable_feed_is_refused_without_its_name(self):
        name = "trail-A9999.csv"  # a name the folder may hold, and not this feed's own
        (self.export / "applications-index.csv").rename(self.export / name)
        self.set_manifest_file(name)
        (self.export / name).chmod(0o000)
        (read, render, _), page = support.three_commands(self, self.export, self.tmp / "out")
        self.assertEqual((read.returncode, read.stderr), (2, "refused: applications-index: unreadable\n"))
        self.assertEqual((render.returncode, render.stderr), (0, ""))
        self.assertIn('rule <span class="mono">unreadable</span>', page)
        self.assertNotIn(name, read.stdout + read.stderr + page)
        # under a name of the sender's choosing it is not opened at all
        planted = f"{support.PLANT}.csv"
        (self.export / name).rename(self.export / planted)
        self.set_manifest_file(planted)
        support.all_refuse(self, self.export, self.tmp / "out", support.unlisted_line(1))

    def test_an_unreadable_manifest_is_refused_by_rule(self):
        (self.export / "manifest.json").chmod(0o000)
        (read, render, dump), page = support.three_commands(self, self.export, self.tmp / "out")
        self.assert_manifest_refused(read)
        self.assert_manifest_refused(dump)
        self.assertEqual((render.returncode, render.stderr), (2, read.stderr))
        self.assertIn('rule <span class="mono">unreadable</span>', page)

    def test_a_deeply_nested_manifest_is_refused_by_rule_without_a_traceback(self):
        (self.export / "manifest.json").write_text("[" * 100000 + "]" * 100000, encoding="utf-8")
        self.assertEqual(self.load_rule(), "manifest")  # RecursionError from json.loads was not caught
        (read, render, dump), page = support.three_commands(self, self.export, self.tmp / "out")
        for run in (read, dump):
            self.assertEqual((run.returncode, run.stdout), (2, ""))
            self.assertTrue(run.stderr.startswith("refused: "), run.stderr)
            self.assertIn("'feeds' list", run.stderr)
        self.assertEqual((render.returncode, render.stderr), (2, read.stderr))
        self.assertIn('rule <span class="mono">manifest</span>', page)

    def test_a_feed_in_an_unsearchable_subfolder_is_refused_without_its_name(self):
        folder = self.export / support.PLANT
        folder.mkdir()
        shutil.copy(self.export / "applications-index.csv", folder / "applications-index.csv")
        self.set_manifest_file(f"{support.PLANT}/applications-index.csv")
        folder.chmod(0o000)
        # the subfolder, and the index no row names now
        support.all_refuse(self, self.export, self.tmp / "out", support.unlisted_line(2))
        # 3.9 is_file() raises here, so the rule is path; newer Pythons read it as missing
        self.assertIn(self.path_rule(f"{support.PLANT}/applications-index.csv"), ("path", "file missing"))

    def test_an_unsearchable_export_folder_is_refused_without_its_name(self):
        export = self.tmp / support.PLANT
        self.export.rename(export)
        export.chmod(0o000)
        (read, render, dump), _ = support.three_commands(self, export, self.tmp / "out")
        for run in (read, dump):
            self.assertEqual(run.returncode, 2)
            # 3.9 is_file() raises on the manifest; newer Pythons read it as missing
            self.assertRegex(run.stderr, r"^refused: .*(unreadable|manifest\.json is missing)")
        self.assertEqual((render.returncode, render.stderr), (2, read.stderr))

    def test_an_export_under_an_unsearchable_folder_is_refused_without_its_name(self):
        parent = self.tmp / support.PLANT
        parent.mkdir()
        export = parent / "export"
        self.export.rename(export)
        parent.chmod(0o000)
        out = self.tmp / "out"
        for args in ((), ("render", "--out", str(out)), ("dump",)):
            with self.subTest(args=args):
                run = support.run_desk(export, *args)
                self.assertNotIn("Traceback", run.stderr)
                self.assertNotIn(support.PLANT, run.stdout + run.stderr)
                self.assertEqual((run.returncode, run.stdout), (2, ""))
                # 3.9 is_dir() raises; newer Pythons say it is not a folder
                self.assertRegex(run.stderr, r"^refused: .*(unreadable|does not name a folder)")
        self.assertFalse(out.exists())

    # (b) name scan
    def test_b_name_scan_finds_planted_name_and_nothing_else(self):
        self.assertEqual(support.name_scan(self.export), [])
        planted = self.export / "applications-index.csv"
        with planted.open("a", encoding="utf-8") as fh:
            fh.write("Jordan Whitfield,Analyst,submitted,2099-02-01,https://example.invalid/x/7\n")
        found = support.name_scan(self.export)
        self.assertEqual(found, [("applications-index.csv", 8, "barred name")])
        # A year other than 2099 is flagged in trail-A4071.csv.
        with (self.export / "trail-A4071.csv").open("a", encoding="utf-8") as fh:
            fh.write("T9999,2099-05-06T10:15:00Z,change,x-2050,,\n")
        found = support.name_scan(self.export)
        self.assertIn(("trail-A4071.csv", 16, "year outside 2099"), found)

    def test_b_name_scan_sees_through_accents_on_either_side(self):
        folder = self.tmp / "scan"
        folder.mkdir()
        page = folder / "note.txt"
        plain, accented = "Jordan Whitfield", "Jord\u00e1n Whitfield"  # invented
        for barred, held in ((accented, plain), (plain, accented), (accented, accented)):
            with self.subTest(barred=barred, held=held):
                page.write_text(f"met {held} today\n", encoding="utf-8")
                self.assertEqual(support.name_scan(folder, [barred]), [("note.txt", 1, "barred name")])
        page.write_text("met Jordan Whitmore today\n", encoding="utf-8")  # control
        self.assertEqual(support.name_scan(folder, [accented]), [])

    # (c) manifest is the only door
    def test_c_extra_file_not_read_and_missing_file_fails(self):
        (self.export / "stray.csv").write_text("not,a,feed\nx,y,z\n", encoding="utf-8")
        self.assertEqual(self.load_rule(), "unlisted")
        move_out(self.export, "stray.csv")
        feeds = self.load()
        self.assertEqual(list(feeds), ["applications-index", "trail", "trail-A0382"])
        manifest = self.export / "manifest.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["feeds"].append(
            {"name": "ghost", "file": "ghost.csv",
             "schema": "applications-index", "freshness": "2099-01-15T09:00:00Z"}
        )
        manifest.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(Refusal):
            self.load()
        self.set_manifest_file(None)
        with self.assertRaises(Refusal):
            self.load()
        move_out(self.export, "applications-index.csv")  # no row names it now
        self.assertEqual(self.load_rule(), "manifest row")

    # (d) read-only
    def test_d_read_only_files_unchanged_by_a_run(self):
        paths = [p for p in self.export.rglob("*") if p.is_file()]
        for p in paths:
            p.chmod(0o444)
        self.export.chmod(0o555)
        before = {p.name: (p.stat().st_mtime_ns, sha256(p)) for p in paths}
        self.load()
        after = {p.name: (p.stat().st_mtime_ns, sha256(p)) for p in paths}
        self.assertEqual(before, after)

    # (e) unset variable
    def test_e_unset_variable_refuses_and_names_it(self):
        with self.assertRaises(Refusal) as ctx:
            load_export({}, schema_dir=support.SCHEMA_DIR)
        self.assertIn(ENV_VAR, str(ctx.exception))
        with self.assertRaises(Refusal):
            load_export({ENV_VAR: "  "}, schema_dir=support.SCHEMA_DIR)

    def test_e_command_line_exits_nonzero_and_names_variable(self):
        env = {k: v for k, v in os.environ.items() if k != ENV_VAR}
        env["PYTHONPATH"] = str(support.ROOT / "src")
        run = subprocess.run(
            [sys.executable, "-m", "career_desk"], env=env,
            capture_output=True, text=True,
        )
        self.assertNotEqual(run.returncode, 0)
        self.assertIn(ENV_VAR, run.stderr)

    def command_lines(self):
        env = dict(os.environ, PYTHONPATH=str(support.ROOT / "src"), **self.env())
        run = subprocess.run(
            [sys.executable, "-B", "-m", "career_desk"], env=env,
            capture_output=True, text=True,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        return run.stdout.splitlines()

    def test_command_line_says_the_shipped_stamps_are_in_the_future(self):
        lines = self.command_lines()
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0], "applications-index: 6 rows, date is in the future, as of 2099-01-15 09:00 UTC")
        self.assertNotIn("stale", "\n".join(lines))
        self.assertNotIn("fresh", "\n".join(lines))

    def test_command_line_prints_both_feeds_that_share_a_name(self):
        self.edit_manifest(lambda f: f[2].__setitem__("name", "trail"))  # as the row before it
        self.assertEqual([line.split(",")[0] for line in self.command_lines()],
                         ["applications-index: 6 rows", "trail: 14 rows", "trail: 4 rows"])

    def test_command_line_says_fresh_for_a_stamp_of_this_minute(self):
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.edit_manifest(lambda f: f[0].__setitem__("freshness", stamp))
        shown = f"{stamp[:10]} {stamp[11:16]} UTC"  # support pins the zone; the line shows no seconds
        self.assertEqual(self.command_lines()[0], f"applications-index: 6 rows, fresh as of {shown}")

    def test_command_line_says_stale_for_a_2020_stamp_only(self):
        self.edit_manifest(lambda f: f[0].__setitem__("freshness", "2020-01-15T09:00:00Z"))
        lines = self.command_lines()
        self.assertRegex(lines[0], r"^applications-index: 6 rows, stale, \d+ d, as of 2020-01-15 09:00 UTC$")
        for line in lines[1:]:
            self.assertIn(", date is in the future, as of 2099-", line)

    def test_command_line_refuses_an_unreadable_stamp(self):
        stamp = lambda value: self.edit_manifest(lambda f: f[1].__setitem__("freshness", value))
        stamp("2099-05-06T10:15:00Z")  # control: the same edit with a readable stamp passes
        self.assertEqual(len(self.command_lines()), 3)
        stamp("yesterday")
        env = dict(os.environ, PYTHONPATH=str(support.ROOT / "src"), **self.env())
        run = subprocess.run(
            [sys.executable, "-B", "-m", "career_desk"], env=env,
            capture_output=True, text=True,
        )
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertEqual(run.stdout, "")
        self.assertEqual(run.stderr, "refused: trail: freshness\n")

    def test_schema_failures_refuse(self):
        csv_path = self.export / "applications-index.csv"
        good = csv_path.read_text(encoding="utf-8")
        for label, text in {
            "extra column": good.replace("link\n", "link,note\n", 1),
            "missing column": good.replace(",link", "", 1),
            "bad date": good.replace("2099-01-03", "03/01/2099", 1),
        }.items():
            with self.subTest(case=label):
                csv_path.write_text(text, encoding="utf-8")
                with self.assertRaises(Refusal):
                    self.load()

    # the trail feed
    def break_trail(self, edit):
        """Rewrite trail-A4071.csv through csv: edit(rows) changes a list of row lists."""
        import csv
        path = self.export / "trail-A4071.csv"
        with path.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        edit(rows)
        with path.open("w", newline="", encoding="utf-8") as fh:
            csv.writer(fh, lineterminator="\n").writerows(rows)

    def restore_trail(self):
        import shutil
        shutil.copy(support.FIXTURE_EXPORT / "trail-A4071.csv", self.export / "trail-A4071.csv")

    def refused_naming_trail(self):
        with self.assertRaises(Refusal) as ctx:
            self.load()
        self.assertIn("trail", str(ctx.exception))
        self.assertIn("line", str(ctx.exception))

    def test_trail_clean_fixture_loads_14_rows(self):
        self.assertEqual(len(self.load()["trail"].rows), 14)

    def test_trail_a_repeated_id_refused(self):
        self.break_trail(lambda r: r[3].__setitem__(0, r[2][0]))
        self.refused_naming_trail()

    def test_trail_b_corrects_unknown_id_refused(self):
        self.break_trail(lambda r: r[3].__setitem__(5, "T0777"))
        self.refused_naming_trail()

    def test_trail_c_corrects_later_id_refused(self):
        self.break_trail(lambda r: r[3].__setitem__(5, "T0009"))
        self.refused_naming_trail()

    def test_trail_d_bad_sha256_refused(self):
        for bad in ("abc123", "A" * 64, "g" * 64):
            with self.subTest(sha=bad):
                self.break_trail(lambda r: r[1].__setitem__(4, bad))
                self.refused_naming_trail()
                self.restore_trail()

    def test_trail_e_non_utc_when_refused(self):
        for bad in ("2099-05-06 10:01:00", "2099-05-06T10:01:00+00:00", "2099-13-06T10:01:00Z", "2099-05-06"):
            with self.subTest(when=bad):
                self.break_trail(lambda r: r[1].__setitem__(1, bad))
                self.refused_naming_trail()
                self.restore_trail()

    def test_trail_f_evidence_label_never_opened(self):
        secret = self.export / "unlisted.md"
        secret.write_text("not in the manifest\n", encoding="utf-8")
        self.break_trail(lambda r: r[1].__setitem__(3, "unlisted.md"))
        secret.chmod(0o000)
        read_text, opened = pathlib.Path.read_text, []

        def recording(path, *args, **kwargs):
            opened.append(path.name)
            return read_text(path, *args, **kwargs)

        try:
            self.assertEqual(self.load_rule(), "unlisted")  # in the folder: counted, never opened
            move_out(self.export, "unlisted.md")
            with mock.patch.object(pathlib.Path, "read_text", recording):
                feeds = self.load()
            self.assertEqual(feeds["trail"].rows[0]["evidence"], "unlisted.md")
            self.assertIn("trail-A4071.csv", opened)  # control: the recording saw the reads
            self.assertNotIn("unlisted.md", opened)
        finally:
            for path in (secret, self.tmp / "moved-out-unlisted.md"):
                if path.exists():
                    path.chmod(0o644)

    def test_trail_g_unlisted_kind_refused(self):
        self.break_trail(lambda r: r[1].__setitem__(2, "opinion"))
        self.refused_naming_trail()

    def test_trail_j_extra_step_kind_accepted_and_made_up_kind_refused(self):
        # CTR's eighth kind, extra-step, writes the same columns; its cause is free text that
        # does not cross into the Desk. A made-up kind is still refused.
        schema = json.loads((support.SCHEMA_DIR / "trail.schema.json").read_text(encoding="utf-8"))
        text = (support.ROOT / "fixtures" / "trail-extra-step.csv").read_text(encoding="utf-8")
        rows = check_csv(text, schema, "trail")
        self.assertEqual(rows[1]["kind"], "extra-step")
        with self.assertRaises(Refusal):
            check_csv(text.replace(",extra-step,", ",opinion,"), schema, "trail")

    def test_trail_h_bad_evidence_label_refused(self):
        for bad in ("x" * 81, "a;b"):
            with self.subTest(evidence=bad):
                self.break_trail(lambda r: r[1].__setitem__(3, bad))
                self.refused_naming_trail()
                self.restore_trail()

    def test_trail_i_dropped_column_refused(self):
        self.break_trail(lambda r: [row.append("why" if i == 0 else "x") for i, row in enumerate(r)])
        with self.assertRaises(Refusal) as ctx:
            self.load()
        self.assertEqual(str(ctx.exception), "trail: unexpected column")  # the header name is not echoed

    # the application join
    def edit_manifest(self, edit):
        path = self.export / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        edit(data["feeds"])
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_join_unknown_application_id_refused_rule_only(self):
        self.edit_manifest(lambda f: f[2].__setitem__("application_id", "A9999"))
        with self.assertRaises(Refusal) as ctx:
            self.load()
        self.assertIn("unknown application_id", str(ctx.exception))
        self.assertNotIn("A9999", str(ctx.exception))
        self.assertEqual(ctx.exception.rule, "unknown application_id")

    def test_join_index_row_with_no_trail_loads(self):
        feeds = self.load()
        with_trail = {f.application_id for f in feeds.values() if f.application_id}
        index_ids = {r["id"] for r in feeds["applications-index"].rows}
        self.assertEqual(len(index_ids), 6)
        self.assertEqual(with_trail, {"A4071", "A0382"})
        self.assertTrue(index_ids - with_trail)
        self.edit_manifest(lambda f: f.pop())
        move_out(self.export, "trail-A0382.csv")
        self.assertEqual(list(self.load()), ["applications-index", "trail"])

    def test_join_trail_without_application_id_or_twice_refused(self):
        self.edit_manifest(lambda f: f[2].pop("application_id"))
        with self.assertRaises(Refusal):
            self.load()
        self.edit_manifest(lambda f: f[2].__setitem__("application_id", "A4071"))
        with self.assertRaises(Refusal):
            self.load()

    def test_join_second_trail_has_four_rows_and_index_ids_unique(self):
        self.assertEqual(len(self.load()["trail-A0382"].rows), 4)
        csv_path = self.export / "applications-index.csv"
        text = csv_path.read_text(encoding="utf-8").replace("A0382,", "A4071,", 1)
        csv_path.write_text(text, encoding="utf-8")
        with self.assertRaises(Refusal):
            self.load()


class TestNotUtf8(ExportCase):
    """A feed that is not UTF-8 is refused like any failed feed, with no traceback."""

    def spoil(self, fixture, name):
        folder = self.tmp / f"spoiled-{fixture}"
        shutil.copytree(support.ROOT / "fixtures" / fixture, folder)
        with (folder / name).open("ab") as fh:
            fh.write(b"\xe9\n")  # a lone Latin-1 byte
        return folder

    def run_cli(self, folder, *args):
        environ = dict(os.environ, PYTHONPATH=str(support.ROOT / "src"))
        environ[ENV_VAR] = str(folder)
        return subprocess.run([sys.executable, "-m", "career_desk", *args], env=environ, capture_output=True, text=True)

    def assert_refused(self, run, feed):
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertEqual(run.stderr, f"refused: {feed}: encoding\n")

    def test_read_refuses_by_name(self):
        self.assert_refused(self.run_cli(self.spoil("export", "trail-A4071.csv")), "trail")

    def test_render_writes_the_page_with_a_refused_panel_naming_the_rule(self):
        out = self.tmp / "out"
        run = self.run_cli(self.spoil("export", "trail-A4071.csv"), "render", "--out", str(out))
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        page = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn("Refused.", page)
        self.assertIn('rule <span class="mono">encoding</span>', page)
        self.assertNotIn("T0001", page)  # no row of the refused file

    def test_dump_refuses_the_jobs_feed_and_the_deadline_feed(self):
        self.assert_refused(self.run_cli(self.spoil("export-jobs-core", "export.json"), "dump"), "export")
        self.assert_refused(self.run_cli(self.spoil("export-jobs-deadline", "deadline.json"), "dump"), "deadline")


if __name__ == "__main__":
    import unittest
    unittest.main()
