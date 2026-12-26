import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lesson_source_check.compare import (
    align_heuristic,
    build_entries,
    compare_lessons,
    describe_change,
    numbers_in,
    similarity,
)
from lesson_source_check.llm import LLMError

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT / "examples" / "compare_original.md"
EDITED = ROOT / "examples" / "compare_edited.md"
MOCK = ROOT / "examples" / "mock_exa.json"


class FakeAligner:
    """Stand-in LLM: returns fixed claims per text and a fixed alignment."""

    def __init__(self, claims_by_text, pairs=None, fail=False):
        self.claims_by_text = claims_by_text
        self.pairs = pairs
        self.fail = fail
        self.align_calls = 0

    def extract_claims(self, text, max_claims=25):
        for key, claims in self.claims_by_text.items():
            if key in text:
                return list(claims)
        return []

    def align_claims(self, original, edited):
        self.align_calls += 1
        if self.fail:
            raise LLMError("alignment failed")
        return [dict(p) for p in self.pairs]


class AlignmentTests(unittest.TestCase):
    def test_similarity_prefers_same_fact(self):
        a = "The Moon orbits Earth about once every 27 days."
        b = "The Moon orbits Earth about once every 29 days."
        c = "The Moon has no light of its own; it reflects sunlight."
        self.assertGreater(similarity(a, b), similarity(a, c))
        self.assertEqual(similarity(a, a), 1.0)

    def test_heuristic_alignment_pairs_removed_and_added(self):
        original = [
            "Water boils at 100 degrees Celsius at sea level.",
            "Sound travels at about 343 meters per second in dry air.",
            "Diamonds are made of carbon.",
        ]
        edited = [
            "Sound travels at about 343 meters per second in dry air.",
            "Water boils at 100 degrees Celsius at sea level.",
            "Light travels faster than sound.",
        ]
        pairs = align_heuristic(original, edited)
        matched = {(p["original"], p["edited"]) for p in pairs if p["original"] is not None and p["edited"] is not None}
        self.assertEqual(matched, {(0, 1), (1, 0)})
        self.assertIn({"original": 2, "edited": None, "similarity": None}, pairs)
        self.assertIn({"original": None, "edited": 2, "similarity": None}, pairs)

    def test_entries_statuses_and_order(self):
        original = ["A claim about bees and flowers.", "Honey bees visit flowers.", "Old claim about rivers."]
        edited = ["Honey bees visit flowers.", "A claim about bees and many flowers.", "New claim about deserts."]
        pairs = [
            {"original": 1, "edited": 0},
            {"original": 0, "edited": 1},
            {"original": 2, "edited": None},
            {"original": None, "edited": 2},
        ]
        entries = build_entries(original, edited, pairs)
        self.assertEqual([e["status"] for e in entries], ["changed", "kept", "removed", "added"])
        self.assertEqual(entries[3]["edited"], "New claim about deserts.")
        self.assertIsNone(entries[2]["edited"])

    def test_punctuation_and_case_only_counts_as_kept(self):
        entries = build_entries(["Water boils at 100 C."], ["water boils at 100 C!"], [{"original": 0, "edited": 0}])
        self.assertEqual(entries[0]["status"], "kept")


class ChangeTypeTests(unittest.TestCase):
    def test_number_change(self):
        types, note = describe_change("It orbits every 27 days.", "It orbits every 29 days.")
        self.assertIn("number", types)
        self.assertIn("27 -> 29", note)

    def test_spelled_out_number_equals_digits(self):
        self.assertEqual(numbers_in("eight spiders"), numbers_in("8 spiders"))
        types, _ = describe_change("People swallow eight spiders.", "People swallow 8 spiders.")
        self.assertNotIn("number", types)

    def test_hedge_added_and_removed(self):
        types, note = describe_change("The treatment lowers blood pressure.", "The treatment may lower blood pressure.")
        self.assertIn("hedge", types)
        self.assertIn("hedge/qualifier added", note)
        types, note = describe_change("The treatment may lower blood pressure.", "The treatment lowers blood pressure.")
        self.assertIn("hedge", types)
        self.assertIn("hedge/qualifier removed", note)

    def test_scope_change(self):
        types, note = describe_change("All birds can fly.", "Most birds can fly.")
        self.assertIn("scope", types)
        self.assertIn("scope changed", note)

    def test_causal_softening(self):
        types, note = describe_change("Smoking causes lung cancer.", "Smoking is linked to lung cancer.")
        self.assertIn("causal", types)
        self.assertIn("softened", note)

    def test_negation(self):
        types, note = describe_change("Sound travels through a vacuum.", "Sound does not travel through a vacuum.")
        self.assertIn("negation", types)
        self.assertIn("negation added", note)

    def test_plain_rewording(self):
        types, note = describe_change("Plants make food using sunlight.", "Plants produce food with sunlight.")
        self.assertTrue(types)
        self.assertTrue(note)


class ComparePipelineTests(unittest.TestCase):
    def test_offline_compare_without_llm(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = compare_lessons(
                str(ORIGINAL), str(EDITED), out_dir=tmp, use_llm=False,
                check_sources=True, mock=str(MOCK),
            )
            self.assertEqual(result["report_type"], "compare")
            self.assertEqual(result["mode"]["alignment"], "text similarity")
            self.assertEqual(result["mode"]["exa"], "mock")
            self.assertEqual(result["summary"], {"kept": 1, "changed": 4, "removed": 1, "added": 1})
            by_status = {}
            for entry in result["entries"]:
                by_status.setdefault(entry["status"], []).append(entry)
            changes = {tuple(e["change_types"]) for e in by_status["changed"]}
            self.assertIn(("number",), changes)
            self.assertIn(("hedge",), changes)
            self.assertIn(("scope",), changes)
            self.assertIn(("causal",), changes)
            # Only changed and added claims are source-checked.
            for entry in result["entries"]:
                if entry["status"] in ("changed", "added"):
                    self.assertIn("source_check", entry)
                    self.assertIn(entry["source_check"]["grade"],
                                  ("well supported", "contested", "partly supported", "not found"))
                else:
                    self.assertNotIn("source_check", entry)
            self.assertEqual(result["source_checked_claims"], 5)
            self.assertEqual(result["searches_run"], 20)

            base = "compare_original-vs-compare_edited.compare"
            md = (Path(tmp) / f"{base}.report.md").read_text(encoding="utf-8")
            data = json.loads((Path(tmp) / f"{base}.report.json").read_text(encoding="utf-8"))
            self.assertIn("before-and-after comparison", md)
            self.assertIn("## Changes in detail", md)
            self.assertIn("number changed (27 -> 29)", md)
            self.assertIn("does not say which version is right", md)
            self.assertIn("Mock fixture", md)
            self.assertEqual(data["summary"]["removed"], 1)
            self.assertIn("outputs", data)
            for word in ("false", "incorrect", "wrong", "debunked"):
                for entry in data["entries"]:
                    self.assertNotEqual(entry["status"], word)

    def test_without_check_sources_no_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = compare_lessons(str(ORIGINAL), str(EDITED), out_dir=tmp, use_llm=False)
            self.assertEqual(result["mode"]["exa"], "not used")
            self.assertEqual(result["searches_run"], 0)
            self.assertTrue(all("source_check" not in e for e in result["entries"]))
            md = Path(result["outputs"]["markdown"]).read_text(encoding="utf-8")
            self.assertNotIn("Source grade (edited wording)", md)

    def test_llm_alignment_used_and_fallback_on_failure(self):
        original = ["Bees pollinate flowers.", "Bees make honey."]
        edited = ["Flowers are pollinated by bees.", "Bees make honey."]
        claims = {"ORIGINAL": original, "EDITED": edited}
        pairs = [
            {"original": 0, "edited": 0, "change_types": ["wording"], "note": "reworded in passive voice"},
            {"original": 1, "edited": 1, "change_types": [], "note": ""},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            o = Path(tmp) / "o.md"
            e = Path(tmp) / "e.md"
            o.write_text("ORIGINAL lesson", encoding="utf-8")
            e.write_text("EDITED lesson", encoding="utf-8")
            fake = FakeAligner(claims, pairs)
            result = compare_lessons(str(o), str(e), out_dir=tmp, llm_client=fake)
            self.assertEqual(fake.align_calls, 1)
            self.assertEqual(result["mode"]["alignment"], "llm")
            self.assertEqual(result["summary"], {"kept": 1, "changed": 1, "removed": 0, "added": 0})

            failing = FakeAligner(claims, pairs, fail=True)
            result = compare_lessons(str(o), str(e), out_dir=tmp, llm_client=failing)
            self.assertEqual(result["mode"]["alignment"], "text similarity")
            self.assertEqual(sum(result["summary"].values()), 2)

    def test_cli_compare_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, "-m", "lesson_source_check", "compare", str(ORIGINAL), str(EDITED),
                 "--no-llm", "--out-dir", tmp],
                cwd=str(ROOT), capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("removed 1, added 1", proc.stdout)
            self.assertTrue(list(Path(tmp).glob("*.compare.report.json")))

    def test_example_files_labeled_made_up(self):
        for path in (ORIGINAL, EDITED):
            self.assertIn("Made-up test data", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
