import tempfile
import unittest
from pathlib import Path

from lesson_source_check.loader import LoaderError, load_lesson, strip_html


class LoaderTests(unittest.TestCase):
    def test_strip_html_drops_script_style_and_nav(self):
        html = (
            "<html><head><title>Hidden Title</title><style>.x { color: red; }</style></head>"
            "<body><nav>Home About Contact</nav><h1>Boiling Point</h1>"
            "<p>Water boils at 100 &deg;C.</p><script>alert('x')</script></body></html>"
        )
        text = strip_html(html)
        self.assertIn("Boiling Point", text)
        self.assertIn("Water boils at 100 °C.", text)
        self.assertNotIn("alert", text)
        self.assertNotIn("Home About", text)
        self.assertNotIn("color: red", text)
        self.assertNotIn("Hidden Title", text)

    def test_load_markdown_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lesson_notes.md"
            path.write_text("# Heading\n\nWater boils at 100 degrees Celsius.\n", encoding="utf-8")
            loaded = load_lesson(str(path))
            self.assertEqual(loaded.name, "lesson_notes")
            self.assertIn("Water boils", loaded.text)
            self.assertIsNone(loaded.source_url)

    def test_load_html_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "page.html"
            path.write_text(
                "<html><body><nav>Menu</nav><p>The sample weighs 2.5 grams.</p>"
                "<script>bad()</script></body></html>",
                encoding="utf-8",
            )
            loaded = load_lesson(str(path))
            self.assertIn("The sample weighs 2.5 grams.", loaded.text)
            self.assertNotIn("Menu", loaded.text)
            self.assertNotIn("bad()", loaded.text)

    def test_missing_file_raises_loader_error(self):
        with self.assertRaises(LoaderError):
            load_lesson("definitely_not_here_12345.md")


if __name__ == "__main__":
    unittest.main()
