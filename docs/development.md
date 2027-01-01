# Working on the code

## Modules

All in `src/career_desk/`. Data moves down this table: read, compute, draw.

| Module | What it does |
|---|---|
| `__main__.py` | Picks the command and prints the usage. |
| `loader.py` | Reads the manifest, refuses a folder that holds anything unnamed, and reads the feeds the manifest names. Runs the plain read. |
| `contract.py` | Checks a CSV feed against its schema; holds the url rule and the hidden-character rule. |
| `intake.py` | The fixed rules for the four JSON feeds: which file may name which schema, and what each object's keys and values may be, in each contract version. Also the version 2 index's rules across rows. |
| `steps.py` | Checks everything below the top level of the steps feed and builds its view. |
| `jobs_core.py` | Builds the Jobs view model from the parsed export. Reads no file and takes its clock from the export. |
| `panels.py` | Copies from the export the blocks shown as given (such as offer target and pinned interviews), keeping only the declared fields. Draws nothing. |
| `funnel.py` | The stage funnel's counts, percents and positions. Writes no HTML. |
| `deadline.py` | Builds the deadline view from the deadline feed and the export, withholding amount-shaped text. |
| `words.py` | The page's words for stage codes, for who acts next and for the other fixed words. |
| `desk.py` | What the page says about the feeds together: At a glance, Due, next steps, which sources need a look, rows that match no application, counts that disagree, and the Applications table when no index is listed. |
| `page.py` | Runs `render`: the page itself, Applications from the index, Trail and Feeds. |
| `jobs_page.py`, `funnel_page.py`, `steps_page.py` | Draw the Jobs panels, the stage funnel and the Application steps panel. |
| `dump.py` | Prints the view model as JSON and writes no file. |

A rule that must hold whatever schema file is used lives in `intake.py`, not in a
schema.

## Tests

    python3 -m unittest discover -s tests -v

Run them as an ordinary user. As root, the tests about files that cannot be read
fail, because root can read everything. They pass on Python 3.9 and 3.11.

The tests use invented data only. A few inputs look alarming on purpose (a
`<script>` string, amount-shaped text), because the tests check that the page
escapes or withholds them.

## Fixture folders

`fixtures/schemas` holds the schemas. The other folders are invented exports:

| Folder | What it fills |
|---|---|
| `export` | The Applications and Trail panels. |
| `export-jobs-core` | The Jobs panels from the jobs feed. No pinned interview or unsent application, and no deadline panel. |
| `export-jobs-rail` | The same panels as `export-jobs-core`, with other counts; for the rail and funnel tests. |
| `export-jobs-funnel` | The Jobs panels, with a role funnel and live applications that fill the stage funnel panel; no deadline panel. |
| `export-jobs-deadline` | The Jobs panels, with one pinned interview, one unsent application and the deadline panel. |
| `export-jobs-page` | As `export-jobs-deadline`, plus a script string that must be escaped and amount-shaped text withheld from the Jobs panels. |
| `export-jobs-processes` | As `export-jobs-deadline`, plus amount-shaped text withheld from the Jobs panels; for the tests of the `processes` rows, which `dump` prints and the page does not draw. |
| `export-jobs` | The Jobs panels with no live application (the stage funnel is not drawn, and the stage table shows roles), no pinned interview or unsent application, and the deadline panel. No Applications or Trail feed, and no steps feed. |
| `export-steps` | The sample that agrees: index, export and steps feed name the same three invented companies, one not yet sent. |
| `export-disagree` | As `export-steps`, but with no unsent application, and an applied roles count that disagrees. |
| `export-v2` | Contract version 2, every feed agreeing: a role with two applications, one not yet sent, a trail for each kind of id, the counts block, a priority on each application, the fixed words of its interview and unsent application, and the deadline panel. |
| `export-v2-faults` | As `export-v2`, plus a steps entry and a pinned interview that match no index row, and a counts block whose parts do not make its total. |

`fixtures/trail-extra-step.csv` is one trail file for the loader tests.
`tests/data/unruled/` holds older, looser copies of eight of these exports, for
tests that switch the intake rules off to reach the checks behind them.
