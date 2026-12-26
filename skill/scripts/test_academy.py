"""Run: python3 scripts/test_academy.py"""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import academy as ac
import exam as ex
import governance as gov
import masters as ma
import classroom as cr
import course as co
import invigilator as inv
import tcf
import director as di
import even_choices as ev
import random
from learner import Learner

PROOF = "Tu as dit: écoute encore, tu ou tout?"


class AcademyTest(unittest.TestCase):
    def setUp(self):
        self.cfg = ac.load_config()
        self.state = ac.new_state(ac.load_config())

    def pass_all(self, sid="S1"):
        for c in self.cfg["competencies"]:
            for who in ("lead", "second"):
                ac.rate(self.cfg, self.state, sid, c[who], c["id"], c["target"], f"{PROOF} ({c[who]})")

    def test_design_is_complete(self):
        self.assertEqual([len(self.cfg[k]) for k in ("teachers", "students", "competencies")], [6, 6, 13])
        ids = {t["id"] for t in self.cfg["teachers"]}
        self.assertEqual({c["lead"] for c in self.cfg["competencies"]}, ids)
        for c in self.cfg["competencies"]:
            self.assertIn(c["second"], ids - {c["lead"]})

    def test_rotation(self):
        for b in range(1, 7):
            self.assertEqual({ac.teacher_for(s, b) for s in range(6)}, set(range(6)))
        for s in range(6):
            self.assertEqual({ac.teacher_for(s, b) for b in range(1, 7)}, set(range(6)))
            obs = ac.observers_for(s)
            self.assertEqual(len(set(obs) | {ac.teacher_for(s, 1)}), 3)

    def test_bad_ratings_are_refused(self):
        for args in (("S1", "T1", "C3", 2, PROOF), ("S1", "T3", "C3", 4, PROOF), ("S1", "T3", "C3", 0, PROOF),
                     ("S1", "T3", "C3", 2, "Bravo!"), ("S9", "T3", "C3", 2, PROOF)):
            with self.assertRaises(ac.AcademyError):
                ac.rate(self.cfg, self.state, *args)
        self.assertEqual(self.state["ratings"], [])

    def test_lower_latest_rating_counts(self):
        c3 = self.cfg["competencies"][2]
        ac.rate(self.cfg, self.state, "S1", "T3", "C3", 3, PROOF)
        self.assertEqual(ac.result(self.state, "S1", c3), 0)
        ac.rate(self.cfg, self.state, "S1", "T4", "C3", 1, PROOF)
        self.assertEqual(ac.result(self.state, "S1", c3), 1)
        ac.rate(self.cfg, self.state, "S1", "T4", "C3", 3, PROOF)
        self.assertEqual(ac.result(self.state, "S1", c3), 3)

    def test_gate_needs_humans(self):
        self.pass_all()
        self.assertEqual(len(ac.gate(self.cfg, self.state, "S1")[1]), 2)
        self.state["human_checks"]["S1"] = {"oral": {}, "lesson": {}}
        self.assertTrue(ac.gate(self.cfg, self.state, "S1")[0])
        self.assertFalse(ac.gate(self.cfg, self.state, "S2")[0])

    def test_ipa(self):
        for good in ("tu [t͡sy]", "Dieu [d͡zjø]", "deux [dø]", "petite [pət͡sɪt]", "tout [tu]", "/ty/", "[t͡s]",
                     "[Choix : intention formulée pour les élèves.]", "[Femme]", "[à discuter]"):
            self.assertEqual(ac.check_ipa(good), [], good)
        for bad in ("deux [d͡zø]", "tout [tsu]", "tu [ty]"):
            self.assertEqual(len(ac.check_ipa(bad)), 1, bad)

    def test_fact_sheet_passes_its_own_check(self):
        self.assertEqual(ac.check_ipa((ac.ROOT / "references/quebec-french.md").read_text("utf-8")), [])

    def test_every_prompt_builds(self):
        for s in self.cfg["students"]:
            for b in range(1, 7):
                for step in range(1, 5):
                    text = ac.art_prompt(self.cfg, self.state, s["id"], b, step)
                    for part in ("## Act as", "## Request", "## Terms", s["name"], "deux [dø]"):
                        self.assertIn(part, text)
        with self.assertRaises(ac.AcademyError):
            ac.art_prompt(self.cfg, self.state, "S1", 7, 1)

    def test_chain_of_command(self):
        reg = gov.registry(self.cfg, self.state)
        self.assertEqual(len(reg), 16)
        cases = [("PRINCIPAL", "AUD", False, True), ("SUPER", "T1", False, True), ("DIR", "S1", False, True),
                 ("T1", "S1", True, True), ("T1", "S1", False, False), ("T1", "T2", False, False),
                 ("T1", "SUPER", False, False), ("SUPER", "AUD", False, False), ("DIR", "SUPER", False, False),
                 ("S1", "S2", False, False), ("AUD", "T1", False, False), ("X", "T1", False, False)]
        for issuer, to, paired, expected in cases:
            self.assertEqual(gov.may_order(reg, issuer, to, paired)[0], expected, (issuer, to, paired))
        for link in gov.connections(self.cfg):  # collaborating never gives command
            if link["from"].startswith("T"):
                self.assertFalse(gov.may_order(reg, link["from"], link["to"], False)[0])

    def test_tasks_need_independent_review(self):
        reg = gov.registry(self.cfg, self.state)
        t = gov.create_task(self.state, reg, "DIR", "T1", False, "Préparer", "Plan écrit")
        with self.assertRaises(ac.AcademyError):
            gov.update_task(self.state, t["id"], "T1", "completed", "fini")
        for status in ("started", "in_progress", "awaiting_review"):
            gov.update_task(self.state, t["id"], "T1", status, "plan joint")
        with self.assertRaises(ac.AcademyError):
            gov.update_task(self.state, t["id"], "T1", "completed", "fini")
        self.assertEqual(gov.update_task(self.state, t["id"], "AUD", "completed", "ok")["status"], "completed")
        with self.assertRaises(ac.AcademyError):  # cannot delegate someone else's task
            gov.create_task(self.state, reg, "T2", "S2", True, "x", "y", parent=t["id"])

    def verdict(self):
        return gov.audit(self.state, "S1", ac.gate(self.cfg, self.state, "S1")[1])[0]

    def test_audit_verdicts(self):
        self.assertEqual(self.verdict(), "UNVERIFIED")
        ac.rate(self.cfg, self.state, "S1", "T3", "C3", 3, PROOF)
        self.assertEqual(self.verdict(), "PARTIALLY COMPLETE")
        self.pass_all()
        self.assertEqual(self.verdict(), "BLOCKED")
        self.state["ratings"][0]["level"] = 1  # tampering
        self.assertEqual(self.verdict(), "FAILED")

    def test_audit_catches_copied_evidence_and_edited_log(self):
        ac.rate(self.cfg, self.state, "S1", "T3", "C3", 3, PROOF)
        ac.rate(self.cfg, self.state, "S1", "T4", "C3", 3, PROOF)
        self.assertEqual(self.verdict(), "FAILED")
        self.state["log"][0]["actor"] = "T1"
        self.assertIn("log entry 1", gov.integrity_problems(self.state)[0])

    def test_full_path_to_approval(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "s.json"
            self.pass_all()
            ac.save_state(f, self.state)

            def run(*args):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    return ac.main(["--state", str(f), *args])
            self.assertEqual(run("approve", "S1"), 1)
            for kind in ("oral", "lesson"):
                self.assertEqual(run("human-check", "S1", kind, "--by", "Prof"), 0)
            for cmd in ("audit", "approve"):
                self.assertEqual(run(cmd, "S1"), 0)
            for cmd in (["report"], ["org"], ["org", "T1"], ["order", "T1", "S1", "x", "--accept", "y"]):
                self.assertEqual(run(*cmd), 0)
            self.assertEqual(run("order", "T1", "S2", "x", "--accept", "y"), 1)

    def answers(self, wrong=0):
        qs = [q for s in ex.load_exam()["sections"] for q in s["questions"]]
        return {str(q["id"]): "zzz" if i < wrong else q["a"][0] for i, q in enumerate(qs)}

    def test_exam_pass_line_is_above_90(self):
        exam = ex.load_exam()
        self.assertEqual([len(s["questions"]) for s in exam["sections"]], [10] * 4)
        for wrong, percent, passed in ((0, 100, True), (3, 92.5, True), (4, 90, False), (40, 0, False)):
            r = ex.mark(exam, self.answers(wrong))
            self.assertEqual((r["percent"], r["passed"]), (percent, passed))

    def test_exam_paper_hides_the_key(self):
        for s in ex.load_exam()["sections"]:
            self.assertNotIn('"a"', ex.paper(s))

    def test_exam_marking(self):
        a, b, c, d = ex.load_exam()["sections"]
        yes = [(a, 8, " Vînt. "), (b, 14, "D) [pət͡sɪt]"), (c, 26, "Michèle Lalonde"), (d, 39, "TECFÉE"),
               (d, 33, "C7"), (c, 23, 1977), (c, 21, "b"), (c, 30, "à cette heure")]
        no = [(a, 8, "vint"), (a, 5, "entendu"), (b, 14, "A"), (c, 23, "1961 ou 1977"), (d, 33, "17"),
              (b, 11, "Aucune"), (d, 34, None), (d, 36, "B")]
        for cases, expected in ((yes, True), (no, False)):
            for s, n, given in cases:
                q = next(q for q in s["questions"] if q["id"] == n)
                self.assertEqual(ex.is_correct(s, q, given), expected, (n, given))
        self.assertEqual(ex.parse_answers('réflexion {x}\n```json\n{"1": "fallu"}\n```'), {"1": "fallu"})
        with self.assertRaises(ac.AcademyError):
            ex.parse_answers("je ne sais pas")

    def test_failed_teacher_is_replaced(self):
        self.pass_all()
        c12 = next(c for c in self.cfg["competencies"] if c["id"] == "C12")
        r = ac.apply_result(self.cfg, self.state, "T1", self.answers(4), "m")
        self.assertFalse(r["passed"])
        self.assertEqual(self.cfg["teachers"][0]["name"], "Dre Coralie Desrosiers")
        self.assertEqual(ac.result(self.state, "S1", c12), 0)  # the old ratings stop counting
        with self.assertRaises(ac.AcademyError):
            ac.rate(self.cfg, self.state, "S1", "T1", "C12", 3, PROOF)
        self.assertEqual(gov.integrity_problems(self.state), [])
        self.assertTrue(ac.apply_result(self.cfg, self.state, "T1", self.answers(3), "m")["passed"])
        ac.rate(self.cfg, self.state, "S1", "T1", "C12", 3, PROOF)
        self.assertEqual(gov.integrity_problems(self.state), [])
        self.state["faculty"]["T2"]["status"] = "qualified"  # self-promotion
        self.assertTrue(gov.integrity_problems(self.state))

    def test_grade_command_saves_the_result(self):
        with tempfile.TemporaryDirectory() as d:
            f, sheet = Path(d) / "s.json", Path(d) / "a.json"
            sheet.write_text(json.dumps(self.answers(4)), "utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                ac.main(["--state", str(f), "init"])
                self.assertEqual(ac.main(["--state", str(f), "exam", "grade", "--seat", "T2",
                                          "--file", str(sheet)]), 0)
            self.assertIn("REMOVED", out.getvalue())
            self.assertEqual(json.loads(f.read_text("utf-8"))["faculty"]["T2"]["status"], "candidate")

    def test_read_stream(self):
        def chunk(text, end=None):
            return b"data: " + json.dumps({"choices": [{"delta": {"content": text}, "finish_reason": end}]}).encode()
        self.assertEqual(ac.read_stream([b": hi", chunk("bon"), chunk("jour", "stop"), b"data: [DONE]"]), "bonjour")
        for broken in ([chunk("bon")], [chunk("bon", "length")]):
            with self.assertRaises(OSError):
                ac.read_stream(broken)

    def test_masters_groups(self):
        with self.assertRaises(ac.AcademyError):  # unqualified teachers cannot take a group
            ma.enroll(self.cfg, self.state)
        for sid in list(self.state["faculty"]):
            ac.apply_result(self.cfg, self.state, sid, self.answers(), "m")
        ma.enroll(self.cfg, self.state)
        exam = ex.load_exam("exam_advanced.json")
        key = {str(q["id"]): q["a"][0] for s in exam["sections"] for q in s["questions"]}
        self.assertEqual((len(key), ex.mark(exam, key)["percent"]), (40, 100))
        calls = []

        def ask(system, user, model=None):
            calls.append(user)
            if "Rédige un cours" in user:
                self.assertNotIn("___", user)  # teachers never see the questions
                return "mot " * 600
            self.assertIn("mot mot", system)  # candidates get their teacher's course
            bad = "Adèle" in system
            return json.dumps({k: "zzz" if bad and int(k) < 5 else v for k, v in key.items()})
        self.assertEqual(ma.run_round(self.cfg, self.state, ask, "m", 4, lambda: None, lambda _: None), 0)
        results = self.state["masters_exams"]
        removed = [e for e in results if not e["passed"]]
        self.assertEqual((len(results), len(removed)), (60, 3))  # 36/40 = 90% is not enough
        self.assertEqual(sum(c["status"] == "candidate" for c in self.state["masters"]), 3)
        for seat in self.state["faculty"]:
            live = [c for c in self.state["masters"] if c["seat"] == seat and c["status"] != "removed"]
            self.assertEqual(len(live), 10)
        self.assertEqual(ma.integrity_problems(self.state) + gov.integrity_problems(self.state), [])
        results[0]["percent"] = 99
        self.assertTrue(ma.integrity_problems(self.state))

    def test_classroom(self):
        bank = ex.load_exam("classroom.json")
        for sheet, n in [(bank["cases"], 30)] + [(f, 20) for f in bank["forms"]]:
            self.assertEqual(len(sheet["sections"][0]["questions"]), n)
        with self.assertRaises(ac.AcademyError):
            cr.pairs(self.state)
        self.state["courses"] = {f"T{i}": {"text": "cours"} for i in range(1, 7)}
        self.state["masters"] = [{"id": f"M{n:03}", "name": f"N{n}", "seat": f"T{n // 10 + 1}", "status": "passed"} for n in range(60)]
        duo = cr.pairs(self.state)
        self.assertEqual((len(duo), len({t["id"] for p in duo for t in p})), (30, 60))
        self.assertTrue(all(a["seat"] != b["seat"] for a, b in duo))
        key = {str(q["id"]): q["a"][0] for q in bank["cases"]["sections"][0]["questions"]}
        form = [q["q"] for f in bank["forms"] for q in f["sections"][0]["questions"]]

        def ask(system, user, model=None):
            if "Débats avec" in system:
                return "argument"
            if "Termine le débat" in system:
                return json.dumps(key)
            if "Juge 30" in system or "Relis tes" in system:
                bad = int(system.split("ACT AS\nN")[1].split(",")[0]) < 10
                return json.dumps({**key, "1": "B"} if bad else key)
            for q in form:  # neither the teacher nor the practice ever contains a test question
                self.assertNotIn(q, system + user)
            return "le bail = the lease\nle loyer = the rent"
        for stage in ("debate", "teach", "untaught"):
            self.assertEqual(cr.run(self.state, stage, ask, "m", 4, lambda: None, lambda _: None), 0)
        room = self.state["classroom"]
        self.assertEqual([len(room[k]) for k in ("debates", "lessons", "untaught")], [60, 60, 60])
        fixed = [r for r in room["debates"] if r["before"]["right"] == 29]
        self.assertEqual((len(fixed), {r["alone"]["right"] for r in fixed}, {r["after"]["right"] for r in fixed}), (10, {29}, {30}))
        self.assertLess(cr.mean(room["untaught"], "after"), 35)  # no lesson: guessing only
        self.assertEqual({r["first_form"] for r in room["lessons"]}, {1, 2})
        self.assertEqual(cr.integrity_problems(self.state), [])
        room["lessons"][0]["success"] = "changed"
        self.assertTrue(cr.integrity_problems(self.state))

    def test_learner_knows_only_what_it_is_taught(self):
        question = '"Le bail" is: A) the lease B) the heating bill C) the deposit D) the landlord'
        for lesson, letter in (("le bail = the lease", "A"), ("le bail = the landlord", "D")):
            replies = []
            for seed in range(40):
                person = Learner(seed)
                self.assertTrue(person.answer(question)[1])  # before the lesson: a guess
                person.study(lesson + "\nle loyer = the rent")
                replies.append(person.answer(question)[0])
            self.assertGreater(replies.count(letter), 34)

    def test_invigilator(self):
        clean = {"num_turns": 1, "usage": {"server_tool_use": {"web_search_requests": 0}}, "permission_denials": [],
                 "subagent_stats": {"spawned": 0}, "modelUsage": {"m": {}}, "session_id": "a"}
        self.assertEqual(inv.breaches(clean, "m"), [])
        for change in ({"num_turns": 2}, {"usage": {}}, {"usage": {"server_tool_use": {"web_search_requests": 1}}}, {"permission_denials": [1]},
                       {"subagent_stats": {"spawned": 1}}, {"modelUsage": {"other": {}}}, {"session_id": None}):
            self.assertTrue(inv.breaches({**clean, **change}, "m"), change)
        people = [{"id": "T1", "name": "a"}, {"id": "T2", "name": "b"}]
        papers = {1: {"oral": "x", "lecture": "x", "ecrit": "sujet", "parole": "sujet"}}
        room, log = {}, []
        for t in ("T1", "T2"):
            for part in tcf.PARTS:
                got = {"answers": {"1": "A"}} if part in ("oral", "lecture") else {"texts": [f"{t}{part}{i} " + " ".join(f"{t}{i}{k}" for k in range(20)) for i in range(3)]}
                room[f"{t}-1-{part}"] = {**got, "seal": inv.seal(got)}
                log.append({"candidate": t, "set": 1, "part": part, "start": "0", "end": "1", "session": t + part, "model": "m", "breaches": []})
        guard = inv.Invigilator(papers, log)
        self.assertEqual(inv.report(people, papers, room, guard)[1], [])
        room["T2-1-ecrit"]["texts"] = room["T1-1-ecrit"]["texts"]  # copied, and changed after hand-in
        _, problems, similar = inv.report(people, papers, room, guard)
        found = " ".join(problems + similar)
        self.assertIn("shared wording", found)
        self.assertIn("changed after", found)
        with self.assertRaises(cr.AcademyError):
            guard.room("T1", 1, "oral", "the paper")("s", "not the paper", "c:m")
        with self.assertRaises(cr.AcademyError):
            inv.Invigilator({1: {"oral": "Corrigé : 1A"}}, [])

    def test_even_choices(self):
        part = "# COMPRÉHENSION ORALE\n" + "\n".join(f"**{q}. Q{q} ?**\nA. un\nB. deux mots bien plus longs\nC. trois\nD. quatre" for q in range(1, 40))
        calls = []

        def ask(system, user, model=None):
            calls.append(user)
            if "Tu contrôles" in system:
                return "[2] sens changé" if len(calls) == 2 else "AUCUN"
            out = []
            for block in user.split("=====")[1].split("[")[1:]:
                if "Le plus long: " in block:
                    top = block.split("Le plus long: ")[1][0]
                    out.append(f"[{block.split(']')[0]}]\n" + "\n".join(f"{k}. choix récrit {k}" + ("x" if k == top else "") for k in "ABCD"))
            return "\n".join(out)
        new, longest = ev.rewrite(part, tcf.questions(part), "t", ask, "m")
        self.assertEqual(len(new), 39)
        self.assertEqual(len(calls), 4)  # question 2 was refused once, rewritten and checked again
        self.assertTrue(all(max(c, key=lambda k: len(c[k])) == longest[q] for q, c in new.items()))
        self.assertEqual(tcf.questions(ev.replace_choices(part, new))[5][1], new[5])
        self.assertTrue(ev.uneven({"A": "x" * 30, "B": "x" * 10, "C": "x" * 10, "D": "x" * 10}, "A"))

    def test_director(self):
        spec = di.BLOCKS[0]
        self.assertEqual([sum(b - a + 1 for p, a, b, *_ in di.BLOCKS if p == part) for part in ("lecture", "oral")], [40, 40])
        rounds = []

        def ask(system, user, model=None):
            if "Tu vérifies" in system:
                rounds.append(user)
                right = {}
                for block in user.split("**")[1:]:
                    if block[0].isdigit():
                        n = block.split(".")[0]
                    elif "vrai choix" in block:
                        right[n] = block.split(". vrai choix")[0][-1]
                if len(rounds) == 1:
                    right["3"] = "?"
                return "\n".join(f"{n}: {a}" for n, a in right.items())
            return json.dumps({"documents": [{"titre": "t", "texte": "texte", "questions": [{"numero": n, "question": "q ?", "bon": "vrai choix", "faux": ["x", "y", "z"]}]} for n in range(1, 8)]})
        got = di.write_block(1, spec, ask, "m")
        self.assertEqual(len(rounds), 2)  # the doubtful question sent the block back once
        self.assertGreater(len(set(got["key"].values())), 1)
        self.assertNotIn("key", di.show_block(got["documents"], False))
        long = [{"texte": "t", "questions": [{"numero": 1, "question": "q", "bon": "b" * 60, "faux": ["x" * 20, "y" * 20, "z" * 20]}]}]
        self.assertTrue(di.block_faults(long, 1, 1, None))
        self.assertTrue(di.block_faults(long, 1, 2, None))
        near = [{"texte": "t", "questions": [{"numero": 1, "question": "q", "bon": "b" * 21, "faux": ["x" * 20, "y" * 20, "z" * 20]}]}]
        self.assertEqual(di.block_faults(near, 1, 1, None, {1}), [])
        self.assertIn("allonge", di.block_faults(near, 1, 1, None, set())[0])
        scripts = {f"T{i}": [f"texte {i}"] for i in range(1, 7)}

        def marker(system, user, model=None):
            self.assertNotIn("T1", user)
            return json.dumps({f"Copie {i}": {"notes": [i] * 5, "faiblesse": "f"} for i in range(1, 7)})
        self.assertEqual(sorted(m["percent"] for m in di.judge("sujet", scripts, marker, "m").values()), [5, 10, 15, 20, 25, 30])

    def test_mastery_course(self):
        units = co.curriculum()
        self.assertEqual([len(w) for _, w in units], [20] * 10)
        for _, words in units:
            for reverse in (False, True):
                text, key = co.question(random.Random(1), words, 3, reverse)
                self.assertIn(f"{key}) {words[3][0 if reverse else 1]}", text)
        good = "ACT AS x\nREQUEST y\nTERMS z\n" + "\n".join(f"{f} = {e}" for f, e in units[0][1])
        self.assertEqual(co.lesson_problems(good, units[0][1]), [])
        self.assertTrue(co.lesson_problems(good.replace("= breakfast", "= noon meal"), units[0][1]))
        self.assertTrue(co.lesson_problems(good.replace("TERMS", ""), units[0][1]))
        noted = "le déjeuner = breakfast, the morning meal\n" + good
        self.assertEqual(co.lesson_problems(noted, units[0][1]), [])
        self.assertTrue(co.lesson_problems("le déjeuner = lunch\n" + good, units[0][1]))
        prompts = []

        def ask(system, user, model=None):
            prompts.append(system + user)
            return "ACT AS x\nREQUEST y\nTERMS z\n" + user.split("one item per line:\n")[1].split("\n\n")[0]
        self.state["courses"] = {f"T{i}": {"text": "cours"} for i in range(1, 7)}
        teacher = {"id": "M001", "name": "N", "seat": "T1"}
        lessons = [co.write_unit(self.state, teacher, u, units, ask, "m")["text"] for u in range(10)]
        for n in range(3):
            r = co.teach_until_pass(self.state, teacher, n, units, lessons, ask, "m")
            self.assertTrue(r["passed"] and r["exams"][-1] >= co.PASS)
            self.assertTrue(all(x < co.PASS for x in r["exams"][:-1]))
            self.assertLess(r["before"], 50)
        self.assertLess(co.lessons_only(0, units, ["nothing"] * 10)["exam"], 50)
        self.assertFalse([p for p in prompts if "A) " in p])  # no test question ever reaches a teacher

    def test_technical_failure_is_not_a_fail(self):
        with self.assertRaises(ac.AcademyError):
            ac.sit_exam(self.cfg["teachers"][0], ex.load_exam(), ask=lambda *_: "panne")

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as d:
            f = str(Path(d) / "s.json")

            def run(*args):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    return ac.main(["--state", f, *args])
            self.assertEqual(run("status"), 1)
            self.assertEqual(run("init"), 0)
            self.assertEqual(run("rate", "S1", "T3", "C3", "2", PROOF), 0)
            self.assertEqual(run("init"), 1)  # must not erase records
            self.assertEqual(len(json.loads(Path(f).read_text("utf-8"))["ratings"]), 1)
            self.assertEqual(run("student", "S1", "--name", "Fanny"), 1)
            self.assertEqual(run("student", "S1", "--name", "Zoé"), 0)
            for cmd in (["schedule"], ["status"], ["brief", "Zoé"],
                        ["human-check", "S1", "oral", "--by", "Prof"]):
                self.assertEqual(run(*cmd), 0)
            self.assertEqual(run("gate", "S1"), 2)
            Path(f).write_text("{}", "utf-8")
            self.assertEqual(run("status"), 1)


class Leadership(unittest.TestCase):
    def test_director_is_best_eligible_grade(self):
        import leadership as le
        good = {"lecture": 100, "oral": 100, "ecrit": 80, "parole": 80}
        rows = le.rank_directors({"T1": {"TEF": good, "TCF": good}, "T2": {"TEF": {**good, "ecrit": 90}, "TCF": good},
                                  "T3": {"TEF": {**good, "lecture": 90, "ecrit": 100, "parole": 100}, "TCF": good}, "T4": {"TEF": {**good, "ecrit": 100}, "TCF": good}},
                                 {"T1": True, "T2": True, "T3": True, "T4": False})
        self.assertEqual([r["id"] for r in rows], ["T2", "T1", "T3", "T4"])
        self.assertEqual([r["eligible"] for r in rows], [True, True, False, False])
        self.assertTrue(le.shows_c2(["C2"] * 3 + ["C1"]))
        self.assertFalse(le.shows_c2(["C2", "C2", "C1", "C1"]))

    def test_shortlist_posts_and_staff(self):
        import leadership as le
        ids = [x[0] for x in le.DEPTS]
        scores = {f"M{n:03}": {x: (n * (k + 3)) % 11 for k, x in enumerate(ids)} for n in range(64)}
        picked = le.shortlist(scores)
        chosen = [c for who in picked.values() for c in who]
        self.assertEqual((len(chosen), len(set(chosen))), (24, 24))
        posts = le.fill(picked, scores, {c: 95 for c in chosen}, {c: True for c in chosen})
        self.assertTrue(all(p["hod"] != p["deputy"] or p["hod"] is None for p in posts.values()))
        teams = le.staff(scores, posts, set())
        held = {p[k] for p in posts.values() for k in ("hod", "deputy") if p[k]}
        self.assertEqual({c for t in teams.values() for c in t} | held, set(scores))
        self.assertIsNone(le.fill(picked, scores, {c: 0 for c in chosen}, {c: True for c in chosen})["D1"]["hod"])
        self.assertIsNone(le.fill(picked, scores, {c: 95 for c in chosen}, {c: False for c in chosen})["D1"]["hod"])

    def test_refill_after_retake(self):
        import leadership as le
        top = {"director": "T1", "deputy": None}
        posts = {"D1": {"hod": None, "deputy": None}, "D6": {"hod": "M1", "deputy": None}}
        news = le.refill(top, posts, {"D1": ["T5", "M2", "M3"], "D6": []}, ["T1", "T2", "T5"])
        self.assertEqual(top["deputy"], "T5")
        self.assertEqual(posts, {"D1": {"hod": "M2", "deputy": "M3"}, "D6": {"hod": "M1", "deputy": None}})
        self.assertEqual(len(news), 3)

    def test_org_rules(self):
        import leadership as le
        org = [{"post": "Owner", "holder": "me", "boss": None}] + [{"post": p, "holder": None, "boss": "Owner"} for p in ("Exam Office", "Chief Invigilator", "Auditor")]
        org += [{"post": "Director", "holder": "T1", "boss": "Owner"}, {"post": "HOD D1", "holder": "T2", "boss": "Director"}]
        self.assertEqual(le.org_problems(org), [])
        self.assertTrue(le.org_problems(org + [{"post": "HOD D2", "holder": "T1", "boss": "Director"}]))
        self.assertTrue(le.org_problems([{**p, "boss": "HOD D1"} if p["post"] == "Director" else p for p in org]))
        self.assertTrue(le.org_problems([{**p, "boss": "Director"} if p["post"] == "Auditor" else p for p in org]))


if __name__ == "__main__":
    unittest.main()
