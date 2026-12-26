"""Research by the PhD-level teachers: predictions first, then experiments, then an honest score."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import academy as ac
import exam as ex
import governance as gov
from classroom import art

QUESTIONS = {
    "1": "Share (%) of all nouns whose spelling ending (1 to 6 letters) predicts their gender at least 90% of the time, when rules "
         "are learned on 70% of the nouns and checked on nouns never seen.",
    "2": "Accuracy (%) on unseen nouns of a model that sees only the spelling.",
    "3": "Accuracy (%) on unseen nouns of the same kind of model that hears only the sound.",
    "4": "Accuracy (%) of the spelling model on the 10% most frequent unseen nouns (film subtitles).",
    "5": "Accuracy (%) of the spelling model on the other 90% of unseen nouns.",
    "6": "Accuracy (%) on unseen nouns when the spelling model has studied only 500 nouns.",
    "7": "Accuracy (%) on unseen nouns if a learner knows only the 20 best endings and says 'masculine' for every other noun."}


def ask_predictions(cfg, out: Path):
    if out.exists():
        raise SystemExit("Predictions are already locked.")
    body = "\n".join(f"{k}. {q}" for k, q in QUESTIONS.items())

    def one(t):
        role = art(f"{t['name']}, a PhD-level researcher in {t['field']}.", "Predict the results of an experiment before it is run. The data "
                   "are about 27,000 French nouns with one gender (Lexique 3.83; 63% masculine).", ["Think independently.",
                   "First give your main hypothesis in two sentences, in English.",
                   'Then end with one JSON object: question number → a number, like {"1": 50}.'])
        text = ac.chat(role, body, t.get("model") or "claude-code:model-a")
        got = {k: float(re.sub(r"[^\d.]", "", str(v))) for k, v in ex.parse_answers(text).items()}
        if set(got) != set(QUESTIONS):
            raise gov.AcademyError(f"{t['name']} left out a prediction")
        return {"id": t["id"], "name": t["name"], "hypothesis": text[:text.rfind("{")].replace("```json", "").strip(), "predictions": got}
    with ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(one, cfg["teachers"]))
    data = {"locked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "questions": QUESTIONS, "rows": rows}
    data["fingerprint"] = hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    print("Locked at", data["locked_at"], data["fingerprint"][:16])


def rules(train, least=10, sure=0.9):
    """The shortest endings that predict gender well enough, learned from training nouns only."""
    import lab
    seen = defaultdict(Counter)
    for r in train:
        for e in lab.endings(r["word"]):
            seen[e][r["y"]] += 1
    good = {}
    for e in sorted(seen, key=len):
        n = sum(seen[e].values())
        y, k = seen[e].most_common(1)[0]
        if n >= least and k / n >= sure and not any(e.endswith(g) for g in good):
            good[e] = (y, n, k / n)
    return good


def experiments(data: Path) -> dict:
    import numpy as np
    import lab
    nouns, _ = lab.load(data)
    train, unseen = lab.part(nouns, "train"), lab.part(nouns, "exam1") + lab.part(nouns, "exam2")
    pct = lambda ok: round(100 * float(np.mean(ok)), 1)  # noqa: E731
    good = rules(train)

    def hit(r, table):
        return next((table[e] for e in lab.endings(r["word"]) if e in table), None)
    caught = [(r, hit(r, good)) for r in unseen]
    covered = [(r, h) for r, h in caught if h]
    spell = lab.Logistic("spelling").fit(train)
    ok = lab.gender_right(spell, unseen)
    listen = lab.gender_right(lab.Logistic("sound").fit(train), unseen)
    freq = np.array([r["freq"] for r in unseen])
    top = np.argsort(-freq, kind="stable")[:len(unseen) // 10]
    common = np.zeros(len(unseen), bool)
    common[top] = True
    curve = {}
    for n in (100, 250, 500, 1000, 2000, 5000, 10000, len(train)):
        runs = [lab.gender_right(lab.Logistic("spelling").fit([train[i] for i in np.random.default_rng(s).permutation(len(train))[:n]], s),
                                 unseen).mean() for s in range(5 if n < 2000 else 2 if n < 10000 else 1)]
        curve[n] = round(100 * float(np.mean(runs)), 1)
    # Choose 20 endings one at a time. The longest known ending decides, so "-age" (m) can correct "-e" (f).
    sizes = Counter(e for r in train for e in lab.endings(r["word"]))
    pick, now = {}, {r["word"]: (0, "m") for r in train}
    for _ in range(20):
        gain = Counter()
        for r in train:
            size, said = now[r["word"]]
            for e in lab.endings(r["word"]):
                if len(e) > size and sizes[e] >= 30:
                    for y in "mf":
                        gain[e, y] += (y == r["y"]) - (said == r["y"])
        e, y = max(gain, key=gain.get)
        pick[e] = y
        for r in train:
            if r["word"].endswith(e) and len(e) > now[r["word"]][0]:
                now[r["word"]] = (len(e), y)

    def say(word):
        return next((pick[e] for e in reversed(lab.endings(word)) if e in pick), "m")
    simple = np.array([say(r["word"]) == r["y"] for r in unseen])
    pairs = Counter((bool(a), bool(b)) for a, b in zip(ok, listen))
    each = {}
    for e, y in pick.items():
        mine = [r for r in unseen if next((x for x in reversed(lab.endings(r["word"])) if x in pick), "") == e]
        each[e] = {"gender": y, "nouns": len(mine), "right": pct([r["y"] == y for r in mine]) if mine else None}
    return {"unseen": len(unseen), "answers": {
                "1": round(100 * len(covered) / len(unseen), 1), "2": pct(ok), "3": pct(listen), "4": pct(ok[common]),
                "5": pct(ok[~common]), "6": curve[500], "7": pct(simple)},
            "always_masculine": pct([r["y"] == "m" for r in unseen]),
            "rule_count": len(good), "rule_accuracy": pct([h[0] == r["y"] for r, h in covered]),
            "rule_share": {g: pct([bool(h) and h[0] == r["y"] for r, h in caught if r["y"] == g]) for g in "mf"},
            "curve": curve, "twenty": each,
            "spelling_only_right": pairs[True, False], "sound_only_right": pairs[False, True],
            "common_words": int(common.sum()), "common_right": int(ok[common].sum()), "rare_right": int(ok[~common].sum()),
            "wrong_common": [r["word"] for r, o in sorted(zip(unseen, ok), key=lambda x: -x[0]["freq"]) if not o][:25]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["predict", "run"])
    p.add_argument("--state", type=Path, default=Path("academy_state.json"))
    p.add_argument("--data", type=Path, default=Path("lexique383.tsv"))
    p.add_argument("--folder", type=Path, default=Path("."))
    a = p.parse_args()
    locked = a.folder / "predictions.json"
    if a.action == "predict":
        cfg = ac.load_config()
        ac.load_state(a.state, cfg)
        return ask_predictions(cfg, locked)
    data = json.loads(locked.read_text())
    if hashlib.sha256(json.dumps(data["rows"], sort_keys=True, ensure_ascii=False).encode()).hexdigest() != data["fingerprint"]:
        sys.exit("The predictions were changed after they were locked.")
    found = experiments(a.data)
    miss = {r["name"]: round(sum(abs(r["predictions"][k] - v) for k, v in found["answers"].items()) / len(QUESTIONS), 1) for r in data["rows"]}
    found["prediction_error"] = dict(sorted(miss.items(), key=lambda x: x[1]))
    (a.folder / "findings.json").write_text(json.dumps(found, ensure_ascii=False, indent=1))
    print(json.dumps(found, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
