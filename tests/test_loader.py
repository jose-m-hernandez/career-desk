import json
import os
import shutil
import subprocess
import sys

import support
from support import ExportCase, sha256

from career_desk.contract import Refusal
from career_desk.loader import ENV_VAR, load_export


class TestLoader(ExportCase):
    def load(self):
        return load_export(self.env(), schema_dir=support.SCHEMA_DIR)

    def test_clean_fixture_loads_six_rows_and_stamp(self):
        feeds = self.load()
        feed = feeds["applications-index"]
        self.assertEqual(len(feed.rows), 6)
        self.assertEqual(feed.freshness, "2099-01-15T09:00:00Z")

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
                self.set_manifest_file(rel)
                with self.assertRaises(Refusal):
                    self.load()

    # (b) name scan
    def test_b_name_scan_finds_planted_name_and_nothing_else(self):
        self.assertEqual(support.name_scan(self.export), [])
        planted = self.export / "applications-index.csv"
        with planted.open("a", encoding="utf-8") as fh:
            fh.write("Jordan Whitfield,Analyst,submitted,2099-02-01,https://example.invalid/x/7\n")
        found = support.name_scan(self.export)
        self.assertEqual(found, [("applications-index.csv", 8, "barred name")])
        # A year other than 2099 is flagged in trail.csv.
        with (self.export / "trail.csv").open("a", encoding="utf-8") as fh:
            fh.write("T9999,2099-05-06T10:15:00Z,change,x-2050,,\n")
        found = support.name_scan(self.export)
        self.assertIn(("trail.csv", 16, "year outside 2099"), found)

    # (c) manifest is the only door
    def test_c_extra_file_not_read_and_missing_file_fails(self):
        (self.export / "stray.csv").write_text("not,a,feed\nx,y,z\n", encoding="utf-8")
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

    def test_command_line_says_fresh_for_the_shipped_stamps(self):
        lines = self.command_lines()
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0], "applications-index: 6 rows, fresh as of 2099-01-15T09:00:00Z")
        self.assertNotIn("stale", "\n".join(lines))

    def test_command_line_says_stale_for_a_2020_stamp_only(self):
        self.edit_manifest(lambda f: f[0].__setitem__("freshness", "2020-01-15T09:00:00Z"))
        lines = self.command_lines()
        self.assertRegex(lines[0], r"^applications-index: 6 rows, stale, \d+ d, as of 2020-01-15T09:00:00Z$")
        for line in lines[1:]:
            self.assertIn(", fresh as of 2099-", line)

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
        self.assertEqual(run.stderr, "refused: feed 'trail': freshness stamp is not UTC ISO-8601\n")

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
        """Rewrite trail.csv through csv: edit(rows) changes a list of row lists."""
        import csv
        path = self.export / "trail.csv"
        with path.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        edit(rows)
        with path.open("w", newline="", encoding="utf-8") as fh:
            csv.writer(fh, lineterminator="\n").writerows(rows)

    def restore_trail(self):
        import shutil
        shutil.copy(support.FIXTURE_EXPORT / "trail.csv", self.export / "trail.csv")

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
        try:
            feeds = self.load()
            self.assertEqual(feeds["trail"].rows[0]["evidence"], "unlisted.md")
        finally:
            secret.chmod(0o644)

    def test_trail_g_unlisted_kind_refused(self):
        self.break_trail(lambda r: r[1].__setitem__(2, "opinion"))
        self.refused_naming_trail()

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
        self.assertIn("unexpected column", str(ctx.exception))
        self.assertIn("why", str(ctx.exception))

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
        self.assertEqual(run.stderr, f"refused: feed '{feed}': file is not UTF-8 text; ask the sender for a fresh export\n")

    def test_read_refuses_by_name(self):
        self.assert_refused(self.run_cli(self.spoil("export", "trail.csv")), "trail")

    def test_render_writes_the_page_with_a_refused_panel_naming_the_rule(self):
        out = self.tmp / "out"
        run = self.run_cli(self.spoil("export", "trail.csv"), "render", "--out", str(out))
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
