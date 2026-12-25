# Evaluation framework

This page describes how the quality of the automatic parts is measured. Results are stored in the
database and shown in the Evaluation lab. `make evaluate` repeats them.

## Extraction benchmark `synthetic-corpus-1`

Twelve short documents, six for development and six held out, from tabular learning, deep learning,
vision, language and time series. They are generated as PDFs from known values, so the truth is known
by construction.

| Set | Extractor | Precision | Recall | F1 | Numbers exactly right | Quotes found in the document |
|---|---|---|---|---|---|---|
| Development | rules-1.1.0 | 1.000 | 1.000 | 1.000 | | |
| Held out, first run | rules-1.0.0 | 1.000 | 0.939 | 0.969 | 0.929 | 50 of 50 |
| Held out, after changes | rules-1.1.0 | 1.000 | 0.955 | 0.977 | 0.952 | 51 of 51 |

The rules changed between the two held-out runs because of problems in three real papers, not because
of the held-out errors. Still, the second number is weaker evidence than the first.

**What these numbers do not show.** The documents are synthetic, short and written by the author of the
rules. No published paper with annotations checked by a person is part of the benchmark. The scores
must not be read as accuracy on real papers.

## Three real papers

Read once by hand, without annotations: XGBoost (1603.02754), Adam (1412.6980), ResNet (1512.03385).

- Structure, title and authors were correct. Reading took 1.5 to 2.6 s each.
- Many fields were `CONFLICTING`, because such papers describe several experiments.
- **No published result was found in any of them.** Their tables use forms such as "top-1 err." that the
  rules do not know. The person has to enter the published values by hand.

For real papers, treat the extraction as a first draft that saves typing.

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

Annotate about twenty open-access papers from five fields, by two people who did not write the rules.
