"""Director's exam room: each PhD candidate sits full TCF-style papers that have no answer key.

    python3 scripts/tcf.py --papers DIR --sets 1 2 3 --state academy_state.json --out DIR --model NAME

Candidates get only the question paper. They work alone and never see each other's answers. Nothing is
scored here, because the papers have no key. The output is one answer file per candidate and set,
plus a comparison that shows where candidates disagree.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import academy as ac
import invigilator as inv
from classroom import art
from governance import AcademyError

PARTS = {"oral": "COMPRÉHENSION ORALE", "lecture": "COMPRÉHENSION ÉCRITE", "ecrit": "PRODUCTION ÉCRITE", "parole": "PRODUCTION ORALE"}
TITLES = {"oral": "Listening", "lecture": "Reading", "ecrit": "Writing", "parole": "Speaking"}


def split_paper(text: str) -> dict:
    """The four parts, found by their headings."""
    at = {}
    for key, title in PARTS.items():
        found = re.search(rf"^#+ [\d. ]*{title}\b.*$", text, re.M | re.I)
        if not found:
            raise AcademyError(f"no heading for {title}")
        at[key] = found.start()
    order = sorted(at, key=at.get)
    return {k: text[at[k]:(at[order[i + 1]] if i + 1 < len(order) else len(text))].strip() for i, k in enumerate(order)}


def questions(part: str) -> dict:
    """{number: (question, {letter: choice})}. Stops if the paper is not 39 questions with four choices."""
    out, n = {}, None
    for line in part.splitlines():
        if m := re.match(r"\*\*(\d+)\.(.*)", line):
            n = int(m[1])
            out[n] = (m[2].replace("**", "").strip(), {})
        elif n and (m := re.match(r"(?:- )?([A-D])\. (.*)", line)):
            out[n][1][m[1]] = m[2].strip()
        elif line.startswith("#"):
            n = None
    if sorted(out) != list(range(1, 40)) or any(set(c) != set("ABCD") for _, c in out.values()):
        raise AcademyError("the paper does not have 39 questions with choices A to D")
    return out


def words(text: str) -> int:
    """TCF counting: a word is whatever stands between two spaces. Lone punctuation does not count."""
    return sum(bool(re.search(r"\w", w)) for w in text.split())


def limits(part: str) -> list[tuple[int, int]]:
    return [(int(a), int(b)) for a, b in re.findall(r"^#+ Tâche \d.*?(\d+) à (\d+) mots", part, re.M)]


def tasks(text: str) -> list[str]:
    return [t.strip() for t in re.split(r"^=== ?TÂCHE \d ?===\s*$", text, flags=re.M)[1:]]


def sit(t: dict, paper: dict, key: str, ask, model: str) -> dict:
    role = art(f"{t['name']}, spécialiste de {t['field']}. Tu passes un examen de français de niveau doctoral.",
               "Réponds à cette partie de l'épreuve, seul ou seule et sans aide.",
               ["Appuie-toi seulement sur les documents de l'épreuve.", "Il n'y a pas de corrigé. N'en invente pas et n'attribue aucune note.",
                "Écris en français soutenu et soigné.",
                "Un surveillant ou une surveillante contrôle la salle: aucune aide, aucun outil, aucune copie."])
    if key in ("oral", "lecture"):
        user = (paper[key] + "\n\nLis chaque document une fois, puis réponds aux 39 questions. Décide par ta propre réflexion. Écris 39 lignes exactement, "
                "au format « 1: A | raison ». La raison, en 25 mots au plus et dans tes propres mots, dit ce qui t'a convaincu ou convaincue dans le document, "
                "ou ce qui te fait hésiter.")
        for attempt in (1, 2):
            got = {int(n): (a, why.strip()) for n, a, why in re.findall(r"^\W*(\d+)\s*[:.]\s*\**([A-D])\**\s*\|(.+)$", ask(role, user, model), re.M)}
            if sorted(got) == list(range(1, 40)):
                return {"answers": {str(n): got[n][0] for n in range(1, 40)}, "reasons": {str(n): got[n][1] for n in range(1, 40)}, "tries": attempt}
        raise AcademyError("the answer sheet was incomplete twice")
    user = (paper[key] + "\n\nFais les trois tâches. Développe tes propres idées: choisis un sujet, des exemples et une position que ta spécialité et ton "
            "jugement te dictent, et évite les formules toutes faites. Avant chaque texte, écris une ligne « === TÂCHE 1 === » (puis 2 et 3). "
            "N'ajoute ni titre ni commentaire.")
    ranges = limits(paper[key]) if key == "ecrit" else []
    if key == "ecrit" and len(ranges) != 3:
        raise AcademyError("the paper does not give three word limits")
    if key == "ecrit":
        user += " Respecte les limites de mots. Un mot est ce qui se trouve entre deux espaces."
    else:
        user += (" Écris exactement ce que tu dirais à voix haute, à environ 130 mots par minute de parole, pour la durée indiquée. Si la tâche prévoit des "
                 "questions de l'examinateur, note-les « Examinateur : » et réponds-y après « Candidat : » ou « Candidate : ».")
    ask_now = user
    for tries in range(1, 5):
        done = tasks(ask(role, ask_now, model))
        bad = [] if len(done) == 3 and all(done) else ["il faut trois tâches, chacune après sa ligne === TÂCHE n ==="]
        bad += [f"tâche {i + 1}: {words(x)} mots au lieu de {a} à {b}" for i, (x, (a, b)) in enumerate(zip(done, ranges)) if not a <= words(x) <= b]
        if not bad:
            return {"texts": done, "tries": tries}
        ask_now = user + "\n\nTa version précédente:\n" + "\n\n".join(f"=== TÂCHE {i + 1} ===\n{x}" for i, x in enumerate(done)) + "\n\nÀ corriger: " + "; ".join(bad)
    raise AcademyError("the texts missed the word limits four times: " + "; ".join(bad))


def answer_file(t: dict, n: int, paper: dict, got: dict) -> str:
    out = [f"# Set {n}: {t['name']}", "", f"Candidate {t['id']}, {t['field']}", "", "## Ready to submit", ""]
    for key in ("oral", "lecture"):
        out += [f"Set {n} {TITLES[key]}: " + " ".join(q + a for q, a in got[key]["answers"].items()), ""]
    for key in ("oral", "lecture"):
        out += [f"## {TITLES[key]}: answers in full", ""]
        out += [f"{q}. {text}  \n   **{got[key]['answers'][str(q)]}.** {choices[got[key]['answers'][str(q)]]}  \n   *Why:* {got[key]['reasons'][str(q)]}" for q, (text, choices) in questions(paper[key]).items()]
        out.append("")
    for key in ("ecrit", "parole"):
        out += [f"## {TITLES[key]}" + (" (written script, no recording)" if key == "parole" else ""), ""]
        for i, x in enumerate(got[key]["texts"]):
            out += [f"### Task {i + 1} ({words(x)} words)", "", x, ""]
    return "\n".join(out)


def comparison(people: list, papers: dict, room: dict) -> tuple[str, int]:
    out, split = ["# Where the candidates disagree", "", "The papers have no answer key, so this shows agreement, not correctness."], 0
    for n, paper in papers.items():
        for key in ("oral", "lecture"):
            for q, (text, choices) in questions(paper[key]).items():
                votes = {t["id"]: room[f"{t['id']}-{n}-{key}"]["answers"][str(q)] for t in people}
                if len(set(votes.values())) > 1:
                    split += 1
                    out += ["", f"## Set {n} {TITLES[key]}, question {q}", "", text, ""]
                    out += [f"- **{a}** ({', '.join(i for i, v in votes.items() if v == a)}): {choices[a]}" for a, _ in collections.Counter(votes.values()).most_common()]
    if not split:
        out += ["", "All candidates gave the same answer to every question. Related AI models can share the same mistakes, so this does not prove the answers are right."]
    return "\n".join(out) + "\n", split


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--papers", type=Path, required=True, help="folder with set1.md, set2.md, ...")
    p.add_argument("--sets", type=int, nargs="+", default=[1, 2, 3])
    p.add_argument("--state", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--models", nargs=6, required=True, help="one model for each seat T1 to T6; use six different ones that passed the PhD exam")
    p.add_argument("--workers", type=int, default=8)
    a = p.parse_args()
    cfg = ac.load_config()
    ac.load_state(a.state, cfg)  # also puts the current faculty in their seats
    people, failures = cfg["teachers"], 0
    for t, model in zip(people, a.models):
        t["model"] = model
    papers = {n: split_paper((a.papers / f"set{n}.md").read_text(encoding="utf-8")) for n in a.sets}
    for paper in papers.values():
        questions(paper["oral"]), questions(paper["lecture"]), limits(paper["ecrit"])
    a.out.mkdir(parents=True, exist_ok=True)
    saved = a.out / "answers.json"
    room = json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else {}
    watch = a.out / "invigilator-log.json"
    guard = inv.Invigilator(papers, json.loads(watch.read_text(encoding="utf-8")) if watch.exists() else [])
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        jobs = {pool.submit(sit, t, papers[n], key, guard.room(t["id"], n, key, papers[n][key]), t["model"]): f"{t['id']}-{n}-{key}"
                for n in papers for t in people for key in PARTS if f"{t['id']}-{n}-{key}" not in room}
        for job in as_completed(jobs):
            try:
                got = job.result()
                room[jobs[job]] = {**got, "seal": inv.seal(got)}
            except AcademyError as err:
                failures += 1
                print(f"{jobs[job]}: NOT DONE, technical problem ({err})", flush=True)
                continue
            with guard.lock:
                watch.write_text(json.dumps(guard.log, ensure_ascii=False, indent=1), encoding="utf-8")
            saved.write_text(json.dumps(room, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"{jobs[job]}: done ({len(room)}/{len(papers) * len(people) * 4})", flush=True)
    with guard.lock:
        watch.write_text(json.dumps(guard.log, ensure_ascii=False, indent=1), encoding="utf-8")
    if failures:
        return 1
    text, problems, similar = inv.report(people, papers, room, guard)
    (a.out / "INVIGILATOR_REPORT.md").write_text(text, encoding="utf-8")
    print("Invigilator: " + ("; ".join(problems) or "no rule was broken") + f". Similar wording to review: {len(similar)} pairs.")
    for n, paper in papers.items():
        for t in people:
            name = f"{t['id']}_{t['name'].replace(' ', '_')}.md"
            (a.out / f"Set_{n}").mkdir(exist_ok=True)
            (a.out / f"Set_{n}" / name).write_text(answer_file(t, n, paper, {k: room[f"{t['id']}-{n}-{k}"] for k in PARTS}), encoding="utf-8")
    text, split = comparison(people, papers, room)
    (a.out / "DISAGREEMENTS.md").write_text(text, encoding="utf-8")
    print(f"All sittings done. Candidates disagree on {split} of {78 * len(papers)} questions.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
