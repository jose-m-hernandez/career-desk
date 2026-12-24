import re
import unittest

# Importing support puts src on sys.path, so career_desk imports without PYTHONPATH.
import support
from career_desk.page import _CSS

# The light :root line as it was before the dark look, with its color-scheme word as it was.
LIGHT_ROOT = (":root { color-scheme: light; --background: oklch(0.992 0 0); --foreground: #222222; --subtle: #6d6d6d; "
              "--rule: oklch(0.922 0 0); --muted: oklch(0.97 0 0); --stale: oklch(0.46 0.17 300); --late: #b42318; "
              "--ok: #1a7f37; --card: oklch(1 0 0); --diagram-edge: oklch(0.556 0 0); }")
TOKENS = ("background foreground subtle rule muted stale late ok card diagram-edge").split()
DARK = {
    "background": "oklch(0.145 0 0)", "foreground": "oklch(0.985 0 0)", "subtle": "#909090",
    "rule": "oklch(1 0 0 / 15%)", "muted": "oklch(0.269 0 0)", "stale": "oklch(0.72 0.17 300)",
    "late": "#e86747", "ok": "#3fb950", "card": "oklch(0.205 0 0)", "diagram-edge": "oklch(0.556 0 0)",
}


class TestDark(unittest.TestCase):
    def dark_block(self):
        start = _CSS.index("@media (prefers-color-scheme: dark)")
        return _CSS[start:_CSS.index("\n}\n", start)]

    def test_light_root_declarations_are_unchanged(self):
        line = next(x for x in _CSS.splitlines() if x.startswith(":root"))
        self.assertEqual(line.replace("color-scheme: light dark;", "color-scheme: light;"), LIGHT_ROOT)

    def test_page_follows_reader_setting(self):
        self.assertIn("color-scheme: light dark;", _CSS)
        self.assertEqual(_CSS.count("prefers-color-scheme"), 1)

    def test_dark_block_names_all_ten_tokens_with_the_table_values(self):
        block = self.dark_block()
        found = dict(re.findall(r"--([a-z-]+): ([^;]+);", block.splitlines()[1]))
        self.assertEqual(sorted(found), sorted(TOKENS))
        self.assertEqual(found, DARK)

    def test_dark_scroll_shadow_uses_no_light_literal(self):
        block = self.dark_block()
        self.assertNotIn("oklch(0.8", block)


if __name__ == "__main__":
    unittest.main()
