# Evaluation framework

This page describes how the quality of the automatic parts is measured. Results are stored in the
database and shown in the Evaluation lab. `make evaluate` repeats them, `make evaluate-papers` runs the
benchmark with published papers.

## Extraction benchmark `synthetic-corpus-1`

Twelve short documents, six for development and six held out, from tabular learning, deep learning,
vision, language and time series. They are generated as PDFs from known values, so the truth is known
by construction.

| Set | Extractor | Precision | Recall | F1 | Numbers exactly right | Quotes found in the document |
|---|---|---|---|---|---|---|
| Development | rules-1.1.0 | 1.000 | 1.000 | 1.000 | | |
| Held out, first run | rules-1.0.0 | 1.000 | 0.939 | 0.969 | 0.929 | 50 of 50 |
| Held out, after changes | rules-1.1.0 | 1.000 | 0.955 | 0.977 | 0.952 | 51 of 51 |
| Held out, new reader for real papers | rules-1.2.0 | 1.000 | 0.955 | 0.977 | 0.952 | 51 of 51 |

The rules changed between the two held-out runs because of problems in three real papers, not because
of the held-out errors. Still, the second number is weaker evidence than the first.

**What these numbers do not show.** The documents are synthetic, short and written by the author of the
rules. The scores must not be read as accuracy on real papers. For that there is the next benchmark.

## Published papers `pmlr-2`

Twenty papers from eight volumes of the Proceedings of Machine Learning Research (ICML, AISTATS, ACML,
MLHC, CHIL), drawn at random in two sets with fixed seeds. For each paper `evaluation/papers.yaml` holds
the address, the checksum, every value of one results table, and for some values the method and dataset
they belong to. For the first set it also holds ten settings per paper. The papers themselves are not
stored. They are downloaded from the publisher and compared by checksum.

The answers were written down from the text of the page before the extractor read the paper. A value counts
as right when metric and number agree. Values that the extractor adds to the table count as wrong.

| Set | Run | Right / extracted / printed | Precision | Recall | F1 |
|---|---|---|---|---|---|
| First, 12 papers | Version 1.0.0 (rules-1.1.0) | 36 / 36 / 260 | 1.000 | 0.138 | 0.243 |
| | **New reader, first run** | 153 / 227 / 260 | **0.674** | **0.588** | **0.628** |
| | After its errors were used | 260 / 260 / 260 | 1.000 | 1.000 | 1.000 |
| Second, 8 papers | **Improved reader, first run** | 151 / 161 / 357 | **0.938** | **0.423** | **0.583** |
| | After its errors were used | 240 / 240 / 357 | 1.000 | 0.672 | 0.804 |

**Only the bold rows are fair estimates for a paper that nobody has looked at.** The rows below them show
that the errors are fixed, not how often new ones occur. The second set was drawn because the first one
had been used up.

- Method and dataset are right for 32 of 34 checked values (after the changes).
- Settings of the first set: of 42 that a paper states, 30 were read, 12 were offered as one of several
  values, none was missing. Of 78 that a paper does not state, 2 were wrongly filled in. In the first run it
  was 26, 10 and 6, with 4 wrongly filled in.
- All 2,213 quotes from 32 real papers (these 20 and 12 for development) occur in their source.

**Known errors.** Several values in one cell ("56.0 / 32.1 / 33.7") are not separated: 112 values of one
paper. A column named only by a symbol is left out. Labels printed sideways are not read, so two halves of
one table cannot be told apart.

**Limits.** One field, one publisher family, one table for each paper, one annotation without a second
person. The answer for one paper was corrected when the run showed that its "weighted macro F1" is defined
as the weighted F1.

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

A second person repeats the annotation of the twenty papers. Then a third set from other fields, for example
medicine and engineering, annotated by two people who did not write the rules.
