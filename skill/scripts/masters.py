"""Six PhD-level teachers each train ten master's-level teachers for the advanced exam.

A teacher writes one course from the topic list only. Candidates then sit a closed-book exam
knowing nothing but that course and what they already know. Marking is done by code.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed

import exam as ex
import governance as gov
from governance import AcademyError

GROUP = 10
FIRST = ("Adèle Bastien Clara Damien Élodie Fabien Gisèle Hugo Inès Jérôme Karine Loïc Manon Nathan "
         "Océane Pascal Quentin Rosalie Simon Tania").split()
LAST = "Allard Boisvert Cloutier Dufresne Émond Gendreau Hamelin Jobin Lessard Nadeau Paradis Rivard".split()


def new_candidate(state: dict, seat: str) -> dict:
    n = state["masters_count"] = state["masters_count"] + 1
    k = n - 1
    # Each pair of names is used once in 240 candidates; the ID is always unique.
    name = f"{FIRST[k % len(FIRST)]} {LAST[(k + k // len(FIRST)) % len(LAST)]}"
    return {"id": f"M{n:03}", "name": name, "seat": seat, "status": "candidate"}


def enroll(cfg: dict, state: dict) -> None:
    if state["masters"]:
        raise AcademyError("The 60 master's teachers are already enrolled.")
    waiting = [t["id"] for t in cfg["teachers"] if state["faculty"][t["id"]]["status"] != "qualified"]
    if waiting:
        raise AcademyError(f"{', '.join(waiting)} must pass the doctoral exam before teaching a group.")
    for t in cfg["teachers"]:
        state["masters"] += [new_candidate(state, t["id"]) for _ in range(GROUP)]
    gov.log(state, "PRINCIPAL", "enroll_masters", {"groups": 6, "each": GROUP})


def write_course(teacher: dict, exam: dict, ask) -> str:
    system = (f"Tu es {teacher['name']}, personnage IA de niveau doctoral, spécialité: {teacher['field']}. "
              f"Style: {teacher['style']}. Tu prépares dix enseignants titulaires d'une maîtrise à un examen difficile.")
    topics = "\n".join("- " + s for s in exam["syllabus"])
    text = ask(system, "Rédige un cours complet et exact de 1500 à 2000 mots sur TOUT ce programme. Tu ne connais pas les "
               "questions de l'examen. Donne les règles, des exemples variés, les noms, les dates, les listes numérotées "
               f"et une méthode de vérification pour chaque type de tâche.\n\n{topics}", teacher.get("model"))
    if len(text.split()) < 500:
        raise AcademyError(f"{teacher['name']}'s course is too short to use.")
    return text


def sit(candidate: dict, course: str, exam: dict, ask, model: str) -> dict:
    system = (f"Tu es {candidate['name']}, titulaire d'une maîtrise en enseignement du français. Tu passes un examen "
              "à livres fermés. Vérifie chaque réponse avant de répondre.")
    if course:
        system += "\n\nVoici le cours que tu as étudié:\n\n" + course
    questions = "\n\n".join(ex.paper(s).split("\n\nRéponds seulement")[0] for s in exam["sections"])
    task = (questions + "\n\nTermine par un seul objet JSON: numéro de question → réponse, "
            'par exemple {"1": "réponse"}. Réponds aux 40 questions.')
    for attempt in (1, 2):
        try:
            answers = ex.parse_answers(ask(system, task, model))
            if len(answers) < 40:
                raise AcademyError("the answer sheet is incomplete")
            return answers
        except AcademyError:
            if attempt == 2:
                raise


def record(state: dict, candidate: dict, answers: dict, exam: dict, model: str, round_no: int) -> dict:
    result = ex.mark(exam, answers)
    entry = {"id": candidate["id"], "name": candidate["name"], "seat": candidate["seat"],
             "round": round_no, "model": model, **result}
    state["masters_exams"].append(entry)
    gov.log(state, "AUD", "masters_exam", entry)
    if result["passed"]:
        candidate["status"] = "passed"
    else:
        candidate["status"] = "removed"
        fresh = new_candidate(state, candidate["seat"])
        state["masters"].append(fresh)
        gov.log(state, "PRINCIPAL", "replace_master",
                {"removed": candidate["id"], "score": result["percent"], "added": fresh["id"]})
    return entry


def run_round(cfg: dict, state: dict, ask, model: str, workers: int, save, say) -> int:
    """Teach groups that have no course yet, then examine every waiting candidate once."""
    if not state["masters"]:
        raise AcademyError("Run 'masters enroll' first.")
    exam = ex.load_exam("exam_advanced.json")
    need = [t for t in cfg["teachers"] if t["id"] not in state["courses"]]
    with ThreadPoolExecutor(max_workers=6) as pool:
        for t, text in zip(need, pool.map(lambda t: write_course(t, exam, ask), need)):
            state["courses"][t["id"]] = {"teacher": t["name"], "text": text}
            gov.log(state, t["id"], "write_course", {"seat": t["id"], "words": len(text.split())})
            save()
    waiting = [c for c in state["masters"] if c["status"] == "candidate"]
    round_no = 1 + max((e["round"] for e in state["masters_exams"]), default=0)
    failures = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {pool.submit(sit, c, state["courses"][c["seat"]]["text"], exam, ask, model): c for c in waiting}
        for job in as_completed(jobs):
            c = jobs[job]
            try:
                e = record(state, c, job.result(), exam, model, round_no)
                say(f"round {round_no} {c['seat']} {c['id']} {c['name']}: {e['right']}/40 "
                    f"{'PASSED' if e['passed'] else 'REMOVED'}")
            except AcademyError as err:
                failures += 1
                say(f"{c['id']}: NOT MARKED, technical problem ({err})")
            save()
    return failures


def integrity_problems(state: dict) -> list[str]:
    logged = [e["detail"] for e in state["log"] if e["action"] == "masters_exam"]
    if logged != state.get("masters_exams", []):
        return ["master's exam results do not match the log"]
    passed = {e["id"] for e in logged if e["passed"]}
    if passed != {c["id"] for c in state.get("masters", []) if c["status"] == "passed"}:
        return ["a master's teacher's status does not match the log"]
    return []


def summary(cfg: dict, state: dict) -> str:
    rows = ["| Teacher | Passed | Sat | Removed | Average | Best |", "|---|---|---|---|---|---|"]
    for t in cfg["teachers"]:
        scores = [e for e in state["masters_exams"] if e["seat"] == t["id"]]
        ok = sum(e["passed"] for e in scores)
        avg = f"{sum(e['percent'] for e in scores) / len(scores):.1f}%" if scores else "-"
        best = f"{max((e['percent'] for e in scores), default=0)}%"
        rows.append(f"| {t['id']} {t['name']} | {ok}/{GROUP} | {len(scores)} | {len(scores) - ok} | {avg} | {best} |")
    return "\n".join(rows)
