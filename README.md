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

- **Manifest only.** It reads only the files `manifest.json` names. A stray
  file is ignored.
- **Stays inside the export.** It refuses a manifest path that is absolute,
  contains `..`, or leaves the export folder through a symlink.
- **On the page, a refusal names a rule, not the contents of any cell.** The
  page prints a fixed rule name such as `unknown application_id`, not the cell
  that broke it. A command-line refusal of a feed quotes no cell and no header
  name either.
- **A manifest word is shown only in a fixed shape.** The page names a feed as
  the command line does. It shows a schema id only when that schema loaded, an
  application id only when it is a capital letter and four to six digits, and a
  file name only when it is `trail-<that id>.csv` for a trail, or
  `<schema id>.<format>` for any other feed whose schema loaded. Otherwise the
  cell reads `not shown`.
- **A missing feed is never a zero.** The page says "No feed found" and shows
  no number for it. When the manifest names no steps feed at all, the
  Application steps panel says "No applications feed delivered."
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
  marked stale on the page and in the plain read command's output. A feed whose
  stamp cannot be read is refused: the page says so, and the plain read command
  exits 2. `dump` exits 2 with the same line when the stamp is written but is
  not a UTC ISO-8601 time and is that feed's only fault. When an export has more
  than one fault, the two commands can name different feeds: `dump` names such a
  stamp first, while the plain read names the first bad feed in manifest order.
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
  value and its field are not. The other panels and `dump` print feed text as
  written, except inside `dump`'s `deadline_view`, which applies the same test.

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
Python 3.9.6 and 3.15.2; no other version has been tried. From the repo root:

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
does not; `fixtures/export-jobs-core` does). `fixtures/export-jobs` is refused,
because its `week_log_rows` holds lists where the schema wants an integer (the
tests correct a copy before using it).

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
| `export-jobs` | Refused on purpose (see above): no Jobs numbers, and its deadline is not shown. |
| `export-steps` | The Application steps panel: three applications, one of them not in its index. Its Jobs panels are those of `export-jobs-core`. |

The deadline panel fills from `export-jobs-deadline`, `export-jobs-page` and
`export-jobs-processes`.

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

- `src/career_desk/loader.py` reads the manifest and the feeds it names.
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
