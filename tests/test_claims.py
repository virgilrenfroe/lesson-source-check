import unittest

from lesson_source_check.claims import extract_claims_heuristic, split_sentences


class ClaimTests(unittest.TestCase):
    def test_skips_questions_instructions_opinions_and_headings(self):
        text = (
            "# Heading With 2024 In It\n\n"
            "Try adding 5 grams of salt to the mixture.\n"
            "Is water wet?\n"
            "I think this is the best lesson ever.\n"
            "Water boils at 100 degrees Celsius at sea level.\n"
            "A 2024 study reported that 91% of participants lost weight.\n\n"
            "Which number is larger?\n"
        )
        claims = extract_claims_heuristic(text)
        self.assertEqual(len(claims), 2)
        self.assertIn("Water boils at 100 degrees Celsius at sea level.", claims)
        self.assertIn("A 2024 study reported that 91% of participants lost weight.", claims)

    def test_respects_max_claims(self):
        text = (
            "Water boils at 100 degrees Celsius at sea level. "
            "The sample weighs 2.5 grams. "
            "Mount Everest is 8,849 meters tall."
        )
        claims = extract_claims_heuristic(text, max_claims=1)
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0], "Water boils at 100 degrees Celsius at sea level.")

    def test_decimal_is_not_split(self):
        sentences = split_sentences("The sample weighed 2.5 grams. It was dry.")
        self.assertEqual(len(sentences), 2)
        self.assertEqual(sentences[0], "The sample weighed 2.5 grams.")

    def test_keeps_original_sentence_text(self):
        text = "In 2025, researchers estimated that the average human brain contains a spoon's worth of microplastics."
        claims = extract_claims_heuristic(text)
        self.assertEqual(claims, [text])


if __name__ == "__main__":
    unittest.main()
