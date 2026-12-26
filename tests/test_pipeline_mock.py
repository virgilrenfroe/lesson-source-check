import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lesson_source_check import __version__, check_lesson
from lesson_source_check.exa import ExaConfigError

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "sample_lesson.md"
MOCK = ROOT / "examples" / "mock_exa.json"


class PipelineMockTests(unittest.TestCase):
    def test_version(self):
        self.assertEqual(__version__, "0.1.0")

    def test_sample_lesson_offline_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = check_lesson(
                str(SAMPLE),
                out_dir=tmp,
                name="sample",
                mock=str(MOCK),
                use_llm=False,
                quiet=True,
            )
            self.assertEqual(result["mode"]["exa"], "mock")
            self.assertEqual(result["mode"]["extraction"], "heuristic")
            self.assertEqual(result["mode"]["grading"], "heuristic")
            claims = result["claims"]
            self.assertEqual(len(claims), 4)
            grades = [c["grade"] for c in claims]
            self.assertEqual(
                grades,
                ["contested", "contested", "well supported", "not found"],
            )
            self.assertEqual(result["summary"], {
                "well supported": 1,
                "contested": 2,
                "partly supported": 0,
                "not found": 1,
            })

            first = claims[0]
            stances = {s["stance"] for s in first["sources"]}
            self.assertIn("supports", stances)
            self.assertIn("contradicts", stances)
            self.assertGreaterEqual(first["counts"]["supports"], 1)
            self.assertGreaterEqual(first["counts"]["contradicts"], 1)

            second = claims[1]
            self.assertEqual(second["grade"], "contested")
            self.assertIn("contradicts", {s["stance"] for s in second["sources"]})
            self.assertIn("supports", {s["stance"] for s in second["sources"]})

            water = claims[2]
            self.assertEqual(water["grade"], "well supported")
            self.assertGreaterEqual(water["counts"]["supports"], 3)
            self.assertEqual(water["counts"]["contradicts"], 0)

            spiders = claims[3]
            self.assertEqual(spiders["grade"], "not found")
            self.assertEqual(spiders["counts"]["supports"], 0)

            for claim in claims:
                domains = [s["domain"] for s in claim["sources"]]
                self.assertEqual(len(domains), len(set(domains)), "domains must be deduped")
                for src in claim["sources"]:
                    self.assertTrue(src["url"])
                    self.assertTrue(src["found_by"])
                    self.assertIn(src["stance"], ("supports", "contradicts", "qualifies", "unrelated"))
                self.assertTrue(claim["note"])
                self.assertNotIn(claim["grade"], ("false", "incorrect", "wrong", "debunked"))

            # Duplicate healthline.com and duplicate nature.com results were dropped.
            self.assertEqual(first["sources"].count(1) if False else sum(
                1 for s in first["sources"] if s["domain"] == "healthline.com"
            ), 1)
            self.assertEqual(sum(
                1 for s in second["sources"] if s["domain"] == "nature.com"
            ), 1)

            md_path = Path(tmp) / "sample.report.md"
            json_path = Path(tmp) / "sample.report.json"
            self.assertTrue(md_path.is_file())
            self.assertTrue(json_path.is_file())
            markdown = md_path.read_text(encoding="utf-8")
            self.assertIn("Mock fixture", markdown)
            self.assertIn("not found", markdown)
            self.assertIn("does not mean the claim is false", markdown)
            self.assertIn("water", markdown.lower())
            data = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(len(data["claims"]), 4)
            self.assertEqual(data["summary"]["contested"], 2)
            self.assertIn("caveat", data)
            self.assertIn("sources", data["claims"][0])

    def test_missing_key_gives_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {"EXA_API_KEY": ""}, clear=False):
                with self.assertRaises(ExaConfigError) as ctx:
                    check_lesson(str(SAMPLE), out_dir=tmp, use_llm=False, quiet=True)
            message = str(ctx.exception)
            self.assertIn("EXA_API_KEY", message)
            self.assertIn("--mock", message)

    def test_json_only_skips_markdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = check_lesson(
                str(SAMPLE),
                out_dir=tmp,
                mock=str(MOCK),
                json_only=True,
                use_llm=False,
                quiet=True,
            )
            self.assertFalse((Path(tmp) / "sample_lesson.report.md").exists())
            self.assertTrue((Path(tmp) / "sample_lesson.report.json").exists())
            self.assertNotIn("markdown", result.get("outputs", {}))


if __name__ == "__main__":
    unittest.main()
