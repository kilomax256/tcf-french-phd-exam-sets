"""Train small French specialists from scratch, examine them on hidden words, and do research.

Two skills: noun gender from the word's form, and pronunciation from spelling. Needs numpy and
the Lexique 3.83 word list (CC BY-SA 4.0, New & Pallier, lexique.org).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np  # noqa: E402

PASS_ABOVE = 90.0
IPA = {"R": "ʁ", "E": "ɛ", "@": "ɑ̃", "°": "ə", "§": "ɔ̃", "O": "ɔ", "Z": "ʒ", "5": "ɛ̃", "S": "ʃ", "9": "œ",
       "2": "ø", "8": "ɥ", "N": "ɲ", "G": "ŋ", "1": "œ̃"}


# ---------- data ----------

def split_of(group: str) -> str:
    """The same word family always lands in the same part, in every run."""
    n = int(hashlib.sha256(group.encode()).hexdigest(), 16) % 100
    return "train" if n < 70 else "dev" if n < 80 else "exam1" if n < 90 else "exam2"


def load(path: Path) -> tuple[list[dict], list[dict]]:
    with open(path, encoding="cp1252", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    nouns, prons = [], defaultdict(lambda: {"sounds": set(), "lemma": ""})
    for r in rows:
        word = r["1_ortho"].lower()
        if r["4_cgram"] == "NOM" and r["14_islem"] == "1" and r["5_genre"] in ("m", "f"):
            last = word.replace("-", " ").split()[-1]
            freq = float(r["7_freqlemfilms2"].replace(",", ".") or 0)
            nouns.append({"word": word, "sound": r["2_phon"], "y": r["5_genre"], "freq": freq, "part": split_of(last)})
        if word.isalpha() and r["2_phon"]:
            prons[word]["sounds"].add(r["2_phon"])
            prons[word]["lemma"] = prons[word]["lemma"] or r["3_lemme"]
    # Join spellings that share any lemma-like stem by using the lemma as the family.
    words = [{"word": w, "sounds": sorted(v["sounds"]), "part": split_of("p:" + v["lemma"])} for w, v in prons.items()]
    return nouns, words


def part(rows: list[dict], name: str) -> list[dict]:
    return [r for r in rows if r["part"] == name]


# ---------- a neural network from scratch ----------

class Net:
    """Two hidden layers, trained with Adam. Input: one-hot symbols at fixed positions."""

    def __init__(self, inputs: int, hidden: int, outputs: int, seed: int):
        rng = np.random.default_rng(seed)
        sizes = [inputs, hidden, hidden // 2, outputs]
        self.w = [rng.normal(0, math.sqrt(2 / max(1, min(a, 40))) if i == 0 else math.sqrt(2 / a), (a, b)).astype("f4")
                  for i, (a, b) in enumerate(zip(sizes, sizes[1:]))]
        self.w[-1] *= 0.1
        self.b = [np.zeros(b, "f4") for b in sizes[1:]]

    def logits(self, x):
        self.a = [x]
        for w, b in zip(self.w[:-1], self.b[:-1]):
            x = np.maximum(x @ w + b, 0)
            self.a.append(x)
        return x @ self.w[-1] + self.b[-1]

    def gradients(self, x, y):
        p = softmax(self.logits(x))
        p[np.arange(len(y)), y] -= 1
        g, gw, gb = p / len(y), [], []
        for i in range(len(self.w) - 1, -1, -1):
            gw.insert(0, self.a[i].T @ g)
            gb.insert(0, g.sum(0))
            if i:
                g = (g @ self.w[i].T) * (self.a[i] > 0)
        return gw + gb

    def fit(self, ids, width, y, epochs, seed, rate=1e-3, batch=512, drop=0.2):
        rng = np.random.default_rng(seed)
        params = self.w + self.b
        m, v, step = [np.zeros_like(p) for p in params], [np.zeros_like(p) for p in params], 0
        total = epochs * math.ceil(len(y) / batch)
        for _ in range(epochs):
            order = rng.permutation(len(y))
            for s in range(0, len(y), batch):
                pick = order[s:s + batch]
                x = onehot(ids[pick], width)
                x *= rng.random(x.shape, "f4") >= drop
                grads = self.gradients(x, y[pick])
                step += 1
                lr = rate * (1 - step / (total + 1))
                for q, grad, mm, vv in zip(params, grads, m, v):
                    mm += 0.1 * (grad - mm)
                    vv += 0.001 * (grad * grad - vv)
                    q -= lr * (mm / (1 - 0.9 ** step)) / (np.sqrt(vv / (1 - 0.999 ** step)) + 1e-8)

    def prob(self, ids, width):
        return np.concatenate([softmax(self.logits(onehot(ids[s:s + 4096], width))) for s in range(0, len(ids), 4096)])


def onehot(ids, width):
    n, k = ids.shape
    x = np.zeros((n, k * width), "f4")
    x[np.arange(n)[:, None], np.arange(k) * width + ids] = 1
    return x


def softmax(z):
    e = np.exp(z - z.max(1, keepdims=True))
    return e / e.sum(1, keepdims=True)


# ---------- gender specialists ----------

def endings(text: str, longest: int = 6) -> list[str]:
    return [text[-n:] for n in range(1, min(longest, len(text)) + 1)]


class EndingCount:
    """Look at the longest ending seen often enough in training."""

    def __init__(self, longest=6, least=4):
        self.longest, self.least = longest, least

    def fit(self, rows, seed=0):
        self.c = defaultdict(Counter)
        for r in rows:
            for e in ["", *endings(r["word"], self.longest)]:
                self.c[e][r["y"]] += 1
        return self

    def fem(self, rows):
        out = []
        for r in rows:
            for e in reversed(["", *endings(r["word"], self.longest)]):
                if sum(self.c[e].values()) >= self.least:
                    out.append((self.c[e]["f"] + .5) / (sum(self.c[e].values()) + 1))
                    break
        return np.array(out)


class Logistic:
    """Weighs every ending, by spelling, by sound, or both."""

    def __init__(self, use="spelling"):
        self.use = use

    def feats(self, r):
        f = ["s" + e for e in endings(r["word"])] + ["n" + str(min(len(r["word"]), 12))] if self.use != "sound" else []
        return f + (["p" + e for e in endings(r["sound"])] if self.use != "spelling" else []) + ["bias"]

    def fit(self, rows, seed=0, epochs=12):
        rng, self.w = np.random.default_rng(seed), defaultdict(float)
        data = [(self.feats(r), r["y"] == "f") for r in rows]
        for e in range(epochs):
            rate = 0.3 / (1 + e)
            for i in rng.permutation(len(data)):
                f, y = data[i]
                err = y - 1 / (1 + math.exp(-max(-30, min(30, sum(self.w[k] for k in f)))))
                for k in f:
                    self.w[k] += rate * (err - 0.002 * self.w[k])
        return self

    def fem(self, rows):
        return np.array([1 / (1 + math.exp(-max(-30, min(30, sum(self.w.get(k, 0) for k in self.feats(r)))))) for r in rows])


class GenderNet:
    def __init__(self, use="spelling", hidden=256, epochs=14, copies=1):
        self.use, self.hidden, self.epochs, self.copies = use, hidden, epochs, copies

    def ids(self, rows):
        def tail(text, n):
            return [self.v.get(c, 0) for c in ("\0" * n + text)[-n:]]
        return np.array([(tail(r["word"], 12) if self.use != "sound" else [])
                         + (tail("".join("~" + c for c in r["sound"])[-20:], 20)
                            if self.use != "spelling" else []) for r in rows])

    def fit(self, rows, seed=0):
        chars = sorted({c for r in rows for c in r["word"] + r["sound"] + "~"})
        self.v = {c: i + 1 for i, c in enumerate(chars)}
        ids, y = self.ids(rows), np.array([r["y"] == "f" for r in rows], int)
        self.nets = []
        for k in range(self.copies):
            net = Net(ids.shape[1] * (len(self.v) + 1), self.hidden, 2, seed + k)
            net.fit(ids, len(self.v) + 1, y, self.epochs, seed + k)
            self.nets.append(net)
        return self

    def fem(self, rows):
        return np.mean([n.prob(self.ids(rows), len(self.v) + 1)[:, 1] for n in self.nets], 0)


class Panel:
    """Several specialists vote with their probabilities."""

    def __init__(self, *members):
        self.members = members

    def fit(self, rows, seed=0):
        for m in self.members:
            m.fit(rows, seed)
        return self

    def fem(self, rows):
        return np.mean([m.fem(rows) for m in self.members], 0)


def gender_right(model, rows) -> np.ndarray:
    return (model.fem(rows) > .5) == np.array([r["y"] == "f" for r in rows])


# ---------- pronunciation specialists ----------

def align(pairs, table):
    """Split each word's sounds over its letters: 0, 1 or 2 sounds per letter (best path)."""
    out = []
    for word, sound in pairs:
        n, m = len(word), len(sound)
        best = [[(-1e9, 0)] * (m + 1) for _ in range(n + 1)]
        best[0][0] = (0.0, 0)
        for i in range(n):
            t = table.get(word[i], {})
            for j in range(m + 1):
                here = best[i][j][0]
                if here < -1e8:
                    continue
                for k in range(0, min(2, m - j) + 1):
                    s = here + t.get(sound[j:j + k], -12.0 - 2 * k)
                    if s > best[i + 1][j + k][0]:
                        best[i + 1][j + k] = (s, k)
        if best[n][m][0] < -1e8:
            continue
        parts, j = [], m
        for i in range(n, 0, -1):
            k = best[i][j][1]
            parts.append(sound[j - k:j])
            j -= k
        out.append((word, parts[::-1]))
    return out


def learn_table(aligned):
    c = defaultdict(Counter)
    for word, parts in aligned:
        for a, p in zip(word, parts):
            c[a][p] += 1
    return {a: {p: math.log(n / sum(t.values())) for p, n in t.items()} for a, t in c.items()}


def aligned_words(rows):
    pairs = [(r["word"], r["sounds"][0]) for r in rows]
    # Start from letters and sounds that sit at similar places in the word.
    c = defaultdict(Counter)
    for w, s in pairs[::5]:
        for i, a in enumerate(w):
            j = round(i * (len(s) - 1) / max(1, len(w) - 1)) if s else 0
            for d in (-1, 0, 1):
                if 0 <= j + d < len(s):
                    c[a][s[j + d]] += 1
            c[a][""] += 1
    table = {a: {p: math.log(n / sum(t.values())) for p, n in t.items()} for a, t in c.items()}
    for _ in range(4):
        table = learn_table(align(pairs[::5], table))
    return align(pairs, table)


class LetterTable:
    """Most common sound for a letter, given its neighbours when they were seen before."""

    def __init__(self, reach=0):
        self.reach = reach

    def fit(self, data, seed=0):
        self.c = defaultdict(Counter)
        for word, parts in data:
            w = "#" * 4 + word + "#" * 4
            for i, p in enumerate(parts):
                for r in range(self.reach + 1):
                    self.c[w[i + 4 - r:i + 5 + r], r][p] += 1
        return self

    def say(self, words):
        out = []
        for word in words:
            w, s = "#" * 4 + word + "#" * 4, ""
            for i in range(len(word)):
                for r in range(self.reach, -1, -1):
                    t = self.c.get((w[i + 4 - r:i + 5 + r], r))
                    if t:
                        s += t.most_common(1)[0][0]
                        break
            out.append(s)
        return out


class SoundNet:
    def __init__(self, reach=4, hidden=384, epochs=5):
        self.reach, self.hidden, self.epochs = reach, hidden, epochs

    def ids(self, words):
        pad = "#" * self.reach
        return np.array([[self.v.get(c, 0) for c in (pad + w + pad)[i:i + 2 * self.reach + 1]] for w in words for i in range(len(w))])

    def fit(self, data, seed=0):
        self.v = {c: i + 1 for i, c in enumerate(sorted({c for w, _ in data for c in w} | {"#"}))}
        self.out = [p for p, n in Counter(p for _, ps in data for p in ps).most_common() if n > 2]
        where = {p: i for i, p in enumerate(self.out)}
        keep = [(w, ps) for w, ps in data if all(p in where for p in ps)]
        ids, y = self.ids([w for w, _ in keep]), np.array([where[p] for _, ps in keep for p in ps])
        self.net = Net(ids.shape[1] * (len(self.v) + 1), self.hidden, len(self.out), seed)
        self.net.fit(ids, len(self.v) + 1, y, self.epochs, seed, batch=1024, drop=0.0, rate=2e-3)
        return self

    def say(self, words):
        best = self.net.prob(self.ids(words), len(self.v) + 1).argmax(1)
        out, at = [], 0
        for w in words:
            out.append("".join(self.out[k] for k in best[at:at + len(w)]))
            at += len(w)
        return out


def sound_right(model, rows) -> np.ndarray:
    return np.array([s in r["sounds"] for s, r in zip(model.say([r["word"] for r in rows]), rows)])


def quebec_ipa(code: str) -> str:
    """Lexique gives a European norm. Add the two best-known Québec rules."""
    out = []
    for i, c in enumerate(code):
        after = code[i + 1:i + 2]
        rest = code[i + 1:]
        if c in "td" and after and after in "iyj8":
            out.append("t͡s" if c == "t" else "d͡z")
        elif c in "iyu" and rest and not set(rest) & set("aeiouyEO@°§5921") and rest[0] not in "vzZRj" and rest not in ("vR",):
            out.append({"i": "ɪ", "y": "ʏ", "u": "ʊ"}[c])
        else:
            out.append(IPA.get(c, c))
    return "[" + "".join(out) + "]"


# ---------- exams ----------

GENDER = {
    "G1 Last letter": lambda: EndingCount(1), "G2 Longest ending": lambda: EndingCount(6),
    "G3 Sound weigher": lambda: Logistic("sound"), "G4 Spelling weigher": lambda: Logistic("spelling"),
    "G5 Neural speller": lambda: GenderNet("spelling"), "G6 Neural listener": lambda: GenderNet("sound"),
    "G7 Spelling and sound weigher": lambda: Logistic("both"),
    "G8 Neural speller and listener": lambda: GenderNet("both", copies=3),
    "G9 Panel": lambda: Panel(GenderNet("both", copies=3), GenderNet("spelling", copies=3), Logistic("both"))}
SOUND = {
    "P1 One letter": lambda: LetterTable(0), "P2 Neighbour table": lambda: LetterTable(3),
    "P3 Short-sighted net": lambda: SoundNet(1, 256, 3), "P4 Wide net": lambda: SoundNet(4, 384, 5),
    "P5 Wider net": lambda: SoundNet(6, 512, 7)}


def interval(right: int, total: int) -> tuple[float, float]:
    """95% Wilson interval, in percent."""
    p, z = right / total, 1.96
    mid, half = p + z * z / (2 * total), z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return 100 * (mid - half) / (1 + z * z / total), 100 * (mid + half) / (1 + z * z / total)


def sit(job):
    name, data, sealed, folder = job
    nouns, words = load(Path(data))
    rows = nouns if name in GENDER else words
    model = (GENDER | SOUND)[name]()
    train = part(rows, "train")
    model.fit(train if name in GENDER else aligned_words(train))
    check = gender_right if name in GENDER else sound_right
    right = check(model, part(rows, sealed))
    low, high = interval(int(right.sum()), len(right))
    import pickle
    (Path(folder) / f"{name.split()[0]}.model").write_bytes(pickle.dumps(model))
    score = 100 * right.mean()
    return {"name": name, "skill": "gender" if name in GENDER else "pronunciation", "exam": sealed, "words": len(right),
            "practice": round(100 * check(model, part(rows, "dev")).mean(), 2), "score": round(score, 2),
            "low": round(low, 2), "high": round(high, 2), "passed": bool(score > PASS_ABOVE)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["exam", "ask"])
    p.add_argument("items", nargs="+", help="exam: specialist numbers such as G1 P2; ask: French nouns")
    p.add_argument("--data", default="lexique383.tsv")
    p.add_argument("--exam", default="exam1", choices=["exam1", "exam2"])
    p.add_argument("--folder", default=".")
    p.add_argument("--gender", default="G9")
    p.add_argument("--sound", default="P5")
    a = p.parse_args()
    if a.action == "exam":
        names = [n for n in GENDER | SOUND if n.split()[0] in a.items]
        book = Path(a.folder) / "model-exams.json"
        with ProcessPoolExecutor(max_workers=3) as pool:
            for r in pool.map(sit, [(n, a.data, a.exam, a.folder) for n in names]):
                past = json.loads(book.read_text()) if book.exists() else []
                if any(x["name"] == r["name"] for x in past):
                    print(f"{r['name']} already sat an exam. The first score stands.")
                    continue
                book.write_text(json.dumps(past + [r], ensure_ascii=False, indent=1))
                print(f"{r['name']}: {r['score']}% on {r['words']} hidden words -> {'PASSED' if r['passed'] else 'REMOVED'}", flush=True)
        return
    import pickle  # only open model files you trained yourself: a pickle can run code
    g, s = (pickle.loads((Path(a.folder) / f"{n}.model").read_bytes()) for n in (a.gender, a.sound))
    for word in a.items:
        sound = s.say([word.lower()])[0]
        f = g.fem([{"word": word.lower(), "sound": sound}])[0]
        print(f"{'une' if f > .5 else 'un'} {word} ({max(f, 1 - f):.0%} sure) {quebec_ipa(sound)}")


if __name__ == "__main__":
    main()
