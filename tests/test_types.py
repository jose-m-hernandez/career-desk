"""The closed column types, what a refusal prints, and a leak test over both CSV feeds."""

import csv
import io
import json
import os
import shutil
import subprocess
import sys
import unittest

import support
from support import ExportCase

from career_desk.contract import CSV_TYPES, Refusal, check_column_types, check_csv, check_json
from career_desk.loader import ENV_VAR, load_export, read_export
from career_desk.page import build_page

STEPS = support.ROOT / "fixtures" / "export-steps"
# Invented. "#" is outside every closed type, so a planted cell is never valid.
PLANT = "ZZPLANTED#"


def one_column(kind, **extra):
    return {"columns": [dict(name="v", type=kind, **extra), {"name": "w", "type": "sha256"}]}


def as_csv(header, *rows):
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows([header, *rows])
    return out.getvalue()


class TestTypes(unittest.TestCase):
    def check(self, kind, value, **extra):
        return check_csv(as_csv(["v", "w"], [value, ""]), one_column(kind, **extra), "f")

    def both(self, kind, rule, good, bad, **extra):
        for value in good:
            with self.subTest(kind=kind, accept=value):
                self.assertEqual(self.check(kind, value, **extra)[0]["v"], value)
        for value in bad:
            with self.subTest(kind=kind, refuse=value):
                with self.assertRaises(Refusal) as ctx:
                    self.check(kind, value, **extra)
                self.assertEqual((str(ctx.exception), ctx.exception.rule), (f"f: line 2: {rule}", rule))

    def test_opaque_id(self):
        self.both("opaque_id", "id", ["A4071", "Z123456"],
                  ["", "A123", "A1234567", "a4071", "AB4071", "4071A", "A4071\n", " A4071", "A40\u0661\u0661"])

    def test_opaque_id_is_unique_and_is_what_corrects_names(self):
        schema = {"columns": [{"name": "id", "type": "opaque_id"}, {"name": "c", "type": "corrects"}]}
        self.assertEqual(len(check_csv("id,c\nA0001,\nA0002,A0001\n", schema, "f")), 2)
        for text, rule in (("id,c\nA0001,\nA0001,\n", "id"), ("id,c\nA0001,A0001\n", "corrects")):
            with self.subTest(rule=rule):
                with self.assertRaises(Refusal) as ctx:
                    check_csv(text, schema, "f")
                self.assertEqual(ctx.exception.rule, rule)

    def test_name_label(self):
        self.both("name_label", "name label",
                  ["A", "7", "Acme & Sons, Inc. (Lab) / R+D_1 - O'Acme", "x" * 80,
                   "Acm\u00e9", "Acme\u2019s Lab \u2013 North \u2014 South"],
                  ["", "x" * 81, "+Acme", " Acme", "-Acme", "Acme ", "Acme\n", "Acme\u00a0Co",
                   "Acme\tCo", "Acme;Co", "<b>", PLANT])

    def test_short_label(self):
        self.both("short_label", "short label", ["a", "globex posting note", "v1.md", "x" * 80, "Acm\u00e9 note"],
                  ["", "x" * 81, "fixture/posting.md", ".hidden", " note", "note ", "note\n", "a;b",
                   "+note", "-note", "a\tb", "a\u00a0b", "a/b", "Acme\u2019s note", "a \u2013 b", "a \u2014 b", "a, b", "a&b"])

    def test_labels_take_letters_of_any_language(self):
        # Invented words: Latin with accents, Cyrillic, Greek, Devanagari (marks
        # after letters, two in a row), Hebrew with a vowel point, Arabic.
        words = ["\u00c9toile Fabriqu\u00e9e", "\u041f\u0440\u0438\u043c\u0435\u0440", "\u0394\u03bf\u03ba\u03b9\u03bc\u03ae",
                 "\u0917\u094d\u0932\u094b\u092c\u0947\u0915\u094d\u0938", "\u0915\u093f\u0902",
                 "\u05d3\u05bb\u05d2\u05de\u05b8\u05d4", "\u0634\u0631\u0643\u0629 \u0645\u062b\u0627\u0644"]
        for kind, rule in (("name_label", "name label"), ("short_label", "short label")):
            self.both(kind, rule, words + ["q" + chr(0x301) * 4], [])

    def test_labels_refuse_what_cannot_be_seen_or_looks_like_another_letter(self):
        # One character per range, each a letter or a mark set after a letter, so
        # only its own list refuses it. U+FFA0 is in both lists.
        invisible = [0x034F, 0x115F, 0x17B4, 0x180B, 0x3164, 0xFE00, 0xFFA0, 0xE0100]
        lookalike = [0xFF21, 0x1D400]
        bad = [f"Ac{chr(code)}me" for code in invisible + lookalike]
        bad += [f"Ac{chr(0x200B)}me", f"Ac{chr(0x202E)}me",  # zero width space, direction override
                "Acme" + chr(0x301),  # not NFC
                chr(0x301) + "Acme", "7" + chr(0x301),  # a mark first, a mark after a digit
                "q" + chr(0x301) * 5]
        for kind, rule in (("name_label", "name label"), ("short_label", "short label")):
            self.both(kind, rule, ["Acme"], bad)

    def test_url(self):
        longest = "https://example.invalid/" + "a" * (300 - len("https://example.invalid/"))
        self.both("url", "url",
                  ["", "https://example.invalid", "https://jobs.example.invalid/acme/1:2", longest],
                  [longest + "a", "http://example.invalid/1", "https://localhost/1", "https://192.0.2.1/1",
                   "https://example.invalid:8443/1", "https://user@example.invalid/1",
                   "https://example.invalid/1?x=1", "https://example.invalid/1#x", "https://example.invalid/a\\b",
                   "https://example.invalid/a b", "https://example.invalid/a\tb", "https://example.invalid/a\x7f",
                   "https://example.invalid/1\n", "https://example.invalid/\u00e9", "https://", "example.invalid/1"])

    def test_date_utc_sha256_enum(self):
        self.both("date", "date", ["2099-01-03"], ["", "03/01/2099", "2099-13-01", "2099-01-03\n"])
        self.both("utc", "utc", ["2099-01-03T10:00:00Z"], ["", "2099-01-03", "2099-01-03T10:00:00Z\n"])
        self.both("sha256", "sha256", ["", "a" * 64], ["a" * 63, "A" * 64, "a" * 64 + "\n"])
        self.both("enum", "enum", ["applied"], ["", "Applied", "applied\n", PLANT], values=["applied"])

    def test_field_count_and_header_refusals_name_the_rule_only(self):
        schema = one_column("name_label")
        cases = {
            "": ("f: empty file"),
            "v\n": "f: missing column",
            f"v,w,{PLANT}\n": "f: unexpected column",
            "v,w,w\n": "f: repeated column",
            f"v,w\n{PLANT}\n": "f: line 2: field count",
        }
        for text, message in cases.items():
            with self.subTest(message=message):
                with self.assertRaises(Refusal) as ctx:
                    check_csv(text, schema, "f")
                self.assertEqual(str(ctx.exception), message)

    def test_a_column_type_outside_the_list_is_refused(self):
        self.assertNotIn("text", CSV_TYPES)
        for kind in CSV_TYPES:  # control: every listed type passes
            check_column_types(one_column(kind), "f")
        for kind in ("text", "id", "str", ""):
            with self.subTest(kind=kind):
                with self.assertRaises(Refusal) as ctx:
                    check_column_types(one_column(kind), "f")
                self.assertEqual(str(ctx.exception), "f: closed type")

    def test_the_shipped_csv_schemas_hold_listed_types_only(self):
        schemas = [json.loads(p.read_text(encoding="utf-8")) for p in support.SCHEMA_DIR.glob("*.schema.json")]
        csv_schemas = [s for s in schemas if s["format"] == "csv"]
        # the index has a second file, its version 2 shape
        self.assertEqual(sorted(s["id"] for s in csv_schemas), ["applications-index", "applications-index", "trail"])
        for schema in csv_schemas:
            check_column_types(schema, schema["id"])


class TestJsonNullTypes(unittest.TestCase):
    """The two JSON-only types that take null (DEV-20261221-22): one test each, control first."""

    def one_key(self, kind, value):
        return check_json(json.dumps({"v": value}), {"keys": [{"name": "v", "type": kind}]}, "f")

    def test_date_or_null_takes_null_or_a_date(self):
        self.assertEqual(self.one_key("date_or_null", "2099-03-01"), [{"v": "2099-03-01"}])  # control
        self.assertEqual(self.one_key("date_or_null", None), [{"v": None}])
        for bad in (5, True, []):
            with self.subTest(bad=bad), self.assertRaises(Refusal) as ctx:
                self.one_key("date_or_null", bad)
            self.assertEqual(ctx.exception.rule, "type")
        with self.assertRaises(Refusal) as ctx:
            self.one_key("date_or_null", "2099-02-30")
        self.assertEqual(ctx.exception.rule, "date")

    def test_str_or_null_takes_null_or_a_string(self):
        self.assertEqual(self.one_key("str_or_null", "Example"), [{"v": "Example"}])  # control
        self.assertEqual(self.one_key("str_or_null", None), [{"v": None}])
        for bad in (5, True, [], {}):
            with self.subTest(bad=bad), self.assertRaises(Refusal) as ctx:
                self.one_key("str_or_null", bad)
            self.assertEqual(ctx.exception.rule, "type")


class TestExport(ExportCase):
    def edit_manifest(self, edit):
        path = self.export / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        edit(data["feeds"])
        path.write_text(json.dumps(data), encoding="utf-8")

    def refusal(self, schema_dir=support.SCHEMA_DIR):
        with self.assertRaises(Refusal) as ctx:
            load_export(self.env(), schema_dir)
        return str(ctx.exception)

    def test_loading_a_schema_with_a_text_column_is_refused(self):
        schemas = self.tmp / "schemas"
        shutil.copytree(support.SCHEMA_DIR, schemas)
        load_export(self.env(), schemas)  # control
        path = schemas / "applications-index.schema.json"
        path.write_text(path.read_text(encoding="utf-8").replace('"name_label"', '"text"', 1), encoding="utf-8")
        self.assertEqual(self.refusal(schemas), "applications-index: closed type")

    def test_a_name_that_does_not_fit_the_label_is_printed_as_its_position(self):
        for name in ("trail-A0382", "x" * 41, "ZZPLANTED", "a b", "trail\n", "globex", "trail-globex", "export-globex"):
            with self.subTest(name=name):
                shutil.copy(support.FIXTURE_EXPORT / "manifest.json", self.export / "manifest.json")
                self.edit_manifest(lambda f: f[2].update(name=name, application_id="A9999"))
                self.assertEqual(self.refusal(), "feed 3: unknown application_id")
        for name in (7, None):  # not a string: the row itself is refused
            with self.subTest(name=name):
                shutil.copy(support.FIXTURE_EXPORT / "manifest.json", self.export / "manifest.json")
                self.edit_manifest(lambda f: f[2].update(name=name, application_id="A9999"))
                self.assertEqual(self.refusal(), "feed 3: manifest row")
        for name in ("applications-index", "trail", "export", "vocab", "deadline", "application-steps"):
            with self.subTest(listed=name):  # control: every listed name is printed
                shutil.copy(support.FIXTURE_EXPORT / "manifest.json", self.export / "manifest.json")
                self.edit_manifest(lambda f: f[2].update(name=name, application_id="A9999"))
                self.assertEqual(self.refusal(), f"{name}: unknown application_id")

    def assert_row_refused(self, message, rule):
        """All three commands: the plain read says message, render draws a refused panel."""
        (read, render, dump), page = support.three_commands(self, self.export, self.tmp / "out")
        self.assertEqual((read.returncode, read.stderr), (2, f"refused: {message}\n"))
        self.assertEqual((render.returncode, render.stderr), (0, ""))
        if rule is None:  # no panel claims a feed whose schema is unknown: only its row says so
            self.assertIn('<td class="fail">refused</td>', support.panel(page, "Feeds"))
        else:
            self.assertIn(f'rule <span class="mono">{rule}</span>', page)
        return dump

    def test_a_cell_over_the_csv_field_limit_is_refused_by_rule(self):
        path = self.export / "applications-index.csv"
        shipped = path.read_text(encoding="utf-8")
        self.assertIn("Acme Widgets", shipped)
        big = "a" * 140000
        for where, text in (("row", shipped.replace("Acme Widgets", big, 1)), ("header", big + "," + shipped)):
            with self.subTest(where):
                path.write_text(text, encoding="utf-8")
                self.assert_row_refused("applications-index: csv", "csv")

    def test_a_name_or_application_id_that_is_not_a_string_refuses_the_row(self):
        for key, feed in (("name", "feed 2"), ("application_id", "trail")):
            for value in ([support.PLANT], {support.PLANT: 1}, 7):
                with self.subTest(key=key, value=value):
                    support.use_fixture(self.export, "export")
                    support.edit_row(self.export, 1, **{key: value})
                    self.assert_row_refused(f"{feed}: manifest row", "manifest row")
        support.use_fixture(self.export, "export")
        support.edit_row(self.export, 0, application_id=None)  # control: null is as good as absent
        load_export(self.env(), support.SCHEMA_DIR)

    def test_dump_refuses_a_jobs_row_that_is_not_typed(self):
        for key, feed in (("name", "feed 1"), ("application_id", "export")):
            with self.subTest(key=key):
                support.use_fixture(self.export, "export-jobs-page")
                support.edit_row(self.export, 0, **{key: [support.PLANT]})
                dump = self.assert_row_refused(f"{feed}: manifest row", "manifest row")
                self.assertEqual((dump.returncode, dump.stderr), (2, f"refused: {feed}: manifest row\n"))

    def test_a_list_as_file_schema_or_freshness_is_refused(self):
        for key, rule in (("file", "manifest row"), ("schema", "schema"), ("freshness", "freshness")):
            with self.subTest(key=key):
                support.use_fixture(self.export, "export")
                if key == "file":  # the row's own file, named by nothing after the edit
                    support.move_out(self.export, "applications-index.csv")
                support.edit_row(self.export, 0, **{key: [support.PLANT]})
                self.assert_row_refused(f"applications-index: {rule}", None if key == "schema" else rule)

    def test_no_entry_keeps_a_value_that_cannot_be_hashed(self):
        support.move_out(self.export, "trail-A4071.csv")  # row 2's file, named by nothing after the edit
        support.edit_row(self.export, 1, name=["a"], file=["b"], schema={"c": 1}, freshness=["d"], application_id=["e"])
        _, entries = read_export(self.env(), support.SCHEMA_DIR)
        for entry in entries:
            {entry.name, entry.file, entry.schema, entry.freshness, entry.application_id}
        self.assertEqual(entries[1].state, "refused")

    def test_manifest_path_and_schema_id_are_not_echoed(self):
        for key, value, rule in (("file", "../ZZPLANTED.csv", "path"), ("file", "/ZZPLANTED.csv", "path"),
                                 ("file", "ZZPLANTED.csv", "file missing"), ("schema", "ZZPLANTED", "schema"),
                                 ("schema", "ZZ PLANTED", "schema"),
                                 # longer than a file name may be: the system's own error quotes it
                                 ("file", "ZZPLANTED" * 100, "path"), ("schema", "ZZPLANTED" * 100, "schema")):
            with self.subTest(value=value):
                support.use_fixture(self.export, "export")
                if key == "file":  # the row's own file, named by nothing after the edit
                    support.move_out(self.export, "applications-index.csv")
                self.edit_manifest(lambda f: f[0].__setitem__(key, value))
                # Python 3.15 reads an over-long file name as missing; 3.9 raises and says path. Both print no name.
                if key == "file" and value == "ZZPLANTED" * 100:
                    self.assertIn(self.refusal(), ("applications-index: path", "applications-index: file missing"))
                else:
                    self.assertEqual(self.refusal(), f"applications-index: {rule}")

    def test_trail_file_name_is_its_application_id(self):
        load_export(self.env(), support.SCHEMA_DIR)  # control: the shipped names
        (self.export / "trail-A4071.csv").rename(self.export / "ZZPLANTED.csv")
        self.edit_manifest(lambda f: f[1].__setitem__("file", "ZZPLANTED.csv"))
        with self.assertRaises(Refusal) as ctx:  # a name of the sender's choosing: never opened
            load_export(self.env(), support.SCHEMA_DIR)
        self.assertEqual(ctx.exception.rule, "unlisted")
        self.assertNotIn(support.PLANT, str(ctx.exception))
        # another application's shape of name is refused too
        (self.export / "ZZPLANTED.csv").rename(self.export / "trail-A2915.csv")
        self.edit_manifest(lambda f: f[1].__setitem__("file", "trail-A2915.csv"))
        self.assertEqual(self.refusal(), "trail: trail file name")

    def test_a_name_with_a_comma_and_an_ampersand_renders_escaped(self):
        path = self.export / "applications-index.csv"
        path.write_text(path.read_text(encoding="utf-8").replace("Acme Widgets", '"Acme, Sons & O\'Co"'), encoding="utf-8")
        text, _ = build_page(self.env(), support.SCHEMA_DIR)
        self.assertIn("<td><bdi>Acme, Sons &amp; O&#x27;Co</bdi> <span", text)
        self.assertNotIn("Sons & O", text)

    def test_a_name_starting_with_plus_is_refused(self):
        path = self.export / "applications-index.csv"
        path.write_text(path.read_text(encoding="utf-8").replace("Acme Widgets", "+Acme Widgets"), encoding="utf-8")
        self.assertEqual(self.refusal(), "applications-index: line 2: name label")


class TestNoLeak(ExportCase):
    """A planted cell or header name reaches no output of any of the three commands."""

    FILES = ("applications-index.csv", "trail-A4071.csv")

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.export)
        shutil.copytree(STEPS, self.export)
        shutil.copy(support.FIXTURE_EXPORT / "trail-A4071.csv", self.export)
        manifest = self.export / "manifest.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        rows = json.loads((support.FIXTURE_EXPORT / "manifest.json").read_text(encoding="utf-8"))["feeds"]
        data["feeds"].append(next(f for f in rows if f["file"] == "trail-A4071.csv"))
        manifest.write_text(json.dumps(data), encoding="utf-8")

    def cli(self, *args):
        env = dict(os.environ, PYTHONPATH=str(support.ROOT / "src"), **{ENV_VAR: str(self.export)})
        return subprocess.run([sys.executable, "-B", "-m", "career_desk", *args], env=env,
                              capture_output=True, text=True)

    def run_all(self):
        """Run the three commands; return (runs, page), with no planted text anywhere."""
        out = self.tmp / "out"
        runs = [self.cli(), self.cli("render", "--out", str(out)), self.cli("dump")]
        page = (out / "index.html").read_text(encoding="utf-8")
        for text in [page, *(r.stdout for r in runs), *(r.stderr for r in runs)]:
            self.assertNotIn("ZZPLANTED", text)
        return runs, page

    def test_control_unplanted_all_three_commands_pass(self):
        runs, page = self.run_all()
        self.assertEqual([r.returncode for r in runs], [0, 0, 0], [r.stderr for r in runs])
        self.assertNotIn("Refused.", page)

    def assert_planted(self, feed, message, rule):
        (load, render, dump), page = self.run_all()
        self.assertEqual((load.returncode, load.stdout, load.stderr), (2, "", f"refused: {feed}: {message}\n"))
        self.assertEqual((render.returncode, render.stderr), (0, ""))
        self.assertIn(f'rule <span class="mono">{rule}</span>', page)
        # dump reads no cell of either CSV feed into its output; a refused index stops it, a trail does not
        said = f"refused: {feed}: {message}\n" if feed == "applications-index" else ""
        self.assertEqual((dump.returncode, dump.stderr), (2 if said else 0, said))

    def plant(self, name, row, column, value):
        path = self.export / name
        with path.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        rows[row][column] = value
        path.write_text(as_csv(*rows), encoding="utf-8")

    def test_a_planted_value_in_each_column_of_both_files(self):
        rules = {
            "applications-index.csv": ["id", "name label", "name label", "enum", "date", "url"],
            "trail-A4071.csv": ["id", "utc", "enum", "short label", "sha256", "corrects"],
        }
        for name in self.FILES:
            shipped = (self.export / name).read_text(encoding="utf-8")
            feed = "applications-index" if name == "applications-index.csv" else "trail"
            self.assertEqual(len(shipped.splitlines()[0].split(",")), len(rules[name]))
            for column, rule in enumerate(rules[name]):
                with self.subTest(file=name, column=column):
                    self.plant(name, 1, column, PLANT)
                    self.assert_planted(feed, f"line 2: {rule}", rule)
                    (self.export / name).write_text(shipped, encoding="utf-8")

    def test_a_planted_header_name(self):
        for name in self.FILES:
            shipped = (self.export / name).read_text(encoding="utf-8")
            feed = "applications-index" if name == "applications-index.csv" else "trail"
            with self.subTest(file=name):
                lines = shipped.splitlines()
                lines = [lines[0] + "," + PLANT] + [line + ",x" for line in lines[1:]]
                (self.export / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
                self.assert_planted(feed, "unexpected column", "unexpected column")
                (self.export / name).write_text(shipped, encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
