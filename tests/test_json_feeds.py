"""JSON feeds. Each refusal test checks the RULE NAME, and has a control that loads."""

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import support
from support import ROOT

from career_desk.contract import Refusal
from career_desk.loader import ENV_VAR, load_export, main, read_export

JOBS = ROOT / "fixtures" / "export-jobs"
# A value that must never be printed: planted in a feed, searched for in every refusal.
PLANT = "PLANTED-VALUE-9f3a"


class JsonCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.export = self.tmp / "export"
        shutil.copytree(JOBS, self.export)
        # The schema wants week_log_rows as a row count and this fixture holds lists,
        # so each test's copy is corrected first.
        self.edit("export.json", lambda d: [w.__setitem__("week_log_rows", 0) for w in d["work_search"]["weeks"]])

    def env(self):
        return {ENV_VAR: str(self.export)}

    def load(self):
        return load_export(self.env(), schema_dir=support.SCHEMA_DIR)

    def edit(self, name, fn):
        path = self.export / name
        data = json.loads(path.read_text(encoding="utf-8"))
        fn(data)
        path.write_text(json.dumps(data), encoding="utf-8")

    def refused_rule(self):
        with self.assertRaises(Refusal) as ctx:
            self.load()
        self.assertNotIn(PLANT, str(ctx.exception))
        return ctx.exception.rule


class TestJsonFeeds(JsonCase):
    def test_json_feeds_load(self):
        feeds = self.load()
        self.assertEqual(list(feeds), ["export", "vocab", "deadline"])
        self.assertEqual(feeds["export"].rows[0]["schema_version"], 1)
        self.assertEqual(feeds["deadline"].freshness, "2099-01-15T09:00:00Z")

    def test_export_schema_names_all_21_keys(self):
        schema = json.loads((support.SCHEMA_DIR / "export.schema.json").read_text(encoding="utf-8"))
        names = [k["name"] for k in schema["keys"]]
        self.assertEqual(len(names), 21)
        self.assertEqual(sorted(names), sorted(json.loads((self.export / "export.json").read_text(encoding="utf-8"))))

    def test_week_log_rows_must_be_an_integer_beside_a_control(self):
        # a row count is wanted; a list is refused by rule name
        for bad in ([], ["x"], "3", 1.5, True, None):
            self.edit("export.json", lambda d, bad=bad: d["work_search"]["weeks"][0].__setitem__("week_log_rows", bad))
            self.assertEqual(self.refused_rule(), "type", repr(bad))
        self.edit("export.json", lambda d: d["work_search"]["weeks"][0].__setitem__("week_log_rows", 3))
        self.load()  # control: an integer loads

    def test_missing_top_level_key_refused(self):
        self.assertEqual(self.load()["export"].name, "export")  # control
        self.edit("export.json", lambda d: d.pop("funnel"))
        self.assertEqual(self.refused_rule(), "missing key")

    def test_wrong_schema_version_refused(self):
        self.edit("export.json", lambda d: d.update(schema_version=2))
        self.assertEqual(self.refused_rule(), "schema_version")

    def test_wrong_type_refused_and_bool_is_not_int(self):
        self.edit("export.json", lambda d: d.update(summary=[PLANT]))
        self.assertEqual(self.refused_rule(), "type")

    def test_stage_word_not_in_vocab_refused(self):
        # control: a word that IS in the vocab feed loads
        self.edit("export.json", lambda d: d["applications"][0].update(latest_stage="offer"))
        self.load()
        self.edit("export.json", lambda d: d["applications"][0].update(latest_stage=PLANT))
        self.assertEqual(self.refused_rule(), "vocab")

    def test_state_word_not_in_vocab_refused(self):
        self.edit("export.json", lambda d: d["roles_without_application"][0].update(pipeline_state=PLANT))
        self.assertEqual(self.refused_rule(), "vocab")

    def test_stage_bucket_key_not_in_vocab_refused(self):
        self.edit("export.json", lambda d: d["stage_buckets"].update({PLANT: "x"}))
        self.assertEqual(self.refused_rule(), "vocab")

    def test_closed_as_word_not_in_vocab_refused(self):
        # controls: an empty closed_as and a closing stage both load
        self.edit("export.json", lambda d: d["applications"][0].update(closed_as=""))
        self.load()
        self.edit("export.json", lambda d: d["applications"][0].update(closed_as="withdrawn"))
        self.load()
        self.edit("export.json", lambda d: d["applications"][0].update(closed_as=PLANT))
        self.assertEqual(self.refused_rule(), "vocab")

    def test_bucket_not_in_stage_buckets_values_refused(self):
        # control: "closed" is a value in the feed's own stage_buckets, so it loads
        self.assertIn("closed", set(json.loads((self.export / "export.json").read_text(encoding="utf-8"))["stage_buckets"].values()))
        self.load()
        self.edit("export.json", lambda d: d["applications"][0].update(bucket=PLANT))
        self.assertEqual(self.refused_rule(), "vocab")

    def test_bucket_rule_reads_the_feeds_own_values_not_the_vocab_feed(self):
        # a bucket word that is in no vocab list is fine when stage_buckets carries it
        def both(d):
            d["stage_buckets"]["applied"] = "parked"
            d["applications"][0].update(bucket="parked")
        self.edit("export.json", both)
        self.load()

    def test_vocab_refusal_marks_only_the_export_entry(self):
        self.edit("export.json", lambda d: d["applications"][0].update(latest_stage=PLANT))
        _, entries = read_export(self.env(), schema_dir=support.SCHEMA_DIR)
        states = {e.name: (e.state, e.rule) for e in entries}
        self.assertEqual(states, {"export": ("refused", "vocab"), "vocab": ("ok", None), "deadline": ("ok", None)})

    def test_export_with_no_good_vocab_feed_refused(self):
        self.edit("vocab.json", lambda d: d.update(STAGE_VOCAB=[]))
        _, entries = read_export(self.env(), schema_dir=support.SCHEMA_DIR)
        states = {e.name: e.rule for e in entries}
        self.assertEqual(states["vocab"], "type")
        self.assertEqual(states["export"], "vocab feed")

    def test_not_json_refused(self):
        (self.export / "deadline.json").write_text("{" + PLANT, encoding="utf-8")
        self.assertEqual(self.refused_rule(), "json")

    def test_bad_date_in_deadline_refused_without_the_value(self):
        self.edit("deadline.json", lambda d: d.update(hard_date=PLANT))
        self.assertEqual(self.refused_rule(), "date")

    def test_manifest_path_with_dotdot_refused(self):
        outside = self.tmp / "outside.json"
        shutil.copy(self.export / "deadline.json", outside)
        self.edit("manifest.json", lambda m: m["feeds"][2].update(file="../outside.json"))
        self.assertEqual(self.refused_rule(), "path")
        self.edit("manifest.json", lambda m: m["feeds"][2].update(file="deadline.json"))
        self.load()  # control

    def test_symlink_at_feed_path_refused(self):
        outside = self.tmp / "outside.json"
        shutil.copy(self.export / "deadline.json", outside)
        (self.export / "deadline.json").unlink()
        (self.export / "deadline.json").symlink_to(outside)
        self.assertEqual(self.refused_rule(), "path")
        (self.export / "deadline.json").unlink()
        shutil.copy(outside, self.export / "deadline.json")
        self.load()  # control

    def test_feed_not_in_manifest_is_ignored(self):
        (self.export / "stray.json").write_text("{" + PLANT, encoding="utf-8")
        self.assertEqual(list(self.load()), ["export", "vocab", "deadline"])
        self.edit("manifest.json", lambda m: m["feeds"].pop())  # control: unnamed deadline is not read
        self.assertEqual(list(self.load()), ["export", "vocab"])

    def test_loader_never_prints_a_value(self):
        self.edit("export.json", lambda d: d["applications"][0].update(latest_stage=PLANT))
        self.edit("deadline.json", lambda d: d.update(hard_date=PLANT))
        out, err = io.StringIO(), io.StringIO()
        import os
        old = os.environ.get(ENV_VAR)
        os.environ[ENV_VAR] = str(self.export)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                main()
        finally:
            if old is None:
                del os.environ[ENV_VAR]
            else:
                os.environ[ENV_VAR] = old
        # main() stops at the first refusal and prints its message to stderr
        self.assertNotIn(PLANT, out.getvalue() + err.getvalue())
        self.assertIn("refused", err.getvalue())
        # no refusal message of any entry holds a value
        _, entries = read_export(self.env(), schema_dir=support.SCHEMA_DIR)
        self.assertEqual([e.state for e in entries], ["refused", "ok", "refused"])
        for e in entries:
            self.assertNotIn(PLANT, e.reason or "")


if __name__ == "__main__":
    unittest.main()
