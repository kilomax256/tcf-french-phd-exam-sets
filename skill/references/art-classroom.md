# ART framework: debates and teaching adults

ART means **Act as, Request, Terms**. Every AI prompt in this stage is built by `art()` in `scripts/classroom.py`, so each one has all three parts.

## The whole stage

- **Act as:** the director of a French teacher-training school in Québec.
- **Request:** have the 60 trained teachers learn from each other by debating real mistakes, then have each one teach an adult with no French. Measure who succeeds.
- **Terms:**
  - Code marks every test from a fixed key. No AI marks itself.
  - Teachers never see a test.
  - Every score has a comparison: rereading alone for debates, no lesson for adults.
  - An adult succeeds with 80% or more after the lessons. This bar was set before any score was seen.
  - A technical failure is not counted as a pass or a fail.
  - Results go into the tamper-evident log.

## The five prompts

| Step | Act as | Request | Key terms |
|---|---|---|---|
| 1. Judge | A Québec French teacher who studied their group's course | Judge 30 real-life sentences | Do not correct what is correct; consider the situation |
| 2. Debate | The same teacher | Argue only the cases where the two disagree | Give the rule and evidence; admit doubt; 300 words |
| 3. Decide | The same teacher | Give final answers | Change only for a better argument, not to be polite |
| 4. Teach | The same teacher | Teach one adult beginner, by goal and job | Simple English, real Québec usage, no guessing, word list at the end |
| 5. Correct | The same teacher | Correct the adult's report, then teach lesson 2 | Correct every mistake; review hard points |

## The four verdicts in a debate

A) nothing to correct; B) grammar or spelling mistake; C) anglicism the OQLF advises against; D) fine in casual speech, wrong register here. Many of the 30 sentences are correct, because correcting good French is a teaching mistake too.

## The adult learner

`scripts/learner.py` is a small model written from scratch. It is **not** a language model. It starts with a short list of English synonyms and no French, and links words to meanings with the Rescorla-Wagner learning rule. Each learner notices 60% to 95% of what they read.

It replaced a small ready-made AI that scored about 80% with no lesson, which would have made every success rate meaningless.

What it can do: learn vocabulary and set phrases, and get things wrong when taught wrong. What it cannot do: speak, write, get tired, feel shy or apply a grammar rule to a new sentence. Its success rate compares teachers and lessons. It does not predict how real adults will do.

## The mastery course (second attempt)

The first two-lesson course passed 1 adult in 60, because most tested words were never taught.

- **Act as:** a team of ten teachers in each group who share one course.
- **Request:** teach each adult 200 everyday words and phrases, and keep going until they pass.
- **Terms:**
  - Every lesson plan has an Act as, Request and Terms section. Code checks this, checks that every word is taught, and rejects changed meanings.
  - A check has 40 new questions. The adult is ready at 90%.
  - The final exam comes after a night's sleep and covers all 200 words with new questions. 80% passes.
  - Report first-try passes too. A failed exam means more daily practice, not just another try.

| Method | Evidence | In the course |
|---|---|---|
| Recall practice, spread out | Spaced recall beat massed recall, g = 0.74 (review in *Educational Psychology Review*, 2020) | Try to remember, then see the answer |
| Spaced review | Large effect for second-language vocabulary (Kim & Webb, 2022) | Everything learned is reviewed every day |
| Mastery learning | 0.52 on average (Kulik et al., 1990), but small on standardized tests | Move to the exam only at 90% |
| Personal tutoring | The corrective step in mastery learning | A lesson on the adult's own missed words |

The learner now forgets overnight. Its memory was matched to human results: about 60% gained right after study and 39% later (Webb et al., 2020). Longer review gaps of 1, 2, 4 and 7 days were tried first on practice adults and failed, so the schedule was changed, not the learner.

**Result:** 60 of 60 passed, 43 on the first exam. The same lessons without practice passed nobody (47% on average). After a week with no practice the average fell to 34%, so keep reviewing after the exam.

**What a pass means:** the adult model knows these 200 items. It says nothing about conversation, writing or words outside the course.

## Commands

```
academy.py classroom debate --model claude-code:model-g
academy.py classroom untaught
academy.py classroom teach --model claude-code:model-g
academy.py classroom results
academy.py course run --model claude-code:model-g
academy.py course results
```

A stopped run continues where it left off.
