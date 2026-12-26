"""A small learning model written from scratch: an adult who knows English and no French.

It is not a language model and has no training data. It links words to meanings with the
Rescorla-Wagner rule: each time words appear together, their link moves toward what was
expected plus a correction for surprise. Everything it knows about French comes from the
lessons it reads, so a wrong lesson teaches it something wrong.
"""
from __future__ import annotations

import random
import re

# English the adult already knows. This list must never contain French.
ENGLISH = [
    {"noon", "midday", "lunch"}, {"breakfast", "morning"}, {"evening", "dinner", "supper"},
    {"lease", "rental", "contract"}, {"rent"}, {"shop", "shopping"}, {"hat", "toque", "beanie"},
    {"nauseous", "nausea", "sick", "queasy"}, {"car", "vehicle"}, {"lock", "locked", "locking"},
    {"unlock", "unlocked", "unlocking"}, {"attend", "attending"}, {"bookstore", "bookshop"},
    {"convenience", "corner"}, {"soft", "soda", "pop"}, {"slush", "slushy"}, {"throat"},
    {"prescription"}, {"girlfriend"}, {"change", "coins"}, {"currently", "now"}, {"bathroom", "washroom"},
    {"blowing", "drifting"}, {"cold", "freezing"}, {"polite", "formal", "politely"}]
SAME = {w: min(group) for group in ENGLISH for w in group}
SKIP = set("a an the is are was be to of in on at it i you your my and or for with this that means mean usually normally "
           "about do does not no say word called quebec quebecois french english".split())
TOKEN = re.compile(r"\d+(?::\d+)?|[^\W\d_]+")


def words(text: str) -> list[str]:
    found = [SAME.get(w, w) for w in TOKEN.findall(text.casefold().replace("½", " 1 2 "))]
    return [w for w in found if w not in SKIP]


def features(text: str) -> set[str]:
    w = words(text)
    return set(w) | {f"{a}_{b}" for a, b in zip(w, w[1:])}


class Learner:
    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.attention = self.rng.uniform(0.6, 0.95)  # people differ in how much they notice
        self.links: dict[str, dict[str, float]] = {}

    def study(self, text: str, readings: int = 2, rate: float = 0.08) -> None:
        parts = [p for line in text.splitlines() for p in re.split(r"(?<=[.!?;])\s+", line)]
        parts = [f for f in (features(p) for p in parts) if 1 < len(f) <= 60]
        for _ in range(readings):
            for part in parts:
                if self.rng.random() > self.attention:
                    continue
                known = set(part)
                for cue in part:
                    known.update(self.links.get(cue, ()))
                expected = {o: sum(self.links.get(c, {}).get(o, 0) for c in part) for o in known}
                for cue in part:
                    row = self.links.setdefault(cue, {})
                    for o in known:
                        if o != cue:
                            row[o] = row.get(o, 0) + rate * ((o in part) - expected[o]) / len(part) ** 0.5

    def strength(self, cues: set[str], outcomes: set[str]) -> float:
        pairs = [self.links.get(c, {}).get(o, 0) + self.links.get(o, {}).get(c, 0) for c in cues for o in outcomes if c != o]
        return sum(pairs) / max(1, len(outcomes))

    def answer(self, question: str) -> tuple[str, bool]:
        """Return a letter, and whether it was only a guess."""
        stem, *rest = re.split(r"\s([A-D])\)\s", " " + question)
        options = dict(zip(rest[::2], rest[1::2]))
        quoted = re.findall(r'"([^"]+)"', stem)
        cues = features(" ".join(quoted) if quoted else stem)
        sets = {k: features(v) for k, v in options.items()}
        shared = set.intersection(*sets.values())
        scores = {k: self.strength(cues, v - shared) for k, v in sets.items()}
        ranked = sorted(scores.values(), reverse=True)
        if ranked[0] <= 0 or ranked[0] - ranked[1] < 1e-6:
            return self.rng.choice(sorted(options)), True
        return max(scores, key=scores.get), False

    def report(self, text: str, limit: int = 12) -> str:
        """Say honestly what was understood from the teacher's 'French = English' lines."""
        lines = [re.split(r"\s=\s", re.sub(r"[*`|]", "", x).strip(" -•"), maxsplit=1) for x in text.splitlines() if " = " in x]
        lines = [x for x in lines if len(x) == 2 and words(x[0])]
        self.rng.shuffle(lines)
        meanings = [m for _, m in lines]
        out = []
        for term, _ in lines[:limit]:
            best = max(meanings, key=lambda m: self.strength(features(term), features(m)))
            sure = self.strength(features(term), features(best)) > 0
            out.append(f"- {term}: I think it means \"{best}\"." if sure else f"- {term}: I don't know this one.")
        return "\n".join(out) or "I did not find a word list to practise."


class Adult(Learner):
    """A learner who also forgets overnight and has shaky recall of weak links.

    The two settings were fitted to published results for human vocabulary study: gains of about
    60% right after study and 39% later (Webb, Yanagisawa & Uchihara, 2020), before any lesson was run.
    """
    NOISE, FORGET = 0.05, 0.30

    def __init__(self, seed: int):
        super().__init__(seed)
        self.keep = 1 - self.FORGET * self.rng.uniform(0.7, 1.3)

    def strength(self, cues, outcomes):
        return super().strength(cues, outcomes) + self.rng.gauss(0, self.NOISE)

    def night(self) -> None:
        for row in self.links.values():
            for o in list(row):
                row[o] *= self.keep
                if abs(row[o]) < 1e-4:
                    del row[o]
