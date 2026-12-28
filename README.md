# French Canadian Teacher Academy

An AI teacher academy built with the ART framework (Act as, Request, Terms), packaged as a Claude skill. The teachers, candidates and learners are AI models. Nothing here is a real degree or an official exam score.

| Folder | What it holds |
|---|---|
| `skill/` | The skill: instructions, scripts, question banks and tests |
| `course/` | **Start here to learn.** The full A1 course: 46 short lessons with recordings: open `index.html` |
| `results/` | Results for the PhD teachers, 60 master's teachers and 60 adult learners |
| `exams/tef/` | Five original TEF Canada-style exams, answers, marks and the invigilator's report |
| `exams/tcf-round-1/`, `exams/tcf-round-2/` | Candidates' answers to TCF Sets 1 to 3 |
| `exams/tcf-papers/` | Sets 1 to 3 with answer choices of similar length |
| `exams/leadership/` | The leadership contest: rules, exams, results and `LEADERSHIP.md`, the full structure |
| `research/` | The research paper, its review and the findings |

## Learn French from zero

Download the repository and open `course/index.html`. Each lesson has one sound, 7 or 8 words, one pattern, a short dialogue and a writing task. Units 2 to 12 end with a text to listen to and questions. Words come back for review after 1, 3, 7, 16 and 35 days. The way on to TEF or TCF Canada is in `skill/references/road-to-nclc7.md`. How the teachers were improved is in `results/teaching-test.md`.

The recordings are a computer voice with a France accent (Piper, voice siwis, CC BY 4.0).

## Leadership

The Director, Deputy Director and six heads of department won their posts by exam. Three deputy posts are empty because nobody met the C2 rule. See `exams/leadership/LEADERSHIP.md`, including its limits.

## Five TEF-style exams

All six PhD candidates passed. The rule was more than 90% in both reading and listening. See `exams/tef/DIRECTOR_RESULTS.md`, including its limits.

**Spoiler:** `exams/tef/DIRECTOR_ONLY_vault.json` holds the answer keys. So do the `EXAM_OFFICE_ONLY` and vault files in `exams/leadership/`.

## Known problems

- The TCF papers can be guessed. A model that never saw the texts chose the same answer as the candidates in 233 of 234 questions, even after the choice lengths were evened out. The papers came without a key, so they are not scored.
- The TEF-style exams can be partly guessed: 298 of 400 without the texts.
- No French teacher has reviewed the material, and no real learner has tried it.

## Tests

`python3 skill/scripts/test_academy.py`, `python3 skill/scripts/test_teach.py` and `python3 skill/scripts/test_lab.py` (needs numpy).

AI model names are replaced with labels such as `model-a`. Put your own model names in the commands. The trained model files, the Lexique 3.83 dictionary (CC BY-SA 4.0) and the full activity log are not included.
