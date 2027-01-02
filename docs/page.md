# What the page shows

One static page, drawn from an export that passed its checks. What an export must
hold is in [contract.md](contract.md); the terms are defined in the
[README](../README.md#words).

## Order

1. **Warning lines**, only when needed: "Check the sources", counts that
   disagree, counts that do not add up.
2. **At a glance**
3. **Due**
4. **Jobs: pinned interviews**
5. **Applications**
6. **Trail** of the selected application, then one panel for each other refused
   trail. When the index itself is refused, one line stands for them all.
7. **The other Jobs panels**: counts, sender's counts (version 2), rail, stage
   funnel, funnel and live applications, offer target, work search, unsent
   applications, currently ineligible, about this data, withheld text, deadline
   (when the manifest lists that feed)
8. **Application steps**
9. **Sources**

## At a glance

Four lines when a jobs export was read; otherwise one line, "Not known: no jobs
export was read."

| Line | It says |
|---|---|
| Due | How many items are overdue or due today, and the next date after that. When none is, "Nothing is overdue or due today." It also counts open items that have an action but no date. The weekly work-search row is not in that count. |
| Interview | The soonest one still to come. Others ahead are counted as "more after it", or "more upcoming" when one is at the same date and time. With none: "No upcoming interview in this export." |
| Deadline | Days left to the deadline and to the target offer date. Without a deadline feed that read, "not known", never a number. |
| Applications | How many are live, how many of those have no next step, and the offers. |

Days are counted from the rendering machine's own day.

## Due

Open rows with a next action or a next date, and one row for the weekly
work-search action.

- **Order:** overdue, today, the next seven days, then rows with no date. Five
  show and the rest fold under "N more".
- **Further ahead:** a row more than seven days away is not listed. When nothing
  dated is due sooner, one line names the next date.
- **The work-search row** reads "Weekly work-search action" and shows none of the
  export's work-search text. Its date is `work_search.due` when that is a date,
  else "no date".
- **A row closed in the index** that the export still gives a date or an action
  stays in Due and says "closed in the index".
- **Who acts:** a version 2 row says who acts and when the action was written. A
  version 1 export may say who acts on an application, and a row that names
  someone shows it. When no application does, the page says so.
- **Posting links** are plain text here.

## Applications

Drawn from the applications index, with the next step, the sent date, the last
event date and the priority added from the jobs export.

- **Order:** open ones first, by next date, then those with no next step. Closed
  ones fold under "Closed (N)".
- **No next step** reads "no next step" where the export's row for it is empty,
  and "next step not known" where the export has no row for it. A version 1 row
  that names who acts and gives no action or date says "no next step · who
  acts: …" and is listed with the undated steps.
- **Stage** is shown by a word. A code the Desk has no word for shows as the code.
- **Priority** gets a column when at least one row names one.
- **Last event** is the date of the latest stage in the export. It is a dash where
  the export has no application for the row or gives no date. The index's
  `last_change` is not drawn.
- **Posting link** is clickable. The index check already refused any link that
  fails the [url rule](contract.md#csv-feeds), so an empty cell is the only other
  case.
- **Trail** says how many rows the trail has, or "no trail yet".

**Without an index.** When the manifest lists no `applications-index.csv`, the
table is drawn from the export's own rows and says so. It has the sent date, the
last event date, and a priority when the export names one, but no link and no
trail, because the export carries neither. A version 2 id reads "not checked"
there. An index that is listed but missing or refused is still shown as missing or
refused, never replaced by the export's rows.

## Jobs: stage funnel

The export's role funnel. From 1024px wide it shows a column for each stage with a
count above 0, bands on a log scale, a mark for each live application that has a
column, and under each column how many left there. A narrower screen shows one row
per such stage, with a bar on a log scale and how many are live and left there,
and no marks. With no live application to plot it says that it is not drawn.
`fixtures/export-jobs-funnel` is an invented export that fills it.

## Application steps

The panel draws no id from its feed and names no file.

- An application the index does not list is shown by its place in the feed
  ("Application 3, not in the index"). When no index was read, the heading is the
  place alone ("Application 3").
- `dump` likewise gives that place and no id in `application_steps`. It gives
  `in_index` as `null` when the manifest lists no index.

## Sources

The feed table folds under one "Sources" line at the foot.

- **Six feeds** draw the page: applications index, trail, jobs export, vocab,
  application steps, deadline. Unless all six are there and fresh, listed by the
  manifest or not, the line says how many are and names the rest ("5 of 6 fresh,
  missing: jobs export").
- **At the top,** the page also names each listed feed that is stale, refused,
  missing or dated in the future, and each kind of feed the manifest does not
  list at all. One application's trail that is not listed is not named there
  while another trail is.
- **In a section,** a mark names the problem feeds that section is mainly drawn
  from, not every feed it reads:
  - Applications has no mark for a trail.
  - Of the Jobs panels, only "Jobs: funnel and live applications" and, in version
    2, "Jobs: unsent applications" are marked for the applications index. They
    say which of their rows the index lacks.
  - A kind of feed the manifest does not list marks no section.
- **An application that is not selected** gets no trail panel for a stale, missing
  or future-dated trail.
- **A feed that reads but that the page cannot build its figures from** is a
  refused feed. The plain read refuses it too, by name and rule, and exits 2. A
  deadline feed refused that way marks Due and Applications too.

### When a feed is missing

No panel shows a zero for it. Most say "No feed found". The exceptions:

| Missing | The page says |
|---|---|
| Applications index, not listed, with a jobs export read | Draws Applications from the export's rows and says so |
| Deadline, not listed | No deadline panel; At a glance says "not known" |
| Steps feed, not listed | "No application steps feed delivered." |
| One application's trail | "No trail yet" |

## Counts and rows that disagree

- **Rows that match no application are counted**, by feed and number, never id.
  In a version 2 export these are [faults](contract.md#faults); in version 1 only
  the page's Sources line says so.
- **Two counts that disagree are both kept.** Only like is compared with like:
  the roles the rail's applications name against the roles funnel's applied row,
  in one line naming both.

## Manifest words are shown only in a fixed shape

| Word | Shown when | Otherwise |
|---|---|---|
| Feed name | it is one of [six names](contract.md#refusals-and-exit-codes) | its place, "feed 3" |
| Schema id | that schema loaded | `not shown` |
| Application id, or a version 2 trail's role id | it is a capital letter and four to six digits and, where the index was read, the index has it | `not in the index` when the index was read and lacks it, else `not shown`. In version 2 no id is shown when no index was read. |
| File name | it is `trail-<that id>.csv` for a trail, or `<schema id>.<format>` for any other feed whose schema loaded | `not shown` |

## Times

- The page and the plain read show times in the zone of the machine that runs
  them, with the zone's short name. A date with no time of day is shown as it is.
- An interview time is given in Pacific time. One that cannot be converted
  (given with no date, say) stays as given, marked PT.
- When the zone data is missing, a Pacific time is shown as given, and At a glance
  adds "time zone could not be converted". It is not called past by its date
  alone: it counts as possibly ahead while its date is today or the day before,
  since a zone east of Pacific can still have it ahead.
- `dump` prints the view model's own values, which do not move with the zone.
- The page is written once. "Today" and "days left" are right at the time shown
  after "Checked"; render again for a new day.

## Freshness

- **Stale:** more than 14 days past the stamp, to the second. The page and the
  plain read say so.
- **Future:** more than a day after the run says "date is in the future", never
  "fresh".
- **A stamp that cannot be read refuses the feed.** The page says so, and the
  plain read exits 2. `dump` exits 2 with the same line when the stamp is that
  feed's only fault.
- **More than one fault:** the two commands can name different feeds. `dump` names
  an unreadable stamp first unless the export feed is refused, when it names that
  refusal. The plain read names the first bad feed in manifest order.

## Text the page withholds

**Amount-shaped text.** A free-text cell that matches the amount test is shown as
a dash. The test matches:

- a currency sign
- a number with digits on both sides of a decimal point
- a comma-grouped number
- three or more digits standing alone
- a number followed by usd, dollar, dollars, k or m

Dates from 1900 to 2099 written YYYY-MM-DD or YYYYMMDD, with no time attached, are
exempt. Other forms, such as USD 90 or 2 million, are shown as written, as are
JSON numbers and id-shaped values in id columns.

| Where | Tested | In the printed count |
|---|---|---|
| Jobs panels | free-text cells | yes |
| At a glance, Due, the Next step column of Applications, and every text cell of an Applications table drawn from the export, company names included | yes | no |
| Other panels, and an index's own company and role | no, shown as written | |
| `dump` | only inside `deadline_view` | |

The count is printed; a counted value and its field are not. A deadline source is
different: only the first `<name>.md` name in it is kept, without `.md`, and
tested. A value with no such name is a dash that is not counted.

**Hidden characters.** An export or deadline feed is refused whole, by rule name,
when one of its strings holds a control character (a newline or tab included), a
format character, a surrogate, a private-use or unassigned code point, a line or
paragraph separator, a listed invisible character, or a full-width, half-width or
mathematical look-alike letter.
