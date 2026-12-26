"""The invigilator: watches every sitting, voids any that break a rule, and checks finished work for copying."""
from __future__ import annotations

import hashlib
import itertools
import json
import re
import subprocess
import tempfile
import threading
from datetime import datetime, timezone

from governance import AcademyError

RULES = ["One candidate, one new private session for each part.", "No tools, web, helpers, files or notes. The room is an empty folder.",
         "The candidate receives only the question paper, never an answer key or another candidate's work.",
         "Papers must not change during the exam. Answers are sealed with a fingerprint when handed in.",
         "A sitting that breaks a rule is void and must be taken again."]


def seal(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def breaches(info: dict, model: str) -> list[str]:
    """What the session record shows. Anything missing counts as a breach, not as a pass."""
    web, bad = (info.get("usage") or {}).get("server_tool_use"), []
    if info.get("num_turns") != 1:
        bad.append("more than one turn")
    if web is None or any(web.values()):
        bad.append("web use")
    if info.get("permission_denials") != []:
        bad.append("tried to use a tool")
    if (info.get("subagent_stats") or {}).get("spawned") != 0:
        bad.append("called a helper")
    if list(info.get("modelUsage") or {}) != [model]:
        bad.append("someone else answered")
    if not info.get("session_id"):
        bad.append("no session record")
    return bad


class Invigilator:
    def __init__(self, papers: dict, log: list):
        self.papers, self.log, self.lock = {n: seal(p) for n, p in papers.items()}, log, threading.Lock()
        for n, p in papers.items():
            if re.search(r"^\W*(corrigé|réponses? correctes?|answer key|clé de correction)\b", "\n".join(p.values()), re.M | re.I):
                raise AcademyError(f"set {n} seems to contain an answer key")

    def room(self, who: str, n: int, part: str, paper: str):
        """A private room for one candidate and one part. Returns the only way to put the paper to them."""
        def ask(system: str, user: str, model: str) -> str:
            start, name = now(), model.split(":", 1)[1]
            if not user.startswith(paper):
                raise AcademyError("the candidate was not given the exact paper")
            command = ["claude", "-p", "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands",
                       "--no-session-persistence", "--output-format", "json", "--model", name, "--system-prompt", system]
            with tempfile.TemporaryDirectory() as empty:
                try:
                    done = subprocess.run(command, input=user, capture_output=True, text=True, cwd=empty, timeout=600)
                    info = json.loads(done.stdout)
                except (OSError, ValueError, subprocess.TimeoutExpired) as err:
                    raise AcademyError(f"the session failed: {str(err)[:200]}") from err
            if done.returncode or info.get("is_error") or not info.get("result"):
                raise AcademyError(f"the session failed: {str(info.get('result'))[:200]}")
            bad = breaches(info, name)
            with self.lock:
                if any(r["session"] == info.get("session_id") for r in self.log):
                    bad.append("shared a session with another sitting")
                self.log.append({"candidate": who, "set": n, "part": part, "start": start, "end": now(), "session": info.get("session_id"), "model": name, "breaches": bad})
            if bad:
                raise AcademyError("VOID, stopped by the invigilator: " + ", ".join(bad))
            return info["result"]
        return ask


def runs(text: str, size: int = 8) -> set:
    w = re.findall(r"\w+", text.casefold())
    return {tuple(w[i:i + size]) for i in range(len(w) - size + 1)}


def copying(people: list, papers: dict, room: dict) -> list[dict]:
    """Shared eight-word runs between two candidates on the same task. Wording from the paper itself does not count."""
    out = []
    for n, paper in papers.items():
        for key in ("ecrit", "parole"):
            given = runs(paper[key])
            for i in range(len(room[f"{people[0]['id']}-{n}-{key}"]["texts"])):
                mine = {t["id"]: runs(room[f"{t['id']}-{n}-{key}"]["texts"][i]) - given for t in people}
                for a, b in itertools.combinations(mine, 2):
                    share = 100 * len(mine[a] & mine[b]) / max(1, min(len(mine[a]), len(mine[b])))
                    out.append({"pair": f"{a} and {b}", "set": n, "part": key, "task": i + 1, "share": round(share, 1)})
    return sorted(out, key=lambda r: -r["share"])


def report(people: list, papers: dict, room: dict, guard: Invigilator) -> tuple[str, list[str], list[str]]:
    problems, log = [], guard.log
    if {n: seal(p) for n, p in papers.items()} != guard.papers:
        problems.append("a paper changed during the exam")
    for name, r in room.items():
        if r.get("seal") != seal({k: v for k, v in r.items() if k != "seal"}):
            problems.append(f"{name}: answers changed after they were handed in")
        who, n, part = name.split("-")
        if not any((x["candidate"], str(x["set"]), x["part"]) == (who, n, part) and not x["breaches"] for x in log):
            problems.append(f"{name}: no clean session on record")
    sessions = [r["session"] for r in log]
    if len(set(sessions)) != len(sessions):
        problems.append("two sittings shared a session")
    pairs, voids = copying(people, papers, room), [r for r in log if r["breaches"]]
    similar = [f"{p['pair']}, set {p['set']} {p['part']} task {p['task']}: {p['share']}% shared wording" for p in pairs if p["share"] >= 10]
    same = {n: {k: len({json.dumps(room[f"{t['id']}-{n}-{k}"]["answers"]) for t in people}) for k in ("oral", "lecture")} for n in papers}
    out = ["# Invigilator's report", "", f"**Result: {'no rule was broken' if not problems and not voids else 'see the rule problems below'}. Similar wording to review: {len(similar)} pairs.**", "", "## Rules", ""]
    out += [f"- {r}" for r in RULES] + ["", "## What was recorded", "", f"- Finished sittings: {len(room)}", f"- Private sessions: {len(sessions)}, all different: {'yes' if len(set(sessions)) == len(sessions) else 'NO'}",
            f"- Sittings voided: {len(voids)}", f"- Highest shared wording between two candidates on one task: {pairs[0]['share']}% (10% or more is listed for review)", "",
            "## Rule problems", ""] + ([f"- {p}" for p in problems] or ["None."])
    out += ["", "## Similar wording to review", "", "These pairs share many eight-word runs on the same task. If their sessions are clean, they had no way to copy: the likely "
            "cause is related AI models answering the same prompt, sometimes with facts the paper supplies.", ""] + ([f"- {p}" for p in similar] or ["None."])
    out += ["", "## Who sat the exam", "", "| Seat | Candidate | AI model |", "|---|---|---|"]
    out += [f"| {t['id']} | {t['name']} | {', '.join(sorted({r['model'] for r in log if r['candidate'] == t['id']}))} |" for t in people]
    out += ["", "## Multiple-choice sheets", "", "| Set | Different listening sheets out of 6 | Different reading sheets out of 6 |", "|---|---|---|"]
    out += [f"| {n} | {s['oral']} | {s['lecture']} |" for n, s in same.items()]
    out += ["", "Matching sheets are not proof of copying. Each question has one best answer, so good candidates should mostly agree. The session records show they had no contact.", "",
            "## Session log (UTC)", "", "| Candidate | Set | Part | Start | End | Session | Result |", "|---|---|---|---|---|---|---|"]
    names = {"oral": "Listening", "lecture": "Reading", "ecrit": "Writing", "parole": "Speaking"}
    out += [f"| {r['candidate']} | {r['set']} | {names[r['part']]} | {r['start']} | {r['end']} | {str(r['session'])[:8]} | {', '.join(r['breaches']) or 'clean'} |"
            for r in sorted(log, key=lambda r: (r["candidate"], r["set"], r["start"]))]
    return "\n".join(out) + "\n", problems, similar
