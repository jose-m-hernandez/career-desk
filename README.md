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
  the index was read, the index has it ("not in the index" otherwise; a version 2
  trail's role id is shown by the same rule, and a version 2 id is not shown when
  no index was read), and a
  file name only when it is `trail-<that id>.csv` for a trail, or
  `<schema id>.<format>` for any other feed whose schema loaded. Otherwise the
  cell reads `not shown`.
- **A missing feed is never a zero.** The page says "No feed found" and shows
  no number for it. When the manifest names no steps feed at all, the
  Application steps panel says "No application steps feed delivered."
- **The top of the page is four lines.** "At a glance" says how many items are
  overdue or due today and the next date after that, the soonest interview still
  to come, the days left to the deadline and to the target offer date, and how
  many applications are live and how many of those have no next step. Days are counted from the rendering machine's own
  day. When nothing is due it reads "Nothing is overdue or due today." and adds
  how many open items have no date; with no interview ahead it reads "No upcoming
  interview in this export." Further interviews ahead are counted as "more after
  it", or "more upcoming" when one is at the same date and time. Without a deadline feed that read, the deadline is
  "not known", never a number.
- **What is due comes next.** The "Due" block lists open rows with a
  next action or a next date, and one row for the weekly work-search action,
  overdue first, then today, then the next seven days, then rows with no date.
  Five rows show and the rest fold under "N more". The work-search row reads
  "Weekly work-search action" and shows none of the export's work-search text;
  its date is `work_search.due` when that is a date, else "no date". A row closed
  in the index that the export still gives a date or an action stays in Due and
  says "closed in the index". A version 2 row says who acts and when the action
  was written. A version 1 export may say who acts on an application, and a row
  that names someone shows it; when no application does, the page says so.
- **Interviews sit under Due**, ahead of the applications.
- **Applications without an index.** When the manifest lists no
  `applications-index.csv`, the Applications table is drawn from the export's own
  rows and says so. It has the sent date, and a priority when the export names
  one, but no link and no trail, because the export carries neither. A version 2
  id reads "not checked" there. An index that is listed but missing or refused is
  still shown as missing or refused, never replaced by the export's rows.
- **Open applications first.** They are listed by next date, then those with no
  next step ("no next step" where the export's row for it is empty, "next step
  not known" where the export has no row for it); a version 1 row that names who
  acts and gives no action or date says "no next step · who acts: …" and is listed
  with the undated steps; closed ones fold under "Closed (N)". A stage is shown by a word;
  a code the Desk has no word for shows as the code itself.
- **Sources are at the foot.** The feed table folds under one "Sources" line. A
  feed the manifest lists that is stale, refused, missing or dated in the future
  is also named at the top. A section carries its own mark for the feeds it is
  mainly drawn from, not for every feed it reads: the Applications table has
  none for a trail, and of the Jobs panels only "Jobs: funnel and live
  applications" is marked for the applications index (it says which ids the
  index lacks). A stale, missing or future-dated trail of an application that is not selected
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
- **Times are local.** The page and the plain read command show them in the zone
  of the machine that runs them, with the zone's short name. A date with no time
  of day is shown as it is. A pinned interview time that cannot be converted (one
  given with no date, say) stays as given, marked PT. When the zone data is
  missing, a given Pacific time is shown as given with "time zone could not be
  converted", and it is not called past by its date alone: it counts as possibly
  ahead while its date is today or the day before, since a zone east of Pacific
  can still have it ahead. `dump` prints the view model's own values, which do
  not move with the zone.
- **The Application steps panel draws no id from its feed and names no file.**
  An application the index does not list is shown by its place in the feed
  ("Application 3, not in the index"). `dump` likewise gives that place and no
  id in `application_steps`. When no index was read, the heading is the place
  alone ("Application 3"). `dump` gives `in_index` as `null` when the manifest
  lists no index, and exits 2 when it lists one that is refused or missing.
- **A steps feed is checked all the way down.** Every object in it is closed, the
  step names come from a list in its schema, and one bad entry refuses the whole
  feed by rule name. For a bad entry, the command-line message names the rule,
  the feed and the entry's place, never a value from the file.
- **Read-only.** It never writes to the export, and it refuses an `--out`
  folder inside the export.
- **A static page.** The page has no script and loads nothing from outside. A
  posting link from the applications index is clickable when it passes the url
  rule (`contract.url_ok`); the test suite checks that those are the only links.
  Any other value is plain text, not a link, and an export-drawn table has no
  link. Cells are escaped.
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

Given a version 1 export whose manifest has a trail feed naming an application
that is not in the applications index, the plain read command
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

`dump` exits 2 for a refused export, deadline or steps feed, and for an
applications index that the manifest lists and that is refused or missing. A
refused trail does not change its exit.

A version 2 export does not refuse such a trail. It is counted as rows that
match no application, a fault (see "Faults" below), and the commands exit 0.

Two faults leave the export incomplete, and for these `render` does not exit 0.
It still writes the page with its "Refused." panel, then prints the refusal line
and exits 2:

- **The export feed lacks a required key**, at the top level or in an object
  inside it (an application without `next_action`, say). The line names the key
  and ends ` in export.json`; the plain read and `dump` print the same line and
  exit 2.
- **The manifest names two export feeds, two deadline feeds, or two applications
  index feeds.** The line reads `the manifest names more than one export feed` (or
  `deadline feed`, or `applications-index feed`). The plain read exits 2 with it
  too, unless a feed is itself refused, when it names that first. `dump` exits 2
  on both, and words the export one its own way. With two index feeds neither is
  read: both are refused with that line, and the page's Applications table says
  Refused.

`render` does not exit 0 either when the manifest is refused or missing (an
unknown `schema_version`, say). It writes the empty page, prints the line the
plain read and `dump` print, and exits 2.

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

Because its dates are in 2099, this read says of every feed that its date is in
the future; that is expected.

Write the page:

    DESK_EXPORT_DIR=fixtures/export PYTHONPATH=src python3 -m career_desk render --out out

Open `out/index.html`. `--select <application id>` picks which application's
trail is shown; the default is the first application that has one. For a version
2 application not yet sent, give its role id.

`python3 -m career_desk --help` prints the three commands and exits.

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

## Contract version 2

The manifest names the version. A `manifest.json` with no `schema_version` key,
or with `1`, is version 1; `2` is version 2; any other value refuses the
manifest. In a version 2 export the applications index, the jobs export and the
steps feed are each checked by their version 2 schema
(`fixtures/schemas/*.v2.schema.json`) and rule row (`intake.py`), and so must be
version 2 themselves. The trail, vocab and deadline files are unchanged. A
version 2 field in a version 1 export is refused, with one exception: version 1
also takes `applications[].next_actor`, as one of the version 2 words or empty.

In either version, an `export.json` `roles_without_application[]` row may also
hold `company` and `role`, each optional: a name as for `employer_canonical`, or
empty, at most 80 characters of letters, digits, spaces and ``. _ / - & , ' ( ) + ’ – —``,
the first a letter or digit, the last not a space. Any other added key is
refused. The page lists these roles under "Jobs: currently ineligible". They are
not meant to carry pay, a contact's name or message text, which is the sender's
job: they are checked for their characters and shape, not their meaning.

In either version, five `export.json` fields take one word from a fixed list, or
empty. No other text passes in them.

| Field | Words | On the page |
|---|---|---|
| `applications[]` `priority` (optional) | `P0`, `P1`, `P2`, `P3` | as written, for live applications only; no column when no live row has the key |
| `pinned_interviews[]` `kind` | `recruiter_screen`, `hm_screen`, `technical`, `onsite`, `company_call`, `take_home`, `online_assessment` | Recruiter call, Hiring manager call, Technical interview, Final round, Company call, Take-home exercise, Online assessment |
| `pinned_interviews[]` `status` | `scheduled` | Scheduled |
| `pinned_interviews[]` `medium` | `phone`, `video`, `in_person` | Phone, Video, In person |
| `unsent_applications[]` `send_state` | `prepared`, `held` | Ready to send, On hold |

The applications index is the one list the other feeds must match: one row per
application, sent or not. A row that refers to an application names it by
`application_id` once sent, else by `role_id`.

Every field that version 2 adds or changes, in full. "Id" is a capital letter
and four to six digits. "Count" is a whole number from 0 to 99999. "Date" is a
real `YYYY-MM-DD` day. None is meant to carry pay, a contact's name or message
text. `next_action` and the note phrases are version 1 free text, checked for
their characters and shape and not for their meaning, and the sender leaves
`next_action` empty.

| File | Field | Type | Allowed values |
|---|---|---|---|
| `manifest.json` | `schema_version` | int | absent or `1` (version 1), `2` |
| `manifest.json`, a trail row | `role_id` | string | an id; in place of `application_id` before sending, never both. The file is `trail-<that id>.csv` |
| `applications-index.csv` | `role_id` (with `application_id`, replaces `id`) | string | an id, on every row. Repeats only across one role's sent rows |
| `applications-index.csv` | `application_id` | string | an id that no other row has and no `role_id` equals, or empty until sent. A role with an empty one has no other row |
| `export.json` | `schema_version` | int | `2` |
| `export.json` `applications[]` | `next_actor` (version 1: these or empty) | string | `you`, `them`, `career`, `unknown` |
| `export.json` `applications[]` | `next_action_written` | string | the date the next action was written; empty exactly when `next_action` and `next_action_date` are both empty |
| `export.json` `unsent_applications[]` | `next_actor` | string | `you`, `them`, `career`, `unknown` |
| `export.json` `unsent_applications[]` | `next_action_written` | string | as for `applications[]` |
| `export.json` `unsent_applications[]` | `role_id` (could be empty) | string | an id |
| `export.json` `interviews[]`, `pinned_interviews[]` | `application_id`, `role_id` | string | both keys present; exactly one an id, the other empty |
| `export.json` `roles_funnel[]` | `key` | string | `sighted`, `eligible`, `pursue`, `applied`, `resume_to_recruiter`, `recruiter_screen`, `hm_screen`, `technical`, `onsite`, `offer`, `accepted`, `interviewed`, `offered`; never empty, each at most once. `signed` is version 1 only |
| `export.json` | `counts` | object | the keys below, all required |
| `export.json` `counts` | `applied.total`, `applied.direct`, `applied.via_recruiter`, `applied.other` | int | counts. One per sent application, a resume handed to a recruiter included |
| `export.json` `counts` | `interviews` | int | count of interviews, not of applications |
| `export.json` `counts` | `reached.applied`, `reached.resume_to_recruiter`, `reached.recruiter_screen`, `reached.hm_screen`, `reached.technical`, `reached.onsite` | int | counts of applications with an event for that exact stage; `applied` also counts any with a later stage |
| `export.json` `counts` | `offered` | int | distinct applications with an offer or accepted event |
| `export.json` `counts` | `accepted` | int | the part of `offered` with an accepted event |
| `export.json` `counts` | `live` | int | sent applications whose latest stage is not rejected, withdrawn, ghosted, declined or accepted |
| `export.json` `counts` | `not_sent` | int | prepared or held, the role still before sending, no application |
| `application-steps.json` | `schema_version` | int | `2` |
| `application-steps.json` `applications[]` | `application_id`, `role_id` (replace `id`) | string | both keys present; exactly one an id, the other empty. No id twice, under either key. A sent entry fills `application_id`. A `role_id` entry is not sent, so its role must have no sent application in the index (rule `sent role`) |
| `application-steps.json` `versions.resume`, `versions.letter` | `latest` | string | `v` and a number from 1 to 999, or empty when the count is 0 (`v1000` and longer are refused; version 1 takes any length) |
| `application-steps.json` `steps[]` | the list | list | all eleven step names, each once |
| `application-steps.json` `steps[]` | `state` | string | `done`, `left`, `not_needed`, `unknown` |
| `application-steps.json` `send` | `resume_version` | string | empty when not sent; else `v` and a number from 1 to 999 (`v1000` and longer are refused), or `unknown` |

### Faults

A fault is stated, not refused: nothing is dropped and no figure is changed.
All three commands say it and exit as they do for a stale feed (0, unless
something is also refused).

- **A row that matches no index row** is counted by feed and number, never id.
  The plain read and `dump` print the count; the page puts it in the Sources
  line. A trail whose id the index does not have counts by its rows (one with no
  row is counted as an empty file). None of its rows is drawn, and neither its id
  nor its file name is shown. With no index read nothing can be matched, and the
  trail is refused as in version 1.
- **An unmatched id is in no output.** The page and `dump` print "not in the
  index" in its place. When the index is missing or refused, no id from a feed or
  the manifest can be checked, so the page shows none ("not checked" or
  "not shown"), and `dump` exits 2 when the manifest lists the index and prints
  "not checked" when it does not. Free text is not searched: an id a sender
  writes into a note or a next action is printed as written.
- **A counts block that does not add up** is named by the sums that fail, at the
  top of the page, by the plain read and by `dump`. The Desk checks that
  `direct + via_recruiter + other` is `applied.total`; that `reached.applied` is
  `applied.total` and no other `reached` figure, `offered` or `live` is above
  it; that `accepted` is not above `offered`; and that the block agrees with the
  export's other figures of the same name: `funnel.applied` (count, direct, via
  recruiter), `funnel.interviews`, `funnel.offered`, `funnel.accepted`,
  `offer_target.offered` and `accepted`, `summary.live_applications`, and the
  number of `unsent_applications` rows (`not_sent`).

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
| `export-v2` | Contract version 2, every feed agreeing: a role with two applications, one not yet sent, a trail for each kind of id, the counts block, a priority on each application, and the fixed words of its interview and unsent application. |
| `export-v2-faults` | As `export-v2`, plus a steps entry and a pinned interview that match no index row, and a counts block whose parts do not make its total. |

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
- `src/career_desk/intake.py` holds the fixed rules for the four JSON feeds:
  which file may name which schema, and what each object's keys and values may
  be, in each contract version; and the version 2 index's rules across rows.
- `src/career_desk/desk.py` works out what the page says about the feeds
  together: what is due, which sources need a look, rows that match no
  application and counts that disagree.
- `src/career_desk/words.py` holds the page's words for stage codes, for who
  acts next and for the other fixed words.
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
