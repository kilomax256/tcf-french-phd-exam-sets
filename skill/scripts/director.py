"""The Director: writes original TEF Canada-style exams, locks up the keys, runs the sittings and marks them.

    director.py build  --exams 1 2 3 4 5 --out DIR --model NAME
    director.py sit    --exams 1 2 3 4 5 --out DIR --state academy_state.json --models M1 M2 M3 M4 M5 M6
    director.py mark   --exams 1 2 3 4 5 --out DIR --state academy_state.json --judges NAME NAME

The layout follows the format CCI Paris Ile-de-France publishes for TEF Canada. Every text and question is new.
Use models that do not sit the exam for writing and judging.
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
import invigilator as inv
from classroom import art
from governance import AcademyError
from tcf import tasks, words

PASS, TRIES = 90, 5
SCALE = ["est totalement pour.", "est pour à certaines conditions.", "est totalement contre.", "ne se prononce pas."]
FOUR = ["Le document 1", "Le document 2", "Le document 3", "Le document 4"]
# (part, first question, last question, what the documents are, fixed choices or None)
BLOCKS = [
    ("lecture", 1, 7, "7 documents courts de la vie quotidienne (affiche, carte, avis, menu, courriel, résultats de sondage...), 20 à 90 mots, une question chacun. Niveaux A1 à B1.", None),
    ("lecture", 8, 13, "6 phrases isolées avec un mot ou groupe de mots manquant, noté ________. Un document par phrase, titre « Phrase ». Les quatre choix ont la même nature grammaticale et un sens voisin, mais un seul convient. Niveaux A2 à B2.", None),
    ("lecture", 14, 17, "2 textes de 60 à 100 mots avec chacun deux mots manquants, notés ____(1)____ et ____(2)____, deux questions par texte. Un seul choix convient. Niveaux B1 à C1.", None),
    ("lecture", 18, 22, "5 séries de quatre documents numérotés 1 à 4, une question par série: trouver le document qui répond à un besoin précis. Séries 1 à 4: petites annonces ou textes courts de 25 à 45 mots. Série 5: quatre petits tableaux de données markdown qui remplacent des graphiques, à associer à une phrase d'interprétation. Niveaux B1 à B2.", FOUR),
    ("lecture", 23, 32, "5 documents administratifs ou professionnels (lettre, note de service, contrat, conditions, tribune), 100 à 180 mots, deux questions chacun, sur le but, un détail ou la position de l'auteur. Niveaux B1 à C1.", None),
    ("lecture", 33, 40, "4 articles de presse de 200 à 300 mots, deux questions chacun, sur l'idée principale et la position de l'auteur ou l'implicite. Niveaux B2 à C2.", None),
    ("oral", 1, 4, "4 conversations courtes entre deux personnes, une question chacune: « Quel dessin correspond à la conversation ? ». Chaque choix décrit un dessin en 8 à 14 mots. Niveaux A1 à A2.", None),
    ("oral", 5, 12, "4 annonces publiques puis 4 messages sur répondeur, 40 à 80 mots, une question chacun sur le but ou l'information principale. Niveaux A2 à B1.", None),
    ("oral", 13, 20, "2 micros-trottoirs. Pour chacun, une question de société posée à 4 personnes: un document par personne (8 documents), 40 à 70 mots de réponse orale naturelle. Mets la question posée au début du texte. La question d'examen est toujours « La personne interrogée... ». Niveaux B1 à B2.", SCALE),
    ("oral", 21, 30, "2 chroniques radio avec une question chacune, puis 3 interviews avec deux questions chacune, puis 1 reportage à plusieurs voix avec deux questions. 120 à 220 mots par document. Niveaux B1 à C1.", None),
    ("oral", 31, 40, "10 documents audio divers (brève, déclaration, extrait d'opinion, conférence, publicité), 70 à 130 mots, une question chacun. Niveaux B2 à C2.", None),
]
THEMES = {1: "logement, santé publique, bibliothèques, vélo en ville", 2: "travail, formation des adultes, alimentation, musées", 3: "transports, énergie, sport amateur, langues",
          4: "commerce local, technologies, voyages, bénévolat", 5: "environnement, école, vieillissement, patrimoine", 6: "colocation, services publics, cinéma, agriculture urbaine"}
HEAD = {"lecture": "COMPRÉHENSION ÉCRITE: 40 questions, 60 minutes", "oral": "COMPRÉHENSION ORALE: 40 questions, 40 minutes (chaque document s'écoute une fois; voici les transcriptions)",
        "ecrit": "EXPRESSION ÉCRITE: 2 sections, 60 minutes", "parole": "EXPRESSION ORALE: 2 sections, 15 minutes"}


C2_EXAMS = {6}
C2 = ("Niveau exigé: C2 pour TOUTES les questions, sans exception, même dans les documents courts. Remplace tout autre niveau indiqué. Langue dense, idiomatique et nuancée; implicite, ironie, concession, "
      "registres et collocations rares. La réponse demande une inférence fine: aucun mot du bon choix ne permet de la repérer directement. Chaque faux choix correspond à une lecture trop rapide.\n")


def read_json(text: str) -> dict:
    try:
        return json.loads(text[text.index("{"):text.rindex("}") + 1])
    except ValueError as err:
        raise AcademyError(f"unreadable reply: {err}") from err


def block_faults(docs: list, first: int, last: int, fixed, may_be_longest=None) -> list[str]:
    """may_be_longest: the questions where a random draw lets the right answer be the longest choice. None skips this check."""
    bad, seen = [], []
    for d in docs:
        if not str(d.get("texte", "")).strip() or not d.get("questions"):
            bad.append("un document n'a pas de texte ou de question")
        for q in d.get("questions", []):
            seen.append(q.get("numero"))
            if not q.get("question"):
                bad.append(f"question {q.get('numero')}: énoncé vide")
            if fixed:
                continue
            good, wrong = str(q.get("bon", "")).strip(), [str(w).strip() for w in q.get("faux", [])]
            if not good or len(wrong) != 3 or len({good, *wrong}) != 4 or not all(wrong):
                bad.append(f"question {q.get('numero')}: il faut un bon choix et trois faux, tous différents")
            elif len(good) > 20 and len(good) > 1.1 * max(map(len, wrong)):
                bad.append(f"question {q.get('numero')}: le bon choix est nettement plus long que les autres, équilibre les longueurs")
            elif may_be_longest is not None and len(good) > 12 and q.get("numero") not in may_be_longest and len(good) >= max(map(len, wrong)):
                bad.append(f"question {q.get('numero')}: allonge un des faux choix de deux ou trois mots, sans le rendre vrai, pour qu'il dépasse le bon")
    if seen != list(range(first, last + 1)):
        bad.append(f"les questions doivent être numérotées de {first} à {last}, dans l'ordre")
    return bad


def finish_block(docs: list, fixed, letters: dict, rng: random.Random) -> tuple[list, dict]:
    """Code, not the writer, decides where the right answer goes."""
    out, key = [], {}
    for d in docs:
        qs = []
        for q in d["questions"]:
            n = q["numero"]
            if fixed:
                choices, key[n] = list(fixed), letters[n]
            else:
                choices = [q["bon"], *q["faux"]]
                rng.shuffle(choices)
                key[n] = "ABCD"[choices.index(q["bon"])]
            qs.append({"n": n, "question": q["question"], "choices": dict(zip("ABCD", choices))})
        out.append({"title": d.get("titre", "Document"), "text": d["texte"], "questions": qs})
    return out, key


def show_block(docs: list, spoken: bool) -> str:
    lines = []
    for d in docs:
        lines += [f"### {'Enregistrement: ' if spoken else ''}{d['title']}", "", d["text"], ""]
        for q in d["questions"]:
            lines += [f"**{q['n']}. {q['question']}**", ""] + [f"- {k}. {v}" for k, v in q["choices"].items()] + [""]
    return "\n".join(lines)


def as_written(block: dict, fixed) -> str:
    """A stored block back in the writer's form, so it can be corrected instead of rewritten."""
    docs = []
    for d in block["documents"]:
        qs = []
        for q in d["questions"]:
            good = block["key"][str(q["n"])]
            qs.append({"numero": q["n"], "question": q["question"], **({} if fixed else {"bon": q["choices"][good], "faux": [v for k, v in q["choices"].items() if k != good]})})
        docs.append({"titre": d["title"], "texte": d["text"], "questions": qs})
    return json.dumps({"documents": docs}, ensure_ascii=False)


def write_block(exam: int, spec: tuple, ask, model: str, old: dict | None = None, role: str = "", intro: str = "") -> dict:
    """role and intro replace the TEF wording when another exam uses the same checks."""
    part, first, last, what, fixed = spec
    rng = random.Random(f"tef-{exam}-{part}-{first}")
    letters = {n: rng.choice("ABCD") for n in range(first, last + 1)}
    free = {n for n in letters if rng.random() < 0.25}
    role = role or art("Directeur ou directrice d'examen, spécialiste du format TEF Canada.", "Écris des documents et des questions entièrement originaux.", [
        "Ne reprends aucun texte ni aucune question d'un vrai test ou d'un livre.", "Une seule réponse est défendable, et le document la prouve.",
        "Les faux choix sont plausibles, de même longueur et de même style que le bon.", "La bonne réponse reformule le document au lieu de le copier.",
        "Pas de noms de personnes réelles. Français correct et naturel."])
    shape = ('{"documents":[{"titre":"...","texte":"...","questions":[{"numero":%d,"question":"...",%s}]}]}' %
             (first, '"justification":"..."' if fixed else '"bon":"...","faux":["...","...","..."]'))
    order = (f"Examen {exam}, {'compréhension orale (écris les transcriptions)' if part == 'oral' else 'compréhension écrite'}, questions {first} à {last}.\n{what}\nVarie les sujets. "
             f"Thèmes de cet examen: {THEMES.get(exam, 'vie quotidienne')}.\n")
    if exam in C2_EXAMS:
        order = re.sub(r" Niveaux [ABC]\d à [ABC]\d\.", "", order) + C2
    order = intro or order
    if fixed:
        order += "Les choix sont fixes: " + " ".join(f"{k}. {v}" for k, v in zip("ABCD", fixed)) + "\nRéponses imposées, à respecter: " + ", ".join(f"{n}={a}" for n, a in letters.items()) + "\n"
    order += f"Réponds seulement en JSON valide, sous cette forme:\n{shape}"
    note = ""
    for turn in range(TRIES + bool(old)):
        raw = as_written(old, fixed) if old and turn == 0 else ask(role, order + note, model)
        try:
            docs = read_json(raw).get("documents", [])
            bad = block_faults(docs, first, last, fixed, free)
        except (AcademyError, AttributeError, TypeError) as err:
            docs, bad = [], [str(err)]
        if not bad:
            done, key = finish_block(docs, fixed, letters, rng)
            said = ask("Tu vérifies un examen de français avant sa diffusion. Tu n'as pas le corrigé.", show_block(done, part == "oral") + "\n\nRéponds à chaque question, une ligne chacune, au "
                       "format « 1: A ». Si aucune réponse ou plus d'une réponse est vraiment défendable, écris « 1: ? raison ».", model)
            got = {int(n): (a, why) for n, a, why in re.findall(r"^\W*(\d+)\s*:\s*\**([A-D?])\**(.*)$", said, re.M)}
            text = {q["n"]: q["choices"] for d in done for q in d["questions"]}
            bad = [f"question {n}: un vérificateur a répondu {('« ' + text[n][got[n][0]] + ' »') if n in got and got[n][0] != '?' else 'que la question est ambiguë ' + (got[n][1] if n in got else '')}"
                   for n in key if got.get(n, ("?", ""))[0] != key[n]]
            if not bad:
                return {"part": part, "first": first, "balanced": True, "documents": done, "key": {str(n): a for n, a in key.items()}}
        note = f"\n\nTa version précédente:\n{raw}\n\nProblèmes à corriger, garde le reste: " + "; ".join(bad[:10])
    raise AcademyError("still has problems: " + "; ".join(bad[:3]))


def write_tasks(exam: int, ask, model: str) -> dict:
    """Section wording follows the published task types. The Director only invents the documents."""
    raw = ask(art("Directeur ou directrice d'examen, spécialiste du format TEF Canada.", "Invente les documents des épreuves d'expression.", ["Textes originaux.", "Sujets complexes qui permettent de montrer un niveau C2, avec nuances et arguments opposés." if exam in C2_EXAMS else "Sujets de la vie courante."]),
              f"Examen {exam}. Thèmes: {THEMES.get(exam, 'vie quotidienne')}. Réponds seulement en JSON avec quatre textes: "
              '{"debut_article":"titre et première phrase d\'un fait divers original, 25 à 45 mots","affirmation":"affirmation discutable lue dans un journal, 12 à 25 mots",'
              '"annonce_info":"annonce de 40 à 70 mots qui donne envie de téléphoner et laisse beaucoup de questions","annonce_ami":"annonce de 40 à 70 mots pour une activité à proposer à un ami"}', model)
    got = read_json(raw)
    if any(not str(got.get(k, "")).strip() for k in ("debut_article", "affirmation", "annonce_info", "annonce_ami")):
        raise AcademyError("a task document is missing")
    return {"ecrit": ("### Section A (25 minutes, 80 mots minimum)\n\nVoici le début d'un article. Écrivez la suite, en plusieurs paragraphes.\n\n> " + got["debut_article"].replace("\n", "\n> ") +
                      "\n\n### Section B (35 minutes, 200 mots minimum)\n\nVous avez lu cette affirmation dans un journal. Écrivez au journal pour donner votre point de vue, avec au moins trois arguments.\n\n> " + got["affirmation"]),
            "parole": ("### Section A (5 minutes)\n\nVous avez lu cette annonce. Vous téléphonez pour avoir plus d'informations. Posez une dizaine de questions. Registre formel (vous).\n\n> " + got["annonce_info"].replace("\n", "\n> ") +
                       "\n\n### Section B (10 minutes)\n\nVous parlez de cette annonce à un ou une amie. Présentez le document et essayez de le ou la convaincre. Registre amical (tu).\n\n> " + got["annonce_ami"].replace("\n", "\n> "))}


def paper(vault: dict, exam: int) -> dict:
    """What a candidate sees: the vault without the keys."""
    out = {}
    for part in ("lecture", "oral"):
        blocks = sorted((vault[f"{exam}-{p}-{a}"] for p, a, *_ in BLOCKS if p == part), key=lambda b: b["first"])
        out[part] = f"# {HEAD[part]}\n\n" + "\n".join(show_block(b["documents"], part == "oral") for b in blocks)
    out.update({k: f"# {HEAD[k]}\n\n{v}" for k, v in vault[f"{exam}-tasks"].items()})
    return out


def key_for(vault: dict, exam: int, part: str) -> dict:
    return {n: a for p, first, *_ in BLOCKS if p == part for n, a in vault[f"{exam}-{p}-{first}"]["key"].items()}


def sit(t: dict, text: str, part: str, ask) -> dict:
    role = art(f"{t['name']}, spécialiste de {t['field']}. Tu passes un examen de français au format TEF Canada.", "Réponds à cette partie, seul ou seule et sans aide.", [
        "Appuie-toi seulement sur les documents.", "Décide par ta propre réflexion et avec tes propres mots.", "Un surveillant contrôle la salle: aucune aide, aucun outil, aucune copie."])
    if part in ("lecture", "oral"):
        user = text + "\n\nRéponds aux 40 questions, 40 lignes exactement, au format « 1: A | raison ». La raison, en 12 mots au plus, est la tienne."
        for _ in range(2):
            got = {n: (a, why.strip()) for n, a, why in re.findall(r"^\W*(\d+)\s*[:.]\s*\**([A-D])\**\s*\|(.+)$", ask(role, user, t["model"]), re.M)}
            if sorted(map(int, got)) == list(range(1, 41)):
                return {"answers": {str(n): got[str(n)][0] for n in range(1, 41)}, "reasons": {str(n): got[str(n)][1] for n in range(1, 41)}}
        raise AcademyError("the answer sheet was incomplete twice")
    user = text + "\n\nFais les deux sections. Avant chacune, écris une ligne « === TÂCHE 1 === » puis « === TÂCHE 2 === ». N'ajoute aucun commentaire. "
    if part == "ecrit":
        user += "Respecte les minimums de mots, sans dépasser 160 mots pour A et 320 pour B. Choisis tes propres idées et exemples."
    else:
        user += ("Écris l'échange comme il se dirait à voix haute, avec « Examinateur : » et « Candidat : » ou « Candidate : ». Environ 350 mots pour A et 650 pour B. "
                 "En B, l'ami n'est pas d'accord et oppose des objections.")
    for turn in range(3):
        done = tasks(ask(role, user, t["model"]))
        if len(done) == 2 and all(done):
            short = part == "ecrit" and (words(done[0]) < 80 or words(done[1]) < 200)
            if not short or turn == 2:  # still too short on the third try: handed in as it is, for the examiners to penalise
                return {"texts": done, "too_short": short}
    raise AcademyError("the two sections were missing three times")


CRITERIA = ["consigne et contenu", "organisation et cohérence", "vocabulaire", "grammaire et orthographe", "aisance et registre"]


SCALE_TEXT = ("Tu es un correcteur ou une correctrice de français, exigeant et juste. Les copies sont anonymes. Utilise toute l'échelle: 10 = B1, 13 = B2, 16 = C1, 19 ou 20 = C2 sans faute relevée. "
              "Pénalise un texte sous le minimum de mots demandé. Cite une faute ou une faiblesse réelle par copie.")


LEVELS = ("B1", "B2", "C1", "C2")
LEVEL = ("\nAjoute à chaque copie \"niveau\": \"B1\", \"B2\", \"C1\" ou \"C2\", le niveau CECR que montre son français, jugé seul et sans comparer les copies. C2: maîtrise grammaticale constante, "
         "grande précision, nuances fines, expressions idiomatiques et connotations maîtrisées, discours fluide et bien construit. Dans le doute entre deux niveaux, donne le plus bas.")


def judge(text: str, scripts: dict, ask, model: str, criteria: list = CRITERIA, scale: str = SCALE_TEXT, order: int = 0, level: bool = False) -> dict:
    """One examiner marks the anonymous scripts against the same scale, 0 to 20 for each of five criteria. order changes who comes first.
    level=True also asks for the CEFR level the French of each script shows."""
    names = {f"Copie {i + 1}": who for i, who in enumerate(random.Random(f"{text}{order or ''}").sample(sorted(scripts), len(scripts)))}
    body = "\n\n".join(f"##### {n} (nombre de mots: {', '.join(str(words(x)) for x in scripts[who])})\n\n" + "\n\n".join(scripts[who]) for n, who in names.items())
    raw = ask(scale, f"{text}\n\n=====\n{body}\n\nNote chaque copie de 0 à 20 pour: {', '.join(criteria)}. Réponds seulement en JSON: "
              '{"Copie 1":{"notes":[0,0,0,0,0],"faiblesse":"..."}, ...}' + (LEVEL if level else ""), model)
    got = read_json(raw)
    if set(got) != set(names) or any(len(g["notes"]) != 5 or not all(0 <= float(x) <= 20 for x in g["notes"]) for g in got.values()):
        raise AcademyError("the examiner's marks were incomplete")
    if level and any(g.get("niveau") not in LEVELS for g in got.values()):
        raise AcademyError("the examiner gave no CEFR level")
    return {names[n]: {"percent": sum(map(float, g["notes"])), "notes": g["notes"], "weakness": g["faiblesse"], **({"level": g["niveau"]} if level else {})} for n, g in got.items()}


def run_jobs(jobs: dict, store: dict, save, workers: int) -> int:
    """jobs = {name: function}. Finished work is kept, so a stopped run can go on later."""
    failures, todo = 0, {k: f for k, f in jobs.items() if k not in store}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        waiting = {pool.submit(f): k for k, f in todo.items()}
        for job in as_completed(waiting):
            try:
                store[waiting[job]] = job.result()
            except (AcademyError, KeyError, TypeError, ValueError) as err:
                failures += 1
                print(f"{waiting[job]}: NOT DONE ({str(err)[:260]})", flush=True)
                save()
                if "limit" in str(err):
                    for other in waiting:
                        other.cancel()
                    print("Usage limit reached. Run the same command again after it resets.", flush=True)
                    break
                continue
            save()
            print(f"{waiting[job]}: done ({len(store)})", flush=True)
    return failures


def results(people: list, exams: list, vault: dict, room: dict, marks: dict) -> str:
    out = ["# Director's results: TEF-style exams", "", f"Pass rule, set before the exam: more than {PASS}% in reading and more than {PASS}% in listening, over all {len(exams)} exams.", "",
           "| Seat | Candidate | Reading | Listening | Writing | Speaking | Result |", "|---|---|---|---|---|---|---|"]
    detail = ["", "## Each exam (right answers out of 40)", "", "| Seat | Part | " + " | ".join(f"Exam {e}" for e in exams) + " |", "|---|---|" + "---|" * len(exams)]
    missed, total = {}, 40 * len(exams)
    for t in people:
        score = {}
        for part in ("lecture", "oral"):
            rows = []
            for e in exams:
                key, said = key_for(vault, e, part), room[f"{t['id']}-{e}-{part}"]["answers"]
                wrong = [n for n in key if said[n] != key[n]]
                rows.append(40 - len(wrong))
                for n in wrong:
                    missed.setdefault((e, part, int(n)), []).append(f"{t['id']} chose {said[n]}")
            score[part] = sum(rows)
            detail.append(f"| {t['id']} | {'Reading' if part == 'lecture' else 'Listening'} | " + " | ".join(map(str, rows)) + " |")
        given = {p: [m[t["id"]]["percent"] for k, m in marks.items() if k.split("-")[1] == p and int(k.split("-")[0]) in exams] for p in ("ecrit", "parole")}
        ok = all(100 * s > PASS * total for s in score.values())
        out.append(f"| {t['id']} | {t['name']} | {score['lecture']}/{total} ({100 * score['lecture'] / total:.1f}%) | {score['oral']}/{total} ({100 * score['oral'] / total:.1f}%) | "
                   f"{sum(given['ecrit']) / len(given['ecrit']):.0f}/100 | {sum(given['parole']) / len(given['parole']):.0f}/100 | {'PASS' if ok else 'FAIL'} |")
    short = [f"- {t['id']}, exam {e}: {' and '.join(str(words(x)) for x in room[f'{t['id']}-{e}-ecrit']['texts'])} words" for t in people for e in exams if room[f"{t['id']}-{e}-ecrit"].get("too_short")]
    out += detail + ["", "## Writing below the minimum length (80 and 200 words)", ""] + (short or ["None."]) + ["", "## Questions someone missed", ""]
    out += [f"- Exam {e}, {'reading' if p == 'lecture' else 'listening'} {n} (key {key_for(vault, e, p)[str(n)]}): {', '.join(who)}" for (e, p, n), who in sorted(missed.items())] or ["None."]
    return "\n".join(out) + "\n"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=["build", "sit", "mark"])
    p.add_argument("--exams", type=int, nargs="+", default=[1, 2, 3, 4, 5])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--state", type=Path)
    p.add_argument("--model")
    p.add_argument("--models", nargs=6)
    p.add_argument("--judges", nargs=2)
    p.add_argument("--workers", type=int, default=8)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)

    def load(name):
        f = a.out / name
        return (json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}), lambda data: f.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    vault, keep = load("DIRECTOR_ONLY_vault.json")
    if a.action == "build":
        drafts = {k: vault.pop(k) for k in list(vault) if not k.endswith("-tasks") and not vault[k].get("balanced")}
        jobs = {f"{e}-{b[0]}-{b[1]}": (lambda e=e, b=b: write_block(e, b, ac.chat, a.model, drafts.get(f"{e}-{b[0]}-{b[1]}"))) for e in a.exams for b in BLOCKS}
        jobs.update({f"{e}-tasks": (lambda e=e: write_tasks(e, ac.chat, a.model)) for e in a.exams})
        failures = run_jobs(jobs, vault, lambda: keep(vault), a.workers)
        for e in a.exams:
            if all(k in vault for k in jobs if k.startswith(f"{e}-")):
                (a.out / f"TEF_Exam_{e}.md").write_text(f"# TEF Canada-style practice exam {e}\n\nOriginal material. No answer key inside.\n\n" + "\n\n".join(paper(vault, e).values()), encoding="utf-8")
        return 1 if failures else 0
    cfg = ac.load_config()
    ac.load_state(a.state, cfg)
    people, (room, keep_room), (marks, keep_marks) = cfg["teachers"], load("answers.json"), load("marks.json")
    papers = {e: paper(vault, e) for e in a.exams}
    if a.action == "sit":
        for t, m in zip(people, a.models):
            t["model"] = m
        log, keep_log = load("invigilator-log.json")
        guard = inv.Invigilator(papers, log or [])

        def one(t, e, part):
            got = sit(t, papers[e][part], part, guard.room(t["id"], e, part, papers[e][part]))
            return {**got, "seal": inv.seal(got)}

        def save():
            keep_room(room)
            with guard.lock:
                keep_log(guard.log)
        if run_jobs({f"{t['id']}-{e}-{part}": (lambda t=t, e=e, part=part: one(t, e, part)) for e in a.exams for t in people for part in papers[e]}, room, save, a.workers):
            return 1
        text, problems, similar = inv.report(people, papers, room, guard)
        (a.out / "INVIGILATOR_REPORT.md").write_text(text, encoding="utf-8")
        print("Invigilator:", "; ".join(problems) or "no rule was broken", f"Similar wording to review: {len(similar)} pairs.")
        return 1 if problems else 0
    jobs = {f"{e}-{part}-{i}": (lambda e=e, part=part, m=m: judge(papers[e][part], {t["id"]: room[f"{t['id']}-{e}-{part}"]["texts"] for t in people}, ac.chat, m))
            for e in a.exams for part in ("ecrit", "parole") for i, m in enumerate(a.judges)}
    if run_jobs(jobs, marks, lambda: keep_marks(marks), a.workers):
        return 1
    (a.out / "DIRECTOR_RESULTS.md").write_text(results(people, a.exams, vault, room, marks), encoding="utf-8")
    print((a.out / "DIRECTOR_RESULTS.md").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
