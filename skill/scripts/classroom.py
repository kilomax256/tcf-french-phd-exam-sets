"""Real-world practice: the 60 trained teachers debate mistakes, then each teaches one adult beginner.

Every prompt uses ART (Act as, Request, Terms). All marking is done by code. Comparison groups
show whether debating and teaching help, or whether scores would have changed anyway.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed

import exam as ex
import governance as gov
from governance import AcademyError
from learner import Learner

# Case 17 (Bon matin) has two defensible answers: the OQLF calls it both informal and English-influenced.
VOID = {17}
OWN = "academy-learner-1"  # the learner model in learner.py
ADULTS = ("a nurse from Manila", "a cook from Mumbai", "a truck driver from Punjab", "a retired teacher from Calgary",
          "a software tester from Lagos", "a cleaner from Lima", "a parent from Seoul", "an electrician from Kyiv",
          "a cashier from Toronto", "an accountant from Tehran", "a farm worker from Guatemala", "a barber from Istanbul")
GOALS = ("find work in Montréal", "talk to a child's school", "rent an apartment", "speak with neighbours", "see a doctor in French")


def art(act: str, request: str, terms: list[str]) -> str:
    return f"ACT AS\n{act}\n\nREQUEST\n{request}\n\nTERMS\n" + "\n".join("- " + t for t in terms)


def answers_from(ask, system: str, user: str, model: str, count: int) -> tuple[dict, str]:
    for attempt in (1, 2):
        try:
            text = ask(system, user, model)
            got = ex.parse_answers(text)
            if len(got) < count:
                raise AcademyError("the answer sheet is incomplete")
            return got, text
        except AcademyError:
            if attempt == 2:
                raise


def score(sheet: dict, answers: dict) -> dict:
    r = ex.mark(sheet, answers)
    return {"right": r["right"], "total": r["total"], "percent": r["percent"], "wrong": [w["id"] for w in r["wrong"]]}


def teacher_role(state: dict, t: dict) -> str:
    return (f"{t['name']}, enseignant ou enseignante de français au Québec, titulaire d'une maîtrise. "
            f"Tu as étudié ce cours:\n\n{state['courses'][t['seat']]['text']}")


def pairs(state: dict) -> list[tuple[dict, dict]]:
    """Partners always come from different groups, so they studied different courses."""
    groups = {}
    for m in state["masters"]:
        if m["status"] == "passed":
            groups.setdefault(m["seat"], []).append(m)
    if len(groups) != 6 or any(len(g) != 10 for g in groups.values()):
        raise AcademyError("All 60 master's teachers must pass their exam first.")
    seats = sorted(groups)
    return [pair for a, b in zip(seats[::2], seats[1::2]) for pair in zip(groups[a], groups[b])]


JSON_END = "Termine par un seul objet JSON: numéro → lettre, pour les 30 phrases."


def debate(state: dict, pair, bank: dict, ask, model: str) -> list[dict]:
    sheet = bank["cases"]
    paper = ex.paper(sheet["sections"][0]).split("\n\nRéponds seulement")[0]
    first, final, alone, talk = {}, {}, {}, {}
    for t in pair:
        first[t["id"]], _ = answers_from(ask, art(teacher_role(state, t), "Juge 30 phrases tirées de la vie réelle.", [
            "Ne corrige pas ce qui est correct.", "Tiens compte de la situation et du registre.", JSON_END]), paper, model, 30)
    a, b = pair
    ids = [q["id"] for q in sheet["sections"][0]["questions"]]

    def letter(t, i):
        return str(first[t["id"]].get(str(i))).strip()[:1].upper()
    disputed = [i for i in ids if letter(a, i) != letter(b, i)]
    lines = "\n".join(f"{q['id']}. {q['q']}" for q in sheet["sections"][0]["questions"] if q["id"] in disputed)
    for t in pair:
        mine = json.dumps(first[t["id"]], ensure_ascii=False)
        if disputed:
            talk[t["id"]] = ask(art(teacher_role(state, t), "Débats avec une personne d'un autre groupe sur les phrases où vous "
                "êtes en désaccord.", ["Donne la règle et une preuve pour chaque phrase.", "Admets tes doutes.", "300 mots au plus."]),
                f"{sheet['sections'][0]['note']}\n\nPhrases en désaccord:\n{lines}\n\nTes réponses: {mine}", model)
    for t, other in ((a, b), (b, a)):
        mine = json.dumps(first[t["id"]], ensure_ascii=False)
        # Comparison: the same teacher rereads alone, without hearing the partner.
        alone[t["id"]], _ = answers_from(ask, art(teacher_role(state, t), "Relis tes 30 réponses et corrige-les au besoin.",
            ["Change une réponse seulement si tu as une bonne raison.", JSON_END]), f"{paper}\n\nTes réponses: {mine}", model, 30)
        if not disputed:
            final[t["id"]] = first[t["id"]]
            continue
        final[t["id"]], _ = answers_from(ask, art(teacher_role(state, t), "Termine le débat et donne tes 30 réponses finales.",
            ["Change d'avis seulement si l'argument est meilleur, pas par politesse.", JSON_END]),
            f"{paper}\n\nTes réponses: {mine}\n\nTes arguments:\n{talk[t['id']]}\n\nRéponses de l'autre: "
            f"{json.dumps(first[other['id']], ensure_ascii=False)}\n\nArguments de l'autre:\n{talk[other['id']]}", model, 30)
    return [{"id": t["id"], "name": t["name"], "seat": t["seat"], "partner": o["id"], "disputed": len(disputed),
             "before": score(sheet, first[t["id"]]), "alone": score(sheet, alone[t["id"]]),
             "after": score(sheet, final[t["id"]]), "argument": talk.get(t["id"], "")} for t, o in ((a, b), (b, a))]


def adult(n: int) -> dict:
    return {"id": f"L{n + 1:03}", "profile": ADULTS[n % len(ADULTS)], "goal": GOALS[n % len(GOALS)]}


def take_test(person: Learner, sheet: dict) -> dict:
    questions = sheet["sections"][0]["questions"]
    replies = {q["id"]: person.answer(q["q"]) for q in questions}
    result = score(sheet, {str(i): letter for i, (letter, _) in replies.items()})
    return {**result, "guessed": sum(guess for _, guess in replies.values())}


def teach(state: dict, teacher: dict, n: int, bank: dict, ask, model: str) -> dict:
    """Test, lesson, learner's report, correction, then a different test. The teacher never sees a test."""
    who, first = adult(n), n % 2  # half the learners start with form 1, half with form 2
    person = Learner(n)
    before = take_test(person, bank["forms"][first])
    role = art(teacher_role(state, teacher), f"Teach one adult beginner: {who['profile']}, whose goal is to {who['goal']}. "
        f"Cover all of these topics: {'; '.join(bank['adult_topics'])}.", [
        "Teach in simple English with French examples.", "Respect the adult: practical situations, no childish tone.",
        "Teach real Quebec usage and say when a word is informal.", "Never teach something you are not sure of.",
        "Write short lines. End each lesson with a word list, one item per line, written: French = English.",
        "You have not seen the learner's test."])
    lesson = ask(role, f"The learner scored {before['percent']}% on a first test and knows no French. "
                 "Give lesson 1 (900 words at most).", model)
    person.study(lesson)
    attempt = person.report(lesson)
    feedback = ask(role, f"You taught:\n\n{lesson}\n\nThe learner reports:\n\n{attempt}\n\nCorrect every mistake, then give "
                   "lesson 2 (900 words at most): review the hard points and add useful words not covered yet.", model)
    person.study(feedback)
    after = take_test(person, bank["forms"][1 - first])
    return {"teacher": teacher["id"], "name": teacher["name"], "seat": teacher["seat"], "learner": who, "model": OWN,
            "first_form": first + 1, "before": before, "after": after, "success": after["percent"] >= bank["success_percent"],
            "lesson": lesson, "attempt": attempt, "feedback": feedback}


def untaught(n: int, bank: dict) -> dict:
    who, first, person = adult(n), n % 2, Learner(n)
    before, after = take_test(person, bank["forms"][first]), take_test(person, bank["forms"][1 - first])
    return {"learner": who, "model": OWN, "first_form": first + 1, "before": before, "after": after,
            "success": after["percent"] >= bank["success_percent"]}


def run(state: dict, stage: str, ask, model: str, workers: int, save, say) -> int:
    """Run what is still missing. Results are saved one by one, so a stopped run can continue."""
    bank, room = ex.load_exam("classroom.json"), state["classroom"]
    duo = pairs(state)
    if stage == "debate":
        done = {r["id"] for r in room["debates"]}
        work = {p[0]["id"]: (debate, state, p, bank, ask, model) for p in duo if p[0]["id"] not in done}
    elif stage == "teach":
        done = {r["teacher"] for r in room["lessons"]}
        people = sorted((t for p in duo for t in p), key=lambda t: t["id"])
        work = {t["id"]: (teach, state, t, n, bank, ask, model)
                for n, t in enumerate(people) if t["id"] not in done}
    else:
        done = {r["learner"]["id"] for r in room["untaught"] if r.get("model") == OWN}
        work = {adult(n)["id"]: (untaught, n, bank) for n in range(60) if adult(n)["id"] not in done}
    key, failures = {"debate": "debates", "teach": "lessons", "untaught": "untaught"}[stage], 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {pool.submit(*args): name for name, args in work.items()}
        for job in as_completed(jobs):
            try:
                got = job.result()
            except AcademyError as err:
                failures += 1
                say(f"{stage} {jobs[job]}: NOT COUNTED, technical problem ({err})")
                continue
            for r in got if isinstance(got, list) else [got]:
                room[key].append(r)
                gov.log(state, r.get("id") or r.get("teacher") or "AUD", "classroom_" + key, r)
                say(f"{stage} {jobs[job]}: {r['before']['percent']}% -> {r['after']['percent']}%")
            save()
    return failures


def integrity_problems(state: dict) -> list[str]:
    room = state.get("classroom", {})
    return [f"classroom {k} do not match the log" for k in room
            if [e["detail"] for e in state["log"] if e["action"] == "classroom_" + k] != room[k]]


def fair(result: dict) -> float:
    """A debate score without the voided cases. The log keeps the original answers."""
    return 100 * (1 - len(set(result["wrong"]) - VOID) / (result["total"] - len(VOID)))


def mean(rows: list[dict], key: str) -> float:
    return sum(r[key]["percent"] for r in rows) / len(rows) if rows else 0.0


def summary(cfg: dict, state: dict) -> str:
    room, out = state["classroom"], []
    d, lessons = room["debates"], room["lessons"]
    un = [r for r in room["untaught"] if r.get("model") == OWN]  # earlier trial learners already knew French
    if d:
        def avg(k):
            return sum(fair(r[k]) for r in d) / len(d)
        moves = [(set(r["before"]["wrong"]) - VOID, set(r["after"]["wrong"]) - VOID) for r in d]
        out += [f"## Debates on {30 - len(VOID)} real-world cases", "", "| | Average |", "|---|---|", f"| First answers | {avg('before'):.1f}% |",
                f"| After rereading alone | {avg('alone'):.1f}% |", f"| After the debate | {avg('after'):.1f}% |", "",
                f"The debates fixed {sum(len(b - a) for b, a in moves)} wrong answers and spoiled "
                f"{sum(len(a - b) for b, a in moves)} right ones. One of the 30 cases was voided for everyone: it had two defensible answers.", ""]
    if lessons:
        def row(name, rows):
            ok = sum(r["success"] for r in rows)
            gain = mean(rows, "after") - mean(rows, "before")
            return (f"| {name} | {len(rows)} | {mean(rows, 'before'):.1f}% | {mean(rows, 'after'):.1f}% | {gain:+.1f} | "
                    f"{ok}/{len(rows)} ({100 * ok / len(rows):.0f}%) |")
        out += ["## Adult beginners", "", "| Group | Adults | Before | After | Gain (points) | Success (80% or more) |", "|---|---|---|---|---|---|"]
        out += [row(f"{t['id']} {t['name']}", rows) for t in cfg["teachers"]
                if (rows := [r for r in lessons if r["seat"] == t["id"]])]
        out += [row("**All taught**", lessons)] + ([row("**No lesson**", un)] if un else [])
    return "\n".join(out)
