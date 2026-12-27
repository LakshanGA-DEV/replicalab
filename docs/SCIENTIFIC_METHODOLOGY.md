# Scientific methodology

## Reading a paper

1. A child process reads the PDF with a time limit of 120 s and a memory limit of 1 GB. It keeps
   pages, section titles, tables and captions. Pages with two columns are read column by column.
2. The extractor (`rules-1.4.0`) looks for 37 methodology fields and named hyperparameters with fixed patterns in the sections
   where they belong. Each hit keeps the sentence, page and section.
3. Results tables are read from the positions of the words, because most papers draw no borders. A number
   becomes a result only when the heading, the row label or the caption names its metric. Everything else
   is left out: a missing value can be added, a wrong one would spoil the comparison. A drop in accuracy
   or the axis of a chart is not a result.
4. Table values are tied to a model, a dataset, a metric and a split. "In percent" in a caption or header is
   applied, and "±" becomes the spread.
5. Different values for one field become `CONFLICTING`. The person decides, the program does not.
6. A complement is inferred only for splits (train 80% gives test 20%) and is marked as inferred.

A program cannot know which of many numbers matters to the reader. If the paper marks one method as its own
and gives one value per metric, these are suggested as targets. Otherwise the person chooses, one target
for each metric. BLEU, perplexity and mAP are shown but cannot be a target, because a run here saves class
predictions or numbers, not translations or boxes.

Scanned PDFs are refused with an explanation, because there is no text to quote.

## Optional language model

If a model is configured, it is asked only about fields the rules did not find. Every proposal must
quote the paper. The program then checks that the quote is in the stored text and that the number is
in the quote. Anything else is listed as rejected. Paper text is sent as data between markers, and no
instruction in it can call a tool, because the model has none. Without a model nothing is missing
from the workflow.

## Which missing details matter

"Epochs" matter for a neural network and not for a random forest. A missing test share does not
matter if the paper uses cross-validation. `affects_run` in `extraction/catalogue.py` holds these rules.

## Reading data files

The profile, the sandbox and the second check read files in the same way. Empty cells, `NA`, `N/A`, `null`
and `nan` are missing. `None` is a value of its own, because it often names a class such as "no disorder".
Only in a column of numbers it counts as missing. The separator (comma, semicolon or tab) is taken from the
first line.

## Networks from papers

If the paper describes a residual network or a Transformer, the plan offers the same kind of network for tables.

| Network | Built from | Taken from the paper when stated |
|---|---|---|
| Fully connected | Layers with ReLU and dropout | Optimizer, rate, batch size, epochs, dropout, weight decay |
| Residual | Blocks of two layers with normalization that add to their input | The same, momentum, schedule |
| Deep, without shortcuts | The residual network with its additions removed | For the comparison |
| Attention | One token for each column, multi-head attention, feed-forward layers | Heads, layers, width, warm-up steps, label smoothing, β₁, β₂ |

They follow the idea and not the exact layers, so "same kind of model" can hold and "same model" cannot. The plan
lists this as an open point, and it counts in the decision.

## Data checks

| Check | Method | Can it prove absence? |
|---|---|---|
| Repeated records | Exact duplicates, also when only a record number differs | Yes, for exact copies |
| Conflicting labels | Equal inputs with different targets | Yes |
| Target leakage | How well each single column, or its empty cells, predicts the target: agreement of classes, or linear and rank correlation for numbers. A warning from 0.98, detected from 0.995. | No. Leakage over several columns is not found. |
| Same entity on both sides | Repeated values in columns named like identifiers | No |
| Future information | Date columns together with a random split | No |
| Constant columns | Number of distinct values | Yes |
| Preprocessing before the split, test set used for tuning | Only visible in code, see the repository inspection | No |

After a run, the test rows are compared with the training rows of that run.

## Code inspection

Python files and notebooks are parsed, never imported or executed. Settings come from calls,
default arguments and configuration files, each with file and line. The comparison lists match,
mismatch, several values and not found. Values computed at run time cannot be seen and are reported
as not found, not as a mismatch.

## Reconstruction

The configuration starts from approved values. Every value shows one origin: paper, inferred, changed
by you, or assumed. Assumptions are listed as open points in the plan, on the verification page and
in the report. Preprocessing is fitted on training rows only.

By default the split changes with the seed, so the spread covers both the split and the model. A fixed
split can be chosen.
