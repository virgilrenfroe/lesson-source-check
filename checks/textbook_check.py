"""Textbook check helper: batch picking, search ledger, independence filter, card validation.
Lesson text is read from checks/lessons/<id>.txt (saved beforehand); this script never fetches pages
and never calls any LLM. Exa searches are made by the agent through the Exa connector."""
import json, os, re, sys, argparse
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_SEARCHES, MAX_LESSONS, MAX_CLAIMS = 70, 3, 30
VERDICTS = ("supported", "contradicted", "not found")
BANNED_HOST = "seethesystems.com"
# publishers whose pages are copies of each other (LibreTexts hosts OpenStax books)
SAME_FAMILY = {"openstax.org": ["openstax.org", "libretexts.org"],
               "libretexts.org": ["libretexts.org", "openstax.org"],
               "oercommons.org": ["oercommons.org"], "khanacademy.org": ["khanacademy.org"]}


def host(url):
    return (urlparse(url).hostname or "").lower()


def on_domain(h, d):
    return h == d or h.endswith("." + d)


def is_independent(result_url, publisher):
    h = host(result_url)
    return not any(on_domain(h, d) for d in SAME_FAMILY.get(publisher, [publisher]))


def filter_independent(results, publisher, lesson_url=""):
    return [r for r in results if r.get("url") != lesson_url and is_independent(r.get("url", ""), publisher)]


def check_queue(queue):
    for l in queue["lessons"]:
        if on_domain(host(l["url"]), BANNED_HOST):
            raise ValueError("seethesystems.com lessons are not allowed: " + l["url"])


def pick_batch(queue, per_lesson=15):
    check_queue(queue)
    batch, claims = [], 0
    for l in queue["lessons"]:
        if l["status"] not in ("pending", "partial"):
            continue
        if len(batch) >= MAX_LESSONS or claims >= MAX_CLAIMS:
            break
        n = min(per_lesson, MAX_CLAIMS - claims)
        batch.append({"id": l["id"], "offset": l.get("claims_done", 0), "max_claims": n})
        claims += n
    return batch


class Ledger:
    def __init__(self, path, limit=MAX_SEARCHES):
        self.path, self.limit = path, limit
        self.count = json.load(open(path))["searches"] if os.path.exists(path) else 0

    def record(self):
        if self.count >= self.limit:
            raise RuntimeError("search limit reached")
        self.count += 1
        json.dump({"searches": self.count}, open(self.path, "w"))
        return self.count


def validate_card(card, passages, publisher):
    """passages: {url: text}. Returns list of problems."""
    p = []
    v = card.get("verdict")
    if v not in VERDICTS:
        return ["bad verdict"]
    if v == "not found":
        return p
    src = card.get("source", "")
    if not is_independent(src, publisher):
        p.append("source not independent")
    if card.get("quote", "") not in passages.get(src, ""):
        p.append("quote not in saved passage")
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--queue", default=os.path.join(HERE, "queue.json"))
    ap.add_argument("--validate", help="run dir with cards.json and exa_raw.json")
    a = ap.parse_args()
    if a.validate:
        cards = json.load(open(os.path.join(a.validate, "cards.json")))
        raw = json.load(open(os.path.join(a.validate, "exa_raw.json")))
        passages = {r["url"]: r["highlights"] for r in raw["passages"]}
        bad = 0
        for c in cards:
            for msg in validate_card(c, passages, c["publisher"]):
                print("PROBLEM", c["claim"][:50], msg); bad += 1
        print("cards:", len(cards), "problems:", bad); sys.exit(1 if bad else 0)
    print(json.dumps(pick_batch(json.load(open(a.queue))), indent=1))


if __name__ == "__main__":
    main()


# ---- claim extractor (run 002): strips page menus, links, headings and figure captions ----
def clean_text(text):
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)           # images
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)         # links -> their label
    text = text.replace("\\.", ".").replace("\\_", "_")
    return text


def extract_claims(text, limit=15, min_words=8):
    """Return up to `limit` full sentences from body prose only."""
    out, seen = [], set()
    for line in clean_text(text).splitlines():
        s = line.strip()
        if not s or s.startswith(("#", "*", "-", ">", "|", "!")) or s[:1].isdigit():
            continue
        if re.match(r"(?i)(skip to|go to|keyboard|figure|table|credit|contents|highlights|print|close|log in|sign in|copyright)", s):
            continue
        for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z])", s):
            sent = sent.strip()
            w = sent.split()
            if len(w) < min_words or not sent.endswith((".", "!")) or "?" in sent:
                continue
            if re.search(r"(?i)\b(figure|credit|click|menu|http|www\.)", sent) or sent in seen:
                continue
            seen.add(sent); out.append(sent)
            if len(out) >= limit:
                return out
    return out
