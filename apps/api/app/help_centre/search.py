"""
Deterministic documentation search, shared by the Help Centre and the Portal
Assistant. No AI, embeddings or external service: normalisation, light
stemming, curated synonyms, bounded typo tolerance and weighted scoring.

The index is built from an already-filtered HelpView, so restricted content
cannot influence ranking, snippets or result counts. Queries are never stored
or logged.
"""
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from app.help_centre.service import HelpView
from app.help_centre.types import Article, Block

MAX_QUERY_CHARS = 300
MAX_TOKENS = 24
MAX_RESULTS = 20

HIGH_SCORE = 0.72
HIGH_MARGIN = 0.12
AMBIGUOUS_SCORE = 0.42
# A result found only through spelling tolerance can never be high confidence.
FUZZY_ONLY_CAP = HIGH_SCORE - 0.01
CONTEXT_BOOST = 0.04
# Leaves headroom so the page boost still separates strong word matches and an
# exact title/question match always ranks first.
NON_EXACT_CAP = 0.95

_FIELD_WEIGHTS = {"title": 5.0, "question": 4.0, "keyword": 4.0, "heading": 3.0, "control": 2.5, "body": 1.0}
_MAX_WEIGHT = max(_FIELD_WEIGHTS.values())
_FUZZY_FACTOR = 0.85
_SYNONYM_FACTOR = 0.85

_STOPWORDS = frozenset(
    "a an and are as at be been but by can could did do does for from get give had has have hey hi how i if in "
    "into is it its just know like me my of on or our please show so some tell than that the their them then "
    "there these they this to us want was we what when where which who why will with would you your need help "
    "trying really actually thanks im id ive am about".split()
)

# One direction only: what a person types -> the portal's own vocabulary.
_SYNONYMS: dict[str, tuple[str, ...]] = {
    "pto": ("leave",),
    "vacation": ("leave",),
    "annual": ("leave",),
    "guest": ("external",),
    "customer": ("client",),
    "colleague": ("team",),
    "staff": ("team",),
    "employee": ("team",),
    "tshirt": ("branded", "merchandise"),
    "shirt": ("branded", "merchandise"),
    "hoodie": ("branded", "merchandise"),
    "order": ("request",),
    "buy": ("request",),
    "purchase": ("request",),
    "brochure": ("document",),
    "pdf": ("document",),
    "login": ("sign",),
    "signin": ("sign",),
    "logon": ("sign",),
    "impersonate": ("impersonation",),
    "permission": ("access",),
    "bp": ("business", "partner"),
    "cm": ("client", "manager"),
    "cs": ("client", "services"),
    "invite": ("invitation",),
    "onboard": ("onboarding",),
    "hide": ("exclusion",),
}

_WORD = re.compile(r"[a-z0-9]+")


def normalise(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    folded = folded.replace("t-shirt", "tshirt").replace("sign-in", "signin").replace("'", "")
    return " ".join(_WORD.findall(folded))


def stem(word: str) -> str:
    """Plural folding only - predictable, unlike a full stemmer."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("sses", "xes", "ches", "shes")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def tokenise(text: str) -> list[str]:
    return [stem(w) for w in normalise(text).split() if w not in _STOPWORDS]


def _allowed_edits(word: str) -> int:
    if len(word) >= 8:
        return 2
    return 1 if len(word) >= 5 else 0


def within_edits(a: str, b: str, limit: int) -> bool:
    """Bounded optimal-string-alignment distance (a swap of neighbours is one edit)."""
    if abs(len(a) - len(b)) > limit:
        return False
    before: list[int] = []
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            cost = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cost = min(cost, before[j - 2] + 1)
            current.append(cost)
        if min(current) > limit:
            return False
        before, previous = previous, current
    return previous[-1] <= limit


@dataclass(frozen=True)
class Hit:
    article_id: str
    score: float
    # 3 = exact title/question/feature name, 2 = contained phrase, 1 = words, 0 = typo-only.
    exactness: int
    block_id: str
    snippet: str


@dataclass(frozen=True)
class _Doc:
    article: Article
    weights: dict[str, float]
    phrases: frozenset[str]
    blocks: tuple[tuple[str, str, frozenset[str]], ...]  # (id, text, tokens)


def _block_text(block: Block) -> str:
    parts = [*block.paragraphs, *block.steps, *block.stages]
    parts += [f"{e.term}. {e.detail}" for e in block.entries]
    for c in block.controls:
        parts.append(f"{c.name}. {c.what}")
        parts += [
            v
            for v in (
                c.when, c.who, c.required, c.optional, c.confirmation, c.changes_data, c.integration,
                c.notifies, c.reversible, c.restrictions, c.success, c.failure,
            )
            if v
        ]
    return " ".join(parts)


class SearchIndex:
    def __init__(self, view: HelpView) -> None:
        self._docs: list[_Doc] = []
        frequency: Counter[str] = Counter()
        for article in view.articles.values():
            doc = self._build(article, view)
            self._docs.append(doc)
            frequency.update(doc.weights.keys())
        total = max(len(self._docs), 1)
        self._idf = {t: 1.0 + math.log((1 + total) / (1 + n)) for t, n in frequency.items()}
        self._unknown_idf = 1.0 + math.log(1 + total)
        # Sorted so typo expansion is deterministic.
        self._vocabulary = sorted(frequency)

    @staticmethod
    def _build(article: Article, view: HelpView) -> _Doc:
        weights: dict[str, float] = {}

        def add(text: str, field: str) -> None:
            for token in tokenise(text):
                weights[token] = max(weights.get(token, 0.0), _FIELD_WEIGHTS[field])

        features = [view.features[f] for f in article.feature_ids]
        add(article.title, "title")
        for question in article.questions:
            add(question, "question")
        for term in (*article.keywords, *article.synonyms):
            add(term, "keyword")
        for feature in features:
            add(feature.name, "keyword")
            for alias in feature.aliases:
                add(alias, "keyword")
        add(article.summary, "heading")
        add(article.answer, "body")
        blocks = []
        for block in article.blocks:
            add(block.heading, "heading")
            for control in block.controls:
                add(control.name, "control")
            for entry in block.entries:
                add(entry.term, "control")
            text = _block_text(block)
            add(text, "body")
            blocks.append((block.id, text, frozenset(tokenise(f"{block.heading} {text}"))))

        # Feature names are shared by several articles, so only an article's
        # own wording counts as an exact phrase.
        phrases = {
            " ".join(tokenise(p))
            for p in (article.title, *article.questions, *article.keywords, *article.synonyms)
        }
        return _Doc(article, weights, frozenset(p for p in phrases if p), tuple(blocks))

    def _expand(self, token: str) -> tuple[list[tuple[str, float]], bool]:
        """Index terms for one query word with their factor, and whether they are typo matches only."""
        terms = [(token, 1.0)] if token in self._idf else []
        terms += [(stem(s), _SYNONYM_FACTOR) for s in _SYNONYMS.get(token, ()) if stem(s) in self._idf]
        if terms:
            return terms, False
        limit = _allowed_edits(token)
        if not limit:
            return [], False
        close = [v for v in self._vocabulary if len(v) >= 4 and within_edits(token, v, limit)]
        return [(v, _FUZZY_FACTOR) for v in close], True

    def search(
        self, query: str, *, limit: int = MAX_RESULTS, context_feature_ids: frozenset[str] = frozenset()
    ) -> list[Hit]:
        tokens = list(dict.fromkeys(tokenise(query[:MAX_QUERY_CHARS])))[:MAX_TOKENS]
        if not tokens:
            return []
        phrase = " ".join(tokenise(query[:MAX_QUERY_CHARS])[:MAX_TOKENS])
        expanded = [(t, *self._expand(t)) for t in tokens]
        # Words found nowhere still count here, so unsupported questions score low.
        possible = sum(self._idf.get(t, self._unknown_idf) for t in tokens) * _MAX_WEIGHT

        hits: list[Hit] = []
        for doc in self._docs:
            hit = self._score(doc, expanded, phrase, possible, context_feature_ids)
            if hit is not None:
                hits.append(hit)
        order = {d.article.id: d.article.order for d in self._docs}
        hits.sort(key=lambda h: (-h.score, -h.exactness, order[h.article_id], h.article_id))
        return hits[: min(limit, MAX_RESULTS)]

    def _score(
        self,
        doc: _Doc,
        expanded: list[tuple[str, list[tuple[str, float]], bool]],
        phrase: str,
        possible: float,
        context_feature_ids: frozenset[str],
    ) -> Hit | None:
        earned = 0.0
        matched: set[str] = set()
        literal = False
        for token, terms, fuzzy in expanded:
            best = 0.0
            for term, factor in terms:
                weight = doc.weights.get(term, 0.0) * factor
                if weight:
                    matched.add(term)
                    literal = literal or not fuzzy
                best = max(best, weight)
            earned += best * self._idf.get(token, self._unknown_idf)

        score = earned / possible if possible else 0.0
        exactness = 1 if literal else 0
        if phrase in doc.phrases:
            exactness, score = 3, 1.0
        else:
            # Whole-word containment. One-word phrases are too broad to count.
            padded = f" {phrase} "
            contained = [p for p in doc.phrases if " " in p and f" {p} " in padded]
            if contained:
                longest = max(len(p.split()) for p in contained)
                coverage = longest / len(phrase.split())
                exactness, score = 2, max(score, 0.5 + 0.45 * coverage)
        if score <= 0:
            return None
        if exactness < 3:
            score = min(score, NON_EXACT_CAP if exactness else FUZZY_ONLY_CAP)
        if context_feature_ids.intersection(doc.article.feature_ids):
            boosted = min(1.0, score + CONTEXT_BOOST)
            score = boosted if exactness else min(boosted, FUZZY_ONLY_CAP)
        block_id, snippet = self._snippet(doc, matched)
        return Hit(doc.article.id, round(score, 4), exactness, block_id, snippet)

    @staticmethod
    def _snippet(doc: _Doc, matched: set[str]) -> tuple[str, str]:
        best = max(doc.blocks, key=lambda b: len(matched & b[2]), default=None)
        if best is None or not matched & best[2]:
            return "", doc.article.summary
        text = best[1]
        return best[0], text if len(text) <= 180 else text[:180].rsplit(" ", 1)[0] + "…"


def classify(hits: list[Hit]) -> str:
    """"high", "ambiguous" or "low" - fixed thresholds, covered by tests."""
    if not hits or hits[0].score < AMBIGUOUS_SCORE:
        return "low"
    # The only article whose own title, question or keyword IS the query wins
    # outright, however many of the same words another article happens to use.
    if hits[0].exactness == 3 and (len(hits) == 1 or hits[1].exactness < 3):
        return "high"
    runner_up = hits[1].score if len(hits) > 1 else 0.0
    if hits[0].score >= HIGH_SCORE and hits[0].score - runner_up >= HIGH_MARGIN:
        return "high"
    return "ambiguous"
