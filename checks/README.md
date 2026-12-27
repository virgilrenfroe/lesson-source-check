# Textbook check

Checks claims from lessons published by OpenStax, LibreTexts, OER Commons and Khan Academy against independent sources, using Exa web search.

- **Independence rule:** a source never confirms itself. Pages on the lesson's own publisher, copies of the same book (LibreTexts hosts OpenStax books) and the lesson itself are dropped.
- **Verdicts:** `supported`, `contradicted`, `not found`. "Not found" means the independent sources did not show the claim in these searches; it does not mean the claim is wrong. Verdicts are a first pass for a person to review.
- **Queue:** `queue.json` lists lessons in order with `claims_done`. A run takes the next pending or partial lessons (at most 3 lessons, 30 claims, 70 Exa searches, $0.45 on Exa) and continues from `claims_done`. The queue is extended with further sections of the same books when fewer than 3 lessons remain.
- **Lesson text:** saved beforehand in `lessons/<id>.txt`; `textbook_check.py` reads those files and fetches nothing.
- **Planted check:** three known-wrong claims in `planted_claims.json` must all come back `contradicted`.
- **Results:** `results/run-NNN/` holds `cards.md`, `cards.json`, `planted.md` and `exa_raw.json`.
