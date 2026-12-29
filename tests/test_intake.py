"""The four ruled intake rows (career_desk/intake.py). Invented data only.

Each plant starts from the control and changes one thing. A plant is checked twice: by
intake.check_feed alone, for the exact refusal line, and through the loader, because the
schema checks that run first catch some of the same things under their own names.
"""

import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import support
from support import PLANT, ROOT, run_desk

from career_desk import intake, loader
from career_desk.contract import Refusal
from career_desk.loader import ENV_VAR, read_export
from career_desk.page import build_page

STAMP = "2099-03-10T09:00:00Z"
DAY = "2099-03-01"
FILES = {schema: file for file, schema in intake.FEEDS.items()}
STAGES = "applied resume_to_recruiter recruiter_screen hm_screen technical onsite offer accepted".split()
CLOSED_AS = "ghosted rejected withdrawn declined_by_owner".split()
STATES = ("pursue exception_needed applied interviewing discovered watchlist closed_posting_gone "
          "closed_no_response closed_by_owner completed_no_further_action dropped_from_marketplace").split()
COUNT = {"count": 1}

CONTROL = {
    "vocab": {"CLOSED_VOCAB": STATES, "STAGE_VOCAB": STAGES + CLOSED_AS},
    "export": {
        "schema_version": 1, "generated_at": STAMP, "since": DAY, "source": "", "next_actor_note": "",
        "pinned_interviews_note": "Example note", "unsent_applications_note": "", "roles_funnel_note": "",
        "stage_buckets": {"applied": "live"},
        "applications": [{
            "application_id": "A1001", "role_id": "R1001", "sent_at": DAY, "channel_group": "direct",
            "counts_as_application": True, "latest_stage": "applied", "latest_stage_at": DAY, "bucket": "live",
            "reached_stage": "applied", "closed_as": "", "employer_canonical": "Example Co",
            "title_canonical": "Example Title", "next_action": "Example step", "next_action_date": DAY,
            "last_changed": DAY, "next_actor": "", "next_actor_source": ""}],
        "roles_without_application": [{"pipeline_state": "pursue", "last_changed": DAY}],
        "interviews": [{"date": DAY}],
        "conversations": [{"date": DAY}],
        "display": {},
        "funnel": {"discovered": COUNT, "applied": {"count": 1, "direct": 1, "via_recruiter": 0},
                   "interviews": COUNT, "offers": COUNT, "rejections": COUNT, "sighted": COUNT,
                   "offered": COUNT, "accepted": COUNT},
        "offer_target": {"target": 1, "offered": 0, "accepted": 0, "unit": "", "hard_date": DAY,
                         "hard_date_rule": "Example rule", "hard_date_status": "", "working_target_date": DAY,
                         "working_target_rule": "", "working_target_status": "", "as_of": DAY, "source": ""},
        "pinned_interviews": [{"date": DAY, "start_time_pt": "09:00", "kind": "", "status": "", "medium": "",
                               "company": "Example Co"}],
        "unsent_applications": [{"role_id": "R1002", "employer_canonical": "Example Co", "title_canonical": "Example Title",
                                 "send_state": "", "next_action": "Example step", "next_action_date": DAY}],
        "summary": {"pursue_now": 1, "exception_needed": 0, "live_applications": 1, "eligible_live": 1},
        "roles_funnel": [{"stage": "", "key": "applied", "count": 1}],
        "work_search": {"action": "Example action", "due": "", "due_note": "", "note": "", "as_of": DAY,
                        "weeks": [{"week_start": DAY, "week_end": DAY}]},
    },
    "deadline": {
        "schema_version": 1, "hard_date": DAY, "working_target": DAY, "updated": DAY,
        "hard_date_meaning": "Example meaning", "hard_date_source": "Example-record.md", "working_target_kind": "",
        "working_target_meaning": "", "owner": "Example owner", "note": "", "working_target_source": "",
        "offers_source": "",
    },
    "application-steps": {"schema_version": 1, "applications": [{
        "id": "A1001",
        "steps": [{"name": "resume", "state": "done"}, {"name": "resume lines approved", "state": "left", "unapproved": 2}],
        "versions": {"resume": {"count": 1, "latest": "v1", "day": DAY}, "letter": {"count": 0, "latest": "", "day": ""}},
        "send": {"state": "not sent", "on": ""}}]},
}
CONTROL = json.loads(json.dumps(CONTROL))  # no two places share one object, so a plant changes one thing


def put(doc, path, value):
    """doc[path[0]]...[path[-1]] = value."""
    for key in path[:-1]:
        doc = doc[key]
    doc[path[-1]] = value


def changed(schema, path, value):
    doc = copy.deepcopy(CONTROL[schema])
    put(doc, path, value)
    return doc


def key_path(path):
    """The row's name for a path: list positions become [] and a map's keys {}."""
    out = ""
    for key in path:
        if isinstance(key, int):
            out += "[]"
        elif out == "stage_buckets":
            out += "{}"
        else:
            out += f".{key}" if out else key
    return out


def line(schema, path, rule, shown=None):
    entry = next((key + 1 for key in path if isinstance(key, int)), None)
    number = "" if entry is None else f": entry {entry}"
    return f"{schema}{number}: {shown or key_path(path) or 'top level'}: {rule}"


def objects(value, path=()):
    """Every closed object in a document, with its path. stage_buckets is the map."""
    if isinstance(value, dict):
        if path != ("stage_buckets",):
            yield path, value
        for key, item in value.items():
            yield from objects(item, path + (key,))
    elif isinstance(value, list):
        for number, item in enumerate(value):
            yield from objects(item, path + (number,))


def leaves(value, path=()):
    if isinstance(value, (dict, list)) and value:
        for key, item in (value.items() if isinstance(value, dict) else enumerate(value)):
            yield from leaves(item, path + (key,))
    else:
        yield path, value


class IntakeCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.export = self.tmp / "export"
        self.export.mkdir()
        self.rows = [{"name": schema, "file": FILES[schema], "schema": schema, "freshness": STAMP} for schema in CONTROL]
        for schema, doc in CONTROL.items():
            self.write(schema, doc)
        self.manifest()

    def manifest(self):
        (self.export / "manifest.json").write_text(json.dumps({"feeds": self.rows}), encoding="utf-8")

    def write(self, schema, doc):
        (self.export / FILES[schema]).write_text(json.dumps(doc), encoding="utf-8")

    def env(self):
        return {ENV_VAR: str(self.export)}

    def entry(self, schema, schema_dir=None):
        _, entries = read_export(self.env(), schema_dir)
        return next(e for e in entries if e.name == schema)

    def direct(self, schema, doc, rule, path, shown=None):
        with self.assertRaises(Refusal) as ctx:
            intake.check_feed(schema, doc, schema)
        self.assertEqual((str(ctx.exception), ctx.exception.rule), (line(schema, path, rule, shown), rule))

    def plant(self, schema, path, value, rule, shown=None):
        """One change to the control: refused by intake in these words, and by the loader."""
        with self.subTest(schema=schema, path=key_path(path), value=ascii(value)):
            doc = changed(schema, path, value)
            self.direct(schema, doc, rule, path, shown)
            self.write(schema, doc)
            entry = self.entry(schema)
            self.assertEqual((entry.state, entry.rows), ("refused", None))
            self.write(schema, CONTROL[schema])

    def passes(self, schema, path, value):
        with self.subTest(schema=schema, path=key_path(path), accept=ascii(value)):
            intake.check_feed(schema, changed(schema, path, value), schema)


class TestControl(IntakeCase):
    def test_the_control_loads_renders_and_dumps(self):
        _, entries = read_export(self.env())
        self.assertEqual([(e.name, e.state, e.reason) for e in entries], [(s, "ok", None) for s in CONTROL])
        out = self.tmp / "out"
        for args in ((), ("render", "--out", str(out)), ("dump",)):
            run = run_desk(self.export, *args)
            self.assertEqual((run.returncode, run.stderr), (0, ""), args)
        page = (out / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("Refused.", page)
        for title in ("Jobs: counts", "Jobs: deadline", "Jobs: work search", "Application steps"):
            self.assertIn(f"<h3>{title}</h3>", page)

    def test_every_shipped_fixture_is_taken_whole(self):
        folders = sorted(ROOT.glob("fixtures/export*"))
        self.assertGreater(len(folders), 8)
        for folder in folders:
            with self.subTest(folder.name):
                env = {ENV_VAR: str(folder)}
                _, entries = read_export(env)
                self.assertEqual([e.reason for e in entries if e.state != "ok"], [])
                self.assertNotIn("Refused.", build_page(env)[0])
                if any(e.schema == "export" for e in entries):
                    self.assertEqual(run_desk(folder, "dump").returncode, 0)

    def test_every_value_a_row_writes_out_passes(self):
        app = ("applications", 0)
        for path, values in (
                (app + ("reached_stage",), STAGES),
                (app + ("closed_as",), CLOSED_AS + [""]),
                (app + ("channel_group",), ["direct", "recruiter", "referral", "marketplace"]),
                (app + ("bucket",), ["live", "bench", "watchlist", "closed"]),
                (("stage_buckets", "applied"), ["live", "bench", "watchlist", "closed"]),
                (("roles_without_application", 0, "pipeline_state"), STATES),
                (("roles_funnel", 0, "key"), STAGES + ["interviewed", "offered", "signed", ""])):
            for value in values:
                self.passes("export", path, value)

    def test_the_edges_that_pass(self):
        app = ("applications", 0)
        for path, value in (
                (("funnel", "discovered", "count"), 0), (("funnel", "discovered", "count"), 99999),
                (("offer_target", "target"), 99), (app + ("counts_as_application",), False),
                (app + ("application_id",), "Z123456"), (("unsent_applications", 0, "role_id"), ""),
                (app + ("employer_canonical",), ""), (app + ("next_action",), ""), (("since",), ""),
                (("pinned_interviews", 0, "start_time_pt"), "23:59"), (("pinned_interviews", 0, "start_time_pt"), ""),
                (app + ("employer_canonical",), "Acme / Sons & Co. (R+D), O'Lab_1 - x"),
                (app + ("next_action",), "Reply: \"yes\"; then #2 [a] {b} <c> 50% $5 = ~ ^ | ` ! ? *"),
                (app + ("next_action",), "Caf" + chr(0xE9) + chr(0x2019) + "s " + chr(0x2013) + chr(0x2014) + " note"),
                (app + ("next_action",), chr(0x41F) + chr(0x440) + chr(0x438)),
                (app + ("next_action",), "x" * 80)):
            self.passes("export", path, value)
        closed = changed("export", app + ("bucket",), "closed")
        for name in ("latest_stage_at", "last_changed", "channel_group"):
            closed["applications"][0][name] = ""
        intake.check_feed("export", closed, "export")
        for name in ("hard_date_meaning", "hard_date_source", "working_target_kind", "working_target_meaning", "owner"):
            self.passes("deadline", (name,), "")
        self.passes("application-steps", ("applications", 0, "versions", "resume", "count"), 100000)


class TestBinding(IntakeCase):
    def refused_binding(self, position, schema_dir=None, **changes):
        self.rows[position].update(changes)
        self.manifest()
        _, entries = read_export(self.env(), schema_dir)
        entry = entries[position]
        self.assertEqual((entry.state, entry.rule, entry.rows), ("refused", "intake binding", None))
        self.assertEqual(entry.reason, f"{entry.label}: intake binding")

    def schemas(self, name, **changes):
        folder = self.tmp / "schemas"
        if not folder.exists():
            shutil.copytree(support.SCHEMA_DIR, folder)
        path = folder / f"{name}.schema.json"
        doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"id": name}
        doc.update(changes)
        path.write_text(json.dumps(doc), encoding="utf-8")
        return folder

    def test_a_ruled_file_under_another_schema(self):
        order = list(CONTROL)
        for schema, other in (("export", "vocab"), ("vocab", "export"), ("deadline", "applications-index"),
                              ("application-steps", "trail")):
            with self.subTest(schema=schema, under=other):
                self.setUp()
                self.refused_binding(order.index(schema), schema=other)

    def test_a_ruled_schema_over_another_file(self):
        (self.export / "applications-index.csv").write_text("id,company,role,stage,last_change,link\n", encoding="utf-8")
        self.rows.append({"name": "extra", "file": "applications-index.csv", "schema": "export", "freshness": STAMP})
        self.refused_binding(len(self.rows) - 1)

    def test_a_ruled_file_written_another_way(self):
        self.rows[1].update(file="./export.json")
        self.manifest()
        with self.assertRaises(Refusal) as ctx:  # the folder check gets there first: the name is not one it knows
            read_export(self.env())
        self.assertEqual(ctx.exception.rule, "unlisted")

    def test_a_json_feed_with_no_row_never_loads(self):
        folder = self.schemas("notes", format="json", keys=[], extra_keys=True)
        (self.export / "applications-index.csv").write_text("{}", encoding="utf-8")
        self.rows.append({"name": "notes", "file": "applications-index.csv", "schema": "notes", "freshness": STAMP})
        self.refused_binding(len(self.rows) - 1, folder)

    def test_a_ruled_feed_whose_schema_says_csv(self):
        folder = self.schemas("export", format="csv", columns=[])
        self.refused_binding(1, folder)


class TestSwappedSchemas(IntakeCase):
    """A schema folder that allows everything changes nothing: the rows are in the code."""

    def lenient(self):
        folder = self.tmp / "lenient"
        folder.mkdir()
        steps = json.loads((support.SCHEMA_DIR / "application-steps.schema.json").read_text(encoding="utf-8"))
        steps.update(keys=[], extra_keys=True, id_pattern=".*")
        del steps["require_version"]
        schemas = {s: {"id": s, "format": "json", "keys": [], "extra_keys": True} for s in ("export", "vocab", "deadline")}
        schemas["application-steps"] = steps
        for name, doc in schemas.items():
            (folder / f"{name}.schema.json").write_text(json.dumps(doc), encoding="utf-8")
        return folder

    def test_each_row_still_holds(self):
        folder = self.lenient()
        for schema, path, value, rule in (
                ("export", ("extra",), 1, "unexpected key"), ("export", ("schema_version",), True, "schema_version"),
                ("vocab", ("STAGE_VOCAB",), [], "empty list"), ("deadline", ("hard_date",), "", "date"),
                ("application-steps", ("applications", 0, "id"), "app-1", "id")):
            with self.subTest(schema=schema, path=path):
                self.assertEqual(self.entry(schema, folder).state, "ok")  # control
                self.write(schema, changed(schema, path, value))
                self.assertEqual(self.entry(schema, folder).rule, rule)
                self.write(schema, CONTROL[schema])

    def test_vocabulary_membership_does_not_depend_on_the_schema(self):
        folder = self.lenient()
        for path, value in ((("applications", 0, "latest_stage"), "no_such_word"), (("stage_buckets",), {"other_word": "live"}),
                            (("applications", 0, "bucket"), "bench")):
            with self.subTest(path=path):
                self.write("export", changed("export", path, value))
                self.assertEqual(self.entry("export", folder).rule, "vocab")


class TestParse(IntakeCase):
    def refused_text(self, schema, text, rule):
        with self.subTest(schema=schema, rule=rule, text=text[:40]):
            (self.export / FILES[schema]).write_text(text, encoding="utf-8")
            entry = self.entry(schema)
            self.assertEqual((entry.reason, entry.rule, entry.rows), (f"{schema}: {rule}", rule, None))
            run = run_desk(self.export, "dump")
            self.assertNotIn("Traceback", run.stderr)
            self.write(schema, CONTROL[schema])

    def test_a_repeated_key_at_any_depth_in_every_feed(self):
        for schema, doc in CONTROL.items():
            text = json.dumps(doc)
            key = next(iter(doc))
            self.refused_text(schema, "{" + json.dumps(key) + ": 1, " + text[1:], "repeated key")
        self.refused_text("export", json.dumps(CONTROL["export"]).replace('"display": {}', '"display": {"a": 1, "a": 1}'),
                          "repeated key")

    def test_the_numbers_json_has_no_word_for(self):
        for word in ("NaN", "Infinity", "-Infinity"):
            text = json.dumps(CONTROL["export"]).replace('"eligible_live": 1', f'"eligible_live": {word}')
            self.refused_text("export", text, "non-finite number")

    DEEP_ARRAY = "[" * 100000 + json.dumps(PLANT) + "]" * 100000
    DEEP_OBJECT = ("{" + json.dumps(PLANT) + ": ") * 100000 + json.dumps(PLANT) + "}" * 100000

    def refused_deep(self, schema, text):
        """Python 3.9 cannot parse this depth and 3.15 can: refused either way, and nothing echoed."""
        rules = {"json"}
        try:
            json.loads(text)
            rules |= {"missing key", "unexpected key", "type"}
        except RecursionError:
            pass
        with self.subTest(schema=schema, text=text[:40]):
            (self.export / FILES[schema]).write_text(text, encoding="utf-8")
            entry = self.entry(schema)
            self.assertEqual((entry.state, entry.rows), ("refused", None))
            self.assertIn(entry.rule, rules)
            # An export object without the export's keys is incomplete: its line names the file, and render exits 2.
            lacks = schema == "export" and entry.rule == "missing key"
            end = f": {entry.rule}" + (" in export.json" if lacks else "")
            self.assertTrue(entry.reason.startswith(f"{schema}: ") and entry.reason.endswith(end))
            self.assertNotIn(PLANT, entry.reason)
            runs, _ = support.three_commands(self, self.export, self.tmp / "out")  # no traceback, PLANT nowhere
            self.assertEqual([run.returncode for run in runs], [2, 2 if lacks else 0, 2])
            self.write(schema, CONTROL[schema])

    def test_nesting_too_deep_to_parse(self):
        for schema in CONTROL:
            self.refused_deep(schema, self.DEEP_ARRAY)
        self.refused_deep("export", self.DEEP_OBJECT)
        # an otherwise conforming file, the depth in a slot the row names
        text = json.dumps(CONTROL["export"]).replace('"display": {}', '"display": ' + self.DEEP_OBJECT)
        self.refused_deep("export", text)


class TestClosedObjects(IntakeCase):
    def test_an_unknown_key_in_any_object(self):
        for schema, doc in CONTROL.items():
            for path, _ in objects(doc):
                self.plant(schema, path + ("extra",), 1, "unexpected key", key_path(path) or "top level")

    def test_a_missing_key_in_any_object(self):
        for schema, doc in CONTROL.items():
            for path, one in objects(doc):
                for key in one:
                    if key == "unapproved":
                        continue
                    with self.subTest(schema=schema, path=key_path(path + (key,))):
                        short = copy.deepcopy(doc)
                        node = short
                        for step in path:
                            node = node[step]
                        del node[key]
                        self.direct(schema, short, "missing key", path + (key,))
                        self.write(schema, short)
                        self.assertEqual(self.entry(schema).state, "refused")
                        self.write(schema, doc)

    def test_unapproved_is_the_one_optional_key(self):
        doc = copy.deepcopy(CONTROL["application-steps"])
        del doc["applications"][0]["steps"][1]["unapproved"]
        intake.check_feed("application-steps", doc, "application-steps")

    def test_a_container_of_the_wrong_kind(self):
        for schema, doc in CONTROL.items():
            for path, one in objects(doc):
                if path:
                    self.plant(schema, path, [], "type")
        for path in (("applications",), ("interviews",), ("roles_funnel",), ("work_search", "weeks")):
            self.plant("export", path, {}, "type")
        self.plant("export", ("stage_buckets",), [], "type")
        self.plant("vocab", ("CLOSED_VOCAB",), {}, "type")
        self.plant("application-steps", ("applications", 0, "steps"), {}, "type")

    def test_display_takes_no_key(self):
        self.plant("export", ("display", "note"), "", "unexpected key", "display")


class TestTypes(IntakeCase):
    def test_version_is_the_integer_one(self):
        for schema in ("export", "deadline", "application-steps"):
            for bad in (2, 0, True, 1.0, "1"):
                self.plant(schema, ("schema_version",), bad, "schema_version")

    def test_utc(self):
        for bad in ("", DAY, "2099-02-30T09:00:00Z", "2099-03-10T24:00:00Z", "2099-03-10T09:00:00+00:00", 1):
            self.plant("export", ("generated_at",), bad, "utc")

    BAD_DAYS = ("2099-02-30", "20990301", "2099-3-1", STAMP, DAY + chr(10), "2099-03-0" + chr(0x661), 20990301, None)

    def test_date_or_empty(self):
        for path in (("since",), ("applications", 0, "sent_at"), ("applications", 0, "latest_stage_at"),
                     ("applications", 0, "last_changed"), ("applications", 0, "next_action_date"),
                     ("roles_without_application", 0, "last_changed"), ("interviews", 0, "date"),
                     ("conversations", 0, "date"), ("offer_target", "hard_date"), ("offer_target", "working_target_date"),
                     ("offer_target", "as_of"), ("pinned_interviews", 0, "date"),
                     ("unsent_applications", 0, "next_action_date"), ("work_search", "as_of"),
                     ("work_search", "weeks", 0, "week_start"), ("work_search", "weeks", 0, "week_end")):
            for bad in self.BAD_DAYS:
                self.plant("export", path, bad, "date")
        for bad in self.BAD_DAYS:
            self.plant("application-steps", ("applications", 0, "send", "on"), bad, "date")
            self.plant("application-steps", ("applications", 0, "versions", "resume", "day"), bad, "date")

    def test_a_deadline_date_is_required(self):
        for name in ("hard_date", "updated"):
            for bad in ("",) + self.BAD_DAYS:
                self.plant("deadline", (name,), bad, "date")

    def test_a_working_target_is_a_date_or_null_never_empty(self):
        for bad in ("",) + tuple(day for day in self.BAD_DAYS if day is not None):
            self.plant("deadline", ("working_target",), bad, "date")

    def deadline_changes(self, changes, rule, path):
        """Several changes to the deadline control at once: refused by intake at path, then by the loader."""
        doc = copy.deepcopy(CONTROL["deadline"])
        doc.update(changes)
        with self.subTest(changes=ascii(changes)):
            self.direct("deadline", doc, rule, path)
            self.write("deadline", doc)
            entry = self.entry("deadline")
            self.assertEqual((entry.state, entry.rows), ("refused", None))
            self.write("deadline", CONTROL["deadline"])

    def test_a_null_working_target_loads_with_both_texts_empty_or_null(self):
        for texts in ({"working_target_kind": "", "working_target_meaning": ""},
                      {"working_target_kind": None, "working_target_meaning": None},
                      {"working_target_kind": "", "working_target_meaning": None},
                      {"working_target_kind": None, "working_target_meaning": ""}):
            with self.subTest(texts=ascii(texts)):
                doc = copy.deepcopy(CONTROL["deadline"])
                doc.update(working_target=None, **texts)
                intake.check_feed("deadline", doc, "deadline")
                self.write("deadline", doc)
                entry = self.entry("deadline")
                self.assertEqual((entry.state, entry.reason), ("ok", None))
                self.write("deadline", CONTROL["deadline"])

    def test_a_null_working_target_refuses_a_written_text(self):
        for name in ("working_target_kind", "working_target_meaning"):
            self.deadline_changes({"working_target": None, name: "Example"}, "written empty", (name,))

    def test_a_null_working_target_refuses_a_bad_phrase_as_a_phrase(self):
        self.deadline_changes({"working_target": None, "working_target_kind": "a/b"}, "phrase", ("working_target_kind",))

    def test_a_dated_working_target_refuses_a_null_text(self):
        for name in ("working_target_kind", "working_target_meaning"):
            self.deadline_changes({name: None}, "phrase", (name,))

    def test_a_null_hard_date_and_updated_are_still_refused(self):
        for name in ("hard_date", "updated"):
            self.plant("deadline", (name,), None, "date")

    def test_never_empty_when_live(self):
        for name in ("latest_stage_at", "last_changed"):
            self.plant("export", ("applications", 0, name), "", "empty when live")

    def test_channel_group_is_never_empty_when_live(self):
        self.plant("export", ("applications", 0, "channel_group"), "", "empty when live")

    def test_time(self):
        for bad in ("24:00", "12:60", "9:00", "09:00:00", "09:00" + chr(10), 900):
            self.plant("export", ("pinned_interviews", 0, "start_time_pt"), bad, "time")

    def test_counts(self):
        funnel = [("funnel", name, "count") for name in CONTROL["export"]["funnel"]]
        paths = funnel + [("funnel", "applied", "direct"), ("funnel", "applied", "via_recruiter"),
                          ("roles_funnel", 0, "count")] + [("summary", name) for name in CONTROL["export"]["summary"]]
        for path in paths:
            for bad in (-1, 100000):
                self.plant("export", path, bad, "range")
            for bad in (True, 1.0, "1", None):
                self.plant("export", path, bad, "type")

    def test_offer_counts(self):
        for name in ("target", "offered", "accepted"):
            for bad in (-1, 100):
                self.plant("export", ("offer_target", name), bad, "range")
            for bad in (True, 1.0, "1"):
                self.plant("export", ("offer_target", name), bad, "type")

    def test_bool(self):
        for bad in (0, 1, "true", None):
            self.plant("export", ("applications", 0, "counts_as_application"), bad, "bool")

    BAD_IDS = ("app-1", "A123", "A1234567", "a1001", "AB1001", "A1001" + chr(10), "A100" + chr(0x661), 1001, None)

    def test_application_id_shape_and_unique(self):
        for bad in ("",) + self.BAD_IDS:
            self.plant("export", ("applications", 0, "application_id"), bad, "id")
        doc = copy.deepcopy(CONTROL["export"])
        doc["applications"].append(dict(doc["applications"][0]))
        with self.assertRaises(Refusal) as ctx:
            intake.check_feed("export", doc, "export")
        self.assertEqual(str(ctx.exception), "export: entry 2: applications[].application_id: repeated id")
        doc["applications"][1]["application_id"] = "A1002"  # control: the same role twice is fine
        intake.check_feed("export", doc, "export")

    def test_role_id(self):
        for bad in ("",) + self.BAD_IDS:
            self.plant("export", ("applications", 0, "role_id"), bad, "id")
        for bad in self.BAD_IDS:
            self.plant("export", ("unsent_applications", 0, "role_id"), bad, "id")

    def test_latest_stage_is_a_word_and_never_empty(self):
        for bad in ("", "Applied", "1st", "a-b", "a" * 41, "applied" + chr(10), "appli" + chr(0xE9), 1):
            self.plant("export", ("applications", 0, "latest_stage"), bad, "word")

    def test_a_map_key_is_a_word(self):
        for bad in ("", "Applied", "a b"):
            doc = changed("export", ("stage_buckets",), {bad: "live"})
            with self.assertRaises(Refusal) as ctx:
                intake.check_feed("export", doc, "export")
            self.assertEqual(str(ctx.exception), "export: stage_buckets{}: word")

    def enum(self, path, *more):
        for bad in ("other", "Live", 1, None) + more:
            self.plant("export", path, bad, "enum")

    def test_enum_next_actor(self):
        """Version 1 takes the closed list or empty; version 2 refuses empty (test_contract_v2)."""
        for value in ("", "you", "them", "career", "unknown"):
            self.passes("export", ("applications", 0, "next_actor"), value)
        self.enum(("applications", 0, "next_actor"), "me", "You", " ")

    FIXED_WORDS = (
        (("pinned_interviews", 0, "kind"),
         "recruiter_screen hm_screen technical onsite company_call take_home online_assessment", "offer"),
        (("pinned_interviews", 0, "status"), "scheduled", "held"),
        (("pinned_interviews", 0, "medium"), "phone video in_person", "email"),
        (("unsent_applications", 0, "send_state"), "prepared held", "sent"),
        (("applications", 0, "priority"), "P0 P1 P2 P3", "P4"),
    )

    def test_a_fixed_word_field_takes_its_list_or_empty_and_nothing_else(self):
        for path, words, near in self.FIXED_WORDS:
            for word in ["", *words.split()]:
                self.passes("export", path, word)
            for bad in (near, words.split()[0].swapcase(), words.split()[0] + " ", "Call Example Person", " ", 1, None, []):
                self.plant("export", path, bad, "enum")

    def test_priority_may_be_left_out_and_the_other_fixed_words_may_not(self):
        doc = copy.deepcopy(CONTROL["export"])
        self.assertNotIn("priority", doc["applications"][0])
        intake.check_feed("export", doc, "export")
        for (block, _, name), _, _ in self.FIXED_WORDS[:4]:
            doc = copy.deepcopy(CONTROL["export"])
            del doc[block][0][name]
            with self.assertRaises(Refusal) as ctx:
                intake.check_feed("export", doc, "export")
            self.assertEqual(str(ctx.exception), f"export: entry 1: {block}[].{name}: missing key")

    def test_no_other_list_takes_a_priority(self):
        for block in ("unsent_applications", "roles_without_application", "pinned_interviews"):
            self.plant("export", (block, 0, "priority"), "P1", "unexpected key", f"{block}[]")

    def test_a_version_1_unsent_row_takes_no_next_actor(self):
        self.plant("export", ("unsent_applications", 0, "next_actor"), "you", "unexpected key", "unsent_applications[]")

    def test_enum_reached_stage(self):
        self.enum(("applications", 0, "reached_stage"), "", "ghosted")

    def test_enum_closed_as(self):
        self.enum(("applications", 0, "closed_as"), "applied")

    def test_enum_bucket(self):
        self.enum(("applications", 0, "bucket"), "", "parked")

    def test_enum_channel_group(self):
        self.enum(("applications", 0, "channel_group"), "agency")

    def test_enum_pipeline_state(self):
        self.enum(("roles_without_application", 0, "pipeline_state"), "", "offer")

    def test_enum_stage_bucket_value(self):
        self.enum(("stage_buckets", "applied"), "", "parked")

    def test_enum_roles_funnel_key(self):
        self.enum(("roles_funnel", 0, "key"), "seen", "Example key")

    INVISIBLE = tuple("Ex" + chr(code) + "ample" for code in (0x200B, 0x202E, 0x3164, 0xFE00, 0x2028, 0xD800, 0x7))
    BAD_LABEL = INVISIBLE + (" Example", "Example ", "-Example", "(Example)", "Ex" + chr(10) + "ample",
                             "Ex" + chr(0xFF21) + "mple", "Example" + chr(0x301) * 5, "Cafe" + chr(0x301), "x" * 81, 5, None)

    def test_name_label(self):
        for path in (("applications", 0, "employer_canonical"), ("applications", 0, "title_canonical"),
                     ("pinned_interviews", 0, "company"), ("unsent_applications", 0, "employer_canonical"),
                     ("unsent_applications", 0, "title_canonical")):
            for bad in self.BAD_LABEL + ("Example; Co", "Example <b>", "Example @ Co", "Example: Co", "Co $5"):
                self.plant("export", path, bad, "name label")

    PHRASE_PATHS = (("pinned_interviews_note",), ("unsent_applications_note",), ("roles_funnel_note",),
                    ("applications", 0, "next_action"), ("offer_target", "hard_date_rule"),
                    ("offer_target", "working_target_rule"), ("offer_target", "source"),
                    ("unsent_applications", 0, "next_action"), ("work_search", "action"), ("work_search", "due"),
                    ("work_search", "due_note"), ("work_search", "note"))

    def test_phrase(self):
        bad = self.BAD_LABEL + ("a/b", "a" + chr(92) + "b", "a@b", "see www.example.invalid", "see WwW.example",
                                "a" + chr(0xA0) + "b", "a" + chr(0x2018) + "b")
        for path in self.PHRASE_PATHS:
            for value in bad:
                self.plant("export", path, value, "phrase")
        for name in ("hard_date_meaning", "hard_date_source", "working_target_kind", "working_target_meaning", "owner"):
            for value in bad:
                self.plant("deadline", (name,), value, "phrase")

    PHRASE_SLOTS = (("export", ("applications", 0, "next_action")), ("deadline", ("owner",)))

    def phrase_refused(self, *values):
        for schema, path in self.PHRASE_SLOTS:
            for value in values:
                with self.subTest(schema=schema, value=value):
                    doc = changed(schema, path, value)
                    self.direct(schema, doc, "phrase", path)
                    self.write(schema, doc)
                    entry = self.entry(schema)
                    self.assertEqual((entry.state, entry.rule, entry.reason, entry.rows),
                                     ("refused", "phrase", line(schema, path, "phrase"), None))
                    self.assertNotIn(value, entry.reason)
                    self.write(schema, CONTROL[schema])

    def test_a_phrase_refuses_a_url_scheme(self):
        self.phrase_refused("https:example.invalid", "data:,x", "tel:123", "example.invalid:443", "1https:x",
                            "see https:x here")

    def test_a_phrase_refuses_a_url_query(self):
        self.phrase_refused("example.invalid?token=x", "name.invalid?1")

    def test_a_phrase_takes_a_bare_domain_a_time_and_plain_punctuation(self):
        for schema, path in self.PHRASE_SLOTS:
            for value in ("example.invalid", "name.md", "Call at 10:30", "Due: Friday", "Ratio 2:1", "Ready? Yes",
                          "Why?"):
                with self.subTest(schema=schema, value=value):
                    self.write(schema, changed(schema, path, value))
                    entry = self.entry(schema)
                    self.assertEqual((entry.state, entry.reason), ("ok", None))
                    self.write(schema, CONTROL[schema])

    def test_written_empty_fields(self):
        app = ("applications", 0)
        paths = [("source",), ("next_actor_note",), app + ("next_actor_source",),
                 ("offer_target", "unit"), ("offer_target", "hard_date_status"), ("offer_target", "working_target_status"),
                 ("roles_funnel", 0, "stage")]
        for bad in ("x", " ", None, 0):
            for path in paths:
                self.plant("export", path, bad, "written empty")
            for name in ("note", "working_target_source", "offers_source"):
                self.plant("deadline", (name,), bad, "written empty")

    def test_vocab_lists(self):
        for name in ("CLOSED_VOCAB", "STAGE_VOCAB"):
            self.plant("vocab", (name,), [], "empty list")
            for bad in ("", "Applied", "a b", 1):
                doc = changed("vocab", (name,), ["applied", bad])
                with self.assertRaises(Refusal) as ctx:
                    intake.check_feed("vocab", doc, "vocab")
                self.assertEqual(str(ctx.exception), f"vocab: entry 2: {name}[]: word")


class TestSteps(IntakeCase):
    APP = ("applications", 0)

    def test_id_is_opaque_and_unique(self):
        for bad in ("", "app-1", "A123", "A1234567", "draft:x", 1):
            self.plant("application-steps", self.APP + ("id",), bad, "id")
        doc = copy.deepcopy(CONTROL["application-steps"])
        doc["applications"].append(copy.deepcopy(doc["applications"][0]))
        with self.assertRaises(Refusal) as ctx:
            intake.check_feed("application-steps", doc, "application-steps")
        self.assertEqual(str(ctx.exception), "application-steps: entry 2: applications[].id: repeated id")
        schema = json.loads((support.SCHEMA_DIR / "application-steps.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["id_pattern"], "[A-Z][0-9]{4,6}")

    def test_the_rest_of_the_steps_row(self):
        step = self.APP + ("steps", 0)
        for path, bad, rule in (
                (step + ("name",), "cover note", "enum"), (step + ("state",), "blocked", "enum"),
                (self.APP + ("send", "state"), "queued", "enum"),
                (self.APP + ("steps", 1, "unapproved"), -1, "range"), (self.APP + ("steps", 1, "unapproved"), 1000, "range"),
                (self.APP + ("steps", 1, "unapproved"), True, "type"),
                (self.APP + ("versions", "resume", "count"), -1, "range"),
                (self.APP + ("versions", "resume", "count"), "1", "type"),
                (self.APP + ("versions", "resume", "latest"), "v0", "latest version"),
                (self.APP + ("versions", "resume", "latest"), "", "latest version")):
            self.plant("application-steps", path, bad, rule)
        self.plant("application-steps", step + ("unapproved",), 0, "unapproved")
        self.plant("application-steps", self.APP + ("steps", 1, "name"), "resume", "unapproved",
                   "applications[].steps[].unapproved")
        doc = copy.deepcopy(CONTROL["application-steps"])
        doc["applications"][0]["steps"].append({"name": "resume", "state": "left"})
        with self.assertRaises(Refusal) as ctx:
            intake.check_feed("application-steps", doc, "application-steps")
        self.assertEqual(str(ctx.exception), "application-steps: entry 1: applications[].steps[].name: repeated step")


class TestNoEcho(IntakeCase):
    """A planted word reaches no refusal, no stderr and no page, wherever it was."""

    def check(self, schema, doc):
        self.write(schema, doc)
        entry = self.entry(schema)
        self.assertEqual(entry.state, "refused")
        for word in (PLANT, PLANT.lower()):
            self.assertNotIn(word, entry.reason)
            self.assertNotIn(word, entry.rule)
            self.assertNotIn(word, build_page(self.env())[0])

    def test_as_an_unknown_key(self):
        for schema, doc in CONTROL.items():
            for path, _ in objects(doc):
                with self.subTest(schema=schema, path=key_path(path)):
                    self.check(schema, changed(schema, path + (PLANT,), PLANT))
                    self.write(schema, doc)

    def test_as_a_bad_value_in_every_slot(self):
        for schema, doc in CONTROL.items():
            for path, value in leaves(doc):
                if not path or value == {}:
                    continue
                with self.subTest(schema=schema, path=key_path(path)):
                    # "/" is outside every closed type, a label's included
                    self.check(schema, changed(schema, path, PLANT + "/@"))
                    self.write(schema, doc)

    def test_as_a_map_key(self):
        for key in (PLANT, PLANT.lower()):  # a bad word, and a word no list holds
            self.check("export", changed("export", ("stage_buckets",), {key: "live"}))
            self.check("export", changed("export", ("stage_buckets",), {"applied": "live", key: PLANT}))

    def test_on_every_command(self):
        for doc in (changed("export", ("applications", 0, "next_action"), PLANT + "/"),
                    changed("export", ("applications", 0, PLANT), 1),
                    changed("export", ("stage_buckets",), {PLANT: "live"})):
            self.write("export", doc)
            runs, _ = support.three_commands(self, self.export, self.tmp / "out")  # asserts PLANT in no output
            self.assertEqual([r.returncode for r in runs], [2, 0, 2])


class TestPage(IntakeCase):
    def test_markup_in_a_phrase_renders_escaped(self):
        markup = "Example <b>Example<b>"
        self.write("export", changed("export", ("applications", 0, "next_action"), markup))
        page = build_page(self.env())[0]
        self.assertIn("Example &lt;b&gt;Example&lt;b&gt;", page)
        self.assertNotIn("<b>", page)


class TestNameSet(unittest.TestCase):
    def test_the_loaders_file_set_and_the_intake_table_agree(self):
        self.assertEqual(loader._CLOSED_FILES, set(intake.FEEDS) | {"applications-index.csv"})
        self.assertEqual(loader._CLOSED_FILES, {"applications-index.csv", "application-steps.json", "deadline.json",
                                                "export.json", "vocab.json"})
        self.assertEqual(set(intake.FEEDS.values()), set(intake._ROWS))
        for file, schema in intake.FEEDS.items():
            self.assertEqual(file, f"{schema}.json")


if __name__ == "__main__":
    unittest.main()
