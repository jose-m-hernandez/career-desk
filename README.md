# career-desk

A read-only desk: it checks exported feeds against schemas and writes one
static page that shows a refusal, never a guess.

It reads an export folder that another tool sends it. It checks each feed
against a schema, and it never writes to the export. Its only output is one
file, `index.html`.

## Why it exists

A dashboard that quietly shows zeros for a missing file, or a half-parsed row
for a broken one, is worse than no dashboard. This one is built the other way
round: if a feed fails its check, that feed's panel says it was refused and
names the rule. On the page it does not name the contents of any cell.

## What it guarantees

- **Manifest only, and nothing else in the folder.** It reads only the files
  `manifest.json` names. The export folder may hold `manifest.json` and those
  files, and a listed name counts only when it is `applications-index.csv`,
  `application-steps.json`, `deadline.json`, `export.json`, `vocab.json` or
  `trail-<id>.csv` (the id a capital letter and four to six digits). A manifest
  row cannot make any other name allowed. Each must be a regular file, not a
  symlink. Anything else in the folder (another file, a subfolder, a symlink, a
  dotfile, a listed name in another letter case) makes all three commands
  (`python3 -m career_desk`, `render` and `dump`) exit 2 before any feed is
  opened. The one exemption is a regular file named exactly `.DS_Store`. The
  line gives a count, never a name. A folder whose names cannot be listed is
  refused too. `render` then writes no page, and a page from an earlier run
  stays in `--out`. When `manifest.json` is missing or cannot be read, that is
  what is reported, and the folder is not counted.
- **Stays inside the export.** It refuses a manifest path that is absolute,
  contains `..`, or leaves the export folder through a symlink.
- **On the page, a refusal names a rule, not the contents of any cell.** The
  page prints a fixed rule name such as `unknown application_id`, not the cell
  that broke it. A command-line refusal of a feed quotes no cell and no header
  name either.
- **A manifest word is shown only in a fixed shape.** The page names a feed as
  the command line does. It shows a schema id only when that schema loaded, an
  application id only when it is a capital letter and four to six digits and, where
  the index was read, the index has it ("not in the index" otherwise), and a
  file name only when it is `trail-<that id>.csv` for a trail, or
  `<schema id>.<format>` for any other feed whose schema loaded. Otherwise the
  cell reads `not shown`.
- **A missing feed is never a zero.** The page says "No feed found" and shows
  no number for it. When the manifest names no steps feed at all, the
  Application steps panel says "No application steps feed delivered."
- **What is due comes first.** The page opens on a "Due" block: open rows with a
  next action or a next date, overdue first, then today, then the next seven
  days, then rows with no date; five rows, then "N more". A row closed in the
  index that the export still gives a date or an action stays in Due and says
  "closed in the index". The export does not say who acts next, and the page
  says so.
- **Open applications first.** They are listed by next date, then those with no
  next step ("no next step" where the export's row for it is empty, "next step
  not known" where the export has no row for it); closed ones fold under "Closed (N)". A stage is shown by a word;
  a code the Desk has no word for shows as the code itself.
- **Sources are at the foot.** The feed table folds under one "Sources" line. A
  feed the manifest lists that is stale, refused, missing or dated in the future
  is also named at the top. A section carries its own mark for the feeds it is
  mainly drawn from, not for every feed it reads: the Applications table has
  none for a trail, and the Jobs panels none for the applications index. A
  stale, missing or future-dated trail of an application that is not selected
  has no trail panel. A kind of feed the manifest does not list at all is named
  at the top as missing and marks no section. One application's trail that is
  not listed is not named there while another trail is: its row says
  `no trail yet`. A feed that reads but that the page cannot build its figures
  from is a refused feed, and the plain read command refuses it too, by name and
  rule, and exits 2; a deadline feed refused that way marks Due and Applications
  too. The page draws from six feeds (applications index, trail, jobs export,
  vocab, application steps, deadline). Unless all six are there and fresh,
  listed by the manifest or not, the line says how many are and names the rest
  ("5 of 6 fresh, missing: jobs export").
- **Rows that match no application are counted**, by feed and number, never id.
- **Two counts that disagree are both kept.** Only like is compared with like:
  the roles the rail's applications name against the roles funnel's applied
  row, in one line naming both.
- **Times are local.** They show in the zone of the machine that renders, with
  the zone's short name. A pinned interview time that cannot be converted (one
  given with no date, say) stays as given, marked PT.
- **The Application steps panel draws no id from its feed and names no file.**
  An application the index does not list is shown by its place in the feed
  ("Application 3, not in the index"). `dump` likewise gives that place and no
  id in `application_steps`. When no index was read, the heading is the place
  alone ("Application 3") and `dump` gives `in_index` as `null`.
- **A steps feed is checked all the way down.** Every object in it is closed, the
  step names come from a list in its schema, and one bad entry refuses the whole
  feed by rule name. For a bad entry, the command-line message names the rule,
  the feed and the entry's place, never a value from the file.
- **Read-only.** It never writes to the export, and it refuses an `--out`
  folder inside the export.
- **A static page.** The test suite checks that the output has no link, no
  script, no external load. Cells are escaped. URL text in the tables is plain
  text, not a link.
- **Stale is stated.** A feed more than 14 days past its freshness stamp is
  marked stale on the page and in the plain read command's output; one dated more
  than a day after the run says "date is in the future", never "fresh". A feed whose
  stamp cannot be read is refused: the page says so, and the plain read command
  exits 2. `dump` exits 2 with the same line when the stamp is missing, empty or
  not a UTC ISO-8601 time and is that feed's only fault. When an export has more
  than one fault, the two commands can name different feeds: `dump` names such a
  stamp first unless the export feed is refused, when it names that refusal,
  while the plain read names the first bad feed in manifest order.
- **Some amount-shaped text is withheld on the Jobs panels.** There, a free-text
  cell that matches the Desk's amount test is shown as a dash and counted. The
  test matches a currency sign, a number with digits on both sides of a decimal
  point, a comma-grouped number, three or more digits standing alone, or a
  number followed by usd, dollar, dollars, k or m; dates from 1900 to 2099
  written YYYY-MM-DD or YYYYMMDD, with no time attached, are exempt. Other
  forms, such as USD 90 or 2 million, are shown as written, as are JSON numbers
  and id-shaped values in id columns. A deadline source is different: only the
  first `<name>.md` name in it is kept, without `.md`, and tested; a value with
  no such name is a dash that is not counted. The count is printed; a counted
  value and its field are not. The Due block and the Next step column of
  Applications apply the same test to the export's text and show a dash; those
  dashes are not in the printed count. The other panels and `dump` print feed
  text as written, except inside `dump`'s `deadline_view`, which applies the
  same test.
- **Text with a hidden character refuses the feed.** An export or deadline feed
  is refused whole, by rule name, when one of its strings holds a control
  character (a newline or tab included), a format character, a surrogate, a
  private-use or unassigned code point, a line or paragraph separator, a listed
  invisible character, or a full-width, half-width or mathematical look-alike
  letter.

## Refusal, by example

Given an export whose manifest has a trail feed naming an application that is
not in the applications index, the plain read command
(`python3 -m career_desk`) exits 2 and prints:

    refused: feed 3: unknown application_id

The line names a feed by its manifest name only when that name is exactly one of
`applications-index`, `trail`, `export`, `vocab`, `deadline` or
`application-steps`, and otherwise by its place in the manifest: `trail-A0382`
is not on the list, and it is the third feed.

`render` on the same export exits 0 and writes the page, which shows a
"Refused." panel for that feed:

> **Refused.** The file failed the check, rule `unknown application_id`. No row
> is shown. The reason names the rule only, never a cell.

The other feeds still show.

One refusal differs. When an object inside the export feed lacks a required key
(an application without `next_action`, say), `render` still writes the page
with its "Refused." panel, then prints the refusal line, which ends
` in export.json`, and exits 2. `dump` prints the same line and exits 2. A
missing top-level key is an ordinary refusal: `render` exits 0.

To reproduce it, make an empty scratch folder outside the repo and put its path
in place of `<scratch>`. From the repo root, copy the shipped export and change
the `application_id` of the `trail-A0382` entry in the copy's manifest to
`A9999`:

    cp -R fixtures/export <scratch>/export
    sed 's/"application_id": "A0382"/"application_id": "A9999"/' fixtures/export/manifest.json > <scratch>/export/manifest.json

Then read it, and render it:

    DESK_EXPORT_DIR=<scratch>/export PYTHONPATH=src python3 -m career_desk
    DESK_EXPORT_DIR=<scratch>/export PYTHONPATH=src python3 -m career_desk render --out <scratch>/out

## Run it

You need Python 3 and nothing else (standard library only). The tests pass on
Python 3.9.6 and 3.11.15. From the repo root:

    python3 -m unittest discover -s tests -v

Read the shipped invented export (made-up companies, dates in 2099):

    DESK_EXPORT_DIR=fixtures/export PYTHONPATH=src python3 -m career_desk

Write the page:

    DESK_EXPORT_DIR=fixtures/export PYTHONPATH=src python3 -m career_desk render --out out

Open `out/index.html`. `--select <application id>` picks which application's
trail is shown; the default is the first application that has one.

The export folder has no default: set `DESK_EXPORT_DIR` or the program refuses
and says so. Use an absolute path, or run from the repo root.

`dump` prints the computed view model as JSON on standard output, for anyone
who wants to check the numbers behind the Jobs panels:

    PYTHONPATH=src DESK_EXPORT_DIR=fixtures/export-jobs-core python3 -m career_desk dump

When the manifest names a steps feed, `dump` also prints `application_steps`,
the numbers behind the Application steps panel, and exits 2 if that feed is
refused or lists no application:

    PYTHONPATH=src DESK_EXPORT_DIR=fixtures/export-steps python3 -m career_desk dump

`dump` needs an export that holds the jobs feed (the shipped `fixtures/export`
does not; `fixtures/export-jobs-core` does).

The "Jobs: stage funnel" panel draws the export's role funnel. From 1024px wide it
shows a column for each stage with a count above 0, bands on a log scale, a mark
for each live application that has a column, and under each column how many left
there. A narrower screen shows one row per such stage, with a bar on a log scale
and how many are live and left there, and no marks. A stage whose count is missing
or is not a whole number of 0 or more is listed as pending, never shown as 0.
`fixtures/export-jobs-funnel` is an invented export that fills it.

## Fixture folders

`fixtures/schemas` holds the schemas. The other folders are invented exports:

| Folder | What it fills |
|---|---|
| `export` | The Applications and Trail panels. |
| `export-jobs-core` | The Jobs panels from the jobs feed. No pinned interview or unsent application, and no deadline panel. |
| `export-jobs-rail` | The same panels as `export-jobs-core`, with other counts; for the rail and funnel tests. |
| `export-jobs-funnel` | The Jobs panels from the jobs feed, with a role funnel and live applications that fill the stage funnel panel; no deadline panel. |
| `export-jobs-deadline` | The Jobs panels, with one pinned interview, one unsent application and the deadline panel. |
| `export-jobs-page` | As `export-jobs-deadline`, plus a script string that must be escaped and amount-shaped text withheld from the Jobs panels. |
| `export-jobs-processes` | As `export-jobs-deadline`, plus amount-shaped text withheld from the Jobs panels; for the tests of the `processes` rows, which `dump` prints and the page does not draw. |
| `export-jobs` | The Jobs panels from the jobs feed, with no live application (the funnel shows roles only), no pinned interview or unsent application, and the deadline panel from `deadline.json`. No Applications or Trail feed, and no steps feed. |
| `export-steps` | The sample that agrees: index, export and steps feed name the same three invented companies, one not yet sent. |
| `export-disagree` | As `export-steps`, but with no unsent application, and an applied roles count that disagrees. |

The deadline panel fills from `export-jobs`, `export-jobs-deadline`,
`export-jobs-page` and `export-jobs-processes`.

## Words

- **The desk** is this program.
- **The export** is a folder of feed files plus a manifest.
- **The manifest** is `manifest.json`, the export's list of its feeds.
- **A feed** is one file the manifest names, with a schema and a freshness
  stamp.
- **A schema** is the description, shipped in `fixtures/schemas`, of what a
  feed must hold to pass its check.
- **The sender** is whatever tool produced the export.
- **An application** is a job application: one row of the applications index,
  or one entry of the steps feed.
- **The steps feed** is the file that lists, for each application, its steps,
  its résumé and letter versions, and whether it was sent.
- **A trail** is the dated steps of one application.
- **The view model** is the numbers computed from the export that the Jobs
  panels show. The Jobs panels are the page's sections titled "Jobs".
- **A panel** is one boxed section of the page.
- **A rule** is the fixed name of a failed check, such as
  `unknown application_id`.
- **A freshness stamp** is the UTC time in the manifest that says how current a
  feed is.

## Layout

- `src/career_desk/loader.py` reads the manifest, refuses a folder that holds
  anything unnamed, and reads the feeds the manifest names.
- `src/career_desk/contract.py` checks a feed against its schema.
- `src/career_desk/steps.py` checks everything below the top level of the steps
  feed and builds its view; `steps_page.py` draws the Application steps panel.
- `src/career_desk/page.py` and `jobs_page.py` write the static page.
- `src/career_desk/funnel.py` works out the stage funnel's counts, percents and
  positions from the view model; it writes no HTML.
- `src/career_desk/funnel_page.py` draws the stage funnel panel.
- `src/career_desk/jobs_core.py` builds the Jobs view model from the parsed
  export; it reads no file and takes its clock from the export.
- `src/career_desk/panels.py` copies from the export the blocks shown as given
  (such as offer target and pinned interviews), keeping only the declared
  fields; it draws nothing.
- `src/career_desk/deadline.py` builds the deadline view from the deadline feed
  and the export, withholding amount-shaped text.
- `src/career_desk/dump.py` prints the view model as JSON and writes no file.
- `fixtures/` is invented data: an export, its schemas, and a few variants
  that the tests use.
- `tests/` holds the tests. They use invented data only. A few inputs look
  alarming on purpose (a `<script>` string, amount-shaped text) because the
  tests check that the page escapes or withholds them.

All rights reserved. See `LICENSE`.
