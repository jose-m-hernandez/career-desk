"""The export folder holds nothing the Desk does not know by name, or nothing runs (R1).

Invented data. Every unlisted name that can hold PLANT holds it, so a printed name fails.
"""

import json
import os
import pathlib
import unittest
from unittest import mock

import support
from support import PLANT, ExportCase, run_desk

from career_desk import loader
from career_desk.contract import Refusal


holds = support.unlisted_line
NOT_LISTABLE = "refused: the export folder could not be listed; check its permissions\n"


class TestExportFolder(ExportCase):
    def setUp(self):
        super().setUp()
        support.use_fixture(self.export, "export-jobs-page")  # all three commands exit 0 on it
        self.out = self.tmp / "out"

    def assert_all_refuse(self, line):
        support.all_refuse(self, self.export, self.out, line)

    def assert_loads(self, *commands):
        (read, render, dump), _ = support.three_commands(self, self.export, self.out)
        runs = {"read": read, "render": render, "dump": dump}
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual((runs[command].returncode, runs[command].stderr), (0, ""))

    def add_row(self, name):
        """A manifest row naming one more file, with the export schema."""
        path = self.export / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["feeds"].append({"name": "extra", "file": name, "schema": "export",
                              "freshness": "2099-03-10T09:00:00Z"})
        path.write_text(json.dumps(data), encoding="utf-8")

    def plant(self, name):
        (self.export / name).write_text("invented\n", encoding="utf-8")

    def move_out_and_link(self, name):
        """The listed name becomes a symlink to a copy of itself outside the folder."""
        outside = self.tmp / f"outside-{name}"
        (self.export / name).rename(outside)
        (self.export / name).symlink_to(outside)

    # the cases that refuse
    def test_an_unlisted_md(self):
        self.plant(f"{PLANT}.md")
        self.assert_all_refuse(holds(1))

    def test_an_unlisted_dotfile(self):
        self.plant(f".{PLANT}")
        self.assert_all_refuse(holds(1))

    def test_names_close_to_an_allowed_one(self):
        for name in (".ds_store", "._export.json", "export.json.bak"):
            with self.subTest(name=name):
                self.plant(name)
                self.assert_all_refuse(holds(1))
                (self.export / name).unlink()

    def test_a_listed_name_in_another_case(self):
        (self.export / "export.json").rename(self.export / "Export.json")
        self.assert_all_refuse(holds(1))

    def test_an_unlisted_subfolder(self):
        (self.export / PLANT).mkdir()
        self.assert_all_refuse(holds(1))

    def test_an_unlisted_symlink(self):
        (self.export / PLANT).symlink_to(self.tmp / "nowhere")
        self.assert_all_refuse(holds(1))

    def test_an_unlisted_fifo(self):
        os.mkfifo(self.export / PLANT)
        self.assert_all_refuse(holds(1))

    def test_a_symlink_at_a_listed_name(self):
        self.move_out_and_link("export.json")
        self.assert_all_refuse(holds(1))

    def test_a_symlinked_manifest(self):
        self.move_out_and_link("manifest.json")
        self.assert_all_refuse(holds(1))

    def test_a_manifest_row_cannot_allow_a_name_outside_the_closed_set(self):
        # an id-shaped trail name is in the closed set; these are not
        for name in (f"{PLANT}.json", f"trail-{PLANT}.csv", "trail-A407.csv", "trail-A4071.json"):
            with self.subTest(name=name):
                support.use_fixture(self.export, "export-jobs-page")
                self.plant(name)
                self.add_row(name)
                self.assert_all_refuse(holds(1))

    def test_a_closed_set_name_no_row_lists(self):
        self.plant("applications-index.csv")
        self.assert_all_refuse(holds(1))

    def test_ds_store_as_a_folder(self):
        (self.export / ".DS_Store").mkdir()
        self.assert_all_refuse(holds(1))

    def test_ds_store_as_a_symlink(self):
        (self.export / ".DS_Store").symlink_to(self.export / "vocab.json")
        self.assert_all_refuse(holds(1))

    def test_the_count_of_two(self):
        self.plant(f"{PLANT}.md")
        (self.export / f"{PLANT}-folder").mkdir()
        self.assert_all_refuse(holds(2))

    def test_an_unlistable_folder(self):
        self.export.chmod(0o111)  # its files open; its names cannot be read
        self.assert_all_refuse(NOT_LISTABLE)

    def test_a_manifest_with_no_feeds_still_counts(self):
        (self.export / "manifest.json").write_text('{"feeds": []}', encoding="utf-8")
        # the three fixture files are now named by no row
        self.assert_all_refuse(holds(3))

    def test_an_earlier_page_is_left_as_it_is(self):
        self.assert_loads("render")
        page = self.out / "index.html"
        before = (page.read_bytes(), page.stat().st_mtime_ns)
        self.plant(f"{PLANT}.md")
        run = run_desk(self.export, "render", "--out", str(self.out))
        self.assertEqual((run.returncode, run.stderr), (2, holds(1)))
        self.assertEqual((page.read_bytes(), page.stat().st_mtime_ns), before)

    def test_no_feed_is_opened_before_the_folder_refuses(self):
        self.plant(f"{PLANT}.md")
        read_text = pathlib.Path.read_text
        opened = []

        def recording(path, *args, **kwargs):
            opened.append(path.name)
            return read_text(path, *args, **kwargs)

        with mock.patch.object(pathlib.Path, "read_text", recording):
            with self.assertRaises(Refusal) as ctx:
                loader.read_export(self.env())
        self.assertEqual(ctx.exception.rule, "unlisted")
        self.assertEqual(opened, ["manifest.json"])

    # a missing or unparseable manifest keeps its own refusal; the folder is not counted
    def test_a_missing_manifest_is_named_first(self):
        (self.export / "manifest.json").unlink()
        run = run_desk(self.export)
        self.assertEqual(run.returncode, 2)
        self.assertIn("manifest.json is missing", run.stderr)

    def test_an_unparseable_manifest_is_named_first(self):
        (self.export / "manifest.json").write_text("{", encoding="utf-8")
        self.plant(f"{PLANT}.md")
        run = run_desk(self.export)
        self.assertEqual(run.returncode, 2)
        self.assertIn("manifest.json is not readable", run.stderr)

    # the controls
    def test_the_listed_files_and_ds_store_load(self):
        self.plant(".DS_Store")
        self.assert_loads("read", "render", "dump")

    def test_every_closed_set_name_loads(self):
        # applications-index.csv and application-steps.json, then the two trail files
        for fixture, commands in (("export-steps", ("read", "render", "dump")),
                                  ("export", ("read", "render"))):  # no jobs feed: dump does not apply
            with self.subTest(fixture=fixture):
                support.use_fixture(self.export, fixture)
                self.plant(".DS_Store")
                self.assert_loads(*commands)

    def test_the_closed_set_matches_the_schemas(self):
        schemas = [json.loads(path.read_text(encoding="utf-8")) for path in support.SCHEMA_DIR.glob("*.schema.json")]
        named = {f"{s['id']}.{s['format']}" for s in schemas if s["id"] != "trail"}
        self.assertEqual(len(named), 5)
        self.assertEqual(loader._CLOSED_FILES, named)


if __name__ == "__main__":
    unittest.main()
