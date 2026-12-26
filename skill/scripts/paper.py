"""Write the research report from the saved results, so every number comes from the data."""
import json
import math
import sys
from pathlib import Path

folder = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
f, first, p, exams = (json.loads((folder / n).read_text()) for n in
                      ("findings.json", "findings-first-method.json", "predictions.json", "model-exams.json"))
rep, odd = (json.loads((folder / n).read_text()) for n in ("repeat-splits.json", "exceptions.json"))
A, n1 = f["answers"], f["common_words"]
n2 = f["unseen"] - n1
x1, x2 = f["common_right"], f["rare_right"]
pool = (x1 + x2) / (n1 + n2)
z = (x1 / n1 - x2 / n2) / math.sqrt(pool * (1 - pool) * (1 / n1 + 1 / n2))
prob = math.erfc(abs(z) / math.sqrt(2))
short = {"1": "Nouns covered by a reliable ending", "2": "Accuracy from spelling", "3": "Accuracy from sound",
         "4": "Accuracy on common nouns", "5": "Accuracy on rarer nouns", "6": "Accuracy after only 500 nouns",
         "7": "Accuracy with 20 endings"}
gaps = [r["rare"] - r["common"] for r in rep]


def span(k):
    v = [r["acc"][k] for r in rep]
    return f"{min(v):.0f} to {max(v):.0f}%"


out = ["# *Le* or *la*? How much French gender can a learner get from the end of the word", "",
       "*Research by the six PhD-level AI teachers and their trained models. Not peer-reviewed by humans.*", "", "## Summary", "",
       f"- **Five endings give {span('5')} accuracy on nouns never seen before**, in five separate random splits. The same five won "
       f"every time. Always saying \"masculine\" gives about {f['always_masculine']:.0f}%.",
       f"- Twenty endings give only a little more: {span('20')}.",
       f"- Spelling helps more than sound: {A['2']}% against {A['3']}%.",
       f"- The most common nouns are slightly harder ({A['4']}%) than rarer ones ({A['5']}%, p = {prob:.2f}). The same direction appeared in "
       f"all five random splits, by {min(gaps):.1f} to {max(gaps):.1f} points. The splits overlap, so this is support, not proof.",
       f"- A program that studies 500 nouns already reaches {A['6']}%. Going from 500 to {max(map(int, f['curve'])):,} adds only {A['2'] - A['6']:.1f} points.",
       "", "## The five endings", "", "| Ending | Say | Examples |", "|---|---|---|",
       "| -ion | *la* | la nation, la question |", "| -té | *la* | la beauté, la santé |", "| -ge | *le* | le voyage, le fromage |",
       "| -me | *le* | le problème, le système |", "| any other -e | *la* | la table, la voiture |",
       "| anything else | *le* | le chat, le bureau |", "",
       "The most common nouns that break these rules, to learn one by one (one vulgar word left out): "
       + ", ".join(f"*{w['word']}* ({w['gender']}.)" for w in odd if w["word"] != "putain") + ".", "",
       "**A suggestion for teachers, not a proven method:** teach these five endings early, and teach the exceptions with *un* or *une*. "
       "No learners were tested, so this still needs a trial in a real class.", "",
       "## All 20 endings", "", "The longest ending wins: *-ge* (masculine) beats *-e* (feminine). All other nouns: say masculine. "
       f"This list was chosen on the main training set and scored {A['7']}%. Many of the later endings cover few nouns.", "",
       "| Ending | Gender | Unseen nouns | Right |", "|---|---|---|---|"]
out += [f"| -{e} | {'feminine' if v['gender'] == 'f' else 'masculine'} | {v['nouns']:,} | "
        f"{'-' if v['right'] is None else str(v['right']) + '%'}{' (weak)' if (v['right'] or 0) < 70 or v['nouns'] < 10 else ''} |"
        for e, v in f["twenty"].items()]
out += ["", "## Trained models and their exams", "", "Each model learned from zero on 70% of the words and sat one exam on words it had "
        "never seen. More than 90% passes. Replacements sat a second, unused exam.", "",
        "| Model | Skill | Exam | Hidden words | Score | Likely range (95%) | Result |", "|---|---|---|---|---|---|---|"]
out += [f"| {r['name']} | {r['skill']} | {r['exam'][-1]} | {r['words']:,} | {r['score']}% | {r['low']} to {r['high']} | "
        f"{'Passed' if r['passed'] else 'Removed'} |" for r in exams]
close = [r["name"] for r in exams if r["passed"] and r["low"] <= 90.5]
if close:
    out += ["", f"{', '.join(close)}: only just passed. The low end of the likely range is at or near 90%, so another exam could go the other way. The ranges treat words as independent. Related word forms are not, so the true ranges are somewhat wider."]
out += ["", "For comparison, a 2021 study reported 92.5% for its best spelling-only gender model and 94.0% when meaning was added. "
        "It used other data, so the scores are not directly comparable.", "",
        "## Predictions made before the experiments", "", f"Locked {p['locked_at'][:16].replace('T', ' ')} UTC.", "",
        "| Question | Result | " + " | ".join(r["id"] for r in p["rows"]) + " |", "|---|---|" + "---|" * len(p["rows"])]
out += [f"| {short[k]} | **{v}%** | " + " | ".join(f"{r['predictions'][k]:g}" for r in p["rows"]) + " |" for k, v in A.items()]
out += ["", "Average miss, in points: " + "; ".join(f"{n} {v}" for n, v in f["prediction_error"].items()) + ".", "",
        "All six were right that spelling beats sound and that common nouns are harder. All six expected 500 nouns to teach much less "
        "than they did. The 20-ending row is not a clean test: the first method gave "
        f"{first['answers']['7']}%, below every prediction, and the corrected one is above every prediction.", "", "## Compared with earlier research", "",
        f"Lyster (2006) found that 80% of masculine and 81% of feminine nouns follow a reliable ending. Here the figures are "
        f"{f['rule_share']['m']}% and {f['rule_share']['f']}%. The masculine figure is close. The feminine one is lower. "
        f"The word lists differ (Lyster used 9,961 nouns from *Le Robert Junior Illustré*), and these {f['rule_count']} rules were found by a "
        "program and tested on unseen nouns, so this does not show that the earlier figure was wrong. "
        f"These figures count nouns whose ending gives the right answer. The {A['1']}% in the table above counts all nouns that have a "
        f"reliable ending, including the {100 - f['rule_accuracy']:.1f}% of them where the rule turns out wrong.", "", "## Method and limits", "",
        "- Data: Lexique 3.83 (New & Pallier, CC BY-SA 4.0), 27,372 nouns with one gender and 121,054 spellings with their pronunciation.",
        "- Compound nouns that share a last part stay together, and so do forms of the same verb or noun in the pronunciation data. "
        "Words from one family, such as *porter* and *porteur*, can still be split.",
        f"- **One method was corrected after the first run.** The first way of choosing 20 endings could only pick feminine ones and gave "
        f"{first['answers']['7']}%. The corrected way gives {A['7']}%. The predictions were already locked. The five-split repeat was then done with "
        "the corrected method, but it reuses the same word list, so a test on another word list is still needed.",
        "- The experiments used the same hidden nouns as the exams. No experiment was used to choose or tune a model.",
        "- Lexique gives European pronunciation. The Québec sounds are added by two fixed rules, not learned.",
        "- These are programs, not people. A real learner forgets, and must use gender while speaking.", "", "## Sources", "",
        "- Lyster, R. (2006). Predictability in French gender attribution: A corpus analysis. *Journal of French Language Studies*.",
        "- Predicting and Explaining French Grammatical Gender (2021). SIGTYP workshop, aclanthology.org/2021.sigtyp-1.9.",
        "- Tucker, G. R. French Speakers' Skill with Grammatical Gender. PhD thesis, McGill University."]
(folder / "research-paper.md").write_text("\n".join(out) + "\n")
print("p =", round(prob, 3), "z =", round(z, 2))
