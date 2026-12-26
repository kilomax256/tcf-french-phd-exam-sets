# *Le* or *la*? How much French gender can a learner get from the end of the word

*Research by the six PhD-level AI teachers and their trained models. Not peer-reviewed by humans.*

## Summary

- **Five endings give 86 to 88% accuracy on nouns never seen before**, in five separate random splits. The same five won every time. Always saying "masculine" gives about 62%.
- Twenty endings give only a little more: 89 to 90%.
- Spelling helps more than sound: 90.6% against 86.0%.
- The most common nouns are slightly harder (88.2%) than rarer ones (90.9%, p = 0.04). The same direction appeared in all five random splits, by 0.3 to 3.9 points. The splits overlap, so this is support, not proof.
- A program that studies 500 nouns already reaches 87.7%. Going from 500 to 19,246 adds only 2.9 points.

## The five endings

| Ending | Say | Examples |
|---|---|---|
| -ion | *la* | la nation, la question |
| -té | *la* | la beauté, la santé |
| -ge | *le* | le voyage, le fromage |
| -me | *le* | le problème, le système |
| any other -e | *la* | la table, la voiture |
| anything else | *le* | le chat, le bureau |

The most common nouns that break these rules, to learn one by one (one vulgar word left out): *femme* (f.), *fois* (f.), *père* (m.), *monde* (m.), *nuit* (f.), *peur* (f.), *maman* (f.), *raison* (f.), *frère* (m.), *type* (m.), *madame* (f.), *eau* (f.), *côté* (m.), *façon* (f.), *genre* (m.), *arme* (f.), *ordre* (m.), *reste* (m.), *photo* (f.), *service* (m.), *soeur* (f.), *verre* (m.), *compte* (m.), *téléphone* (m.), *rêve* (m.), *capitaine* (m.), *prison* (f.), *paix* (f.), *âme* (f.), *voix* (f.), *maître* (m.), *avion* (m.), *faim* (f.), *oncle* (m.), *million* (m.), *erreur* (f.), *clé* (f.), *peuple* (m.), *dame* (f.).

**A suggestion for teachers, not a proven method:** teach these five endings early, and teach the exceptions with *un* or *une*. No learners were tested, so this still needs a trial in a real class.

## All 20 endings

The longest ending wins: *-ge* (masculine) beats *-e* (feminine). All other nouns: say masculine. This list was chosen on the main training set and scored 89.1%. Many of the later endings cover few nouns.

| Ending | Gender | Unseen nouns | Right |
|---|---|---|---|
| -e | feminine | 1,597 | 80.5% |
| -ion | feminine | 342 | 97.1% |
| -ge | masculine | 197 | 95.4% |
| -té | feminine | 195 | 89.7% |
| -me | masculine | 164 | 92.1% |
| -tre | masculine | 35 | 88.6% |
| -ire | masculine | 38 | 76.3% |
| -ène | masculine | 21 | 52.4% (weak) |
| -ble | masculine | 16 | 62.5% (weak) |
| -aison | feminine | 7 | 100.0% (weak) |
| -cle | masculine | 5 | 100.0% (weak) |
| -ste | masculine | 15 | 86.7% |
| -ope | masculine | 15 | 73.3% |
| -ide | masculine | 8 | 75.0% (weak) |
| -dre | masculine | 5 | 60.0% (weak) |
| -ore | masculine | 6 | 83.3% (weak) |
| -one | masculine | 20 | 75.0% |
| -ile | masculine | 12 | 66.7% (weak) |
| -ate | masculine | 11 | 63.6% (weak) |
| -bre | masculine | 6 | 66.7% (weak) |

## Trained models and their exams

Each model learned from zero on 70% of the words and sat one exam on words it had never seen. More than 90% passes. Replacements sat a second, unused exam.

| Model | Skill | Exam | Hidden words | Score | Likely range (95%) | Result |
|---|---|---|---|---|---|---|
| G1 Last letter | gender | 1 | 2,667 | 72.25% | 70.52 to 73.92 | Removed |
| G2 Longest ending | gender | 1 | 2,667 | 89.31% | 88.08 to 90.43 | Removed |
| G3 Sound weigher | gender | 1 | 2,667 | 85.34% | 83.95 to 86.63 | Removed |
| G4 Spelling weigher | gender | 1 | 2,667 | 90.25% | 89.07 to 91.32 | Passed |
| G5 Neural speller | gender | 1 | 2,667 | 87.96% | 86.67 to 89.14 | Removed |
| G6 Neural listener | gender | 1 | 2,667 | 82.0% | 80.5 to 83.41 | Removed |
| P1 One letter | pronunciation | 1 | 12,097 | 4.92% | 4.55 to 5.32 | Removed |
| P2 Neighbour table | pronunciation | 1 | 12,097 | 85.15% | 84.5 to 85.77 | Removed |
| P3 Short-sighted net | pronunciation | 1 | 12,097 | 57.29% | 56.4 to 58.17 | Removed |
| P4 Wide net | pronunciation | 1 | 12,097 | 90.54% | 90.01 to 91.05 | Passed |
| G7 Spelling and sound weigher | gender | 2 | 2,747 | 91.04% | 89.92 to 92.06 | Passed |
| G8 Neural speller and listener | gender | 2 | 2,747 | 90.32% | 89.15 to 91.37 | Passed |
| G9 Panel | gender | 2 | 2,747 | 91.48% | 90.38 to 92.47 | Passed |
| P5 Wider net | pronunciation | 2 | 12,339 | 91.3% | 90.79 to 91.79 | Passed |

G4 Spelling weigher, P4 Wide net, G7 Spelling and sound weigher, G8 Neural speller and listener, G9 Panel: only just passed. The low end of the likely range is at or near 90%, so another exam could go the other way. The ranges treat words as independent. Related word forms are not, so the true ranges are somewhat wider.

For comparison, a 2021 study reported 92.5% for its best spelling-only gender model and 94.0% when meaning was added. It used other data, so the scores are not directly comparable.

## Predictions made before the experiments

Locked 2026-12-26 05:23 UTC.

| Question | Result | T1 | T2 | T3 | T4 | T5 | T6 |
|---|---|---|---|---|---|---|---|
| Nouns covered by a reliable ending | **80.0%** | 73 | 80 | 78 | 80 | 73 | 77 |
| Accuracy from spelling | **90.6%** | 91 | 91 | 91 | 92 | 90.5 | 90 |
| Accuracy from sound | **86.0%** | 88 | 88 | 88 | 89.5 | 87.5 | 87 |
| Accuracy on common nouns | **88.2%** | 84 | 84 | 83 | 86 | 83 | 81 |
| Accuracy on rarer nouns | **90.9%** | 92 | 92 | 92 | 92.7 | 91.3 | 91 |
| Accuracy after only 500 nouns | **87.7%** | 81 | 82 | 81 | 83 | 81 | 80 |
| Accuracy with 20 endings | **89.1%** | 83 | 85 | 84 | 85 | 84 | 84 |

Average miss, in points: Dre Aurélie Sansregret 2.5; Dre Ophélie Bastarache 2.5; Dr Tristan Lafrenière 3.2; Dr Joaquim Pelletier 3.5; Dre Rosalie Lachance 3.7; Dr Étienne Robichaud 3.9.

All six were right that spelling beats sound and that common nouns are harder. All six expected 500 nouns to teach much less than they did. The 20-ending row is not a clean test: the first method gave 81.5%, below every prediction, and the corrected one is above every prediction.

## Compared with earlier research

Lyster (2006) found that 80% of masculine and 81% of feminine nouns follow a reliable ending. Here the figures are 82.0% and 65.8%. The masculine figure is close. The feminine one is lower. The word lists differ (Lyster used 9,961 nouns from *Le Robert Junior Illustré*), and these 96 rules were found by a program and tested on unseen nouns, so this does not show that the earlier figure was wrong. These figures count nouns whose ending gives the right answer. The 80.0% in the table above counts all nouns that have a reliable ending, including the 5.3% of them where the rule turns out wrong.

## Method and limits

- Data: Lexique 3.83 (New & Pallier, CC BY-SA 4.0), 27,372 nouns with one gender and 121,054 spellings with their pronunciation.
- Compound nouns that share a last part stay together, and so do forms of the same verb or noun in the pronunciation data. Words from one family, such as *porter* and *porteur*, can still be split.
- **One method was corrected after the first run.** The first way of choosing 20 endings could only pick feminine ones and gave 81.5%. The corrected way gives 89.1%. The predictions were already locked. The five-split repeat was then done with the corrected method, but it reuses the same word list, so a test on another word list is still needed.
- The experiments used the same hidden nouns as the exams. No experiment was used to choose or tune a model.
- Lexique gives European pronunciation. The Québec sounds are added by two fixed rules, not learned.
- These are programs, not people. A real learner forgets, and must use gender while speaking.

## Sources

- Lyster, R. (2006). Predictability in French gender attribution: A corpus analysis. *Journal of French Language Studies*.
- Predicting and Explaining French Grammatical Gender (2021). SIGTYP workshop, aclanthology.org/2021.sigtyp-1.9.
- Tucker, G. R. French Speakers' Skill with Grammatical Gender. PhD thesis, McGill University.
