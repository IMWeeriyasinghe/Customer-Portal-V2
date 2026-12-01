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
from dataclasses import dataclass, replace

from app.help_centre.service import HelpView
from app.help_centre.types import Article, Block

MAX_QUERY_CHARS = 300
MAX_TOKENS = 24
MAX_RESULTS = 20

# Cross-validated on held-out examples: 0.72 and 0.12 gave 12 wrong direct answers in 1,363 questions;
# these give 1. Anything less certain is offered as a choice instead.
HIGH_SCORE = 0.80
HIGH_MARGIN = 0.20
# Must stay above 0.3, the lowest score the assistant offers as a choice.
AMBIGUOUS_SCORE = 0.38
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
# How much a close match to one of the guide's own phrases counts, beside word matches.
_PHRASE_SHARE = 0.35
# How much it counts that a word is central to a guide, not just mentioned in it.
_FOCUS_SHARE = 0.3
_FOCUS_FULL = 0.15
# How much a guide loses when its wording is less like the question than another guide's. This
# keeps small words and word order ("who can", "what does"), which word matching ignores.
# Cross-validated on the example questions: it mainly prevents confident wrong answers.
_WORDING_SHARE = 0.3
_WORDING_PHRASES = 3
_SMALL_WORD_WEIGHT = 0.35
_WORD_PAIR_WEIGHT = 0.5
# How much a guide loses when the question has one of its `avoid` words.
_AVOID_PENALTY = 0.12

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
    "meaning": ("mean",),
    "statistic": ("analytic", "chart"),
    "gone": ("missing",),
    "preassign": ("preassignment",),
    "browse": ("search",),
    "graph": ("chart",),
    "website": ("portal",),
    "site": ("portal",),
    "disappear": ("missing",),
    "blank": ("empty",),
    "unable": ("cannot",),
    "cant": ("cannot",),
    "coworker": ("colleague", "team"),
    "account": ("user",),
    "disable": ("deactivate",),
    "enable": ("activate",),
    "delete": ("remove",),
    "erase": ("remove",),
    "mail": ("email",),
    "logo": ("artwork",),
    "parcel": ("request",),
    "walkthrough": ("tour",),
    "broken": ("problem",),
    "issue": ("problem",),
    "fail": ("problem", "error"),
    "vanish": ("missing",),
    "lost": ("missing",),
    "confirm": ("check",),
    "verify": ("check",),
    "deliver": ("delivery",),
    "kind": ("type",),
    "sort": ("type",),
    "area": ("section",),
    "decline": ("reject",),
    "somebody": ("person",),
    "people": ("person",),
    "individual": ("person",),
    "explore": ("investigate",),
    "appoint": ("assign",),
    "swap": ("replace",),
    "modify": ("change", "edit"),
    "amend": ("change", "edit"),
}

_WORD = re.compile(r"[a-z0-9]+")


def normalise(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    folded = folded.replace("t-shirt", "tshirt").replace("sign-in", "signin").replace("'", "")
    return " ".join(_WORD.findall(folded))


def stem(word: str) -> str:
    """Light suffix folding, applied to guides and questions alike, so it is predictable."""
    if len(word) > 4 and word.endswith("ies"):
        word = word[:-3] + "y"
    elif len(word) > 4 and word.endswith(("sses", "xes", "ches", "shes")):
        word = word[:-2]
    elif len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    for suffix, shortest in (("ment", 8), ("ing", 6), ("ed", 6)):
        if len(word) >= shortest and word.endswith(suffix):
            word = word[: -len(suffix)]
            if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "ls":
                word = word[:-1]
            break
    return word[:-1] if len(word) > 4 and word.endswith("e") else word


# Questions are folded before the lookup, so the keys must be too.
_STEMMED_SYNONYMS = {stem(word): targets for word, targets in _SYNONYMS.items()}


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


def _wording(text: str) -> dict[str, float]:
    """Every word, with small words counting less, plus each pair of neighbouring words."""
    words = [stem(w) for w in normalise(text).split()]
    out: Counter[str] = Counter()
    for word in words:
        out[word] += _SMALL_WORD_WEIGHT if word in _STOPWORDS else 1.0
    for first, second in zip(["^", *words], [*words, "$"], strict=True):
        out[f"{first} {second}"] += _WORD_PAIR_WEIGHT
    return out


class _Wording:
    """Cosine similarity between a question and each guide's own phrases."""

    def __init__(self, articles: list[Article]) -> None:
        self._owner: list[str] = []
        phrases: list[dict[str, float]] = []
        frequency: Counter[str] = Counter()
        for a in articles:
            texts = {normalise(t) for t in (a.title, *a.questions, *a.examples, *a.keywords, *a.synonyms)}
            for text in sorted(texts):
                parts = _wording(text)
                phrases.append(parts)
                self._owner.append(a.id)
                frequency.update(parts.keys())
        total = len(phrases)
        self._weight = {k: 1 + math.log((1 + total) / (1 + n)) for k, n in frequency.items()}
        self._index: dict[str, list[tuple[int, float]]] = {}
        for i, parts in enumerate(phrases):
            for key, value in self._unit(parts).items():
                self._index.setdefault(key, []).append((i, value))

    def _unit(self, parts: dict[str, float]) -> dict[str, float]:
        weighted = {k: v * self._weight[k] for k, v in parts.items() if k in self._weight}
        size = math.sqrt(sum(v * v for v in weighted.values())) or 1.0
        return {k: v / size for k, v in weighted.items()}

    def similarity(self, query: str) -> dict[str, float]:
        """Each guide's average similarity over its closest phrases, 0 to 1."""
        scores: Counter[int] = Counter()
        for key, value in self._unit(_wording(query)).items():
            for i, other in self._index[key]:
                scores[i] += value * other
        by_article: dict[str, list[float]] = {}
        for i, score in scores.items():
            by_article.setdefault(self._owner[i], []).append(score)
        return {
            a: sum(sorted(found, reverse=True)[:_WORDING_PHRASES]) / _WORDING_PHRASES
            for a, found in by_article.items()
        }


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
    # Each phrase's words, with their total weight.
    phrase_words: list[tuple[frozenset[str], float]]
    # For each word, how central it is to the guide's own phrases: 0 to 1.
    focus: dict[str, float]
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
        for doc in self._docs:
            for text in sorted(doc.phrases):
                words = frozenset(text.split())
                doc.phrase_words.append((words, sum(self._idf[w] for w in words)))
        self._articles = {d.article.id: d.article for d in self._docs}
        self._avoid = {
            a.id: frozenset(stem(w) for w in a.avoid) for a in self._articles.values() if a.avoid
        }
        self._wording = _Wording(list(self._articles.values()))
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
        for question in (*article.questions, *article.examples):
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
            for p in (
                article.title, *article.questions, *article.examples, *article.keywords, *article.synonyms,
            )
        }
        spread = Counter(word for phrase in phrases for word in set(phrase.split()))
        focus = {w: min(1.0, n / (len(phrases) * _FOCUS_FULL)) for w, n in spread.items()}
        return _Doc(article, weights, frozenset(p for p in phrases if p), [], focus, tuple(blocks))

    def _expand(self, token: str) -> tuple[list[tuple[str, float]], bool]:
        """Index terms for one query word with their factor, and whether they are typo matches only."""
        terms = [(token, 1.0)] if token in self._idf else []
        terms += [(stem(s), _SYNONYM_FACTOR) for s in _STEMMED_SYNONYMS.get(token, ()) if stem(s) in self._idf]
        if terms:
            return terms, False
        limit = _allowed_edits(token)
        if not limit:
            return [], False
        # Typing mistakes rarely change the first letter ("bread" is not "read").
        close = [v for v in self._vocabulary if len(v) >= 4 and v[0] == token[0] and within_edits(token, v, limit)]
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
        hits = self._separate(query[:MAX_QUERY_CHARS], hits)
        hits.sort(key=lambda h: (-h.score, -h.exactness, self._articles[h.article_id].order, h.article_id))
        return hits[: min(limit, MAX_RESULTS)]

    def _separate(self, query: str, hits: list[Hit]) -> list[Hit]:
        """Tells similar guides apart. It only lowers scores, so it can never create confidence."""
        if not hits:
            return hits
        # The same cap as word matching, so a very long question costs no more.
        words = normalise(query).split()[: MAX_TOKENS * 2]
        similar = self._wording.similarity(" ".join(words))
        closest = max(similar.get(h.article_id, 0.0) for h in hits)
        asked = {stem(w) for w in words}
        out = []
        for hit in hits:
            if hit.exactness < 3:
                penalty = _WORDING_SHARE * (closest - similar.get(hit.article_id, 0.0))
                if asked & self._avoid.get(hit.article_id, frozenset()):
                    penalty += _AVOID_PENALTY
                hit = replace(hit, score=max(0.0, round(hit.score - penalty, 4)))
            out.append(hit)
        return out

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
                central = 1 - _FOCUS_SHARE + _FOCUS_SHARE * doc.focus.get(term, 0.0)
                weight = doc.weights.get(term, 0.0) * factor * central
                if weight:
                    matched.add(term)
                    literal = literal or not fuzzy
                best = max(best, weight)
            earned += best * self._idf.get(token, self._unknown_idf)

        score = earned / possible if possible else 0.0
        score = (1 - _PHRASE_SHARE) * score + _PHRASE_SHARE * self._closest_phrase(doc, expanded)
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
                exactness, score = 2, max(score, 0.35 * score + 0.65 * (0.4 + 0.55 * coverage))
        if score <= 0:
            return None
        if exactness < 3:
            score = min(score, NON_EXACT_CAP if exactness else FUZZY_ONLY_CAP)
        if context_feature_ids.intersection(doc.article.feature_ids):
            boosted = min(1.0, score + CONTEXT_BOOST)
            score = boosted if exactness else min(boosted, FUZZY_ONLY_CAP)
        block_id, snippet = self._snippet(doc, matched)
        return Hit(doc.article.id, round(score, 4), exactness, block_id, snippet)

    def _closest_phrase(
        self, doc: _Doc, expanded: list[tuple[str, list[tuple[str, float]], bool]]
    ) -> float:
        """Weighted word overlap (Dice) with the guide's most similar title, question or keyword: 0 to 1."""
        asked = [(self._idf.get(t, self._unknown_idf), terms) for t, terms, _fuzzy in expanded]
        total = sum(weight for weight, _terms in asked)
        best = 0.0
        for words, size in doc.phrase_words:
            shared = sum(w * max((f for t, f in terms if t in words), default=0.0) for w, terms in asked)
            if shared:
                best = max(best, 2 * shared / (total + size))
        return min(best, 1.0)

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
