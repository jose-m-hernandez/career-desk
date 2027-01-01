# career-desk

A read-only desk for a job search: it checks exported feeds against schemas and
writes one static page that shows a refusal, never a guess.

Another tool sends it an export folder. It checks each feed in that folder, never
writes to it, and produces one file, `index.html`.

## Why it exists

A dashboard that quietly shows zeros for a missing file, or a half-parsed row
for a broken one, is worse than no dashboard. This one is built the other way
round: if a feed fails its check, that feed's panel says it was refused and
names the rule. The page never repeats what was in the cell that broke it.

## How an export becomes a page

```mermaid
flowchart TD
    A["Export folder"] --> B{"Only files the manifest may name?"}
    B -- no --> X["No page. An earlier page stays."]
    B -- yes --> C{"Manifest reads?"}
    C -- no --> Y["Empty page that says why"]
    C -- yes --> D["Check each feed on its own"]
    D -- passes --> F["Its panel shows the data"]
    D -- fails --> G["Its panel says Refused and names the rule"]
    F --> P["One page: index.html"]
    G --> P
```

A folder with no manifest goes straight to the empty page.

## What it guarantees

- **Manifest only.** It reads the files `manifest.json` names, from a closed
  list of file names. Any other item in the folder stops all three commands
  before a feed is opened.
- **Read-only.** It never writes to the export, and it refuses an `--out` folder
  inside the export.
- **A refusal names a rule, not the contents of any cell.** That holds on the
  page and on the command line.
- **A missing feed is never a zero.** The page says the feed is missing and
  shows no number for it.
- **Stale is stated.** A feed more than 14 days past its freshness stamp is
  marked. So is one dated more than a day in the future.
- **A static page.** No script, and nothing loaded from outside. The only links
  are the posting links in the Applications table, which the tests check. Every
  cell is escaped.
- **Disagreement is shown.** Rows that match no application are counted, and two
  counts that disagree are both kept.

The details are in [docs/page.md](docs/page.md) (what the page shows, and what it
withholds) and [docs/contract.md](docs/contract.md) (what an export must hold).

## Run it

You need Python 3.9 or later and nothing else (standard library only). Turning
interview times into local time also needs the system's time zone data. Run
everything from the repo root.

Read the shipped invented export (made-up companies, dates in 2099):

    DESK_EXPORT_DIR=fixtures/export PYTHONPATH=src python3 -m career_desk

Because its dates are in 2099, this read says of every feed that its date is in
the future; that is expected.

Write the page, then open `out/index.html`:

    DESK_EXPORT_DIR=fixtures/export PYTHONPATH=src python3 -m career_desk render --out out

That export holds only an applications index and trails. For a full page, use
`fixtures/export-v2`.

Print the computed view model as JSON, to check the numbers behind the page:

    DESK_EXPORT_DIR=fixtures/export-jobs-core PYTHONPATH=src python3 -m career_desk dump

Run the tests (a few need files that can't be read, so they fail as root):

    python3 -m unittest discover -s tests -v

| Command | What it does |
|---|---|
| `python3 -m career_desk` | The plain read: one line per feed on standard output. |
| `render --out DIR [--select ID]` | Writes `DIR/index.html`. `DIR` is made if only its last level is missing. |
| `dump` | Prints the view model as JSON on standard output. Needs a jobs feed (`export.json`). |

- `DESK_EXPORT_DIR` has no default. Without it the program refuses and says so.
  Use an absolute path, or run from the repo root.
- `--select` picks whose trail is shown; the default is the first application
  that has one. For a version 2 application not yet sent, give its role id. An
  id the index lacks exits 2. With no index read, `--select` is ignored.
- When the manifest names a steps feed, `dump` also prints `application_steps`,
  the numbers behind the Application steps panel.
- `python3 -m career_desk --help` prints the three commands.

## Refusal, by example

Make an empty scratch folder outside the repo and put its path in place of
`<scratch>`. Copy the shipped export and change the `application_id` of the
`trail-A0382` entry in the copy's manifest to `A9999`, which the applications
index does not have:

    cp -R fixtures/export <scratch>/export
    sed 's/"application_id": "A0382"/"application_id": "A9999"/' fixtures/export/manifest.json > <scratch>/export/manifest.json

The plain read exits 2:

    DESK_EXPORT_DIR=<scratch>/export PYTHONPATH=src python3 -m career_desk

    refused: feed 3: unknown application_id

`render` exits 0 and writes the page. The other feeds still show, and this one's
panel says:

    DESK_EXPORT_DIR=<scratch>/export PYTHONPATH=src python3 -m career_desk render --out <scratch>/out

> **Refused.** The file failed the check, rule `unknown application_id`. No row
> is shown. The reason names the rule only, never a cell.

The line says "feed 3" because `trail-A0382` is not one of the six feed names the
Desk prints. [docs/contract.md](docs/contract.md#refusals-and-exit-codes) lists
them, and every exit code.

## Where to read next

| Read | For |
|---|---|
| [docs/page.md](docs/page.md) | Each panel, the order of rows, what is withheld, times. |
| [docs/contract.md](docs/contract.md) | The export: manifest, feeds, every version 2 field, fixed words, faults, exit codes. |
| [docs/development.md](docs/development.md) | The modules and the invented exports the tests use. |
| [AGENTS.md](AGENTS.md) | Rules for a coding agent working here. |

## Words

- **The export** is a folder of feed files plus a manifest. **The export feed**,
  or jobs feed, is the one file in it called `export.json`.
- **The manifest** is `manifest.json`, the export's list of its feeds.
- **A feed** is one file the manifest names, with a schema and a freshness
  stamp: the UTC time that says how current it is.
- **A schema**, in `fixtures/schemas`, describes what a feed must hold.
- **The sender** is whatever tool produced the export.
- **An application** is one job application: a row of the applications index, or
  an entry of the steps feed.
- **The steps feed** lists, for each application, its steps, its résumé and
  letter versions, and whether it was sent.
- **A trail** is the dated steps of one application, or in version 2 of a role
  not yet sent.
- **The view model** is what the Desk computes from the export feed.
- **A rule** is the fixed name of a failed check, such as
  `unknown application_id`.

All rights reserved. See [LICENSE](LICENSE).
