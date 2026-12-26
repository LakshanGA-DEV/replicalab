# Aurora Voltage

A dark laboratory in graphite with a glowing edge of coral and amber. Each neon color has one meaning, so
color carries information.

![The interface on a desktop and a phone](images/board.webp)

The design picture of the dashboard is the reference for color, layout and components. Earlier versions
followed a written palette with violet and magenta. Version 1.2.0 replaced it, because the picture is the
wanted design.

## Color

| Token | Dark | Light | Role |
|---|---|---|---|
| `--void` | `#0a0b11` | `#f7f5f3` | Page |
| `--nebula` | `#0b0d14` | `#fbfaf9` | Sidebar, inputs |
| `--surface` | `#0f1219` | `#ffffff` | Panels |
| `--raised` | `#1b212b` | `#f3f0ed` | Hover, selected rows |
| `--ink` | `#f8f8fa` | `#16181d` | Text |
| `--mist` | `#c6c9d1` | `#454a55` | Secondary text |
| `--slate` | `#979ca8` | `#5f6470` | Labels |
| `--coral` | `#ff6b6b` | `#c23329` | **What you can act on, and what the paper says** |
| `--amber` | `#ffc857` | `#885200` | **What waits for a person or is partly settled** |
| `--teal` | `#00e5c6` | `#00705f` | **What the platform measured** |

Hot Coral, Luminous Amber, Turquoise and Graphite are the four colors of the picture. In the light theme they
are darker, because the neon values do not reach 4.5:1 on white.

Status always has an icon and a word: green reproduced or passed, amber partial or warning, red failed, blue
blocked, grey open. Color alone never carries a status.

## Type

Space Grotesk for the name, Inter for headings and text, JetBrains Mono for code, checksums and configuration
names. Numbers use figures of equal width. The fonts are part of the build, so no request goes to another
server. Body text is 14 px, and 13 px in tables.

## Light

On wide screens a line of coral and amber runs around the application and glows softly. Panels have a thin edge
that turns from grey to coral. Three things glow: the frame, the decision and the center of the knowledge
graph. Everything else is still until the pointer is over it.

## Layout

A sidebar of 15.5 rem with the account at its foot, a top bar with the place, the search (Ctrl K), the
notifications and the theme, and a page of at most 92 rem. Panels have a radius of 14 px, controls 9 px. A
project has a head with its picture, its key words and the main actions, and nine tabs.

The overview of a project is one board: decision, metrics and interval in the first row, then the paper, the
seven stages, the comparison and the checks, then graph, evidence, data and code, then runs, statistics and
audit trail.

## Charts

- Published values are coral, reproduced values turquoise, the tolerance is an amber band. Shape, position or a
  label differ as well as the color. The pair was checked for color vision deficiency in both themes.
- Charts sit on the panel, in the colors of the theme.
- Bars start at zero, and the numbers stand on them. Interval plots start near the data and show the
  tolerance. ROC and precision-recall curves always run from 0 to 1.
- The bell curve on the overview is drawn from the measured mean and standard deviation, and says so. The dots
  are the runs.
- Each chart has a text alternative. All but the confusion matrix, which is a table already, and the bars and
  scatter plot of a dataset can be switched to a table.
- Axis labels keep a readable size on a phone.

## Motion

Between 150 and 250 ms, only for feedback and for dialogs. The threads on the landing page are drawn
once. A pulse marks a seed that is running. With "reduce motion" all of it is off.

## States

Every request uses the same three building blocks: `Loading`, `Failure` with retry and trace number,
and `Empty` with the next step. Missing rights show "Not available with your role". Old data stays
visible while new data loads. There are no invented progress bars: progress counts finished runs, and a stage
shows a time only when it was measured.

## Sizes

| Width | Layout |
|---|---|
| From 1536 px | The board with four columns |
| 1024 to 1535 px | Sidebar, two or three columns |
| Below 1024 px | Menu in a drawer, project tabs scroll, tables scroll inside their panel |
| Below 640 px | One column. Metrics, stages, decision and report come first. |
