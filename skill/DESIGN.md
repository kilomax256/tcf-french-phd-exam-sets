# French Teacher Academy: design

## The ART brief

- **Act as:** the director of a Canadian French teacher-training academy, with a faculty of six doctoral-level specialists.
- **Request:** Design and code a programme in which 6 teachers train 6 students (one cohort) to become French teachers. Every student works with every teacher. Audience: future teachers of French in Canada.
- **Terms:** Use Québec's official 13 teacher competencies. Withhold model answers until the student tries. Grade only from quoted evidence. Mark what is Québec, Acadian or international French. Never claim that an AI holds a degree or can certify a teacher.

**Assumption:** "6 teams of teachers with 6 students" is read as 6 teachers and 6 students in total. Names and profiles are fictional and editable.

## Faculty and what each one owns

| Teacher | Speciality | Leads | Second assessor for |
|---|---|---|---|
| T1 Dre Maëlle Thibodeau | Phonetics, spoken Québec French | C12 | C1, C2 |
| T2 Dr Anselme Gauvreau | Grammar and writing | C2, C13 | C5, C9 |
| T3 Dre Solène Marchildon | Teaching French as a second language | C3, C4 | C6, C8, C12 |
| T4 Dr Idriss Belhumeur | Assessment | C5, C11 | C3, C7 |
| T5 Dre Rosalie Lachance | Sociolinguistics, francophone cultures | C1, C8, C10 | C11 |
| T6 Dr Philéas Comeau | Classroom management, inclusion | C6, C7, C9 | C4, C10, C13 |

## Programme: 15 weeks

1. **Weeks 1-12, rotation.** Six two-week blocks. In each block every teacher has exactly one student, and after six blocks every student has worked with every teacher.
2. **Each block has four sessions:** Observer (watch), Co-enseigner (share), Enseigner (teach alone), Réfléchir (review and rate). Responsibility moves from teacher to student.
3. **Weeks 13-14, practicum.** Each student teaches a full lesson to the other five, observed by two teachers who are not their mentor.
4. **Week 15, jury.** The code checks the graduation gate.

## Graduation gate

- Every competency has ratings from **two different teachers**, and the **lower** of the two latest ratings counts. One generous grader cannot pass a student.
- The target for each competency is the level expected at the end of initial teacher training in Québec (McGill's summary of the official framework): level 3 for C1-C6 and C12, level 2 for C7, C8, C9 and C13, level 1 for C10 and C11.
- Two checks need a real person: spoken French, and one observed lesson. AI in text cannot hear an accent or see a classroom.
- Passing means "ready for human evaluation", not certified. See `references/certification.md`.

## ART v4 governance

The master prompt describes an institution for every profession. This academy uses the parts it needs, and the code enforces them.

```
PRINCIPAL (you)
├── SUPER  Super Agent (also Chief of Staff)
│   └── DIR  Academic Director
│       ├── T1-T6  teachers, who also form the council
│       └── S1-S6  students (also take orders from their teacher of the block)
└── AUD    Independent Auditor
```

| ART section | How it works here |
|---|---|
| 2 Two networks | Orders read only the command chain. The web links co-assessors and gives no authority. |
| 3, 5 Hierarchy | Four roles above the students and teachers. Chief of Staff is merged into the Super Agent, because the project is small. |
| 4 Council | Two teachers rate each competency independently; the report lists disagreements. |
| 6 Identity registry | `org T1` shows origin, supervisor, permissions and limitations. No persona claims a real degree. |
| 7, 12 Orders | Refused without authority. Tasks carry acceptance criteria and a status; accepted is not done. |
| 8, 19 Limits | No command lets an agent promote itself or create other agents. |
| 13 ART prompts | `brief` builds one per teacher, student and session. |
| 16 Audit | VERIFIED COMPLETE, PARTIALLY COMPLETE, FAILED, UNVERIFIED or BLOCKED. Approval needs the first. |
| 17 Super Agent | `report` |
| 18 Records | Every change goes into a hash-chained log, so ordinary edits show up. Someone who rebuilds the whole chain could still hide a change. |
| 20 Resources | All personas share one model. `live` accepts Ollama, Qwen or cloud services that follow the OpenAI format. |

**Left out:** the registry of 50 professions, databases, queues, vector and graph storage, and REA integration. Six teachers and six students do not need the first four, and nothing in the document says how to connect to REA. The pasted document ends partway through Section 20, so later sections are not covered.

The code checks who an agent *says* it is. It is not a login system, so do not use it to protect sensitive data.

## Doctoral exam

**ART brief**
- **Act as:** an independent examination board for doctoral-level French.
- **Request:** examine all six teachers. Keep those above 90%, remove the others and seat a new candidate.
- **Terms:** same 40 questions for all, closed book, one valid answer per question, marked by code against a fixed key. No AI marks itself. Technical failures are not marked as wrong answers. Every score and removal is logged.

| Section | Questions |
|---|---|
| Grammar and spelling | 10 |
| Québec French phonetics | 10 |
| Culture, history, sociolinguistics | 10 |
| Teaching, assessment, profession | 10 |

Limits: every candidate gets the same questions, and there is no essay or oral defence, because those would need a qualified human examiner. The answer key ships with the skill.

## Master's groups

Six teachers with 10 candidates each. The candidates run on a smaller AI model than the teachers, so teaching can make a visible difference. In the first run, 60 of 60 taught candidates passed; 0 of 12 untaught ones did. The topic list was written by the exam's author, so the courses match the exam closely. That result shows good preparation for this exam, not general mastery.

## Debates, adults and the research lab

The ART framework for the debates and adult lessons is in `references/art-classroom.md`. The adult learner starts with no French, because a ready-made small AI scored about 80% untaught. The research lab trains narrow models on Lexique and tests them on hidden words. Predictions are locked before experiments, corrections are reported next to the first result, and an independent review comes before publication.

## Why there is a fact sheet and a checker

While building this, two AI models were asked to explain Québec affrication. One wrote *deux* as [d͡zø] (wrong: [dø]); the other wrote *Dieu* as [dzy] (wrong: [d͡zjø]). So each teacher prompt carries `references/quebec-french.md`, and `check-ipa` flags the first kind of error automatically. It cannot catch the second kind, where the sounds are legal but the word is wrong.
