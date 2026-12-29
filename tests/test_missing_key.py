"""An incomplete export exits non-zero with one line naming what is wrong.

A missing required key names the key and the file; a second export or deadline feed names the feed.
"""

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

    def test_a_missing_top_level_key(self):
        path = self.export / "export.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        del doc["roles_funnel"]
        path.write_text(json.dumps(doc), encoding="utf-8")
        line = "refused: export: roles_funnel: missing key in export.json\n"
        for command, run in zip(("render", "dump"), self.commands()):
            with self.subTest(command=command):
                self.assertEqual((run.returncode, run.stderr), (2, line))

    def test_a_missing_top_level_key_behind_another_fault(self):
        path = self.export / "export.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        del doc["roles_funnel"]
        path.write_text(json.dumps(doc), encoding="utf-8")
        support.edit_row(self.export, 0, freshness="")  # row 0 is the export: refused before its keys are read
        line = "refused: export: roles_funnel: missing key in export.json\n"
        for command, run in zip(("read", "render", "dump"), (support.run_desk(self.export), *self.commands())):
            with self.subTest(command=command):
                self.assertEqual((run.returncode, run.stderr), (2, line))

    def test_a_second_export_or_deadline_feed(self):
        path = self.export / "manifest.json"
        shipped = path.read_text(encoding="utf-8")
        for schema in ("export", "deadline"):
            data = json.loads(shipped)
            row = next(r for r in data["feeds"] if r["schema"] == schema)
            data["feeds"].append(dict(row, name="second"))
            path.write_text(json.dumps(data), encoding="utf-8")
            line = f"refused: the manifest names more than one {schema} feed; ask for a fresh export\n"
            for command, args in (("read", ()), ("render", ("render", "--out", str(self.tmp / "out")))):
                with self.subTest(schema=schema, command=command):
                    run = support.run_desk(self.export, *args)
                    self.assertEqual((run.returncode, run.stderr), (2, line))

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


class TestNestedKeyBehindAnotherFault(support.ExportCase):
    def setUp(self):
        super().setUp()
        support.use_fixture(self.export, "export-v2")

    def spoil(self, change, long_text=None):
        """change(doc) on export.json; long_text is then put in place of the string "LONG" as a bare number."""
        path = self.export / "export.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        change(doc)
        text = json.dumps(doc)
        if long_text:
            text = text.replace('"LONG"', long_text)
        path.write_text(text, encoding="utf-8")

    def refuses(self, path, entry=None):
        number = "" if entry is None else f"entry {entry}: "
        line = f"refused: export: {number}{path}: missing key in export.json\n"
        out = self.tmp / "out"
        for args in ((), ("render", "--out", str(out)), ("dump",)):
            with self.subTest(args=args[:1]):
                run = support.run_desk(self.export, *args)
                self.assertEqual((run.returncode, run.stderr), (2, line))

    def test_behind_a_bad_source(self):
        def change(doc):
            del doc["applications"][0]["next_action"]
            doc["source"] = "unexpected"

        self.spoil(change)
        self.refuses("applications[].next_action", entry=1)

    def test_behind_a_very_long_integer(self):
        # Only a Python that limits the digits of an integer refuses the parse.
        def change(doc):
            del doc["applications"][0]["next_action"]
            doc["funnel"]["discovered"]["count"] = "LONG"

        # Put in as text: the same limit stops json.dumps writing an int this long.
        self.spoil(change, long_text="9" * 5000)
        self.refuses("applications[].next_action", entry=1)

    def test_behind_a_wrong_type_elsewhere(self):
        def change(doc):
            del doc["work_search"]["weeks"][0]["week_end"]
            doc["summary"] = []

        self.spoil(change)
        self.refuses("work_search.weeks[].week_end", entry=1)

    def test_behind_a_bad_value_in_an_earlier_application(self):
        def change(doc):
            doc["applications"][0]["next_action_date"] = "soon"
            del doc["applications"][1]["next_action"]

        self.spoil(change)
        self.refuses("applications[].next_action", entry=2)

    def test_in_a_version_1_export(self):
        support.use_fixture(self.export, "export-jobs-page")

        def change(doc):
            del doc["funnel"]["applied"]["direct"]
            doc["source"] = "unexpected"

        self.spoil(change)
        self.refuses("funnel.applied.direct")

    def test_a_bad_source_with_no_key_missing_keeps_its_line(self):
        self.spoil(lambda doc: doc.update(source="unexpected"))
        line = "refused: export: source: written empty\n"
        out = self.tmp / "out"
        for args, expected in (((), (2, line)), (("render", "--out", str(out)), (0, "")), (("dump",), (2, line))):
            with self.subTest(args=args[:1]):
                run = support.run_desk(self.export, *args)
                self.assertEqual((run.returncode, run.stderr), expected)


if __name__ == "__main__":
    unittest.main()
