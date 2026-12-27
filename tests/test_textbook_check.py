import os, sys, json, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "checks"))
import textbook_check as tc


def q(*items):
    return {"lessons": [{"id": i, "url": u, "status": s, "claims_done": d} for i, u, s, d in items]}


class T(unittest.TestCase):
    def test_batch_offsets_and_limits(self):
        qu = q(("a", "https://openstax.org/a", "partial", 4), ("b", "https://x.org/b", "done", 0),
               ("c", "https://x.org/c", "pending", 0), ("d", "https://x.org/d", "pending", 0),
               ("e", "https://x.org/e", "pending", 0))
        b = tc.pick_batch(qu, per_lesson=15)
        self.assertEqual(len(tc.pick_batch(qu, per_lesson=10)), 3)
        self.assertEqual([x["id"] for x in b], ["a", "c"])  # 15+15 claims reach the 30-claim cap
        self.assertEqual(b[0]["offset"], 4)
        self.assertLessEqual(sum(x["max_claims"] for x in b), 30)

    def test_search_limit(self):
        with tempfile.TemporaryDirectory() as d:
            l = tc.Ledger(os.path.join(d, "l.json"), limit=2)
            l.record(); l.record()
            with self.assertRaises(RuntimeError):
                l.record()

    def test_independence(self):
        self.assertFalse(tc.is_independent("https://openstax.org/books/x", "openstax.org"))
        self.assertFalse(tc.is_independent("https://phys.libretexts.org/x", "openstax.org"))
        self.assertTrue(tc.is_independent("https://www.nasa.gov/x", "openstax.org"))
        self.assertTrue(tc.is_independent("https://openstax.org/x", "oercommons.org"))
        r = [{"url": "https://openstax.org/a"}, {"url": "https://nasa.gov/b"}]
        self.assertEqual(len(tc.filter_independent(r, "openstax.org")), 1)

    def test_verdict_validation(self):
        pas = {"https://nasa.gov/b": "an equal and opposite reaction"}
        ok = {"verdict": "supported", "source": "https://nasa.gov/b", "quote": "equal and opposite"}
        self.assertEqual(tc.validate_card(ok, pas, "libretexts.org"), [])
        self.assertTrue(tc.validate_card(dict(ok, quote="made up"), pas, "libretexts.org"))
        self.assertTrue(tc.validate_card(dict(ok, verdict="false"), pas, "libretexts.org"))
        self.assertTrue(tc.validate_card(dict(ok, source="https://openstax.org/b"), pas, "libretexts.org"))
        self.assertEqual(tc.validate_card({"verdict": "not found"}, pas, "openstax.org"), [])

    def test_banned_queue_entry(self):
        with self.assertRaises(ValueError):
            tc.check_queue(q(("z", "https://www.seethesystems.com/x", "pending", 0)))

    def test_planted_claims_file(self):
        p = json.load(open(os.path.join(os.path.dirname(__file__), "..", "checks", "planted_claims.json")))
        self.assertEqual(len(p), 3)


if __name__ == "__main__":
    unittest.main()
