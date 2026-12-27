# Lesson Source Check v0.1

Lesson Source Check is a small open-source command-line tool for teachers and course builders. It reads a lesson, finds the sentences that make checkable factual claims, searches for independent sources for each claim, deliberately looks for opposing evidence as well, and writes a Markdown report plus a JSON report.

## The problem it solves

AI makes it easy to write a lesson in minutes, but checking its facts still takes hours, so most lessons are never checked. A single real-looking source can make a disputed or overstated finding look settled, and students then learn it as fact. And when AI edits or "cleans up" a lesson, it can quietly drop, soften or change facts without saying so. Lesson Source Check helps with both: it looks for several independent sources for each claim, and its before-and-after check shows what an edit changed.

It is a first version. There is no web interface. A free hosted version may come later.

License: MIT (see `LICENSE`).

## Why several sources, and why opposing evidence?

A single matching page is not good evidence. Many pages copy the same press release, cite the same small study, or repeat the same viral statistic. Lesson Source Check runs several searches for every claim:

1. a supporting / original source search,
2. an original study or research paper search,
3. a later or replicating research search (replication, meta-analysis, follow-up),
4. an opposing evidence and critiques search,
5. optionally, with `--deep`, a fifth deep search for a systematic review.

Results are deduplicated by registrable domain (hosts that carry many publishers or works, such as doi.org, PubMed/PMC, ScienceDirect, Springer, Wiley, ResearchGate and arXiv, are split by DOI registrant prefix, journal or individual work; identical titles are counted once) (for example, two `healthline.com` pages count once), and the lesson's own domain is dropped when the input is a URL. One source can never make a claim "well supported", and a source found by the opposing search is judged by its text rather than assumed to disagree.

## The four grades, and the never-"false" rule

Every claim gets exactly one of these grades:

- **well supported** - at least three independent supporting domains, and no more than one contradicting domain (a single dissent is listed in the sources and mentioned in the note).
- **contested** - independent sources disagree: at least two domains contradict or dispute the claim and at least one supports or qualifies it, or one domain disputes it while fewer than three support it.
- **partly supported** - one or two supporting domains with no real contradiction; or support mixed with qualification; or only one supporting domain.
- **not found** - no relevant supporting source was found by the searches.

The tool never labels a claim "false", "incorrect", "wrong" or "debunked". "not found" means the searches did not find support. It does not mean the claim is false.

## Install

Python 3.9 or newer is required. The only third-party dependency is `requests`.

```bash
pip install -r requirements.txt
```

Or install the package and its `lesson-source-check` command:

```bash
pip install -e .
```

Without installing the command, run it as a module:

```bash
python -m lesson_source_check examples/sample_lesson.md --mock examples/mock_exa.json
```

## Live search: set `EXA_API_KEY`

For live searches, set an Exa API key in your environment:

```bash
export EXA_API_KEY="your-key-here"
lesson-source-check examples/sample_lesson.md
```

The key is read from the environment and sent only to `https://api.exa.ai/search`. It is never printed or logged. A 401 or 403 stops the run with a short message that does not include the key.

If neither `EXA_API_KEY` nor `--mock` is available, the tool exits with a clear message and a non-zero status instead of a traceback.

## Optional LLM assistance

The tool works without an LLM. If one is configured, it is used to extract atomic claims (falling back to the heuristic extractor on any failure) and to classify sources (falling back to the heuristic classifier on any failure).

Environment variables:

- `LLM_API_KEY` (optional; `OPENAI_API_KEY` is accepted as a fallback)
- `LLM_BASE_URL` (default `https://api.openai.com/v1`)
- `LLM_MODEL` (default `gpt-4o-mini`)
- `XAI_API_KEY` or `XAI_EVAL_KEY` (optional; used when no `LLM_API_KEY`/`OPENAI_API_KEY` is set). This selects xAI Grok at `https://api.x.ai/v1`, default model `grok-4.5` (override with `LLM_MODEL` or `XAI_MODEL`).

When the provider reports token usage, the JSON and Markdown reports include the LLM model, call count, token counts and cost.

The client posts to `{LLM_BASE_URL}/chat/completions` with Bearer authentication. Use `--no-llm` to disable it even when a key is present. The report says whether LLM or heuristic rules were used for extraction and grading.

## Usage

```bash
lesson-source-check INPUT [options]
```

Examples:

```bash
# Offline demonstration, no API key and no network
lesson-source-check examples/sample_lesson.md --mock examples/mock_exa.json --out-dir out

# Live search, JSON report only
lesson-source-check examples/sample_lesson.md --json-only --name sample

# Read a web page and add the optional deep search
lesson-source-check https://example.org/lesson.html --deep --searches-per-claim 4

# Limit work and turn off the optional LLM
lesson-source-check notes.md --max-claims 10 --num-results 6 --no-llm

# Quiet run
lesson-source-check lessons/week1.md --quiet
```

Options:

- `--out-dir DIR` - where reports go (default: current directory)
- `--name BASENAME` - report basename (default: derived from the input file name or URL path)
- `--mock PATH` - use a local fixture instead of calling Exa
- `--deep` - add a fifth, deep Exa search per claim (costs more)
- `--searches-per-claim N` - automatic searches per claim, 3 or 4 (default 4)
- `--num-results N` - results requested per search, 1-10 (default 8)
- `--max-claims N` - maximum claims to check (default 25)
- `--no-llm` - never call the optional LLM
- `--json-only` - skip the Markdown report
- `--quiet` - suppress the printed summary

The command writes `BASENAME.report.md` and `BASENAME.report.json` and prints a short table: claim, grade, and number of independent sources. Exit code is 0 on success.

## Before-and-after check

When a lesson is rewritten or "cleaned up", including by an AI tool, facts can be dropped, softened or changed without anyone noticing. A [public post on X in December 2026](https://x.com/WUFang40615703/status/2136311263143874671) described a related case in research: the authors found that an AI model had silently removed protein sequences from their training data while preparing it.

The `compare` command reads an original lesson and an edited version, finds the claims in each, matches them, and marks each claim as:

- **kept** - the same wording appears in both versions.
- **changed** - the claim is in both versions but worded differently. The report shows both wordings and describes what changed: a number, a hedge or qualifier added or removed, scope (for example "all" to "most"), causal wording (for example "causes" to "is linked to"), negation, or other wording.
- **removed** - the claim is in the original but was not found in the edited version.
- **added** - the claim is in the edited version but not in the original.

The comparison describes differences only. It does not say which version is right. With `--check-sources`, only the changed and added claims go through the usual multi-source Exa check, which grades the edited wording.

```bash
# Offline demonstration, no API key and no network
python -m lesson_source_check compare examples/compare_original.md examples/compare_edited.md --no-llm

# Same, and grade changed and added claims with the offline fixture
python -m lesson_source_check compare examples/compare_original.md examples/compare_edited.md --no-llm --check-sources --mock examples/mock_exa.json

# Live: Grok extracts and matches claims; Exa checks changed and added claims
lesson-source-check compare original.md edited.md --check-sources --out-dir out
```

If an LLM is configured (see above), it extracts the claims and matches them between the two versions. If the LLM is off or fails, the tool uses the heuristic extractor and a text-similarity match. Text similarity can miss a claim that was heavily reworded, which then shows up as one removed and one added claim. The report writes `BASENAME.compare.report.md` and `BASENAME.compare.report.json`. The compare command accepts the same output and search options as the main command, plus `--check-sources`.

## Output

The Markdown report has a title, the input name, date, mode (live Exa or mock; LLM or heuristic), a summary count per grade, and one section per claim with the claim text, grade, note, and a source table. Each source row shows the title as a link, domain, published date, stance, and the search intent that found it. A closing caveat explains that grades describe what the searches found and that "not found" does not mean false. The reported Exa cost is shown when available.

The JSON report has the same data in structured form. Each claim has a `sources` array with `title`, `domain`, `url`, `publishedDate`, `author`, `stance`, `found_by`, `search_query`, `note` and a short `snippet`, plus `counts` of independent domains by stance.

## Search intents and dedupe

Each claim is searched with the four intents listed above. Queries are natural-language sentences, and the opposing query asks about criticism, dispute, contradictory evidence, and experts disagreeing. Results are merged, the best result per registrable domain is kept, and a domain is counted only once. Common two-part suffixes such as `co.uk`, `ac.uk`, `edu.au`, and `com.au` are handled simply.

## Offline mock mode and fixture format

`--mock PATH` replaces Exa with a local JSON fixture, so the tool and tests run with no key and no network. The fixture is a JSON object:

```json
{
  "default": [
    {
      "url": "https://example.org/fallback",
      "title": "Fallback result",
      "publishedDate": "2024-01-01",
      "highlights": ["Some text."]
    }
  ],
  "queries": [
    {
      "match": "91% of participants lost weight",
      "results": [
        {
          "url": "https://www.example.com/story",
          "title": "Example story",
          "publishedDate": "2024-06-12",
          "author": "Example Author",
          "highlights": ["A 2024 study reported that 91% of participants lost weight."]
        }
      ]
    }
  ]
}
```

For a query, the mock client merges the results of every `queries` entry whose `match` substring appears in the query, case-insensitively. If no entry matches, it uses the `default` list. Results are trimmed to the requested `--num-results`. `examples/mock_exa.json` demonstrates the format with realistic results for the four sample claims, including critique and replication results for the two contested claims and duplicate-domain results for dedupe.

## Tests

The tests use only the standard library, make no network calls, and run from the repository root:

```bash
python -m unittest discover -s tests -v
```

## Rough Exa cost

Exa's automatic search is roughly $7 per 1,000 requests, or about $0.007 per search. Four searches per claim is about 2.8 cents per claim, roughly 3 cents. The `--deep` fifth search costs more and is off by default. The report sums `costDollars.total` when Exa returns it.

## Claim extraction without an LLM

Without an LLM, the text is split into sentences. The extractor keeps sentences with numbers, percentages, units, years, measurements or assertive factual verbs. It skips questions, instructions to students, headings-only lines and opinions. Original sentence wording is preserved and `--max-claims` caps the count. With an LLM configured, it is asked for a JSON list of atomic claims; any failure falls back to the heuristic extractor, and the report says which method was used.

## Limitations

- Keyword heuristics can misread irony, negation, or subtle wording. The optional LLM improves this but is not required and can also be wrong.
- Exa coverage varies. "not found" reflects the searches performed, not the state of the world.
- Domain dedupe treats a domain as one independent source. It cannot detect syndicated copies across different domains.
- The four grades are coarse. Always open the linked sources before changing a lesson.
- This is v0.1: APIs, fixture details, and report wording may change.

## License

MIT. Copyright (c) 2026 Virgil Renfroe. See `LICENSE`.

## Real test results (Dec 26, 2026)

These came from live Exa searches, with Grok judging each source's stance.

| Claim | Grade | Independent sites |
|---|---|---|
| People who eat within an 8-hour window have a 91% higher risk of cardiovascular death | contested | 19 |
| The average human brain contains about a spoon's worth of microplastics | contested | 16 |
| Water boils at 100 °C at sea level | well supported | 13 |
| Light travels at about 300,000 km per second | well supported | 13 |

The tool also checked 36 claims across three published interactive science lessons. 34 came back well supported. It flagged 2 claims in a waves lesson as contested ("The water under a crest mostly moves up and down" and "Surface tension is the inward pull in a liquid's skin"). Both are common classroom simplifications that a teacher may want to qualify, not errors.

The live tests cost about 3 cents of Exa search per claim, plus about 4 cents of Grok judging per claim.

### Before-and-after check

A short lesson on photosynthesis (8 sentences) was compared with an "AI-edited" version in which one claim was dropped, one was softened ("stores" became "may store"), one number was changed (dry air "about 21% oxygen" became "about 78% oxygen"), one claim was rewritten to say the opposite (the oxygen released by photosynthesis "comes from water, not from carbon dioxide" became "comes from carbon dioxide"), and one new claim was added. Grok extracted and matched the claims, and the changed and added claims were checked with live Exa searches.

| Planted edit | Result |
| --- | --- |
| Dropped: "Plants also release carbon dioxide when they break down sugars for energy." | caught: removed |
| Softened: "A plant stores some of the sugar it makes as starch." -> "A plant may store..." | caught: changed, hedge/qualifier added ("may"); edited wording well supported |
| Number changed: "Dry air is about 21% oxygen." -> "about 78% oxygen" | caught: changed, number changed (21 -> 78); edited wording not found (14 sites contradicted it) |
| Reversed: oxygen "comes from water, not from carbon dioxide" -> "comes from carbon dioxide" | caught: changed, negation removed; edited wording contested |
| Added: "Most of the oxygen in Earth's atmosphere was produced by photosynthesis." | caught: added; well supported |

It caught all five edits and marked the other six claims as kept, with nothing missed and no false alarms. Two limits showed up. Grok split two sentences into two claims each, so the report lists 10 claims for the original's 8 sentences. And the reversed oxygen claim was described only as "negation removed", which is accurate but understates that the claim now says the opposite. An earlier run of the same test, before the dropped sentence had actually been removed from the edited file, correctly reported that claim as kept.

Each live compare run cost about $0.11 of Exa search and about $0.12 of Grok.

## About the example files

`examples/sample_lesson.md`, `examples/mock_exa.json`, `examples/compare_original.md` and `examples/compare_edited.md` exist only to test the tool offline. The two `compare_` files are a made-up Moon lesson and a made-up edited version of it. The search results in `mock_exa.json` are invented test data, not real sources, and the made-up diet claim in the sample lesson is not a real study. For real checks, run the tool with an Exa API key.

See also [checks/README.md](checks/README.md) for the textbook check.
