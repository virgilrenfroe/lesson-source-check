import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "checks"))
import textbook_check as t
L = os.path.join(os.path.dirname(__file__), "..", "checks", "lessons")

class Extractor(unittest.TestCase):
    def test_strips_menu_and_links(self):
        txt = "Skip to Content [Go to accessibility page](https://x.org/a) Keyboard shortcuts menu\n\n[Logo](https://x.org/)\n\n# Title\n\nThe displacement of an object is the change in its position over time.\n"
        c = t.extract_claims(txt)
        self.assertEqual(c, ["The displacement of an object is the change in its position over time."])
    def test_real_lessons_clean_and_capped(self):
        for f in sorted(os.listdir(L)):
            c = t.extract_claims(open(os.path.join(L, f)).read())
            self.assertLessEqual(len(c), 15)
            for s in c:
                self.assertNotIn("](", s); self.assertNotIn("http", s)
                self.assertNotIn("Skip to", s)
if __name__ == "__main__":
    unittest.main()
