"""Doctoral French exam: closed-book questions and fixed marking (no AI marks itself)."""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from governance import AcademyError

EXAM_FILE = Path(__file__).resolve().parent.parent / "assets" / "exam.json"


def load_exam(name: str = "exam.json") -> dict:
    return json.loads((EXAM_FILE.parent / name).read_text(encoding="utf-8"))


def paper(section: dict) -> str:
    """Questions only. The answer key never goes to a candidate."""
    lines = [f"## {section['name']}", section["note"], ""]
    lines += [f"{q['id']}. {q['q']}" for q in section["questions"]]
    first = section["questions"][0]["id"]
    return "\n".join(lines) + ("\n\nRéponds seulement avec un objet JSON: numéro de question → réponse, "
                               f'par exemple {{"{first}": "réponse"}}. Réponds à toutes les questions.')


def _clean(text: str, accents: bool) -> str:
    text = unicodedata.normalize("NFC", str(text)).casefold().replace("’", "'").strip(" .;:!?\"«»()\u00a0")
    if not accents:
        text = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    return text


def is_correct(section: dict, question: dict, answer) -> bool:
    if answer is None or not str(answer).strip():
        return False
    keys = question["a"]
    if question.get("letter") or all(re.fullmatch("[A-E]", k) for k in keys):
        found = re.match(r"\s*([A-Ea-e])(?![^\W\d_])", str(answer))
        return bool(found) and found[1].upper() == keys[0]
    if section.get("mode") == "contains":
        given = _clean(answer, accents=False)
        if len(given) > 60 or re.search(r"\b(ou|or)\b|/", given):
            return False  # no hedging between answers
        return any(re.search(rf"(?<!\w){re.escape(_clean(k, False))}(?!\w)", given) for k in keys)
    return _clean(answer, accents=True) in [_clean(k, True) for k in keys]


def parse_answers(text: str) -> dict:
    """Read the last JSON object in a reply. Refuse to mark an unreadable paper."""
    for block in reversed(re.findall(r"\{[^{}]*\}", text, flags=re.S)):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        if data and all(str(k).strip().isdigit() for k in data):
            return {str(k).strip(): v for k, v in data.items()}
    raise AcademyError("the answer sheet could not be read")


def mark(exam: dict, answers: dict) -> dict:
    sections, wrong, right, total = {}, [], 0, 0
    for s in exam["sections"]:
        got = 0
        for q in s["questions"]:
            if is_correct(s, q, answers.get(str(q["id"]))):
                got += 1
            else:
                wrong.append({"id": q["id"], "given": answers.get(str(q["id"])), "expected": q["a"][0]})
        sections[s["name"]] = f"{got}/{len(s['questions'])}"
        right, total = right + got, total + len(s["questions"])
    percent = round(100 * right / total, 1)
    return {"right": right, "total": total, "percent": percent,
            "passed": 100 * right > exam["pass_above_percent"] * total, "sections": sections, "wrong": wrong}
