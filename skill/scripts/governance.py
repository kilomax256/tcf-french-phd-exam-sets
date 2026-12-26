"""ART governance: registry, chain of command, collaboration web, orders, audit log.

Two networks are kept apart on purpose. `may_order` reads only the chain of
command. `connections` describes who works together and never grants authority.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone


class AcademyError(Exception):
    """A problem the user can fix."""


STATUSES = {"accepted": {"started", "blocked"}, "started": {"in_progress", "blocked", "failed"},
            "in_progress": {"awaiting_review", "blocked", "failed"}, "blocked": {"started", "failed"},
            "awaiting_review": {"completed", "in_progress", "failed"}, "completed": set(), "failed": set()}


# ---------- tamper-evident log ----------

def _digest(event: dict) -> str:
    body = {k: v for k, v in event.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def log(state: dict, actor: str, action: str, detail: dict) -> None:
    events = state["log"]
    event = {"n": len(events) + 1, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "actor": actor, "action": action, "detail": dict(detail),
             "previous": events[-1]["hash"] if events else ""}
    event["hash"] = _digest(event)
    events.append(event)


def integrity_problems(state: dict) -> list[str]:
    """Find edited, removed or unlogged records."""
    problems, previous = [], ""
    for i, e in enumerate(state["log"], 1):
        if e.get("n") != i or e.get("previous") != previous or e.get("hash") != _digest(e):
            problems.append(f"log entry {i} was changed or removed")
            break
        previous = e["hash"]
    logged = [e["detail"] for e in state["log"] if e["action"] == "rate"]
    if logged != state["ratings"]:
        problems.append("ratings do not match the log")
    if [e["detail"] for e in state["log"] if e["action"] == "exam"] != state["exams"]:
        problems.append("exam results do not match the log")
    holders = {e["detail"]["seat"]: e["detail"]["added"] for e in state["log"] if e["action"] == "replace_teacher"}
    passed = {(e["seat"], e["name"]) for e in state["exams"] if e["passed"]}
    for seat, f in state["faculty"].items():
        if f["name"] != holders.get(seat, f["name"]) or (
                f["status"] == "qualified") != ((seat, f["name"]) in passed):
            problems.append(f"{seat}'s status does not match the log")
    checks: dict = {}
    for e in state["log"]:
        if e["action"] == "human_check":
            d = e["detail"]
            checks.setdefault(d["student"], {})[d["kind"]] = {"by": d["by"], "note": d["note"]}
    if checks != state["human_checks"]:
        problems.append("human checks do not match the log")
    return problems


# ---------- Agent Identity Registry ----------

def registry(cfg: dict, state: dict) -> dict[str, dict]:
    rows = [dict(r) for r in cfg["institution"]]
    rows += [{"id": t["id"], "name": t["name"], "profession": "Formation à l'enseignement",
              "specialization": t["field"], "level": 4, "supervisor": "DIR", "origin": "ART_GENERATED",
              "agent_type": "ai_persona", "model": t.get("model"),
              "permissions": ["issue_orders"] if t.get("status") == "candidate" else ["issue_orders", "rate"],
              "exam_status": t.get("status", "not examined"),
              "limitations": "personnage IA; aucun diplôme réel; n'entend pas l'oral"} for t in cfg["teachers"]]
    rows += [{"id": s["id"], "name": s["name"], "profession": "Futur enseignant ou future enseignante",
              "specialization": s["goal"], "level": 5, "supervisor": "DIR",
              "origin": "USER_CREATED" if s.get("seat") == "human" else "ART_GENERATED",
              "agent_type": "human" if s.get("seat") == "human" else "ai_persona", "permissions": [],
              "limitations": "en formation"} for s in state["students"]]
    created = state["log"][0]["at"] if state["log"] else None
    for r in rows:
        r.update(department="Académie", project="FTA-1", created_at=created, created_by="PRINCIPAL",
                 model="aucun (humain)" if r["agent_type"] == "human" else r.get("model") or "modèle partagé de la séance",
                 active_tasks=[t["id"] for t in state["tasks"]
                               if t["to"] == r["id"] and t["status"] not in ("completed", "failed")])
    return {r["id"]: r for r in rows}


def connections(cfg: dict) -> list[dict]:
    """The collaboration web. It carries no command authority."""
    pairs: dict = {}
    for c in cfg["competencies"]:
        pairs.setdefault(tuple(sorted((c["lead"], c["second"]))), []).append(c["id"])
    web = [{"from": a, "to": b, "type": "peer_review", "purpose": "cotation indépendante: " + ", ".join(ids)}
           for (a, b), ids in sorted(pairs.items())]
    web += [{"from": "AUD", "to": t["id"], "type": "quality_review", "purpose": "vérifier les preuves"}
            for t in cfg["teachers"]]
    web.append({"from": "SUPER", "to": "AUD", "type": "consultation", "purpose": "lire les verdicts"})
    return [{"id": f"L{i}", "project": "FTA-1", "status": "active", **w} for i, w in enumerate(web, 1)]


# ---------- orders ----------

def may_order(reg: dict, issuer: str, to: str, paired: bool) -> tuple[bool, str]:
    for who in (issuer, to):
        if who not in reg:
            return False, f"unknown agent {who}"
    if issuer == to:
        return False, "an agent cannot give orders to itself"
    if "issue_orders" not in reg[issuer]["permissions"]:
        return False, f"{issuer} has no command role"
    if issuer == "PRINCIPAL":
        return True, "Principal has final authority"
    if to == "AUD":
        return False, "the Auditor is independent and answers only to the Principal"
    if issuer.startswith("T") and to.startswith("S") and to != "SUPER":
        return (True, "assigned for this block") if paired else (
            False, f"{to} is not assigned to {issuer} in this block")
    boss = reg[to]["supervisor"]
    while boss:
        if boss == issuer:
            return True, "in the chain of command"
        boss = reg[boss]["supervisor"]
    return False, f"{to} is outside the command scope of {issuer}"


def create_task(state: dict, reg: dict, issuer: str, to: str, paired: bool, objective: str,
                acceptance: str, parent: str | None = None) -> dict:
    ok, why = may_order(reg, issuer, to, paired)
    if not ok:
        raise AcademyError(f"Order refused: {why}.")
    if not objective.strip() or not acceptance.strip():
        raise AcademyError("An order needs an objective and acceptance criteria.")
    if parent:
        owner = find_task(state, parent)
        if owner["to"] != issuer:
            raise AcademyError(f"Order refused: {parent} is not assigned to {issuer}.")
    task = {"id": f"K{len(state['tasks']) + 1}", "project": "FTA-1", "from": issuer, "to": to,
            "parent": parent, "objective": objective, "acceptance": acceptance,
            "verification": "AUD", "status": "accepted", "result": ""}
    state["tasks"].append(task)
    log(state, issuer, "order", task)
    return task


def find_task(state: dict, task_id: str) -> dict:
    for t in state["tasks"]:
        if t["id"].casefold() == task_id.casefold():
            return t
    raise AcademyError(f"Unknown task '{task_id}'.")


def update_task(state: dict, task_id: str, actor: str, status: str, note: str) -> dict:
    task = find_task(state, task_id)
    if status not in STATUSES[task["status"]]:
        allowed = ", ".join(sorted(STATUSES[task["status"]])) or "nothing, it is closed"
        raise AcademyError(f"{task['id']} is {task['status']}. Next can be: {allowed}.")
    reviewing = task["status"] == "awaiting_review"
    if reviewing and actor != "AUD":
        raise AcademyError("Only AUD can close or return a task that is awaiting review.")
    if not reviewing and actor != task["to"]:
        raise AcademyError(f"Only {task['to']} can report on {task['id']}.")
    if status in ("awaiting_review", "completed", "failed", "blocked") and not note.strip():
        raise AcademyError("Add --note with the result, evidence or reason.")
    task["status"], task["result"] = status, note or task["result"]
    log(state, actor, "task_update", {"task": task["id"], "status": status, "note": note})
    return task


# ---------- independent audit ----------

def audit(state: dict, student_id: str, missing: list[str]) -> tuple[str, list[str]]:
    problems = integrity_problems(state)
    if problems:
        return "FAILED", problems
    rated = [r for r in state["ratings"] if r["student"] == student_id]
    if not rated:
        return "UNVERIFIED", ["no ratings yet"]
    seen: dict = {}
    for r in rated:
        seen.setdefault(r["evidence"].casefold(), set()).add(r["teacher"])
    copied = [e for e, who in seen.items() if len(who) > 1]
    if copied:
        return "FAILED", [f"two teachers used identical evidence: « {e} »" for e in copied]
    if not missing:
        return "VERIFIED COMPLETE", []
    if all(m.startswith("human check") for m in missing):
        return "BLOCKED", missing
    return "PARTIALLY COMPLETE", missing
