# French Canadian Teacher Academy

An AI teacher academy built with the ART framework (Act as, Request, Terms), packaged as a Claude skill. The teachers, candidates and learners are AI models. Nothing here is a real degree or an official exam score.

| Folder | What it holds |
|---|---|
| `skill/` | The skill: instructions, scripts, question banks and tests |
| `results/` | Results for the PhD teachers, 60 master's teachers and 60 adult learners |
| `exams/tef/` | Five original TEF Canada-style exams, answers, marks and the invigilator's report |
| `exams/tcf-round-1/`, `exams/tcf-round-2/` | Candidates' answers to TCF Sets 1 to 3 |
| `exams/tcf-papers/` | Sets 1 to 3 with answer choices of similar length |
| `exams/leadership/` | The leadership contest: rules, exams, results and `LEADERSHIP.md`, the full structure |
| `research/` | The research paper, its review and the findings |

## Leadership

The Director, Deputy Director and six heads of department won their posts by exam. Three deputy posts are empty because nobody met the C2 rule. See `exams/leadership/LEADERSHIP.md`, including its limits.

## Five TEF-style exams

All six PhD candidates passed. The rule was more than 90% in both reading and listening. See `exams/tef/DIRECTOR_RESULTS.md`, including its limits.

**Spoiler:** `exams/tef/DIRECTOR_ONLY_vault.json` holds the answer keys. So do the `EXAM_OFFICE_ONLY` and vault files in `exams/leadership/`.

## Known problems

- The TCF papers can be guessed. A model that never saw the texts chose the same answer as the candidates in 233 of 234 questions, even after the choice lengths were evened out. The papers came without a key, so they are not scored.
- The TEF-style exams can be partly guessed: 298 of 400 without the texts.
- No French teacher has reviewed the material.

## Tests

`python3 skill/scripts/test_academy.py` and `python3 skill/scripts/test_lab.py` (needs numpy).

AI model names are replaced with labels such as `model-a`. Put your own model names in the commands. The trained model files, the Lexique 3.83 dictionary (CC BY-SA 4.0) and the full activity log are not included.
