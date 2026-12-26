"""Rewrite the choices of a TCF-style paper to similar lengths, so length no longer gives the answer away.

    python3 scripts/even_choices.py --papers DIR --out DIR --sets 1 2 3 --model NAME

The writer has no answer key and is told at random which choice to make longest. Letters stay in place, so an
existing key still fits. A second session compares every new choice with the original.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import academy as ac
import tcf
from governance import AcademyError

SPREAD, ROUNDS = 1.25, 10


def uneven(new: dict, longest: str) -> str:
    size = {k: len(v) for k, v in new.items()}
    if set(size) != set("ABCD") or not all(size.values()):
        return "il faut quatre choix"
    if max(size.values()) > SPREAD * min(size.values()):
        return "longueurs trop différentes: " + ", ".join(f"{k}={n}" for k, n in size.items())
    if any(n >= size[longest] for k, n in size.items() if k != longest):
        return f"{longest} doit être le plus long: " + ", ".join(f"{k}={n}" for k, n in size.items())
    return ""


def show(q: int, text: str, choices: dict) -> str:
    return f"[{q}] {text}\n" + "\n".join(f"{k}. {v}" for k, v in choices.items())


def blocks(part: str) -> list[tuple[str, dict]]:
    """Each document with its own questions."""
    every, out = tcf.questions(part), []
    for text in re.split(r"^(?=#+ (?:Enregistrement|Texte) \d)", part, flags=re.M)[1:]:
        out.append((text, {int(q): every[int(q)] for q in re.findall(r"^\*\*(\d+)\.", text, re.M)}))
    if sorted(q for _, qs in out for q in qs) != sorted(every):
        raise AcademyError("could not match every question with its document")
    return out


def rewrite(part: str, old: dict, name: str, ask, model: str) -> tuple[dict, dict]:
    rng = random.Random(name)
    longest, new = {q: rng.choice("ABCD") for q in old}, {}
    todo = {q: "" for q in old}
    writer = ("Tu révises les choix de réponse d'un examen de français de niveau doctoral. Tu n'as pas de corrigé. Récris les quatre choix de chaque question "
              "pour qu'ils aient presque la même longueur, le même style et le même degré de précision. Garde exactement le sens de chaque choix, donc une "
              "affirmation vraie reste vraie et une fausse reste fausse pour la même raison. Allonge les choix courts avec des détails cohérents avec leur sens, "
              "raccourcis les longs. N'ajoute pas de mots absolus (toujours, exclusivement) absents de l'original. Garde l'accord grammatical avec la question.")
    checker = ("Tu contrôles la révision d'un examen de français. Pour chaque question, compare chaque choix récrit avec l'original, d'après le document. Signale "
               "seulement un vrai problème: sens changé, choix faux devenu défendable, bon choix devenu faux, deux bonnes réponses, ou faute de français.")
    for _ in range(ROUNDS):
        items = "\n\n".join(show(q, *old[q]) + f"\nLe plus long: {longest[q]}" + (f"\nVersion refusée:\n" + "\n".join(f"{k}. {v}" for k, v in new[q].items()) + f"\nRaison: {why}" if why and q in new else "")
                            for q, why in todo.items())
        reply = ask(writer, f"{part}\n\n=====\nRécris les choix de ces questions. Vise à peu près le même nombre de mots pour les quatre choix. Le choix indiqué « Le plus long » a un mot de "
                    f"plus. Ne compte pas les lettres: un programme le fait et te dira quoi corriger.\n\n{items}\n\nRéponds seulement avec, pour chaque question, une ligne [numéro] puis quatre lignes A. B. C. D.", model)
        for block in re.split(r"^\W*\[(?=\d+\])", reply, flags=re.M)[1:]:
            q = int(block.split("]")[0])
            if q in todo:
                new[q] = {k: v.strip() for k, v in re.findall(r"^\W*([A-D])\. (.+)$", block, re.M)}
        faults = {q: uneven(new.get(q, {}), longest[q]) for q in todo}
        fresh = [q for q in todo if not faults[q]]
        if fresh:
            pairs = "\n\n".join(f"ORIGINAL {show(q, *old[q])}\nRÉCRIT\n" + "\n".join(f"{k}. {v}" for k, v in new[q].items()) for q in fresh)
            said = ask(checker, f"{part}\n\n=====\n{pairs}\n\nRéponds avec une ligne par problème, au format « [numéro] raison ». S'il n'y en a aucun, réponds « AUCUN ».", model)
            found = {int(n): why for n, why in re.findall(r"^\W*\[(\d+)\]\s*(.+)$", said, re.M)}
            if not found and "AUCUN" not in said:
                raise AcademyError("the checker's reply could not be read")
            faults.update({q: why for q, why in found.items() if q in fresh})
        todo = {q: why for q, why in faults.items() if why}
        if not todo:
            return new, longest
    raise AcademyError(f"{name}: questions {sorted(todo)} still have problems: {list(todo.values())[:3]}")


def replace_choices(part: str, new: dict) -> str:
    out, n = [], None
    for line in part.splitlines():
        if m := re.match(r"\*\*(\d+)\.", line):
            n = int(m[1])
        elif line.startswith("#"):
            n = None
        elif n and (m := re.match(r"((?:- )?([A-D])\. )", line)):
            line = m[1] + new[n][m[2]]
        out.append(line)
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--papers", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--sets", type=int, nargs="+", default=[1, 2, 3])
    p.add_argument("--model", required=True, help="use a model that will not sit the exam")
    p.add_argument("--workers", type=int, default=12)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    texts = {n: (a.papers / f"set{n}.md").read_text(encoding="utf-8") for n in a.sets}

    saved = a.out / "choices.json"
    done, failures = (json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else {}), 0
    parts = {(n, k): tcf.split_paper(texts[n])[k] for n in a.sets for k in ("oral", "lecture")}
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        jobs = {pool.submit(rewrite, doc, old, f"{n}-{k}-{min(old)}", ac.chat, a.model): (n, k, old)
                for (n, k), part in parts.items() for doc, old in blocks(part) if any(f"{n}-{k}-{q}" not in done for q in old)}
        for job in as_completed(jobs):
            n, k, old = jobs[job]
            try:
                new, _ = job.result()
            except AcademyError as err:
                failures += 1
                print(f"set {n} {k}, questions {min(old)}-{max(old)}: NOT DONE ({err})", flush=True)
                continue
            done.update({f"{n}-{k}-{q}": c for q, c in new.items()})
            saved.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"set {n} {k}, questions {min(old)}-{max(old)}: rewritten and checked ({len(done)}/{78 * len(a.sets)})", flush=True)
    if failures:
        return 1
    for (n, k), part in parts.items():
        texts[n] = texts[n].replace(part, replace_choices(part, {q: done[f"{n}-{k}-{q}"] for q in range(1, 40)}))
    for n, text in texts.items():
        (a.out / f"set{n}.md").write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
