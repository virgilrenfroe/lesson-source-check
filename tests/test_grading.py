import unittest

from lesson_source_check.grading import (
    ALLOWED_STANCES,
    GRADES,
    classify_heuristic,
    grade_claim,
)


def source(domain, title, text, found_by="supporting / original source"):
    return {
        "domain": domain,
        "url": "https://" + domain + "/item",
        "title": title,
        "highlights": [text],
        "publishedDate": "2024-01-01",
        "author": "",
        "found_by": found_by,
    }


class GradingTests(unittest.TestCase):
    WATER = "Water boils at 100 degrees Celsius at sea level."

    def test_single_support_is_only_partly_supported(self):
        sources = [
            source("usgs.gov", "Boiling point", "Water boils at 100 degrees Celsius at sea level.")
        ]
        classified = classify_heuristic(self.WATER, sources)
        self.assertEqual(classified[0]["stance"], "supports")
        grade, note, counts = grade_claim(self.WATER, classified)
        self.assertEqual(grade, "partly supported")
        self.assertEqual(counts["supports"], 1)
        self.assertTrue(note)

    def test_three_independent_supports_well_supported(self):
        sources = [
            source("usgs.gov", "Boiling point", "Water boils at 100 degrees Celsius at sea level."),
            source("britannica.com", "Boiling", "At sea level water boils at 100 degrees Celsius."),
            source("engineeringtoolbox.com", "Boiling points", "Water boils at 100 degrees Celsius at sea level."),
        ]
        classified = classify_heuristic(self.WATER, sources)
        self.assertEqual([s["stance"] for s in classified], ["supports", "supports", "supports"])
        grade, _, counts = grade_claim(self.WATER, classified)
        self.assertEqual(grade, "well supported")
        self.assertEqual(counts["supports"], 3)

    def test_contested_needs_support_and_contradiction(self):
        claim = "In 2025, researchers estimated that the average human brain contains a spoon's worth of microplastics."
        sources = [
            source(
                "nytimes.com",
                "Microplastics in the brain",
                "In 2025, researchers estimated that the average human brain contains a spoon's worth of microplastics.",
            ),
            source(
                "science.org",
                "Scientists challenge brain microplastics claim",
                "Critics say the claim that the human brain contains a spoon's worth of microplastics is overstated and based on a small sample.",
                found_by="opposing evidence and critiques",
            ),
        ]
        classified = classify_heuristic(claim, sources)
        stances = {s["domain"]: s["stance"] for s in classified}
        self.assertEqual(stances["nytimes.com"], "supports")
        self.assertEqual(stances["science.org"], "contradicts")
        grade, _, counts = grade_claim(claim, classified)
        self.assertEqual(grade, "contested")
        self.assertEqual(counts["supports"], 1)
        self.assertEqual(counts["contradicts"], 1)

    def test_opposing_search_intent_does_not_force_contradiction(self):
        source_item = source(
            "usgs.gov",
            "Boiling point",
            "Water boils at 100 degrees Celsius at sea level.",
            found_by="opposing evidence and critiques",
        )
        classified = classify_heuristic(self.WATER, [source_item])
        self.assertEqual(classified[0]["stance"], "supports")

    def test_no_supporting_source_is_not_found(self):
        claim = "The average person swallows eight spiders per year in their sleep."
        sources = [
            source(
                "snopes.com",
                "Do people swallow spiders in their sleep?",
                "No evidence supports the claim that the average person swallows eight spiders per year in their sleep.",
            )
        ]
        classified = classify_heuristic(claim, sources)
        self.assertEqual(classified[0]["stance"], "contradicts")
        grade, _, counts = grade_claim(claim, classified)
        self.assertEqual(grade, "not found")
        self.assertEqual(counts["supports"], 0)

    def test_grades_and_stances_never_use_false(self):
        self.assertEqual(GRADES, ("well supported", "contested", "partly supported", "not found"))
        self.assertEqual(ALLOWED_STANCES, ("supports", "contradicts", "qualifies", "unrelated"))
        for grade in GRADES:
            self.assertNotIn(grade, ("false", "incorrect", "wrong", "debunked"))


if __name__ == "__main__":
    unittest.main()
