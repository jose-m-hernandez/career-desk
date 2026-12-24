"""An export that lacks a required key: render and dump exit non-zero with one line naming the key and the file."""

import json
import unittest

import support


class TestMissingKey(support.ExportCase):
    def setUp(self):
        super().setUp()
        support.use_fixture(self.export, "export-jobs-page")

    def commands(self):
        out = self.tmp / "out"
        return (support.run_desk(self.export, "render", "--out", str(out)),
                support.run_desk(self.export, "dump"))

    def lacks(self, section, key):
        path = self.export / "export.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        del doc[section][0][key]
        path.write_text(json.dumps(doc), encoding="utf-8")
        # the whole line, so no field value can be in it
        line = f"refused: export: entry 1: {section}[].{key}: missing key in export.json\n"
        for command, run in zip(("render", "dump"), self.commands()):
            with self.subTest(command=command):
                self.assertEqual((run.returncode, run.stderr), (2, line))

    def test_a_complete_export_exits_zero(self):
        for run in self.commands():
            self.assertEqual((run.returncode, run.stderr), (0, ""))

    def test_applications_without_employer_canonical(self):
        self.lacks("applications", "employer_canonical")

    def test_applications_without_title_canonical(self):
        self.lacks("applications", "title_canonical")

    def test_applications_without_application_id(self):
        self.lacks("applications", "application_id")

    def test_applications_without_next_action(self):
        self.lacks("applications", "next_action")

    def test_applications_without_next_action_date(self):
        self.lacks("applications", "next_action_date")

    def test_applications_without_latest_stage_at(self):
        self.lacks("applications", "latest_stage_at")

    def test_roles_funnel_without_count(self):
        self.lacks("roles_funnel", "count")

    def test_roles_funnel_without_stage(self):
        self.lacks("roles_funnel", "stage")


if __name__ == "__main__":
    unittest.main()
