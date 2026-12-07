import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from notes.render import render  # noqa: E402


class RenderTests(unittest.TestCase):
    def test_paragraphs_are_escaped(self):
        self.assertEqual(render("a <b>\n\nc"), "<p>a &lt;b&gt;</p>\n<p>c</p>")


if __name__ == "__main__":
    unittest.main()
