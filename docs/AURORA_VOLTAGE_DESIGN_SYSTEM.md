# Aurora Voltage

A dark laboratory with four neon colors. Each neon has one meaning, so color carries information.

![Verification page](images/verification.webp)

## Color

| Token | Dark | Light | Role |
|---|---|---|---|
| `--void` | `#090716` | `#f6f4fc` | Page |
| `--nebula` | `#120d25` | `#ece8f7` | Sidebar, inputs |
| `--surface` | `#1b1433` | `#ffffff` | Panels |
| `--raised` | `#251c43` | `#f3effc` | Hover, selected rows |
| `--ink` | `#f5f3fc` | `#1a1230` | Text |
| `--mist` | `#b8aecf` | `#51476e` | Secondary text |
| `--slate` | `#948db0` | `#675e82` | Labels |
| `--violet` | `#a855f7` | `#8b2fe0` | **What you can act on** |
| `--magenta` | `#ff3dab` | `#c4147a` | **What waits for a person** |
| `--orange` | `#ff873d` | `#b9480b` | **What the paper says** |
| `--blue` | `#66d9ff` | `#0b69a8` | **What the platform measured** |

Muted Slate is `#77718E` in the specification. That color reaches only about 4:1 on the panels, so it
was lifted until small text passes 4.5:1.

Status has its own colors and always an icon and a word: green passed, amber partial or warning, coral
failed, grey blocked or unknown. The neon colors never show a status.

## Type

Space Grotesk for headings, Inter for text, JetBrains Mono for code, numbers in tables, checksums and
configuration names. Numbers use figures of equal width. The fonts are part of the build, so no
request goes to another server. Body text is 14 px, and 13 px in tables.

## Light

Resting elements do not glow. Hover shows a faint violet border, the selected element a stronger one,
and the main button lights up under the pointer. One light field lies behind the top of the page. The
landing page is the only place where all four colors meet, because it shows the whole path from paper
to result.

## Layout

A sidebar of 15 rem, a top bar with search (Ctrl K), and a page of at most 84 rem. Panels have a radius
of 12 px, controls 8 px. Working pages have a wide column and a column of 21 rem for facts, reviews
and comments.

## Charts

- The plot area is white in both themes.
- Published values are orange bars (`#c2410c`), reproduced values blue dots (`#0b69a8`). The shapes
  differ as well as the colors. The pair was checked for color vision deficiency.
- Axis labels keep their size on a phone, because charts are drawn at their real width.
- Scales are not cut to exaggerate. Comparison plots start near the data, show the tolerance as a band
  and print the numbers. ROC and precision-recall curves always run from 0 to 1.
- Each chart has a text alternative. All but the confusion matrix, which is a table already, and the
  bars and scatter plot can be switched to a table.
- No gradients, glow or animation inside a plot.

## Motion

Between 150 and 250 ms, only for feedback and for dialogs. The threads on the landing page are drawn
once. A pulse marks a seed that is running. With "reduce motion" all of it is off.

## States

Every request uses the same three building blocks: `Loading`, `Failure` with retry and trace number,
and `Empty` with the next step. Missing rights show "Not available with your role". Old data stays
visible while new data loads. There are no invented progress bars: progress counts finished runs.

## Sizes

| Width | Layout |
|---|---|
| From 1280 px | Two columns |
| 1024 to 1279 px | Sidebar, one column |
| Below 1024 px | Menu in a drawer, project tabs scroll, tables scroll inside their panel |

## The dashboard draft

An early picture of the dashboard used coral, amber and turquoise. Its layout ideas are used here:
steps, comparison, checks, material and audit in one overview. Its colors are not, because the Aurora
Voltage specification is final.
