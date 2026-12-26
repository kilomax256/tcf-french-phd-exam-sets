"""A mastery course for adult beginners: 10 units, 200 words and phrases, taught until each adult passes.

Methods: small units, recall practice with correction, daily mixed review, personal tutoring on missed
words, and moving on only when ready. Every check and exam is newly generated. Teachers never see one.
"""
from __future__ import annotations

import random
import re
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from pathlib import Path

import governance as gov
from classroom import adult, art, pairs, teacher_role
from governance import AcademyError
from learner import Adult

READY, PASS, QUESTIONS, MOST_CYCLES = 90, 80, 40, 40
ALL = 200
ART_GUIDE = """Use the ART framework to plan your lesson. Write these three headings first, with one or two sentences under each:
ACT AS (who you are for this adult), REQUEST (what the adult will be able to do), TERMS (your rules, limits and how you will check)."""


def curriculum() -> list[tuple[str, list[tuple[str, str]]]]:
    units = []
    for line in (Path(__file__).resolve().parent.parent / "assets" / "curriculum.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            units.append((line[2:], []))
        elif line.strip():
            units[-1][1].append(tuple(line.split(" = ")))
    return units


def question(rng: random.Random, words: list, i: int, reverse: bool) -> tuple[str, str]:
    """One multiple-choice question. The wrong choices come from the same unit, so they are close."""
    ask, give = (1, 0) if reverse else (0, 1)
    choices = [words[i][give]] + [w[give] for w in rng.sample([w for k, w in enumerate(words) if k != i], 3)]
    rng.shuffle(choices)
    text = f'"{words[i][ask]}" means: ' + " ".join(f"{c}) {x}" for c, x in zip("ABCD", choices))
    return text, "ABCD"[choices.index(words[i][give])]


def test(person: Adult, units: list, seed: str, count: int = QUESTIONS) -> dict:
    """New questions, spread evenly over the units, half in each direction. The adult gets no answers back.

    A check has 40 questions. A final exam has 200, one for every word, so a lucky pass is very unlikely.
    """
    rng, wrong = random.Random(seed), []
    for u, (_, words) in enumerate(units):
        for n, i in enumerate(rng.sample(range(len(words)), count // len(units))):
            text, key = question(rng, words, i, n % 2 == 1)
            if person.answer(text)[0] != key:
                wrong.append([u, i])
    return {"percent": 100 * (count - len(wrong)) / count, "wrong": wrong}


def practise(person: Adult, units: list, items: list, rng: random.Random, tries: int = 3) -> list:
    """Try to recall every item in mixed order, then see the right answer. Missed items come back, up to three tries.

    Daily review is deliberate. Gaps of 1, 2, 4 and 7 days were tried first on practice adults and lost too much overnight.
    """
    missed, first = items, None
    for _ in range(tries):
        again = []
        for u, i in rng.sample(missed, len(missed)):
            words = units[u][1]
            text, key = question(rng, words, i, rng.random() < 0.5)
            if person.answer(text)[0] != key:
                again.append((u, i))
            person.study(f"{words[i][0]} = {words[i][1]}", readings=1)
        first, missed = again if first is None else first, again
    return first or []


def lesson_problems(text: str, words: list) -> list[str]:
    """Check the ART plan, that every word is taught, and that no meaning was changed."""
    bad = [h for h in ("ACT AS", "REQUEST", "TERMS") if h not in text.upper()]
    clean = re.sub(r"[*`]", "", text).replace("’", "'").replace("œ", "oe").casefold()
    given = {}
    for line in clean.splitlines():
        left, mark, right = line.strip(" -•|").partition(" = ")
        if mark:
            given.setdefault(left.strip(), []).append(right.strip(" .|"))
    for french, english in words:
        got, want = given.get(french.casefold(), []), english.casefold()
        # The exact line must be there, and a line with extra notes must still contain the right meaning.
        wrong = [g for g in got if not re.search(rf"(?<!\w){re.escape(want)}(?!\w)", g)]
        if want not in got or wrong:
            bad.append(f"{french} = {english}" + (f" (you wrote: {wrong[0]})" if wrong else " (missing from the final list)"))
    return bad


def write_lesson(role: str, body: str, words: list, ask, model: str) -> str:
    need = "\n".join(f"{f} = {e}" for f, e in words)
    prompt = (f"{ART_GUIDE}\n\n{body}\n\nEnd with this word list, copied exactly, one item per line:\n{need}")
    for _ in range(3):
        text = ask(role, prompt, model)
        bad = lesson_problems(text, words)
        if not bad:
            return text
        prompt += "\n\nYour last version had these problems. Fix them: " + "; ".join(bad[:8])
    raise AcademyError("the lesson plan failed its check three times: " + "; ".join(bad[:3]))


def role_for(state: dict, teacher: dict) -> str:
    return art(teacher_role(state, teacher), "Teach adult beginners who know no French.", [
        "Teach in simple English with French examples.", "Respect the adult: real situations, no childish tone.",
        "Use short lines: one French phrase and its meaning.", "Give one memory hook for each hard word.",
        "Never teach something you are not sure of.", "You will never see the exam."])


def write_unit(state: dict, teacher: dict, u: int, units: list, ask, model: str) -> dict:
    name, words = units[u]
    text = write_lesson(role_for(state, teacher), f"Write a 500-word lesson on: {name}. Your nine colleagues will teach from it too.", words, ask, model)
    return {"teacher": teacher["id"], "seat": teacher["seat"], "unit": u, "text": text}


def teach_until_pass(state: dict, teacher: dict, n: int, units: list, lessons: list, ask, model: str) -> dict:
    who, person, rng = adult(n), Adult(1000 + n), random.Random(f"practice-{n}")
    day, checks, exams, tutoring, known = 0, [], [], [], []
    before = test(person, units, f"before-{n}")["percent"]
    for u in range(len(units)):  # one unit a day, plus a review of everything so far
        day += 1
        person.study(lessons[u], readings=1)
        known += [(u, i) for i in range(len(units[u][1]))]
        practise(person, units, known, rng)
        person.night()
    while len(checks) < MOST_CYCLES:
        check = test(person, units, f"check-{n}-{len(checks)}")
        checks.append(check["percent"])
        if check["percent"] >= READY:
            person.night()
            day += 1
            exam = test(person, units, f"exam-{n}-{len(exams)}", ALL)
            exams.append(exam["percent"])
            if exam["percent"] >= PASS:
                break
        # Not ready yet: review everything, then tutor the words this adult missed on the first try.
        day += 1
        # Each failed exam adds one more review session a day, up to four.
        for _ in range(min(4, 1 + len(exams))):
            weak = practise(person, units, known, rng)[:15]
        if weak and len(tutoring) < 3:
            words = [units[u][1][i] for u, i in weak]
            note = write_lesson(role_for(state, teacher), f"Your learner is {who['profile']} and wants to {who['goal']}. They keep missing the words "
                                "below. Write a 250-word personal lesson that separates the ones they may be mixing up.", words, ask, model)
            tutoring.append(note)
            person.study(note, readings=1)
        practise(person, units, weak, rng)
        person.night()
    return {"teacher": teacher["id"], "name": teacher["name"], "seat": teacher["seat"], "learner": who, "before": before, "checks": checks,
            "exams": exams, "passed": bool(exams) and exams[-1] >= PASS, "days": day, "tutoring": tutoring}


def lessons_only(n: int, units: list, lessons: list) -> dict:
    """Comparison: the same lessons, once each, with no practice, review or tutoring."""
    person = Adult(1000 + n)
    for text in lessons:
        person.study(text, readings=1)
        person.night()
    return {"learner": adult(n)["id"], "exam": test(person, units, f"exam-{n}-0", ALL)["percent"]}


def run(state: dict, ask, model: str, workers: int, save, say) -> int:
    units, room, failures = curriculum(), state["course"], 0
    people = sorted((t for p in pairs(state) for t in p), key=lambda t: t["id"])
    groups = {}
    for t in people:
        groups.setdefault(t["seat"], []).append(t)

    def collect(key, jobs):
        nonlocal failures
        for job in as_completed(jobs):
            try:
                r = job.result()
            except AcademyError as err:
                failures += 1
                say(f"{key} {jobs[job]}: NOT COUNTED, technical problem ({err})")
                continue
            room[key].append(r)
            gov.log(state, r["teacher"], "course_" + key, r)
            save()
            say(f"unit {r['seat']} {r['unit'] + 1}: lesson ready" if key == "units" else
                f"{r['teacher']} {r['learner']['id']}: {r['before']:.0f}% -> exams {r['exams']} on day {r['days']}")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        have = {(r["seat"], r["unit"]) for r in room["units"]}
        collect("units", {pool.submit(write_unit, state, t, u, units, ask, model): f"{seat} {u + 1}"
                          for seat, g in groups.items() for u, t in enumerate(g) if (seat, u) not in have})
        shared = {seat: {r["unit"]: r["text"] for r in room["units"] if r["seat"] == seat} for seat in groups}
        done = {r["teacher"] for r in room["adults"]}
        small = {"courses": state["courses"]}
    with ProcessPoolExecutor(max_workers=4) as pool:  # the learners are heavy computing, so use separate processes
        collect("adults", {pool.submit(teach_until_pass, small, t, n, units, [shared[t["seat"]][u] for u in range(len(units))], ask, model): t["id"]
                           for n, t in enumerate(people) if t["id"] not in done and len(shared[t["seat"]]) == len(units)})
    return failures


def integrity_problems(state: dict) -> list[str]:
    return [f"course {k} do not match the log" for k, rows in state.get("course", {}).items()
            if [e["detail"] for e in state["log"] if e["action"] == "course_" + k] != rows]


def summary(cfg: dict, state: dict) -> str:
    rows, units = state["course"]["adults"], curriculum()
    if not rows:
        return "No adult has finished the course yet."
    order = {m["id"]: n for n, m in enumerate(sorted((m for m in state["masters"] if m["status"] == "passed"), key=lambda m: m["id"]))}
    shared = {}
    for r in state["course"]["units"]:
        shared.setdefault(r["seat"], {})[r["unit"]] = r["text"]
    with ProcessPoolExecutor(max_workers=4) as pool:
        jobs = {r["teacher"]: pool.submit(lessons_only, order[r["teacher"]], units, [shared[r["seat"]][u] for u in range(len(units))]) for r in rows}
        plain = {k: job.result()["exam"] for k, job in jobs.items()}

    def line(name, g):
        first = [r["exams"][0] for r in g if r["exams"]]
        return (f"| {name} | {sum(r['passed'] for r in g)}/{len(g)} | {sum(x >= PASS for x in first)}/{len(g)} | "
                f"{sum(r['before'] for r in g) / len(g):.0f}% | {sum(first) / max(1, len(first)):.0f}% | {sum(r['days'] for r in g) / len(g):.0f} | "
                f"{sum(plain[r['teacher']] for r in g) / len(g):.0f}% ({sum(plain[r['teacher']] >= PASS for r in g)}/{len(g)}) |")
    out = ["## Mastery course", "", f"Final exam: {ALL} new questions, one for each course word or phrase. {PASS}% or more passes.", "",
           "| Group | Passed | Passed first exam | Before | First exam | Days | Same lessons, no practice |", "|---|---|---|---|---|---|---|"]
    out += [line(f"{t['id']} {t['name']}", g) for t in cfg["teachers"] if (g := [r for r in rows if r["seat"] == t["id"]])]
    return "\n".join(out + [line("**All**", rows)])
