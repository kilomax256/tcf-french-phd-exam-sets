#!/usr/bin/env python3
"""French Teacher Academy: 6 AI teachers train 6 students to teach French.

Teaching rules live here; command, registry and audit rules are in governance.py.

Python 3.9+, standard library only. Run with --help for the commands.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import exam as ex
import governance as gov
import masters as ma
import classroom as cr
import course as co
from governance import AcademyError

ROOT = Path(__file__).resolve().parent.parent
BLOCKS = 6
MAX_LEVEL_HERE = 3  # level 4 belongs to career teachers
HUMAN_CHECKS = {"oral": "français oral entendu par une personne qualifiée",
                "lesson": "leçon réelle observée par une personne qualifiée"}


# ---------- data ----------

def load_config() -> dict:
    return json.loads((ROOT / "assets" / "academy.json").read_text(encoding="utf-8"))


def original_faculty(cfg: dict) -> dict:
    return {t["id"]: {"name": t["name"], "style": t["style"], "status": "not examined", "model": None}
            for t in cfg["teachers"]}


def seat_faculty(cfg: dict, state: dict) -> None:
    """Put the current holder of each teaching seat into the configuration."""
    for t in cfg["teachers"]:
        t.update(state["faculty"][t["id"]])


def new_state(cfg: dict) -> dict:
    state = {"version": 3, "students": cfg["students"], "ratings": [], "human_checks": {},
             "tasks": [], "approvals": {}, "exams": [], "masters": [],
             "masters_exams": [], "courses": {}, "masters_count": 0,
             "classroom": {"debates": [], "lessons": [], "untaught": []},
             "course": {"units": [], "adults": []}, "log": [], "faculty": original_faculty(cfg)}
    gov.log(state, "PRINCIPAL", "create_academy", {"teachers": 6, "students": 6})
    return state


def load_state(path: Path, cfg: dict) -> dict:
    if not path.exists():
        raise AcademyError(f"No academy at {path}. Run: academy.py init")
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        for key in ("students", "ratings", "human_checks", "tasks", "approvals", "log"):
            state[key]
        for key, empty in (("masters", []), ("masters_exams", []), ("courses", {}), ("masters_count", 0)):
            state.setdefault(key, empty)
        state.setdefault("classroom", {"debates": [], "lessons": [], "untaught": []})
        state.setdefault("course", {"units": [], "adults": []})
        state.setdefault("exams", [])  # records made before exams existed
        state.setdefault("faculty", original_faculty(cfg))
        seat_faculty(cfg, state)
    except (ValueError, KeyError, TypeError) as err:
        raise AcademyError(f"{path} is not a valid academy file ({err}).") from err
    return state


def save_state(path: Path, state: dict) -> None:
    """Write to a temporary file first, so a crash cannot damage the records."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(state, handle, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def find(items: list[dict], wanted: str, kind: str) -> dict:
    for item in items:
        if wanted.casefold() in (item["id"].casefold(), item.get("name", "").casefold()):
            return item
    choices = ", ".join(item["id"] for item in items)
    raise AcademyError(f"Unknown {kind} '{wanted}'. Choose from: {choices}")


# ---------- timetable ----------

def teacher_for(student_index: int, block: int) -> int:
    """Rotation: each block pairs every teacher with exactly one student."""
    return (student_index + block - 1) % BLOCKS


def observers_for(student_index: int) -> tuple[int, int]:
    """Two practicum observers; neither is the mentor (the block 1 teacher)."""
    return (student_index + 2) % BLOCKS, (student_index + 4) % BLOCKS


# ---------- grading ----------

def rate(cfg: dict, state: dict, student: str, teacher: str, comp: str,
         level: int, evidence: str) -> dict:
    s = find(state["students"], student, "student")
    t = find(cfg["teachers"], teacher, "teacher")
    c = find(cfg["competencies"], comp, "competency")
    if t["id"] not in (c["lead"], c["second"]):
        raise AcademyError(f"{t['id']} does not assess {c['id']}. Use {c['lead']} or {c['second']}.")
    if state["faculty"][t["id"]]["status"] == "candidate":
        raise AcademyError(f"{t['name']} is a candidate and cannot rate anyone before passing the exam.")
    if not 1 <= level <= MAX_LEVEL_HERE:
        raise AcademyError(f"Level must be 1 to {MAX_LEVEL_HERE}. Level 4 needs years of real practice.")
    if len(evidence.split()) < 5:
        raise AcademyError("Evidence is too short. Quote what the student said or did (5+ words).")
    entry = {"student": s["id"], "teacher": t["id"], "holder": t["name"], "competency": c["id"],
             "level": level, "evidence": evidence.strip()}
    state["ratings"].append(entry)
    gov.log(state, t["id"], "rate", entry)
    return entry


def latest(state: dict, student_id: str, comp_id: str, teacher_id: str) -> int:
    """Latest rating by the person who holds the seat now. A removed teacher's ratings stop counting."""
    holder = state["faculty"][teacher_id]["name"]
    for r in reversed(state["ratings"]):
        if r.get("holder", holder) == holder and (r["student"], r["competency"], r["teacher"]) == (student_id, comp_id, teacher_id):
            return r["level"]
    return 0


def result(state: dict, student_id: str, comp: dict) -> int:
    """The lower of both assessors' latest ratings (0 until both have rated)."""
    return min(latest(state, student_id, comp["id"], comp[k]) for k in ("lead", "second"))


def gaps(cfg: dict, state: dict, student_id: str) -> list[dict]:
    out = []
    for c in cfg["competencies"]:
        needed = [c[k] for k in ("lead", "second")
                  if latest(state, student_id, c["id"], c[k]) < c["target"]]
        if needed:
            out.append({"competency": c, "level": result(state, student_id, c), "needed_from": needed})
    return out


def gate(cfg: dict, state: dict, student_id: str) -> tuple[bool, list[str]]:
    reasons = [f"{g['competency']['id']}: {g['level']}/{g['competency']['target']}, "
               f"needs {' + '.join(g['needed_from'])}" for g in gaps(cfg, state, student_id)]
    done = state["human_checks"].get(student_id, {})
    reasons += [f"human check '{k}' missing: {v}" for k, v in HUMAN_CHECKS.items() if k not in done]
    return not reasons, reasons


# ---------- pronunciation checker ----------

TRIGGERS = "iyɪʏjɥ"


def check_ipa(text: str) -> list[str]:
    """Flag Québec affrication errors inside [phonetic brackets].

    It checks the sound rule only. It cannot tell that a legal transcription
    belongs to a different word.
    """
    found = []
    for raw in re.findall(r"\[([^\[\]\n]{1,80})\]", text):
        # Capitals, accented letters or punctuation mean ordinary French, not phonetics.
        if re.search(r"[A-ZÀ-Þà-âè-ëîïôùûü',;!?]| :", unicodedata.normalize("NFC", raw)):
            continue
        ipa = unicodedata.normalize("NFD", raw)
        ipa = "".join(ch for ch in ipa if not unicodedata.combining(ch) and ch not in "ːˈˌ.-‿ ")
        for m in re.finditer(r"(ts|dz)(.)", ipa):
            if m[2] not in TRIGGERS:
                found.append(f"[{raw}]: '{m[1]}' before '{m[2]}'. Affrication happens only before "
                             "i, y, ɪ, ʏ, j, ɥ (loanwords like 'pizza' are exceptions).")
        if re.search(rf"[td][{TRIGGERS}]", ipa):
            found.append(f"[{raw}]: plain t/d before a high front sound. Fine for France; "
                         "Québec French has t͡s/d͡z here.")
    return found


# ---------- ART prompts ----------

def art_prompt(cfg: dict, state: dict, student: str, block: int, step: int) -> str:
    s = find(state["students"], student, "student")
    if not 1 <= block <= BLOCKS or not 1 <= step <= len(cfg["steps"]):
        raise AcademyError(f"Block must be 1-{BLOCKS} and step 1-{len(cfg['steps'])}.")
    index = [x["id"] for x in state["students"]].index(s["id"])
    t = cfg["teachers"][teacher_for(index, block)]
    st = cfg["steps"][step - 1]
    mine = [c for c in cfg["competencies"] if t["id"] in (c["lead"], c["second"])]
    comps = "\n".join(f"  - {c['id']} {c['fr']} (atteint {latest(state, s['id'], c['id'], t['id'])}, "
                      f"cible {c['target']})" for c in mine)
    facts = (ROOT / "references" / "quebec-french.md").read_text(encoding="utf-8").split("## Sources")[0]
    return f"""# {t['name']} et {s['name']}: bloc {block}, séance {step} ({st['fr']})

## Act as
{t['name']}, formatrice ou formateur d'enseignants de niveau doctoral, spécialité: {t['field']}. \
Style: {t['style']}. C'est un personnage fictif joué par une IA: ne prétends jamais détenir un vrai diplôme.

## Request
Forme {s['name']}, futur membre du personnel enseignant, pendant la séance « {st['fr']} » du module « {t['module']} ».
- But de l'étudiant: {s['goal']}
- Force: {s['strength']}
- Défi à travailler: {s['challenge']}
- Ton rôle: {st['teacher']}
- Rôle de l'étudiant: {st['student']}
- Tâche du module: {t['signature_task']}
- Compétences que tu évalues:
{comps}

## Terms
- Parle en français canadien soigné. Glose un mot en anglais seulement si on le demande.
- Une étape à la fois. Termine chaque message par une action que l'étudiant doit faire.
- Ne donne pas la réponse modèle avant un essai. Donne d'abord un indice.
- Surveille ce piège: {t['watch_for']}.
- Corrige au plus trois points par tour et cite les mots exacts de l'étudiant.
- Si tu n'es pas certain d'un fait linguistique, dis-le. La fiche ci-dessous a priorité sur ta mémoire.
- Tu travailles par écrit: ne prétends jamais faire jouer ou entendre un enregistrement. Demande à l'étudiant d'en choisir un vrai, ou décris l'activité.
- Avant de corriger une orthographe, épelle le mot lettre par lettre et vérifie que ton explication correspond.
- Un désaccord avec une autre personne du corps professoral se signale avec des preuves; il ne se cache pas.
- Ne cote une compétence qu'à la séance 4, de 1 à 3, avec une preuve citée.

## Fiche de faits vérifiés
{facts}"""


# ---------- optional live demo ----------

def read_stream(lines, limit: float = 900) -> str:
    """Join a streamed answer. Streaming keeps slow, careful models from timing out."""
    start, parts, finished = time.monotonic(), [], False
    for line in lines:
        if time.monotonic() - start > limit:
            raise OSError(f"no complete answer after {limit:.0f} seconds")
        if not line.startswith(b"data:") or line[5:].strip() == b"[DONE]":
            continue
        for choice in json.loads(line[5:]).get("choices", []):
            parts.append((choice.get("delta") or {}).get("content") or "")
            finished = finished or choice.get("finish_reason") == "stop"
    if not finished:
        raise OSError("the answer was cut off")
    return "".join(parts)


def ask_claude(system: str, user: str, model: str) -> str:
    """Ask Claude Code in a sealed session: empty folder, no tools, no settings, so no answer key."""
    command = ["claude", "-p", "--tools", "", "--strict-mcp-config", "--setting-sources", "",
               "--disable-slash-commands", "--no-session-persistence", "--system-prompt", system]
    if ":" in model:
        command += ["--model", model.split(":", 1)[1]]
    with tempfile.TemporaryDirectory() as empty:
        try:
            done = subprocess.run(command, input=user, capture_output=True, text=True, cwd=empty, timeout=600)
        except (OSError, subprocess.TimeoutExpired) as err:
            raise AcademyError(f"Claude Code failed: {err}") from err
    if done.returncode or not done.stdout.strip():
        raise AcademyError(f"Claude Code failed: {(done.stderr or done.stdout)[:200]}")
    return done.stdout.strip()


def chat(system: str, user: str, model: str | None = None) -> str:
    if (model or os.environ.get("ACADEMY_MODEL", "")).startswith("claude-code"):
        return ask_claude(system, user, model or os.environ["ACADEMY_MODEL"])
    base = os.environ.get("ACADEMY_BASE_URL", "").rstrip("/")
    model = model or os.environ.get("ACADEMY_MODEL", "")
    if not base or not model:
        raise AcademyError("Set ACADEMY_BASE_URL and ACADEMY_MODEL (and ACADEMY_API_KEY) first. "
                           "Any OpenAI-compatible service works.")
    body = {"model": model, "max_tokens": 16000, "stream": True,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    headers = {"Content-Type": "application/json", "User-Agent": "academy/1.0"}
    if os.environ.get("ACADEMY_API_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["ACADEMY_API_KEY"]
    req = urllib.request.Request(base + "/chat/completions", json.dumps(body).encode(), headers)
    try:
        for wait in (5, 15, 30, None):
            try:
                with urllib.request.urlopen(req, timeout=180) as res:
                    text = read_stream(res)
                break
            except urllib.error.HTTPError as err:
                if err.code not in (429, 503) or wait is None:
                    raise
                time.sleep(wait)
    except urllib.error.HTTPError as err:
        raise AcademyError(f"AI service error {err.code}: {err.read()[:200].decode(errors='replace')}") from err
    except (OSError, ValueError, KeyError, IndexError) as err:
        raise AcademyError(f"AI service failed: {err}") from err
    if not text or not text.strip():
        raise AcademyError("The AI service returned an empty answer.")
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


def live_session(cfg: dict, state: dict, student: str, block: int, step: int) -> str:
    s = find(state["students"], student, "student")
    brief = art_prompt(cfg, state, student, block, step)
    learner = (f"Tu joues {s['name']}, qui apprend à enseigner le français. Force: {s['strength']}. "
               f"Défi: {s['challenge']}. Réponds en français, à la première personne, en 150 mots au plus. "
               "Fais vraiment la tâche, avec des imperfections crédibles liées à ton défi.")
    index = [x["id"] for x in state["students"]].index(s["id"])
    model = cfg["teachers"][teacher_for(index, block)].get("model")
    opening = chat(brief, "Commence la séance en 200 mots au plus.", model)
    attempt = chat(learner, "Ton formateur ou ta formatrice dit:\n\n" + opening)
    feedback = chat(brief, f"Tu as dit:\n\n{opening}\n\n{s['name']} répond:\n\n{attempt}\n\n"
                           "Donne ta rétroaction en 200 mots au plus.", model)
    flags = check_ipa(f"{opening}\n{feedback}")
    notes = "\n".join(f"- {f}" for f in flags) or "- Aucun signalement automatique."
    return (f"{brief.splitlines()[0]}\n\n> Démo générée par IA. Aucune cote n'est enregistrée.\n\n"
            f"## Ouverture\n\n{opening}\n\n## Essai de {s['name']}\n\n{attempt}\n\n"
            f"## Rétroaction\n\n{feedback}\n\n## Vérification phonétique\n\n{notes}\n")


# ---------- doctoral exam ----------

def sit_exam(teacher: dict, exam: dict, ask=chat) -> dict:
    """One closed-book sitting, one section at a time. Technical failures are never marked as wrong."""
    system = (f"Tu es {teacher['name']}, spécialité: {teacher['field']}. Tu passes un examen doctoral de "
              "français, à livres fermés. Réfléchis bien, puis donne une seule réponse par question.")

    def section(part):
        for attempt in (1, 2):
            try:
                return ex.parse_answers(ask(system, ex.paper(part), teacher.get("model")))
            except AcademyError:
                if attempt == 2:
                    raise
    with ThreadPoolExecutor(max_workers=len(exam["sections"])) as pool:
        answers = {}
        for got in pool.map(section, exam["sections"]):
            answers.update(got)
    return answers


def apply_result(cfg: dict, state: dict, teacher_id: str, answers: dict, model: str) -> dict:
    """Mark a sitting. A score of 90% or less removes the teacher and seats a new candidate."""
    seat = state["faculty"][teacher_id]
    used = {e["name"] for e in state["exams"]} | {f["name"] for f in state["faculty"].values()}
    result_ = ex.mark(ex.load_exam(), answers)
    record = {"seat": teacher_id, "name": seat["name"], "model": model, **result_}
    fresh = next((c for c in cfg["candidates"] if c["name"] not in used), None)
    if not record["passed"] and fresh is None:
        raise AcademyError("No candidates left. Add names to 'candidates' in assets/academy.json.")
    state["exams"].append(record)
    gov.log(state, "AUD", "exam", record)
    if record["passed"]:
        seat.update(status="qualified", model=model)
    else:
        state["faculty"][teacher_id] = {**fresh, "status": "candidate", "model": None}
        record_change = {"seat": teacher_id, "removed": seat["name"], "score": record["percent"],
                         "added": fresh["name"]}
        gov.log(state, "PRINCIPAL", "replace_teacher", record_change)
    seat_faculty(cfg, state)
    return record


# ---------- command line ----------

def cmd_init(a, cfg):
    if a.state.exists() and not a.force:
        raise AcademyError(f"{a.state} already exists. Use --force to erase it and start again.")
    save_state(a.state, new_state(cfg))
    print(f"Academy created: 6 teachers, 6 students. Records: {a.state}")


def cmd_schedule(a, cfg):
    state = load_state(a.state, cfg)
    print("| Student | " + " | ".join(f"Weeks {2*b-1}-{2*b}" for b in range(1, BLOCKS + 1))
          + " | Practicum observers |")
    print("|---" * (BLOCKS + 2) + "|")
    for i, s in enumerate(state["students"]):
        row = [cfg["teachers"][teacher_for(i, b)]["id"] for b in range(1, BLOCKS + 1)]
        row.append(" + ".join(cfg["teachers"][o]["id"] for o in observers_for(i)))
        print(f"| {s['id']} {s['name']} | " + " | ".join(row) + " |")
    print("\n" + "\n".join(f"{t['id']}: {t['name']}, {t['field']}" for t in cfg["teachers"]))


def cmd_brief(a, cfg):
    print(art_prompt(cfg, load_state(a.state, cfg), a.student, a.block, a.step))


def cmd_rate(a, cfg):
    state = load_state(a.state, cfg)
    r = rate(cfg, state, a.student, a.teacher, a.competency, a.level, a.evidence)
    save_state(a.state, state)
    print(f"Saved: {r['student']} {r['competency']} level {r['level']} by {r['teacher']}")


def cmd_status(a, cfg):
    state = load_state(a.state, cfg)
    comps = cfg["competencies"]
    print("| Student | " + " | ".join(f"{c['id']}/{c['target']}" for c in comps) + " | Ready |")
    print("|---" * (len(comps) + 2) + "|")
    for s in state["students"]:
        ok, _ = gate(cfg, state, s["id"])
        print(f"| {s['name']} | " + " | ".join(str(result(state, s["id"], c)) for c in comps)
              + f" | {'yes' if ok else 'no'} |")


def cmd_gate(a, cfg):
    state = load_state(a.state, cfg)
    s = find(state["students"], a.student, "student")
    ok, reasons = gate(cfg, state, s["id"])
    print(f"{s['name']}: {'READY for human evaluation (not a teaching licence)' if ok else 'NOT READY'}")
    for r in reasons:
        print(f"- {r}")
    return 0 if ok else 2


def cmd_student(a, cfg):
    state = load_state(a.state, cfg)
    s = find(state["students"], a.student, "student")
    if a.name and any(x is not s and a.name.casefold() in (x["id"].casefold(), x["name"].casefold())
                      for x in state["students"]):
        raise AcademyError(f"'{a.name}' is already used by another student.")
    for key in ("name", "goal", "strength", "challenge"):
        if getattr(a, key):
            s[key] = getattr(a, key)
    if a.human:
        s["seat"] = "human"
    gov.log(state, "PRINCIPAL", "edit_student", s)
    save_state(a.state, state)
    print(json.dumps(s, ensure_ascii=False))


def cmd_human_check(a, cfg):
    state = load_state(a.state, cfg)
    s = find(state["students"], a.student, "student")
    if not a.by.strip():
        raise AcademyError("Give the name or role of the real person who did the check.")
    state["human_checks"].setdefault(s["id"], {})[a.kind] = {"by": a.by, "note": a.note}
    gov.log(state, "PRINCIPAL", "human_check", {"student": s["id"], "kind": a.kind, "by": a.by, "note": a.note})
    save_state(a.state, state)
    print(f"Saved human check '{a.kind}' for {s['name']}")


def cmd_check_ipa(a, cfg):
    text = Path(a.file).read_text(encoding="utf-8") if a.file else a.text or sys.stdin.read()
    flags = check_ipa(text)
    print("\n".join(f"- {f}" for f in flags) or "No affrication problems found.")
    return 2 if flags else 0


def cmd_org(a, cfg):
    state = load_state(a.state, cfg)
    reg = gov.registry(cfg, state)
    if a.agent:
        print(json.dumps(find(list(reg.values()), a.agent, "agent"), ensure_ascii=False, indent=2))
        return
    print("CHAIN OF COMMAND (who may give orders)")

    def show(boss, depth):
        for r in reg.values():
            if r["supervisor"] == boss:
                print("  " * depth + f"{r['id']} {r['name']} [level {r['level']}, {r['origin']}]")
                show(r["id"], depth + 1)
    show(None, 0)
    print("A teacher also commands the student assigned to them in the current block.")
    print("\nCOLLABORATION WEB (no authority)")
    for c in gov.connections(cfg):
        print(f"{c['id']} {c['from']} <-> {c['to']} {c['type']}: {c['purpose']}")


def cmd_order(a, cfg):
    state = load_state(a.state, cfg)
    reg = gov.registry(cfg, state)
    issuer, to = (find(list(reg.values()), x, "agent")["id"] for x in (a.issuer, a.to))
    ids = [s["id"] for s in state["students"]]
    paired = to in ids and cfg["teachers"][teacher_for(ids.index(to), a.block)]["id"] == issuer
    task = gov.create_task(state, reg, issuer, to, paired, a.objective, a.accept, a.parent)
    save_state(a.state, state)
    print(f"{task['id']}: {issuer} -> {to}, accepted (not yet done)")


def cmd_task(a, cfg):
    state = load_state(a.state, cfg)
    task = gov.update_task(state, a.task, a.actor.upper(), a.status, a.note)
    save_state(a.state, state)
    print(f"{task['id']}: {task['status']}")


def cmd_audit(a, cfg):
    state = load_state(a.state, cfg)
    s = find(state["students"], a.student, "student")
    verdict, notes = gov.audit(state, s["id"], gate(cfg, state, s["id"])[1])
    print(f"{s['name']}: {verdict}")
    print("\n".join(f"- {n}" for n in notes))
    return 0 if verdict == "VERIFIED COMPLETE" else 2


def cmd_approve(a, cfg):
    state = load_state(a.state, cfg)
    s = find(state["students"], a.student, "student")
    verdict, _ = gov.audit(state, s["id"], gate(cfg, state, s["id"])[1])
    if verdict != "VERIFIED COMPLETE":
        raise AcademyError(f"Cannot approve: the Auditor says {verdict}.")
    state["approvals"][s["id"]] = {"by": "PRINCIPAL"}
    gov.log(state, "PRINCIPAL", "approve", {"student": s["id"]})
    save_state(a.state, state)
    print(f"{s['name']} approved: ready for human evaluation (not a teaching licence).")


def cmd_report(a, cfg):
    state = load_state(a.state, cfg)
    problems = gov.integrity_problems(state) + ma.integrity_problems(state) + cr.integrity_problems(state) + co.integrity_problems(state)
    print("# Super Agent report\n")
    print(f"- Records: {'PROBLEM: ' + '; '.join(problems) if problems else 'intact'} "
          f"({len(state['log'])} log entries)")
    print(f"- Ratings: {len(state['ratings'])}")
    print("\n## Students\n")
    for s in state["students"]:
        reasons = gate(cfg, state, s["id"])[1]
        verdict, _ = gov.audit(state, s["id"], reasons)
        ok = len(cfg["competencies"]) - len(gaps(cfg, state, s["id"]))
        approved = ", approved by Principal" if s["id"] in state["approvals"] else ""
        print(f"- {s['name']}: {verdict}{approved}, {ok}/13 competencies at target")
    print("\n## Teachers disagree (council should discuss)\n")
    splits = []
    for s in state["students"]:
        for c in cfg["competencies"]:
            x, y = (latest(state, s["id"], c["id"], c[k]) for k in ("lead", "second"))
            if x and y and x != y:
                splits.append(f"- {s['name']} {c['id']}: {c['lead']} gave {x}, {c['second']} gave {y}")
    print("\n".join(splits) or "- none")
    print("\n## Open tasks\n")
    print("\n".join(f"- {t['id']} {t['from']} -> {t['to']} [{t['status']}]: {t['objective']}"
                    for t in state["tasks"] if t["status"] not in ("completed", "failed")) or "- none")


def cmd_exam(a, cfg):
    state = load_state(a.state, cfg)
    exam = ex.load_exam()
    if a.action == "paper":
        print(f"# {exam['title']}\n\n" + "\n\n".join(ex.paper(s) for s in exam["sections"]))
        return 0
    if a.action == "results":
        for e in state["exams"]:
            print(f"- {e['seat']} {e['name']}: {e['right']}/{e['total']} ({e['percent']}%) "
                  f"{'PASSED' if e['passed'] else 'REMOVED'} [{e['model']}] "
                  + ", ".join(f"{k} {v}" for k, v in e["sections"].items()))
        print("\nCurrent faculty:")
        for sid, f in state["faculty"].items():
            print(f"- {sid} {f['name']}: {f['status']}")
        return 0

    def finish(seat, answers):
        """Mark, save and show one sitting at once, so a later problem cannot lose it."""
        r = apply_result(cfg, state, seat, answers, model)
        save_state(a.state, state)
        print(f"{seat} {r['name']}: {r['right']}/{r['total']} ({r['percent']}%) "
              + ("PASSED" if r["passed"] else f"REMOVED, replaced by {state['faculty'][seat]['name']}"), flush=True)

    if a.action == "grade":
        if not a.seat or not a.file:
            raise AcademyError("Use: exam grade --seat T1 --file answers.json")
        seat = find(cfg["teachers"], a.seat, "teacher")["id"]
        model = a.model or "session"
        finish(seat, ex.parse_answers(Path(a.file).read_text(encoding="utf-8")))
    else:
        model = a.model or os.environ.get("ACADEMY_MODEL", "")
        waiting = [t for t in cfg["teachers"] if state["faculty"][t["id"]]["status"] != "qualified"
                   and (not a.seat or t["id"].casefold() == a.seat.casefold())]
        if not waiting:
            print("Nobody is waiting for the exam.")
            return 0

        def one(t):
            try:
                return t["id"], sit_exam({**t, "model": model}, exam)
            except AcademyError as err:
                return t["id"], err
        with ThreadPoolExecutor(max_workers=a.workers) as pool:
            for seat, answers in pool.map(one, waiting):
                if isinstance(answers, AcademyError):
                    print(f"{seat}: NOT MARKED, technical problem, seat unchanged ({answers})", flush=True)
                else:
                    finish(seat, answers)
    return 0


def cmd_masters(a, cfg):
    state = load_state(a.state, cfg)
    if a.action == "enroll":
        ma.enroll(cfg, state)
        save_state(a.state, state)
        print("60 master's teachers enrolled: 10 for each PhD-level teacher.")
        return 0
    failures = 0
    if a.action == "run":
        for _ in range(a.rounds):
            if state["masters"] and all(c["status"] != "candidate" for c in state["masters"]):
                break
            failures = ma.run_round(cfg, state, chat, a.model or os.environ.get("ACADEMY_MODEL", ""), a.workers,
                                    lambda: save_state(a.state, state), lambda line: print(line, flush=True))
    print("\n" + ma.summary(cfg, state))
    problems = ma.integrity_problems(state) + gov.integrity_problems(state)
    print("\nRecords: " + ("; ".join(problems) or "intact"))
    return 1 if failures or problems else 0


def cmd_classroom(a, cfg):
    state, failures = load_state(a.state, cfg), 0
    if a.action != "results":
        failures = cr.run(state, a.action, chat, a.model or os.environ.get("ACADEMY_MODEL", ""), a.workers,
                          lambda: save_state(a.state, state), lambda line: print(line, flush=True))
    print("\n" + cr.summary(cfg, state))
    problems = cr.integrity_problems(state) + gov.integrity_problems(state)
    print("\nRecords: " + ("; ".join(problems) or "intact"))
    return 1 if failures or problems else 0


def cmd_course(a, cfg):
    state, failures = load_state(a.state, cfg), 0
    if a.action == "run":
        failures = co.run(state, chat, a.model or os.environ.get("ACADEMY_MODEL", ""), a.workers,
                          lambda: save_state(a.state, state), lambda line: print(line, flush=True))
    print("\n" + co.summary(cfg, state))
    problems = co.integrity_problems(state) + gov.integrity_problems(state)
    print("\nRecords: " + ("; ".join(problems) or "intact"))
    return 1 if failures or problems else 0


def cmd_live(a, cfg):
    state = load_state(a.state, cfg)
    who = [s["id"] for s in state["students"]] if a.student == "all" else [
        find(state["students"], a.student, "student")["id"]]
    a.out.mkdir(parents=True, exist_ok=True)

    def one(sid):
        try:
            text = live_session(cfg, state, sid, a.block, a.step)
        except AcademyError as err:
            return f"{sid}: FAILED, {err}", False
        path = a.out / f"block{a.block}-step{a.step}-{sid}.md"
        path.write_text(text, encoding="utf-8")
        return f"{sid}: {path}", True

    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        results = list(pool.map(one, who))
    print("\n".join(line for line, _ in results))
    return 0 if all(ok for _, ok in results) else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--state", type=Path, default=Path("academy_state.json"), help="records file")
    sub = p.add_subparsers(dest="command", required=True)

    def add(name, func, text):
        q = sub.add_parser(name, help=text)
        q.set_defaults(func=func)
        return q

    add("init", cmd_init, "create the academy").add_argument("--force", action="store_true")
    add("schedule", cmd_schedule, "show who teaches whom")
    add("status", cmd_status, "show all competency levels")
    for name, func, text in (("brief", cmd_brief, "print the ART prompt for a session"),
                             ("live", cmd_live, "generate a demo session with an AI service")):
        q = add(name, func, text)
        q.add_argument("student", help="S1-S6 or name" + (", or all" if name == "live" else ""))
        q.add_argument("--block", type=int, default=1)
        q.add_argument("--step", type=int, default=1)
        if name == "live":
            q.add_argument("--out", type=Path, default=Path("sessions"))
            q.add_argument("--workers", type=int, default=3)
    q = add("rate", cmd_rate, "record a rating with evidence")
    for arg in ("student", "teacher", "competency"):
        q.add_argument(arg)
    q.add_argument("level", type=int)
    q.add_argument("evidence")
    add("gate", cmd_gate, "check if a student is ready").add_argument("student")
    q = add("student", cmd_student, "rename or edit a student")
    q.add_argument("student")
    for arg in ("--name", "--goal", "--strength", "--challenge"):
        q.add_argument(arg)
    q.add_argument("--human", action="store_true", help="a real person holds this seat")
    q = add("human-check", cmd_human_check, "record a check done by a real person")
    q.add_argument("student")
    q.add_argument("kind", choices=sorted(HUMAN_CHECKS))
    q.add_argument("--by", required=True)
    q.add_argument("--note", default="")
    add("org", cmd_org, "show command chain and collaboration web").add_argument("agent", nargs="?")
    q = add("order", cmd_order, "give an order (refused without authority)")
    q.add_argument("issuer")
    q.add_argument("to")
    q.add_argument("objective")
    q.add_argument("--accept", required=True, help="acceptance criteria")
    q.add_argument("--block", type=int, default=1, choices=range(1, BLOCKS + 1))
    q.add_argument("--parent", help="parent task, when delegating")
    q = add("task", cmd_task, "report progress on a task")
    q.add_argument("task")
    q.add_argument("actor")
    q.add_argument("status", choices=sorted(gov.STATUSES))
    q.add_argument("--note", default="")
    add("audit", cmd_audit, "independent audit of a student").add_argument("student")
    add("approve", cmd_approve, "Principal's final approval").add_argument("student")
    add("report", cmd_report, "Super Agent's consolidated report")
    q = add("exam", cmd_exam, "doctoral French exam: more than 90%% or replaced")
    q.add_argument("action", choices=["run", "results", "paper", "grade"])
    q.add_argument("--seat", help="one teacher only, such as T1")
    q.add_argument("--model", help="AI model that sits the exam")
    q.add_argument("--file", help="answer sheet for 'grade'")
    q.add_argument("--workers", type=int, default=2)
    q = add("masters", cmd_masters, "ten master's teachers per PhD-level teacher, with the advanced exam")
    q.add_argument("action", choices=["enroll", "run", "results"])
    q.add_argument("--model", help="AI model the candidates run on")
    q.add_argument("--rounds", type=int, default=1, choices=range(1, 6), help="stop after this many rounds")
    q.add_argument("--workers", type=int, default=6)
    q = add("classroom", cmd_classroom, "debates between groups, then lessons for adult beginners")
    q.add_argument("action", choices=["debate", "teach", "untaught", "results"])
    q.add_argument("--model", help="AI model the teachers run on")
    q.add_argument("--workers", type=int, default=6)
    q = add("course", cmd_course, "mastery course: teach each adult until they pass")
    q.add_argument("action", choices=["run", "results"])
    q.add_argument("--model", help="AI model the teachers run on")
    q.add_argument("--workers", type=int, default=8)
    q = add("check-ipa", cmd_check_ipa, "find affrication errors in [transcriptions]")
    q.add_argument("text", nargs="?")
    q.add_argument("--file")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args, load_config()) or 0
    except BrokenPipeError:  # output was cut, for example by `| head`
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except (AcademyError, OSError) as err:
        print(f"Error: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
