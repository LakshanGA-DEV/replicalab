# Evaluation framework

This page describes how the quality of the automatic parts is measured. Results are stored in the
database and shown in the Evaluation lab. `make evaluate` repeats them, `make evaluate-papers` runs the
benchmark with published papers.

## Extraction benchmark `synthetic-corpus-2`

Twelve short documents, six for development and six held out, from tabular learning, deep learning,
vision, language and time series. They are generated as PDFs from known values, so the truth is known
by construction.

| Set | Extractor | Precision | Recall | F1 | Numbers exactly right | Quotes found in the document |
|---|---|---|---|---|---|---|
| Development | rules-1.1.0 | 1.000 | 1.000 | 1.000 | | |
| Held out, first run | rules-1.0.0 | 1.000 | 0.939 | 0.969 | 0.929 | 50 of 50 |
| Held out, after changes | rules-1.1.0 | 1.000 | 0.955 | 0.977 | 0.952 | 51 of 51 |
| Held out, new reader for real papers | rules-1.2.0 | 1.000 | 0.955 | 0.977 | 0.952 | 51 of 51 |
| Held out, answers of corpus 2 | rules-1.3.0 | 1.000 | 0.955 | 0.977 | 0.953 | 52 of 52 |
| Held out, same answers | rules-1.4.0 | 1.000 | 0.955 | 0.977 | 0.953 | 52 of 52 |

The rules changed between the two held-out runs because of problems in three real papers, not because
of the held-out errors. Still, the second number is weaker evidence than the first.

**Corpus 2.** Version 1.3.0 of the rules knows residual networks and momentum. One held-out document names
both, and the old answers did not list them because no field existed. Measured against the old answers
the score was 0.954, against the corrected answers it is 0.977. The two corrections were made after seeing
the output, so the last two rows are not new independent measurements.

**What these numbers do not show.** The documents are synthetic, short and written by the author of the
rules. The scores must not be read as accuracy on real papers. For that there is the next benchmark.

## Published papers `papers-4`

Forty-four papers from volumes of the Proceedings of Machine Learning Research (ICML, AISTATS, ACML,
MLHC, CHIL), drawn at random in four sets with fixed seeds. For each paper `evaluation/papers.yaml` holds
the address, the checksum, every value of one or more results tables, and for some values the method and dataset
they belong to. For most papers it also holds ten settings. The papers themselves are not
stored. They are downloaded from the publisher and compared by checksum.

A third set holds three well-known papers with **all** their results tables: Attention Is All You Need,
Deep Residual Learning for Image Recognition, and Efficient Estimation of Word Representations in Vector
Space. They were chosen, not drawn, and are read from arXiv. If arXiv cannot be reached, this set is
skipped and the others are still measured.

The answers were written down from the text of the page before the extractor read the paper. A value counts
as right when metric and number agree. Values that the extractor adds to the table count as wrong.

| Set | Run | Right / extracted / printed | Precision | Recall | F1 |
|---|---|---|---|---|---|
| First, 12 papers | Version 1.0.0 (rules-1.1.0) | 36 / 36 / 260 | 1.000 | 0.138 | 0.243 |
| | **New reader, first run** | 153 / 227 / 260 | **0.674** | **0.588** | **0.628** |
| | After its errors were used | 260 / 260 / 260 | 1.000 | 1.000 | 1.000 |
| Second, 8 papers | **Improved reader, first run** | 151 / 161 / 357 | **0.938** | **0.423** | **0.583** |
| | After its errors were used | 357 / 357 / 357 | 1.000 | 1.000 | 1.000 |
| Third, 3 famous papers | **Version 1.1.0 unchanged, first run** | 142 / 149 / 277 | **0.953** | **0.513** | **0.667** |
| | After its errors were used | 277 / 277 / 277 | 1.000 | 1.000 | 1.000 |
| Fourth (`fresh-2`), 12 papers | **Version 1.2.0 unchanged, first run** | 150 / 257 / 664 | **0.584** | **0.226** | **0.326** |
| | After its errors were used | 664 / 664 / 664 | 1.000 | 1.000 | 1.000 |
| Fifth (`fresh-3`), 12 papers | **Version 1.2.0 unchanged, first run** | 221 / 315 / 520 | **0.702** | **0.425** | **0.529** |
| | **Improved reader, first run** | 291 / 369 / 520 | **0.789** | **0.560** | **0.655** |
| | After its errors were used (rules 1.4.0) | 478 / 484 / 520 | 0.988 | 0.919 | 0.952 |

**Only the bold rows are fair estimates for a paper that nobody has looked at.** The rows below them show
that the errors are fixed, not how often new ones occur. The fifth set compares two versions on papers that
neither had seen: 1.2.0, and the reader improved with the fourth set. The final rules 1.4.0 were improved with the
fifth set as well and have not met a new one, so the fair estimate for them is the row "Improved reader, first run".

- The earlier estimate of version 1.2.0, that nearly every value found is right, did not hold for the new sets.
- Method and dataset are right for 85 of 89 checked values (after the changes). In the first run on the fifth set it
  was 11 of 21.
- Settings, first run on the fifth set (11 papers): of 27 that a paper states, 13 were read, 5 were offered as one of
  several values, 8 were missed and 1 was wrong. Of 83 not stated, 5 were wrongly filled in. After the
  changes: 19 read, 6 offered, 2 missing, and 6 of 83 wrongly filled in.
- One paper of the fifth set could not be read at all in the first run, because its drawings used up the memory. It
  counts as nothing found.
- The quotes were compared with their source for the first three sets only (2,533 quotes, all found, with rules 1.2.0 and 1.3.0).

**Known errors.** One table with a merged heading and grouped rows is not read (35 values). In one table, two methods
whose names begin with MAE are still read as an error. A column named only by a symbol is left out.

**Limits.** One field, few publishers, one annotation without a second person. Four values of one paper in the fifth
set had been left out by mistake. They were added later, and both first runs were scored again with them. The answer for one paper was corrected when the run showed that its "weighted macro F1" is defined
as the weighted F1.

## Public repositories `repositories-1`

`evaluation/repositories.yaml` lists 36 public training scripts at a fixed commit, with the settings that each
one uses when it is started without options. The files are downloaded from GitHub and compared by checksum. They are
read, never run. Sizes of networks are read as well but were not written down, so they are not scored.

| Set | Run | Right / found / expected | Precision | Recall |
|---|---|---|---|---|
| 21 well-known scripts, chosen | Inspector 1 (version 1.2.0) | 73 / 76 / 115 | 0.961 | 0.635 |
| | Inspector 2, after its errors were used | 115 / 117 / 115 | 0.983 | 1.000 |
| 15 scripts, drawn at random | **Inspector 1, first run** | 38 / 41 / 58 | **0.927** | **0.655** |
| | **Inspector 2, first run** | 54 / 55 / 58 | **0.982** | **0.931** |
| | Inspector 2, after its errors were used | 58 / 58 / 58 | 1.000 | 1.000 |

The two values counted as wrong are both in the code: the default test share of scikit-learn, and a weight decay of
zero for one group of parameters. The scripts are mostly examples and tutorials. Large projects are harder.

## Dataset problems `dataset-problems-1`

Thirteen kinds of problems were put into five public tables, one at a time, 57 cases in all. The untouched tables
are checked too, because a check that always warns would find everything.

| Checks | Noticed | False alarms on untouched tables |
|---|---|---|
| Analyst 2 (version 1.2.0) | 35 of 57 | 0 of 30 |
| Analyst 3 | 57 of 57 | 0 of 30 |

The list of problems was written before the checks were improved, by the same person. Weak leakage, or leakage over
several columns, is not in it and is not found.

## Decision benchmark `scenarios-1`

Eight controlled experiments with a known right answer: everything matches, missing hyperparameters,
other split, other preprocessing, missing package, missing data, published values that are 20 points
off, and a GPU that does not exist. Result: 8 of 8 decided as expected.

## Agents

Runs, failures and time of every agent are counted from real use and shown in the Evaluation lab. The
agents work with fixed rules, so repeated runs give the same output.

With a language model the output can vary. Its share of rejected proposals is stored per paper. No
model was evaluated, because no provider was available. The tests use scripted answers.

## Rules

- Corpus, rules, engine and results have versions. Old results stay.
- The held-out set is run after a change is finished, not while working on it.
- An empty page means that nothing was measured. No score is ever filled in.

## Next step

A second person repeats the annotation of the papers. Then a new set from other fields, for example
medicine and engineering, annotated by two people who did not write the rules.
