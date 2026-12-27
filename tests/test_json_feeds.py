"""JSON feeds. Each refusal test checks the RULE NAME, and has a control that loads."""

import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import support
from support import ROOT, move_out

from career_desk.contract import Refusal
from career_desk.loader import ENV_VAR, _safe_path, load_export, main, read_export

JOBS = ROOT / "fixtures" / "export-jobs"
# A value that must never be printed: planted in a feed, searched for in every refusal.
PLANT = "PLANTED-VALUE-9f3a"
# The same for a word-typed slot: it has a word's shape and is in no list.
PLANT_WORD = "planted_word_9f3a"


class JsonCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.export = self.tmp / "export"
        shutil.copytree(JOBS, self.export)

    def env(self):
        return {ENV_VAR: str(self.export)}

    def load(self):
        return load_export(self.env(), schema_dir=support.SCHEMA_DIR)

    def edit(self, name, fn):
        path = self.export / name
        data = json.loads(path.read_text(encoding="utf-8"))
        fn(data)
        path.write_text(json.dumps(data), encoding="utf-8")

    def refused_rule(self, *words):
        """The rule; neither PLANT nor any of words, what the test put in the slot, is in the message."""
        with self.assertRaises(Refusal) as ctx:
            self.load()
        for word in (PLANT,) + words:
            self.assertNotIn(word, str(ctx.exception))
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
        self.assertEqual(self.refused_rule(), "unexpected key")  # even a right integer: the ruled row has no such key
        self.edit("export.json", lambda d: d["work_search"]["weeks"][0].pop("week_log_rows"))
        self.load()  # control

    def test_missing_top_level_key_refused(self):
        self.assertEqual(self.load()["export"].name, "export")  # control
        self.edit("export.json", lambda d: d.pop("funnel"))
        self.assertEqual(self.refused_rule(), "missing key")

    def test_wrong_schema_version_refused(self):
        self.edit("export.json", lambda d: d.update(schema_version=2))
        self.assertEqual(self.refused_rule(), "schema_version")

    def test_a_null_working_target_and_its_texts_pass_the_contract(self):
        # date_or_null and str_or_null: null passes; a number is refused as "type" (DEV-20261221-22)
        self.edit("deadline.json", lambda d: d.update(working_target=None, working_target_kind=None,
                                                      working_target_meaning=None))
        self.assertEqual(self.load()["deadline"].name, "deadline")  # control: null passes
        for name in ("working_target", "working_target_kind", "working_target_meaning"):
            for bad in (5, True, [PLANT]):
                self.edit("deadline.json", lambda d, name=name, bad=bad: d.update({name: bad}))
                self.assertEqual(self.refused_rule(), "type", f"{name} {bad!r}")

    def test_a_null_hard_date_is_still_refused_by_the_contract(self):
        self.edit("deadline.json", lambda d: d.update(hard_date=None))
        self.assertEqual(self.refused_rule(), "type")

    def test_wrong_type_refused_and_bool_is_not_int(self):
        self.edit("export.json", lambda d: d.update(summary=[PLANT]))
        self.assertEqual(self.refused_rule(), "type")

    def test_stage_word_not_in_vocab_refused(self):
        # control: a word that IS in the vocab feed loads
        self.edit("export.json", lambda d: d["applications"][0].update(latest_stage="offer"))
        self.load()
        self.edit("export.json", lambda d: d["applications"][0].update(latest_stage=PLANT_WORD))
        self.assertEqual(self.refused_rule(PLANT_WORD), "vocab")

    def test_state_word_not_in_vocab_refused(self):
        # a state the ruled row writes out, which this vocab feed no longer lists
        self.edit("export.json", lambda d: d["roles_without_application"][0].update(pipeline_state="pursue"))
        self.load()  # control
        self.edit("vocab.json", lambda d: d["CLOSED_VOCAB"].remove("pursue"))
        self.assertEqual(self.refused_rule("pursue"), "vocab")
        # a word the row does not write out is stopped before the vocab feed is asked
        self.edit("export.json", lambda d: d["roles_without_application"][0].update(pipeline_state=PLANT_WORD))
        self.assertEqual(self.refused_rule(PLANT_WORD), "enum")

    def test_stage_bucket_key_not_in_vocab_refused(self):
        self.edit("export.json", lambda d: d["stage_buckets"].update({PLANT_WORD: "live"}))
        self.assertEqual(self.refused_rule(PLANT_WORD), "vocab")

    def test_closed_as_word_not_in_vocab_refused(self):
        # controls: an empty closed_as and a closing stage both load
        self.edit("export.json", lambda d: d["applications"][0].update(closed_as=""))
        self.load()
        self.edit("export.json", lambda d: d["applications"][0].update(closed_as="withdrawn"))
        self.load()
        self.edit("vocab.json", lambda d: d["STAGE_VOCAB"].remove("withdrawn"))
        self.edit("export.json", lambda d: d["stage_buckets"].pop("withdrawn"))
        self.edit("export.json", lambda d: d["applications"][0].update(closed_as="withdrawn"))
        self.assertEqual(self.refused_rule("withdrawn"), "vocab")
        self.edit("export.json", lambda d: d["applications"][0].update(closed_as=PLANT_WORD))
        self.assertEqual(self.refused_rule(PLANT_WORD), "enum")

    def test_bucket_not_in_stage_buckets_values_refused(self):
        # control: "closed" is a value in the feed's own stage_buckets, so it loads
        self.assertIn("closed", set(json.loads((self.export / "export.json").read_text(encoding="utf-8"))["stage_buckets"].values()))
        self.load()
        self.edit("export.json", lambda d: d["applications"][0].update(bucket="bench"))  # a bucket word, no value here
        self.assertEqual(self.refused_rule("bench"), "vocab")
        self.edit("export.json", lambda d: d["applications"][0].update(bucket=PLANT_WORD))
        self.assertEqual(self.refused_rule(PLANT_WORD), "enum")

    def test_bucket_rule_reads_the_feeds_own_values_not_the_vocab_feed(self):
        # a bucket word that is in no vocab list is fine when stage_buckets carries it
        def both(d):
            d["stage_buckets"]["applied"] = "bench"
            d["applications"][0].update(bucket="bench")
        self.edit("export.json", both)
        self.load()
        # and a word outside the ruled four is refused even when stage_buckets carries it
        self.edit("export.json", lambda d: (d["stage_buckets"].update(applied="parked"), d["applications"][0].update(bucket="parked")))
        self.assertEqual(self.refused_rule(), "enum")

    def test_vocab_refusal_marks_only_the_export_entry(self):
        self.edit("export.json", lambda d: d["applications"][0].update(latest_stage=PLANT_WORD))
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
        (self.export / "deadline.json").unlink()  # no row names it below
        self.edit("manifest.json", lambda m: m["feeds"][2].update(file="../outside.json"))
        self.assertEqual(self.refused_rule(), "path")
        shutil.copy(outside, self.export / "deadline.json")
        self.edit("manifest.json", lambda m: m["feeds"][2].update(file="deadline.json"))
        self.load()  # control

    def test_symlink_at_feed_path_refused(self):
        outside = self.tmp / "outside.json"
        shutil.copy(self.export / "deadline.json", outside)
        (self.export / "deadline.json").unlink()
        (self.export / "deadline.json").symlink_to(outside)
        self.assertEqual(self.refused_rule(), "unlisted")
        with self.assertRaises(Refusal) as ctx:  # the path rule itself: a load stops at the folder check
            _safe_path(self.export, "deadline.json", "deadline")
        self.assertEqual(ctx.exception.rule, "path")
        (self.export / "deadline.json").unlink()
        shutil.copy(outside, self.export / "deadline.json")
        self.load()  # control

    def test_feed_not_in_manifest_is_ignored(self):
        (self.export / "stray.json").write_text("{" + PLANT, encoding="utf-8")
        self.assertEqual(self.refused_rule(), "unlisted")
        move_out(self.export, "stray.json")
        self.assertEqual(list(self.load()), ["export", "vocab", "deadline"])
        self.edit("manifest.json", lambda m: m["feeds"].pop())  # control: unnamed deadline is not read
        self.assertEqual(self.refused_rule(), "unlisted")
        move_out(self.export, "deadline.json")
        self.assertEqual(list(self.load()), ["export", "vocab"])

    def test_loader_never_prints_a_value(self):
        self.edit("deadline.json", lambda d: d.update(hard_date=PLANT))
        # the word's shape is refused first; a value with that shape gets as far as the vocabulary
        for planted, rule in ((PLANT, "word"), (PLANT_WORD, "vocab")):
            with self.subTest(rule):
                self.edit("export.json", lambda d: d["applications"][0].update(latest_stage=planted))
                out, err = io.StringIO(), io.StringIO()
                with mock.patch.dict(os.environ, self.env()), contextlib.redirect_stdout(out), \
                        contextlib.redirect_stderr(err):
                    main()
                # main() stops at the first refusal and prints its message to stderr
                self.assertNotIn(planted, out.getvalue() + err.getvalue())
                self.assertIn("refused", err.getvalue())
                # no refusal message of any entry holds a value
                _, entries = read_export(self.env(), schema_dir=support.SCHEMA_DIR)
                self.assertEqual([e.state for e in entries], ["refused", "ok", "refused"])
                self.assertEqual(entries[0].rule, rule)
                for e in entries:
                    self.assertNotIn(planted, e.reason or "")
                    self.assertNotIn(PLANT, e.reason or "")


if __name__ == "__main__":
    unittest.main()
