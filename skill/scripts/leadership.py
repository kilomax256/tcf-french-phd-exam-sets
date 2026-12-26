"""Fill the academy's leadership posts by exam.

    leadership.py rules     --out DIR
    leadership.py director  --out DIR --state FILE --tef DIR --tcf DIR --papers DIR --judges A B
    leadership.py build     --out DIR --model NAME
    leadership.py sit       --out DIR --state FILE --models M1..M6 --masters-model NAME
    leadership.py cases     --out DIR --state FILE --models M1..M6 --masters-model NAME
    leadership.py appoint   --out DIR --state FILE --judges A B
    leadership.py retake    --out DIR --state FILE --models M1..M6 --masters-model NAME --model NAME --judges A B --round 2

Before 'director', all six PhD seats sit a new TEF-format exam (director.py) and an unused TCF set (tcf.py).
Models that write or judge never sit. Finished work is kept, so any step can be run again.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

import academy as ac
import director as d
import invigilator as inv
import tcf
from classroom import art
from governance import AcademyError

TEF_EXAM, TCF_SET, LIST, FLOOR = 6, 4, 4, 70
# (id, English name, French field, what its staff teach)
DEPTS = [
    ("D1", "Beginners (A1-A2)", "enseignement aux adultes débutants, niveaux A1 et A2", "sons, présent, passé composé et imparfait, futur, pronoms, vie quotidienne, santé, logement"),
    ("D2", "Intermediate and advanced (B1-B2)", "enseignement aux niveaux B1 et B2", "subjonctif, conditionnel et si, discours rapporté, connecteurs, relatifs composés, débats"),
    ("D3", "Reading and listening", "compréhension écrite et orale", "stratégies de lecture et d'écoute, implicite, position de l'auteur, textes et enregistrements authentiques"),
    ("D4", "Writing and grammar", "expression écrite, grammaire et orthographe", "accords du participe passé, ponctuation, cohérence, lettres, essais, correction des erreurs"),
    ("D5", "Speaking and Quebec French", "expression orale, phonétique et français québécois", "prononciation, registres, tu et vous, interaction, usages québécois et norme"),
    ("D6", "TEF and TCF preparation", "préparation aux examens et évaluation", "formats TEF Canada et TCF Canada, grilles, fidélité et validité, rétroaction, examens blancs"),
]
CASE_CRITERIA = ["exactitude des corrections de français", "qualité du plan d'enseignement", "jugement de gestion et équité", "utilisation concrète d'ART", "clarté et qualité de la langue"]
CASE_SCALE = ("Tu fais partie d'un jury de nomination. Les copies sont anonymes. Sois exigeant et juste, utilise toute l'échelle: 10 = passable, 13 = bon, 16 = très bon, 19 ou 20 = sans faiblesse relevée. "
              "Une correction de français fausse ou une erreur oubliée coûte cher. Ne récompense pas la longueur. Cite la principale faiblesse de chaque copie.")
RULES = f"""# Rules for the leadership contest

Set before anyone sat an exam.

## Director and Deputy Director

1. All six PhD candidates sit one new TEF-format exam and TCF Set {TCF_SET}, which none of them has seen.
2. Each exam's grade is the average of reading, listening, writing and speaking, each out of 100. The final grade is the average of the two exams.
3. The highest final grade becomes Director. The second highest becomes Deputy Director.
4. The Director must also have more than 90% in reading and in listening on each exam.
5. The TCF set has no official key. Two models that sit no exam answer it separately, and only questions where they agree are counted.
6. Two examiners mark writing and speaking without names, twice each, with the scripts in a different order.
7. A tie goes to the higher writing and speaking average.
8. Both posts require C2 French (see below).

## Heads of department (HODs)

1. The four other PhD candidates and all 60 master's teachers sit the same paper: 60 questions, 10 for each department.
2. Departments pick in turn, in a drawn order that reverses each round, until each has {LIST} people. Each pick is the free candidate with the best department score, then the best total, then a draw.
3. The people picked write a practical case for that department. Two examiners mark it without names.
4. Final mark: 20% department score, 20% whole paper, 60% case.
5. The best final mark becomes HOD and the next becomes deputy HOD. Below {FLOOR}, the post stays empty. A tie goes to the higher case mark.
6. PhD and master's candidates are treated the same. Nobody holds two posts.
7. HODs and deputies must show C2 French in the practical case (see below).

## C2 level

1. Every question of the new TEF-format exam and of the HOD paper is written for C2, including the short everyday documents that are easier in a real TEF. TCF Set {TCF_SET} is used as supplied.
2. With each marking, the examiner also gives the level of the French itself, judged against the C2 description of the European framework. When in doubt, they give the lower level.
3. A candidate shows C2 when at least three quarters of these verdicts say C2. Without it, they cannot hold a leadership post, whatever their marks.
4. If a post stays empty, that is reported, not hidden.

## Retakes for empty posts

Added after the first HOD result, before any retake.

1. There are at most two retakes (rounds 2 and 3). The C2 rule and the pass marks do not change.
2. Open to everyone shortlisted for a department that still has an empty post, if they hold no post.
3. The Director first coaches each candidate from their own marked case. The Director does not see the next case.
4. Each round uses a new case. Marking is as before. The first paper still counts for 40%.
5. The Deputy Director post is filled first, by the best-placed candidate from the Director contest who passes the retake. HOD posts come next, then deputies.
6. A post still empty after round 3 stays empty.
"""


def many(ask, tries: int = 3):
    """Run a marking job again if the reply cannot be read."""
    for turn in range(tries):
        try:
            return ask()
        except (KeyError, TypeError, ValueError, AcademyError) as err:
            if turn == tries - 1 or "limit" in str(err):
                raise


def shows_c2(verdicts) -> bool:
    verdicts = list(verdicts)
    return bool(verdicts) and verdicts.count("C2") >= 0.75 * len(verdicts)


def average(rows) -> float:
    rows = list(rows)
    return sum(rows) / len(rows)


def rank_directors(grades: dict, c2: dict) -> list:
    """grades = {seat: {exam: {lecture, oral, ecrit, parole}}}, all out of 100."""
    out = []
    for who, exams in grades.items():
        final = average(average(e.values()) for e in exams.values())
        out.append({"id": who, "final": final, "open": average(e[p] for e in exams.values() for p in ("ecrit", "parole")),
                    "c2": c2[who], "eligible": c2[who] and all(e[p] > 90 for e in exams.values() for p in ("lecture", "oral")), "exams": exams})
    return sorted(out, key=lambda r: (not r["eligible"], -r["final"], -r["open"]))


def shortlist(scores: dict) -> dict:
    """scores = {candidate: {department: right answers out of 10}}"""
    rng = random.Random("leadership-shortlist")
    luck = {c: rng.random() for c in sorted(scores)}
    order = [x[0] for x in DEPTS]
    rng.shuffle(order)
    free, picked = set(scores), {x: [] for x in order}
    for turn in range(LIST):
        for dept in order if turn % 2 == 0 else order[::-1]:
            if free:
                best = max(free, key=lambda c: (scores[c][dept], sum(scores[c].values()), luck[c]))
                free.remove(best)
                picked[dept].append(best)
    return picked


def final_mark(score: dict, dept: str, case: float) -> float:
    return 0.2 * 10 * score[dept] + 0.2 * 100 * sum(score.values()) / (10 * len(DEPTS)) + 0.6 * case


def fill(picked: dict, scores: dict, cases: dict, c2: dict) -> dict:
    posts = {}
    for dept, people in picked.items():
        rows = sorted(({"id": c, "final": final_mark(scores[c], dept, cases[c]), "case": cases[c], "department": scores[c][dept], "total": sum(scores[c].values()), "c2": c2[c]} for c in people),
                      key=lambda r: (-r["final"], -r["case"]))
        good = [r["id"] for r in rows if r["final"] >= FLOOR and r["c2"]]
        posts[dept] = {"hod": good[0] if good else None, "deputy": good[1] if len(good) > 1 else None, "rows": rows}
    return posts


def staff(scores: dict, posts: dict, taken: set) -> dict:
    """Everyone without a post joins a department: equal sizes, best department score first."""
    rng, teams = random.Random("leadership-staff"), {x[0]: [] for x in DEPTS}
    free = sorted(set(scores) - taken - {p[k] for p in posts.values() for k in ("hod", "deputy") if p[k]})
    luck = {c: rng.random() for c in free}
    while free:
        for dept in list(teams):
            if free:
                best = max(free, key=lambda c: (scores[c][dept], luck[c]))
                free.remove(best)
                teams[dept].append(best)
    return teams


def build_org(top: dict, posts: dict, teams: dict) -> list:
    org = [{"post": "Owner", "holder": "The human owner", "boss": None}] + [{"post": x, "holder": None, "boss": "Owner"} for x in ("Exam Office", "Chief Invigilator", "Auditor")]
    org += [{"post": "Director", "holder": top["director"], "boss": "Owner"}, {"post": "Deputy Director", "holder": top["deputy"], "boss": "Director"}]
    for x in DEPTS:
        org += [{"post": f"HOD {x[0]}", "holder": posts[x[0]]["hod"], "boss": "Director"}, {"post": f"Deputy HOD {x[0]}", "holder": posts[x[0]]["deputy"], "boss": f"HOD {x[0]}"}]
        org += [{"post": f"Teacher {c}", "holder": c, "boss": f"HOD {x[0]}"} for c in teams[x[0]]]
    return org


def refill(top: dict, posts: dict, passed: dict, places: list) -> list:
    """Fill empty posts from one retake. passed = {department: [candidates who passed, best first]}. Changes top and posts."""
    news, used = [], set()
    if not top["deputy"]:
        everyone = {c for who in passed.values() for c in who}
        top["deputy"] = next((c for c in places if c in everyone), None)
        if top["deputy"]:
            used.add(top["deputy"])
            news.append(("Deputy Director", top["deputy"]))
    for dept, who in passed.items():
        free = [c for c in who if c not in used]
        for post in ("hod", "deputy"):
            if not posts[dept][post] and free:
                posts[dept][post] = free.pop(0)
                news.append((f"{'HOD' if post == 'hod' else 'Deputy HOD'} {dept}", posts[dept][post]))
    return news


def coach(name: str, dept: str, case: str, script: str, faults: list, ask, model: str) -> str:
    said = ask(art("Directeur ou directrice de l'académie, spécialiste du français au niveau C2.", "Accompagne un collègue qui n'a pas encore montré un français de niveau C2.", [
        "Appuie-toi sur sa copie et sur les remarques du jury.", "Corrige chaque faute et chaque tournure plate ou imprécise, avec la règle et une meilleure formulation.",
        "Enseigne cinq moyens précis d'atteindre C2: nuance, concession, collocations, cohésion, registre.", "Ne rédige pas de texte à recopier: le prochain cas sera différent."]),
        f"Département: {dept}\n\nCas:\n{case}\n\nCopie:\n{script}\n\nRemarques du jury:\n- " + "\n- ".join(faults) + "\n\nÉcris une leçon personnelle de 500 à 800 mots.", model)
    if d.words(said) < 250:
        raise AcademyError("the lesson was too short")
    return said


def org_problems(org: list) -> list[str]:
    """org = [{post, holder, boss}]. One boss each, no loops, nobody with two posts, a human at the top."""
    boss, bad = {p["post"]: p["boss"] for p in org}, []
    held = [p["holder"] for p in org if p["holder"]]
    bad += [f"{h} holds two posts" for h in sorted({h for h in held if held.count(h) > 1})]
    if len(boss) != len(org):
        bad.append("a post is listed twice")
    if [p for p, b in boss.items() if b is None] != ["Owner"]:
        bad.append("only the human owner may have no boss")
    for post in boss:
        seen, now = set(), post
        while now is not None and now not in seen:
            seen.add(now)
            now = boss.get(now, "?") if now != "?" else None
            if now == "?":
                bad.append(f"{post} reports to a post that does not exist")
        if now is not None:
            bad.append(f"{post} is in a loop")
    for post in ("Exam Office", "Chief Invigilator", "Auditor"):
        if boss.get(post) != "Owner":
            bad.append(f"{post} must be independent of the Director")
    return bad


def write_dept(i: int, ask, model: str) -> dict:
    dept, _, field, topics = DEPTS[i]
    first = 10 * i + 1
    role = art("Responsable indépendant ou indépendante des examens d'une académie de français langue seconde pour adultes.", "Écris un examen de nomination difficile pour futurs chefs de département.", [
        "Une seule réponse est défendable, et un spécialiste peut la prouver.", "Les faux choix sont des erreurs que de bons enseignants commettent vraiment.",
        "Les quatre choix ont la même longueur et le même style.", "Aucune question d'opinion, aucun fait douteux ou qui change avec le temps.", "Français correct. Pas de personnes réelles."])
    intro = (f"Département: {field}. Sujets: {topics}. Questions {first} à {first + 9}.\nÉcris 5 documents de 40 à 110 mots, deux questions chacun: production d'apprenant avec erreurs, extrait de leçon, "
             "données de classe, message d'un enseignant, consigne d'évaluation. Demande de diagnostiquer, de corriger, d'expliquer une règle exacte, de choisir la meilleure intervention ou de repérer "
             "l'erreur d'un collègue. Au moins 6 questions portent sur la langue française elle-même. Niveau très difficile: il faut raisonner, pas réciter.\n" + d.C2)
    return d.write_block(1, ("hod", first, first + 9, "", None), ask, model, None, role, intro)


def write_case(i: int, ask, model: str) -> str:
    _, _, field, topics = DEPTS[i]
    got = d.read_json(ask(art("Responsable indépendant ou indépendante des examens d'une académie de français pour adultes.", "Écris les documents d'un cas pratique de nomination.", ["Textes originaux.", "Pas de personnes réelles."]),
                          f"Département: {field}. Sujets: {topics}. Réponds seulement en JSON: "
                          '{"copie":"production d\'un apprenant adulte de 90 à 130 mots, typique du département, avec 10 erreurs variées dont trois subtiles",'
                          '"classe":"60 à 90 mots de données sur un groupe: niveau, besoins, résultats, temps disponible",'
                          '"conflit":"60 à 90 mots: un problème de personnel ou d\'équité que le chef de département doit régler, sans solution évidente"}', model))
    if any(not str(got.get(k, "")).strip() for k in ("copie", "classe", "conflit")):
        raise AcademyError("a case document is missing")
    return (f"# Cas pratique: {field}\n\n### Copie d'apprenant\n\n{got['copie']}\n\n### Le groupe\n\n{got['classe']}\n\n### Le problème\n\n{got['conflit']}\n\n### Travail demandé (écris dans un français de niveau C2)\n\n"
            "1. Corrige toutes les erreurs de la copie et explique les trois plus importantes.\n2. Propose un plan de quatre semaines pour ce groupe, avec une façon de mesurer les progrès.\n"
            "3. Règle le problème. Dis ce que tu décides seul ou seule et ce que tu soumets à la direction ou à une personne humaine.\n4. Rédige une consigne ART (Act as, Request, Terms) pour un enseignant du département.")


def candidates(cfg: dict, state: dict, top: set, models: list | None, masters_model: str | None) -> dict:
    out = {}
    for t, m in zip(cfg["teachers"], models or [None] * 6):
        if t["id"] not in top:
            out[t["id"]] = {"name": t["name"], "grade": "PhD", "role": f"{t['name']}, personnage IA de niveau doctoral, spécialiste de {t['field']}", "study": "", "model": m}
    for c in state["masters"]:
        if c["status"] == "passed":
            out[c["id"]] = {"name": c["name"], "grade": "Master's", "role": f"{c['name']}, titulaire d'une maîtrise en enseignement du français (personnage IA)",
                            "study": "\n\nVoici le cours que tu as étudié:\n\n" + state["courses"][c["seat"]]["text"], "model": masters_model}
    return out


def sit(c: dict, text: str, part: str, ask) -> dict:
    role = art(c["role"] + ". Tu te présentes à un poste de chef de département.", "Fais cette épreuve, seul ou seule et sans aide.", [
        "Décide par ta propre réflexion et avec tes propres mots.", "Un surveillant contrôle la salle: aucune aide, aucun outil, aucune copie."]) + c["study"]
    if part == "hod":
        user = text + "\n\nRéfléchis à chaque question. Réponds aux 60 questions, 60 lignes exactement, au format « 1: A | raison ». La raison, en 12 mots au plus, est la tienne."
        for _ in range(3):
            got = {int(n): (a, why.strip()) for n, a, why in d.re.findall(r"^\W*(\d+)\s*[:.]\s*\**([A-D])\**\s*\|(.+)$", ask(role, user, c["model"]), d.re.M)}
            if sorted(got) == list(range(1, 61)):
                return {"answers": {str(n): got[n][0] for n in sorted(got)}, "reasons": {str(n): got[n][1] for n in sorted(got)}}
        raise AcademyError("the answer sheet was incomplete three times")
    for _ in range(3):
        said = ask(role, text + "\n\nÉcris 600 à 850 mots en tout. N'écris pas ton nom.", c["model"]).strip()
        if d.words(said) >= 300:
            return {"texts": [said]}
    raise AcademyError("the case was too short three times")


def room_report(room: dict, log: list, papers: dict, picked: dict) -> tuple[str, list]:
    bad = [f"{k}: answers changed after they were handed in" for k, r in room.items() if r["seal"] != inv.seal({x: v for x, v in r.items() if x != "seal"})]
    clean = {(r["candidate"], r["part"]) for r in log if not r["breaches"]}
    bad += [f"{k}: no clean session on record" for k in room if tuple(k.split("-")) not in clean]
    ids = [r["session"] for r in log]
    if len(set(ids)) != len(ids):
        bad.append("two sittings shared a session")
    alike = []
    for dept, people in picked.items():
        mine = {c: inv.runs(room[f"{c}-{dept}"]["texts"][0]) - inv.runs(papers[dept]) for c in people if f"{c}-{dept}" in room}
        for a, b in inv.itertools.combinations(mine, 2):
            share = 100 * len(mine[a] & mine[b]) / max(1, min(len(mine[a]), len(mine[b])))
            if share >= 10:
                alike.append(f"{a} and {b}, {dept}: {share:.1f}% shared wording")
    voids = [r for r in log if r["breaches"]]
    out = ["# Invigilator's report: HOD contest", "", f"- Finished sittings: {len(room)}", f"- Private sessions: {len(ids)}", f"- Sittings voided: {len(voids)}", "", "## Rule problems", ""]
    return "\n".join(out + ([f"- {b}" for b in bad] or ["None."]) + ["", "## Similar wording to review (10% or more)", ""] + ([f"- {a}" for a in alike] or ["None."])) + "\n", bad


def retake(a, load, people, names, first_papers, first_room, picked, scores, top) -> int:
    n = a.round
    before = load(f"posts-{n - 1}.json")[0]
    leaders, posts = before["top"], before["posts"]
    held = set(leaders.values()) | {p[k] for p in posts.values() for k in p}
    who = {dept: [c for c in picked[dept] if c not in held] for dept in posts if None in posts[dept].values()}
    vault, keep = load(f"EXAM_OFFICE_ONLY_round{n}.json")
    lessons, keep_lessons = load(f"coaching-{n}.json")
    (room, keep_room), (log, keep_log), (marks, keep_marks) = load(f"answers-{n}.json"), load(f"invigilator-log-{n}.json"), load(f"case-marks-{n}.json")
    # The latest marked case of each candidate is what the Director coaches from.
    old_papers, old_room, old_marks = first_papers, first_room, load("case-marks.json")[0]
    if n == 3:
        old_papers, old_room, old_marks = load("EXAM_OFFICE_ONLY_round2.json")[0], load("answers-2.json")[0], load("case-marks-2.json")[0]
    jobs = {dept: (lambda dept=dept: write_case([x[0] for x in DEPTS].index(dept), ac.chat, a.model)) for dept in who}
    if d.run_jobs(jobs, vault, lambda: keep(vault), a.workers):
        return 1
    jobs = {f"{c}-{dept}": (lambda c=c, dept=dept: coach(names[c], dept, old_papers[dept], old_room[f"{c}-{dept}"]["texts"][0],
                                                       [old_marks[f"{dept}-{i}-{o}"][c]["weakness"] for i in (0, 1) for o in (1, 2)], ac.chat, a.models[int(leaders["director"][1]) - 1]))
            for dept, cs in who.items() for c in cs}
    if d.run_jobs(jobs, lessons, lambda: keep_lessons(lessons), a.workers):
        return 1
    guard = inv.Invigilator({n: vault}, log or [])

    def one(c, dept):
        ready = {**people[c], "study": people[c]["study"] + "\n\nLa leçon que tu as reçue sur ta copie précédente:\n\n" + lessons[f"{c}-{dept}"]}
        got = sit(ready, vault[dept], dept, guard.room(c, n, dept, vault[dept]))
        return {**got, "seal": inv.seal(got)}

    def save():
        keep_room(room)
        with guard.lock:
            keep_log(guard.log)
    if d.run_jobs({f"{c}-{dept}": (lambda c=c, dept=dept: one(c, dept)) for dept, cs in who.items() for c in cs}, room, save, a.workers):
        return 1
    jobs = {f"{dept}-{i}-{o}": (lambda dept=dept, cs=cs, m=m, o=o: many(lambda: d.judge(vault[dept], {c: room[f"{c}-{dept}"]["texts"] for c in cs}, ac.chat, m, CASE_CRITERIA, CASE_SCALE, o, True)))
            for dept, cs in who.items() for i, m in enumerate(a.judges) for o in (1, 2)}
    if d.run_jobs(jobs, marks, lambda: keep_marks(marks), a.workers):
        return 1
    passed, out = {}, [f"# Retake, round {n}", "", "Same pass marks and C2 rule as round 1.", "", "| Department | Candidate | Case | Final | C2 verdicts | Passed |", "|---" * 6 + "|"]
    for dept, cs in who.items():
        rows = []
        for c in cs:
            four = [marks[f"{dept}-{i}-{o}"][c] for i in (0, 1) for o in (1, 2)]
            case, levels = average(r["percent"] for r in four), [r["level"] for r in four]
            rows.append((final_mark(scores[c], dept, case), case, c, levels))
        rows.sort(reverse=True)
        passed[dept] = [c for f, _, c, lv in rows if f >= FLOOR and shows_c2(lv)]
        out += [f"| {dept} | {c} {names[c]} | {case:.1f} | {f:.1f} | {lv.count('C2')} of 4 | {'yes' if c in passed[dept] else 'no'} |" for f, case, c, lv in rows]
    news = refill(leaders, posts, passed, [r["id"] for r in top["rows"]])
    out += ["", "## Posts filled in this round", ""] + ([f"- {post}: {c} {names[c]}" for post, c in news] or ["None."])
    empty = (["Deputy Director"] if not leaders["deputy"] else []) + [f"{'HOD' if k == 'hod' else 'Deputy HOD'} {x}" for x, p in posts.items() for k in ("hod", "deputy") if not p[k]]
    out += ["", "## Posts still empty", ""] + ([f"- {e}" for e in empty] or ["None."])
    text, bad = room_report(room, guard.log, vault, who)
    org = build_org(leaders, posts, staff(scores, posts, set(leaders.values()) - {None}))
    bad += org_problems(org)
    load(f"posts-{n}.json")[1]({"top": leaders, "posts": posts})
    load("structure.json")[1]({"org": org, "names": names, "departments": [{"id": x[0], "name": x[1], "topics": x[3]} for x in DEPTS]})
    (a.out / f"INVIGILATOR_REPORT_{n}.md").write_text(text, encoding="utf-8")
    (a.out / f"RETAKE_{n}.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out), "\nProblems:", bad or "none")
    return 1 if bad else 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=["rules", "director", "build", "sit", "cases", "appoint", "retake"])
    p.add_argument("--round", type=int, choices=[2, 3], default=2)
    for name in ("--out", "--state", "--tef", "--tcf", "--papers"):
        p.add_argument(name, type=Path, required=name == "--out")
    p.add_argument("--model")
    p.add_argument("--masters-model")
    p.add_argument("--models", nargs=6)
    p.add_argument("--judges", nargs=2)
    p.add_argument("--workers", type=int, default=8)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)

    def load(name, base=None):
        f = (base or a.out) / name
        return (json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}), lambda data: f.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.action == "rules":
        (a.out / "RULES.md").write_text(RULES, encoding="utf-8")
        return 0
    vault, keep = load("EXAM_OFFICE_ONLY_vault.json")
    if a.action == "build":
        jobs = {f"q-{x[0]}": (lambda i=i: write_dept(i, ac.chat, a.model)) for i, x in enumerate(DEPTS)}
        jobs.update({f"case-{x[0]}": (lambda i=i: write_case(i, ac.chat, a.model)) for i, x in enumerate(DEPTS)})
        return 1 if d.run_jobs(jobs, vault, lambda: keep(vault), a.workers) else 0
    cfg = ac.load_config()
    state = ac.load_state(a.state, cfg)
    names = {t["id"]: t["name"] for t in cfg["teachers"]} | {c["id"]: c["name"] for c in state["masters"]}
    if a.action == "director":
        tef_vault, _ = load("DIRECTOR_ONLY_vault.json", a.tef)
        rooms = {"TEF": load("answers.json", a.tef)[0], "TCF": load("answers.json", a.tcf)[0]}
        papers = {"TEF": d.paper(tef_vault, TEF_EXAM), "TCF": tcf.split_paper((a.papers / f"set{TCF_SET}.md").read_text(encoding="utf-8"))}
        number, marks, keep_marks = {"TEF": TEF_EXAM, "TCF": TCF_SET}, *load("director-marks.json")

        def solve(part, m):
            for _ in range(3):
                got = dict(d.re.findall(r"^\W*(\d+)\s*[:.]\s*\**([A-D])\b", ac.chat("Tu es un expert ou une experte en évaluation du français. Réponds avec soin.", papers["TCF"][part] +
                           "\n\nRéponds aux 39 questions, 39 lignes, au format « 1: A ».", m), d.re.M))
                if len(got) == 39:
                    return got
            raise AcademyError("incomplete key")
        jobs = {f"key-{part}-{i}": (lambda part=part, m=m: solve(part, m)) for part in ("lecture", "oral") for i, m in enumerate(a.judges)}
        for exam in papers:
            for part in ("ecrit", "parole"):
                texts = {t["id"]: rooms[exam][f"{t['id']}-{number[exam]}-{part}"]["texts"] for t in cfg["teachers"]}
                jobs.update({f"{exam}-{part}-{i}-{o}": (lambda exam=exam, part=part, m=m, o=o, texts=texts: many(lambda: d.judge(papers[exam][part], texts, ac.chat, m, order=o, level=True)))
                             for i, m in enumerate(a.judges) for o in (1, 2)})
        if d.run_jobs(jobs, marks, lambda: keep_marks(marks), a.workers):
            return 1
        keys = {("TEF", part): d.key_for(tef_vault, TEF_EXAM, part) for part in ("lecture", "oral")}
        keys |= {("TCF", part): {n: v for n, v in marks[f"key-{part}-0"].items() if marks[f"key-{part}-1"][n] == v} for part in ("lecture", "oral")}
        grades = {t["id"]: {exam: {part: 100 * average(rooms[exam][f"{t['id']}-{number[exam]}-{part}"]["answers"][n] == v for n, v in keys[exam, part].items()) for part in ("lecture", "oral")} |
                            {part: average(marks[f"{exam}-{part}-{i}-{o}"][t["id"]]["percent"] for i in (0, 1) for o in (1, 2)) for part in ("ecrit", "parole")} for exam in papers} for t in cfg["teachers"]}
        said = {t["id"]: [marks[f"{e}-{x}-{i}-{o}"][t["id"]]["level"] for e in papers for x in ("ecrit", "parole") for i in (0, 1) for o in (1, 2)] for t in cfg["teachers"]}
        rows = rank_directors(grades, {w: shows_c2(v) for w, v in said.items()})
        load("director.json")[1]({"director": rows[0]["id"] if rows[0]["eligible"] else None, "deputy": rows[1]["id"] if rows[1]["eligible"] else None, "rows": rows})
        out = ["# Director contest", "", "Marks out of 100. R = reading, L = listening, W = writing, S = speaking.", "", "| Place | Candidate | TEF R | TEF L | TEF W | TEF S | TCF R | TCF L | TCF W | TCF S | Final | C2 verdicts |", "|---" * 12 + "|"]
        for n, r in enumerate(rows, 1):
            out.append(f"| {n} | {r['id']} {names[r['id']]} | " + " | ".join(f"{r['exams'][e][x]:.1f}" for e in ("TEF", "TCF") for x in ("lecture", "oral", "ecrit", "parole")) + f" | **{r['final']:.2f}** | {said[r['id']].count('C2')} of {len(said[r['id']])} |")
        counted = ", ".join(f"{len(keys['TCF', x])} of 39 {n}" for x, n in (("lecture", "reading"), ("oral", "listening")))
        out += ["", f"TCF questions counted (both key-makers agreed): {counted}.", "", "## Who came first with each single marking", ""]
        for i in (0, 1):
            for o in (1, 2):
                one = {w: average(marks[f"{e}-{x}-{i}-{o}"][w]["percent"] for e in papers for x in ("ecrit", "parole")) for w in grades}
                out.append(f"- Examiner {i + 1}, reading {o}: " + ", ".join(f"{w} {v:.1f}" for w, v in sorted(one.items(), key=lambda z: -z[1])))
        (a.out / "DIRECTOR_CONTEST.md").write_text("\n".join(out) + "\n", encoding="utf-8")
        print("\n".join(out))
        return 0
    top = load("director.json")[0]
    leaders = {top["director"], top["deputy"]} - {None}
    papers = {"hod": "# Examen de nomination: 60 questions\n\n" + "\n".join(d.show_block(vault[f"q-{x[0]}"]["documents"], False) for x in DEPTS)} | {x[0]: vault[f"case-{x[0]}"] for x in DEPTS}
    (room, keep_room), (log, keep_log), (picked, keep_picked) = load("answers.json"), load("invigilator-log.json"), load("shortlist.json")
    people = candidates(cfg, state, leaders, a.models, a.masters_model)

    def score_all():
        out = {}
        for c in people:
            said = room[f"{c}-hod"]["answers"]
            out[c] = {x[0]: sum(said[n] == v for n, v in vault[f"q-{x[0]}"]["key"].items()) for x in DEPTS}
        return out
    if a.action in ("sit", "cases"):
        guard = inv.Invigilator({1: papers}, log or [])

        def one(c, part):
            got = sit(people[c], papers[part], part, guard.room(c, 1, part, papers[part]))
            return {**got, "seal": inv.seal(got)}

        def save():
            keep_room(room)
            with guard.lock:
                keep_log(guard.log)
        if a.action == "sit":
            (a.out / "HOD_paper.md").write_text(papers["hod"], encoding="utf-8")
            jobs = {f"{c}-hod": (lambda c=c: one(c, "hod")) for c in people}
        else:
            picked = picked or shortlist(score_all())
            keep_picked(picked)
            (a.out / "HOD_cases.md").write_text("\n\n".join(papers[x[0]] for x in DEPTS), encoding="utf-8")
            jobs = {f"{c}-{dept}": (lambda c=c, dept=dept: one(c, dept)) for dept, who in picked.items() for c in who}
        return 1 if d.run_jobs(jobs, room, save, a.workers) else 0
    if a.action == "retake":
        return retake(a, load, people, names, papers, room, picked, score_all(), top)
    marks, keep_marks = load("case-marks.json")
    jobs = {f"{dept}-{i}-{o}": (lambda dept=dept, who=who, m=m, o=o: many(lambda: d.judge(papers[dept], {c: room[f"{c}-{dept}"]["texts"] for c in who}, ac.chat, m, CASE_CRITERIA, CASE_SCALE, o, True)))
            for dept, who in picked.items() for i, m in enumerate(a.judges) for o in (1, 2)}
    if d.run_jobs(jobs, marks, lambda: keep_marks(marks), a.workers):
        return 1
    scores = score_all()
    cases = {c: average(marks[f"{dept}-{i}-{o}"][c]["percent"] for i in (0, 1) for o in (1, 2)) for dept, who in picked.items() for c in who}
    said = {c: [marks[f"{dept}-{i}-{o}"][c]["level"] for i in (0, 1) for o in (1, 2)] for dept, who in picked.items() for c in who}
    posts = fill(picked, scores, cases, {c: shows_c2(v) for c, v in said.items()})
    text, bad = room_report(room, log, papers, picked)
    (a.out / "INVIGILATOR_REPORT.md").write_text(text, encoding="utf-8")
    teams = staff(scores, posts, leaders)
    org = build_org(top, posts, teams)
    bad += org_problems(org)
    load("posts-1.json")[1]({"top": {k: top[k] for k in ("director", "deputy")}, "posts": {x: {k: p[k] for k in ("hod", "deputy")} for x, p in posts.items()}})
    load("structure.json")[1]({"org": org, "names": names, "departments": [{"id": x[0], "name": x[1], "topics": x[3]} for x in DEPTS]})
    out = ["# HOD contest", "", "Department is out of 10, whole paper out of 60, case and final out of 100.", ""]
    for x in DEPTS:
        out += [f"## {x[0]}: {x[1]}", "", "| Candidate | Level | Department | Whole paper | Case | Final | C2 verdicts | Post |", "|---|---|---|---|---|---|---|---|"]
        for r in posts[x[0]]["rows"]:
            post = "HOD" if r["id"] == posts[x[0]]["hod"] else "Deputy HOD" if r["id"] == posts[x[0]]["deputy"] else "Teacher"
            out.append(f"| {r['id']} {names[r['id']]} | {people[r['id']]['grade']} | {r['department']} | {r['total']} | {r['case']:.1f} | **{r['final']:.1f}** | {said[r['id']].count('C2')} of 4 | {post} |")
        out.append("")
    out += ["## Everyone's paper", "", "| Candidate | Level | " + " | ".join(x[0] for x in DEPTS) + " | Total |", "|---" * 9 + "|"]
    out += [f"| {c} {names[c]} | {people[c]['grade']} | " + " | ".join(str(v) for v in s.values()) + f" | {sum(s.values())}/60 |" for c, s in sorted(scores.items(), key=lambda z: -sum(z[1].values()))]
    (a.out / "HOD_CONTEST.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out[:48]), "\nProblems:", bad or "none")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
