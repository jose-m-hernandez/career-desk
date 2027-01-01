# The export contract

What an export folder must hold for the Desk to read it, and what the Desk does
when it does not. The rules that run are the schemas in `fixtures/schemas` and the
checks in `src/career_desk/intake.py`.

- [The folder](#the-folder)
- [The manifest](#the-manifest)
- [The feeds](#the-feeds)
- [Fixed words](#fixed-words)
- [Version 2](#version-2)
- [Faults](#faults)
- [Refusals and exit codes](#refusals-and-exit-codes)

## The folder

The folder may hold `manifest.json` and the files it names, and nothing else.

- **A closed list.** A listed name counts only when it is
  `applications-index.csv`, `application-steps.json`, `deadline.json`,
  `export.json`, `vocab.json` or `trail-<id>.csv` (the id a capital letter and
  four to six digits). A manifest row cannot make any other name allowed.
- **Regular files.** Each must be a regular file, not a symlink.
- **Anything else** (another file, a subfolder, a symlink, a dotfile, a listed
  name in another letter case) makes all three commands exit 2 before any feed is
  opened. The line gives a count, never a name. `render` writes no page, and a
  page from an earlier run stays in `--out`.
- **One exemption:** a regular file named exactly `.DS_Store`.
- **A folder whose names cannot be listed** is refused too.
- **A missing or unreadable `manifest.json`** is what is reported, and the folder
  is not counted.
- **Paths stay inside.** A manifest path that is absolute, contains `..`, or leads
  out of the folder refuses that feed.

## The manifest

```json
{
  "schema_version": 2,
  "feeds": [
    {"name": "export", "file": "export.json", "schema": "export", "freshness": "2099-03-10T09:00:00Z"},
    {"name": "trail", "file": "trail-A0382.csv", "schema": "trail", "application_id": "A0382", "freshness": "2099-03-10T09:00:00Z"}
  ]
}
```

- **`schema_version`** names the contract version for the whole export: absent or
  `1` is version 1, `2` is version 2, and any other value refuses the manifest.
- **`feeds`** is a list, one row per file. Every row has `name`, `file`, `schema`
  and `freshness`, a UTC time as `YYYY-MM-DDTHH:MM:SSZ`.
- **A trail row** also has `application_id`, or in version 2 `role_id` in its
  place for a role not yet sent, never both. The id must be in the applications
  index, and the file is `trail-<that id>.csv`.

## The feeds

| File | Schema id | Holds | How many |
|---|---|---|---|
| `applications-index.csv` | `applications-index` | The one list the other feeds must match: one row per application (version 2: sent or not) | one |
| `export.json` | `export` | Applications, interviews, funnel, work search. Drawn as the Jobs panels, At a glance and Due | one |
| `vocab.json` | `vocab` | The two word lists the export's stage and state words are checked against | one; the export is refused (rule `vocab feed`) without exactly one that reads |
| `application-steps.json` | `application-steps` | Each application's steps, versions and send state | one |
| `deadline.json` | `deadline` | The deadline and the target offer date | one |
| `trail-<id>.csv` | `trail` | One application's dated steps | one per application |

A JSON file and its schema id must pair as above, else the feed is refused (rule
`intake binding`). Every feed may be left out: the page then says it is missing.
Leaving out `vocab.json` refuses `export.json`, and with no index read every
trail is refused.

### CSV feeds

Every column is required and no other is allowed.

| File | Columns |
|---|---|
| `applications-index.csv`, version 1 | `id`, `company`, `role`, `stage`, `last_change`, `link` |
| `applications-index.csv`, version 2 | `role_id`, `application_id`, `company`, `role`, `stage`, `last_change`, `link` |
| `trail-<id>.csv` | `id`, `when`, `kind`, `evidence`, `sha256`, `corrects` |

**The url rule** (`contract.url_ok`), for `link`: empty, or an `https://` address
of at most 300 characters whose host has two or more labels, the last starting
with a letter. No port, user, query, fragment, backslash or whitespace. A link
that fails refuses the whole index (rule `url`).

### JSON feeds

Every object is closed: a missing key or an added one refuses the feed. The keys
are in the schemas and, for the objects inside them, in `intake.py`. The rules a
sender is likeliest to meet:

- **Names** (`employer_canonical`, `title_canonical`, `company`, `role`): empty,
  or at most 80 characters of letters, digits, spaces and
  ``. _ / - & , ' ( ) + ’ – —``, the first a letter or digit, the last not a
  space.
- **Free text** (`next_action`, the notes, the deadline's texts; rule `phrase`):
  empty, or at most 80 characters, the first a letter or digit, the last not a
  space. No `/`, `\`, `@`, emoji or `…`, and no web address: no `www.`, no
  scheme such as `https:`, no `?query`.
- **A live application** needs `channel_group`, `latest_stage_at` and
  `last_changed`.
- **`funnel.applied.count`** must equal the number of `applications[]` rows, and
  each row's `counts_as_application` must be `true`.
- **At least one record must carry a date**, so that the page can say what day the
  export describes.
- **Hidden characters** refuse the feed; the list is in
  [page.md](page.md#text-the-page-withholds).

A steps feed is checked all the way down. Its step names come from a closed list,
and one bad entry refuses the whole feed. The command-line message names the
rule, the feed and the entry's place, never a value from the file.

In either version, an `export.json` `roles_without_application[]` row may also
hold `company` and `role`, each optional and checked as a name. Any other added
key is refused. The page lists the rows whose `pipeline_state` is
`exception_needed` under "Jobs: currently ineligible".

**What must not cross.** The index and the export are not meant to carry pay, a
contact's name or message text. That is the sender's job: the Desk checks
characters and shape, not meaning.

## Fixed words

In either version, five `export.json` fields take one word from a fixed list, or
empty. No other text passes in them.

| Field | Words | On the page |
|---|---|---|
| `applications[]` `priority` (optional) | `P0`, `P1`, `P2`, `P3` | as written. In Applications, a column when any row names one, closed rows included. In "Jobs: funnel and live applications", live rows only, and no column when no live row has the key |
| `pinned_interviews[]` `kind` | `recruiter_screen`, `hm_screen`, `technical`, `onsite`, `company_call`, `take_home`, `online_assessment` | Recruiter call, Hiring manager call, Technical interview, Final round, Company call, Take-home exercise, Online assessment |
| `pinned_interviews[]` `status` | `scheduled` | Scheduled |
| `pinned_interviews[]` `medium` | `phone`, `video`, `in_person` | Phone, Video, In person |
| `unsent_applications[]` `send_state` | `prepared`, `held` | Ready to send, On hold |

## Version 2

In a version 2 export the applications index, the jobs export and the steps feed
are each checked by their version 2 schema (`fixtures/schemas/*.v2.schema.json`)
and rule row (`intake.py`), and so must be version 2 themselves. The trail, vocab
and deadline files are unchanged. A version 2 field in a version 1 export is
refused, with one exception: version 1 also takes `applications[].next_actor`, as
one of the version 2 words or empty.

A row that refers to an application names it by `application_id` once sent, else
by `role_id`.

Every field that version 2 adds or changes, in full. "Id" is a capital letter and
four to six digits. "Count" is a whole number from 0 to 99999. "Date" is a real
`YYYY-MM-DD` day. `next_action` and the note phrases are version 1 free text.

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

## Faults

A version 2 export can have two kinds of fault. A fault is stated, not refused:
nothing is dropped, no figure is changed, and the exit code is the one a stale
feed gives (0, unless something is also refused). The plain read and `dump` print
it; `render` says it on the page.

**A row that matches no index row** is counted by feed and number, never id, and
the page puts the count in the Sources line. A trail whose id the index does not
have counts by its rows (one with no row is counted as an empty file). None of its
rows is drawn, and neither its id nor its file name is shown. With no index read
nothing can be matched, and the trail is refused as in version 1.

**A counts block that does not add up** is named by the sums that fail, at the top
of the page and by the two commands. The Desk checks that:

- `direct + via_recruiter + other` is `applied.total`
- `reached.applied` is `applied.total`, and no other `reached` figure, `offered`
  or `live` is above it
- `accepted` is not above `offered`
- the block agrees with the export's other figures of the same name:
  `funnel.applied` (count, direct, via recruiter), `funnel.interviews`,
  `funnel.offered`, `funnel.accepted`, `offer_target.offered` and `accepted`,
  `summary.live_applications`, and the number of `unsent_applications` rows
  (`not_sent`)

**An unmatched id is in no output.** The page and `dump` print "not in the index"
in its place. When the index is missing or refused, no id from a feed or the
manifest can be checked, so the page shows none ("not checked" or "not shown").
`dump` exits 2 when the manifest lists that index, and prints "not checked" when it
does not. Free text is not searched: an id a sender writes into a note or a next
action is printed as written.

## Refusals and exit codes

A refused feed prints one line, `refused: <feed>: <rule>`, sometimes with the
entry and the key. The feed is named by its manifest name only when that is
exactly one of `applications-index`, `trail`, `export`, `vocab`, `deadline` or
`application-steps`, and otherwise by its place in the manifest (`feed 3`). The
line quotes no cell and no header name.

| What is wrong | Plain read | `render` | `dump` |
|---|---|---|---|
| Nothing, a stale feed, or a [fault](#faults) | 0 | 0 | 0 |
| `DESK_EXPORT_DIR` unset or not a folder | 2 | 2, no page | 2 |
| An item in the folder that the manifest may not name | 2 | 2, no page | 2 |
| Manifest missing or refused | 2 | 2, the empty page | 2 |
| Export feed lacks a required key, at any depth | 2 | 2, page with its Refused panel | 2 |
| Two export, deadline or applications-index feeds | 2 | 2, page with its Refused panel | 2 |
| Export, index, steps or deadline feed refused, or listed with its file missing | 2 | 0 | 2 |
| Vocab feed missing, refused or doubled (the export is refused with it) | 2 | 0 | 2 |
| Trail feed refused for its freshness stamp | 2 | 0 | 2 |
| Trail feed refused for anything else, or its file missing | 2 | 0 | 0 |
| Export feed not listed | 0 | 0 | 2 |
| No feed listed at all (`"feeds": []`) | 0 | 0, the empty page | 2 |
| Two steps feeds, or a steps feed with no application | 0 | 0 | 2 |
| `--select` names an id the index lacks, or `--out` is refused | | 2, no page | |

When a refusal makes `render` exit 2, it still prints the refusal line. When two
things are wrong, the plain read names the first bad feed in manifest order. The
exceptions:

- **A missing key.** `render` and `dump` name the key and end the line
  ` in export.json`, whatever else is wrong with the export feed.
- **Two export or two deadline feeds.** The line is `the manifest names more than
  one export feed` (or `deadline feed`), and the plain read names any refused feed
  first. `dump` words the export one its own way.
- **Two applications-index feeds.** Neither is read: each one that would have
  passed is refused with `the manifest names more than one applications-index
  feed`, and the page's Applications table says Refused.

**A trail the index does not have.** Version 1 refuses it (rule
`unknown application_id`). Version 2 counts it as a fault when the file is named
for that same id, and refuses it for its file name when not.
