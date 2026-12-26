# Usability review

**No usability test with real users took place.** This is a review by the developer with a checklist,
screenshots in three sizes and automated browser tests. It cannot replace watching someone who sees
ReplicaLab for the first time.

## The journey of a new researcher

`e2e/journey.spec.ts` performs these steps through the interface only, in about 30 seconds.

| Task | Where the next step is shown | Result |
|---|---|---|
| Understand the product | Landing page with one example | Not tested with people |
| Create a project, open the demonstration | Empty dashboard offers both | Works |
| See what was found in the paper | Notice "Next: Methodology" | Works |
| Find missing details | Filter "Only what is missing or unclear" | Works |
| Correct a value | Pencil next to it. The paper's value stays visible. | Works |
| Attach data and code | Steps on the overview | Works |
| Check the plan | Origin under each value, open points beside it | Works |
| Lock criteria and approve | One panel on the experiment page | Works |
| Follow the runs | Table with states, logs per seed | Works |
| Understand the decision | First panel of the overview: outcome, one sentence, numbers, checks | Not tested with people |
| Export | Button on the verification page | Works |

## Problems found in this review and fixed

- The search dialog opened with the focus on "Close".
- The graph was too small to read. It now runs from top to bottom and can be searched.
- The methodology asked for "optimizer" and "epochs" in a random forest study.
- Chart labels became tiny on phones.
- "Differs from the paper (same data split)" said the opposite of what it meant.
- The overview listed steps but not the answer. It now starts with the decision and its numbers.
- A person had to know which project holds an experiment. The search now finds experiments and pages too.
- In the search, Escape emptied the field and left the dialog open.
- A table with 64 columns filled the plan with check boxes. Long lists are folded now.
- The comparison showed names such as `training.architecture`. It shows words.
- Names in the graph and in the list of checks were cut off on narrow screens.

## Known weak points

- Nine tabs in a project are many. On a phone they scroll.
- Statistical words such as "equivalence" are explained only briefly.
- About half of the published values of a new paper are found. The others have to be typed in, which takes time.

## Accessibility

Target: WCAG 2.2 AA. This is a target, not a certificate.

| Check | How | Result |
|---|---|---|
| Automatic rules of axe-core for WCAG 2.0 to 2.2 A and AA | Every page, dark and light on a desktop, dark on tablet and phone | No violations |
| No sideways scrolling | Every page at 1440, 834 and 390 px | None |
| Keyboard | Skip link, search, dialogs, focus | Tested for these. Tabs also work with arrow keys. |
| Reduced motion | Style rule | Checked in the code |
| Charts | Text alternative and table view | Checked in the code |
| Screen reader | | **Not tested** |
| Zoom to 400% | | **Not tested** |

Automatic rules find only a part of all problems.

## Plan for a real test

Five people: two students, two engineers, one reviewer. Tasks: open the demonstration, find the
contradiction between paper and code, plan one change, explain the decision in their own words.
Record with consent: completion, time, wrong turns, questions.
