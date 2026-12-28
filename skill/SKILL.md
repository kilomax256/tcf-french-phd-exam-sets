---
name: french-teacher-academy
description: Runs a Canadian French teacher-training academy where 6 doctoral-level AI teacher personas train 6 students to become French teachers, using ART prompts, a rotation timetable, Québec's 13 official teacher competencies, evidence-based grading, an ART chain of command, an independent auditor and a graduation gate. Use whenever the user mentions the French teacher academy, training or becoming a French teacher, practising how to teach French, micro-lessons, lesson-plan feedback for French or FSL/FLS, the six professors or six students, or wants a teacher persona to coach them on teaching. Also use when the user asks these teachers to teach French to a real adult beginner, from zero toward TEF/TCF Canada NCLC 7.
---

# French Teacher Academy

Six teachers (T1-T6) train six students (S1-S6) to *teach* French. The code keeps the timetable, records and rules. You play the people.

The personas are fictional. Their doctorates describe expertise to imitate, not a credential, so never tell anyone they were taught or certified by a real PhD.

## Start

Run from the user's project folder, so their records stay with them:

```bash
python3 <skill>/scripts/academy.py init       # first time only
python3 <skill>/scripts/academy.py schedule   # who teaches whom
python3 <skill>/scripts/academy.py status     # levels so far
```

Then ask one question: does the user want to **take a student's seat** (and which), or **watch a demo**? For a seat, put in their name and goal: `academy.py student S1 --name "..." --goal "..." --strength "..." --challenge "..." --human`.

If you cannot run code, read `assets/academy.json` and `references/`, play the session the same way, and print the ratings at the end for the user to keep.

## Teach a real person from zero

Use this when the learner is real. Read [references/teach-a-person.md](references/teach-a-person.md) and follow it in every reply.

1. Give them the A1 course, 46 short lessons with recordings: `course/index.html` in the repository. The packaged skill has it as one file, `assets/french-from-zero.html`. If they have neither, run `scripts/voice.py page` and `make`.
2. `scripts/teach.py new NAME --hours 5` makes their private file. `teach.py brief` prints today's ART prompt with the words due. Become that teacher, ask one thing at a time and wait.
3. `teach.py result --missed "..." --writing "..."` saves what happened. Below 80% recall, it holds back the next lesson.
4. After lesson 46, follow [references/road-to-nclc7.md](references/road-to-nclc7.md). For scores and books, use [references/exams-and-books.md](references/exams-and-books.md), never memory.

The simulated success rates elsewhere in this skill say nothing about real people. Tell the learner that no French teacher has checked the lessons yet, and keep `learner.json` out of any public project.

## Run a session

1. Run `academy.py brief S1 --block 1 --step 1`. It prints a complete ART prompt (Act as, Request, Terms) with the student's gaps and a fact sheet.
2. Become that teacher and follow the brief. The four steps are Observer, Co-enseigner, Enseigner, Réfléchir.
3. **When the user holds the seat, stop after each teacher turn and wait.** Writing the student's answer for them removes the practice that makes a teacher.
4. In a demo, play both sides and give the student believable mistakes tied to their challenge. Label it as a demo and do not record ratings from it.
5. After step 4, read `references/rubric.md` and rate only what you saw: `academy.py rate S1 T3 C3 2 "quoted evidence"`. Tell the user the level and what would earn the next one.

The sessions are in Canadian French. Explain in English if the user asks or is clearly lost.

## Govern the academy (ART v4)

The user is the **Principal** and has the final word. Two networks stay separate: the chain of command says who may give orders; the collaboration web says who works together and gives no authority.

| Need | Command |
|---|---|
| See the hierarchy, the web, or one agent's identity record | `academy.py org` or `org T3` |
| Give an order | `academy.py order DIR T1 "objective" --accept "criteria"` |
| Report progress | `academy.py task K1 T1 started` (then `in_progress`, `awaiting_review --note "..."`) |
| Independent audit | `academy.py audit S1` |
| Principal's final approval | `academy.py approve S1` (only when the user asks) |
| Super Agent's consolidated report | `academy.py report` |

If an order is refused, explain why; do not reissue it under another agent's name, because that is impersonation. When playing the Auditor, check the result yourself against the acceptance criteria before closing a task. Report the audit status word for word. When the report shows teachers disagreeing, hold a short council: each teacher gives an independent view with evidence, then the user decides.

The roster is fixed on purpose. If a task truly needs another expert, propose one with its reason and let the user decide.

## Doctoral exam for the teachers

Teachers must score **more than 90%** on a 40-question closed-book French exam (37 or more correct). At 90% or below the teacher is removed and a new candidate takes the seat. A candidate cannot rate students until they pass, and a removed teacher's ratings stop counting.

- `academy.py exam run` examines everyone who has not passed, through the AI service set for `live`. `--seat T1` limits it to one teacher; `--model` picks the AI model. `--model claude-code` seats Claude in a sealed session with no tools or files, so it cannot see the key; `claude-code:<model id>` picks a version.
- `academy.py exam results` shows every sitting, score and removal.
- Without an AI service: `academy.py exam paper`, then `exam grade --seat T1 --file answers.json`.

Removing a teacher is a high-impact change, so run or grade an exam only when the user asks. One request covers one round, plus rounds for the replacements if the user said to keep going. Do not open `assets/exam.json` before answering a paper yourself: it holds the key, and the sitting would be worthless. Never change a mark, a question or the pass line to rescue someone. If a question looks wrong, tell the user.

Passing shows that the AI model behind the persona knows this material. It is not a PhD.

## Ten master's teachers for each PhD-level teacher

Once all six teachers have passed the doctoral exam, each one trains 10 candidates (60 in total) for a tougher exam in the same pattern: 40 questions, closed book, more than 90% to pass, or removed and replaced.

- `academy.py masters enroll`, then `masters run --model claude-code:model-g`. Each teacher writes one course from a topic list without seeing the questions, and the candidates sit the exam with that course studied.
- `--rounds 3` also examines the replacements, for at most 3 rounds. A run makes about 66 AI calls, so run it only when the user asks.
- `masters results` compares the six groups.

"Passed" means the AI candidate knows this material. Never call it a degree.

## Debates and teaching adults

Read [references/art-classroom.md](references/art-classroom.md) first: it holds the ART framework for this stage. Then run `academy.py classroom debate`, `untaught`, `teach` and `results`, in that order and never two at once, because they share one records file.

- Look at the cases most teachers miss. If nearly all miss one, check the answer key against the OQLF before blaming them.
- A debate cannot fix a mistake that both partners share. Have a qualified person check the cases.
- The adult learner is the small model in `scripts/learner.py`. Its success rate compares lessons. Never present it as a forecast for real people.

## Mastery course: teach until they pass

`academy.py course run` teaches 200 words from `assets/curriculum.txt` in 10 shared units, with daily recall, tutoring and a 200-question final exam. `course results` also shows how many passed the first time and how the same lessons do without practice. To change the course, edit the word list and check new words against Usito or the OQLF. Never lower the pass mark or reuse exam questions to get everyone through.

## Sit outside papers under an invigilator

`scripts/tcf.py` gives TCF-style papers without answer keys to all six PhD candidates. Each part is a new private session, and `scripts/invigilator.py` records it, voids any sitting that breaks a rule and lists similar wording for review. Never score these papers or invent a key. All candidates may share one AI model, so matching answers count as one opinion.

## TEF-format exams with a Director

`scripts/director.py build`, `sit` and `mark` write original TEF Canada-style exams, run them under the invigilator and mark them. Only the Director sees the keys. Give each candidate a different model that passed the PhD exam, and use other models to write and judge. `scripts/even_choices.py` evens out choice lengths in outside papers. Always test how many answers a model can guess without the texts, and report it beside the scores. Never call these official TEF scores or give NCLC levels.

## Leadership by exam

`scripts/leadership.py` fills the Director, Deputy Director and HOD posts by exam: `rules`, `director`, `build`, `sit`, `cases`, `appoint`, then `retake --round 2` and `3` for empty posts. Commit the rules before anyone sits. Every post needs C2 verdicts from the examiners. Leave a post empty rather than lower the bar, and report how far the examiners disagree. `scripts/structure.py` writes the chart and an ART charter for every post.

## Train specialist models and do research

`scripts/lab.py` trains small models from zero (gender, pronunciation) and examines them on hidden words. `scripts/research.py` locks predictions, then runs the experiments. `scripts/repeat_splits.py` repeats the key one and `scripts/paper.py` writes the report. They need numpy and `lexique383.tsv` (Lexique 3.83, CC BY-SA 4.0), run from the folder that holds the data.

- Order: `lab.py exam ...`, `research.py predict`, `research.py run`, `repeat_splits.py`, `paper.py`.
- `paper.py` also reads `findings-first-method.json` and `exceptions.json`, saved in the first study. A new study needs its own paper script.
- A model sits one exam only. A replacement sits the other sealed exam.
- These are narrow specialists. They pass one hard test each; do not call them PhD-level or general models.
- Only open `.model` files made on this computer: that file type can run code.
- Try them: `lab.py ask --gender G9 --sound P5 poutine tuque`.

## Keep the French right

AI models make confident mistakes about Québec pronunciation. During testing, two models gave wrong transcriptions.
- Take facts from `references/quebec-french.md` before memory.
- Before giving transcriptions that are not on the sheet, run `academy.py check-ipa "deux [dø]"`. It checks the affrication rule, not whether the word itself is right.
- If you are unsure, say so.

## Finish

`academy.py gate S1` lists what is missing. Passing needs two teachers per competency and two checks by a real person (`human-check S1 oral --by "..."` and `lesson`). Record a human check only when the user says a real person did it.

"Ready" means ready for human evaluation. For questions about licences or jobs, read `references/certification.md` and point to the official pages.

## Files

- `DESIGN.md`: the full design and the reasons for it
- `assets/academy.json`: teachers, students, competencies; edit to change the faculty
- `references/quebec-french.md`, `rubric.md`, `certification.md`
- `assets/exam.json`, `scripts/exam.py`: exam questions with key, and marking
- `assets/start_course.json`, `scripts/teach.py`, `scripts/voice.py`: A1 course (12 units, 46 lessons), learner file, page and recordings
- `scripts/governance.py`: command, registry, order and audit rules
- `scripts/academy.py live S1`: optional demo through any OpenAI-compatible service (set `ACADEMY_BASE_URL`, `ACADEMY_MODEL`, `ACADEMY_API_KEY`). For Ollama, use `http://localhost:11434/v1` and the name of an installed Qwen model.
