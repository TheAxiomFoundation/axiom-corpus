# Start days on nine sections of 7 CFR parts 271 and 275 and on a USDA page

Built 2026-12-31 with `python -m scripts.repro.us_snap_federal_start_days`.

## Why

These rows had only the day of our copy as `expression_date`, and that day says nothing about when the text applies. The nine
sections hold the definitions of SNAP and rules that a State's SNAP program rests on. The USDA page explains the program's
special rules for elderly or disabled members. All of them are rows that our rule encoding wants to read and holds back for want of
a start day (the list of December 30, 2026 isn't in this repository). The other rows of the three scopes keep what they have.

## Result

| Row | Start day | What states it |
| --- | --- | --- |
| 7 CFR 271.1 | 2025-01-16 | 89 FR 102342: "This final rule is effective January 16, 2025." |
| 7 CFR 271.2 | 2026-07-07 | 91 FR 25082: "This rule is effective July 7, 2026." |
| 7 CFR 271.5 | 2021-01-01 | annual editions, at least since |
| 7 CFR 271.7 | 2016-01-01 | annual editions, at least since; the oldest edition read |
| 7 CFR 271.9 | 2017-01-19 | 81 FR 92550: "This final rule is effective January 19, 2017." |
| 7 CFR 275.1 | 2018-01-01 | annual editions, at least since |
| 7 CFR 275.10 | 2018-01-01 | annual editions, at least since |
| 7 CFR 275.12 | 2022-01-01 | annual editions, at least since |
| 7 CFR 275.17 | 2016-01-01 | annual editions, at least since; the oldest edition read |
| USDA, special rules for the elderly or disabled, blocks 2, 3 and 5 | 2026-10-01 | block 1: "The information presented here is for Oct. 1, 2026 through Sept. 30, 2027." |

Three successor scopes hold them, with 10, 32 and 43 rows. Only `effective_date` and `effective_basis` of the twelve rows are
new. A start day says since when all words of the row apply as they stand; most of them are older. A release takes each successor in
place of its predecessor, never both. The third one also holds the day of the memo page of `2026-12-30-snap-letter-start-days.md`.

## How the days were found

- **Annual editions:** `sources/cfr-annual-editions/title-7-part-271.json` and `title-7-part-275.json`, written with
  `python -m scripts.read_cfr_annual_editions PROVISIONS --title 7 --volume 4 --part 271 --sections 1 2 5 7 9 --out FILE` and with
  `--part 275 --sections 1 10 12 17`.
- **Rules:** where the newest words came from a rule after an edition, the rule's effective day is nearer than the next January 1.
  271.2 isn't in any edition yet: the edition of 2026 prints every paragraph but the four definitions that the rule of May 8, 2026
  added or revised, and the rule prints those.

## The reader of the annual editions

Three things on govinfo's pages stopped the reader or misled it, and it now handles them:

- A note on a later change can hold a second `SECTION` element with the words to come (271.1 in 2025, 271.2 in 2017 and 2025). Only the section
  itself counts.
- govinfo answers with its error page where an edition lacks the section (271.9 in 2016). That year prints nothing.
- An edition prints a new section in full before its first day, and only the note says so (271.9 in 2017: "was added, effective
  Jan. 19, 2017"). Such an edition doesn't count.

The days of part 273 (`2026-12-30-us-7-cfr-273-edition-days.md`) stay as they are: none of its 220 pages has such a note, and every
edition has its sections. The reader knows only the usual words of a note that a section was added later, so it now prints every note on
a later effective day for a person to read.

## Rows that get no day

- **Block 4** of the USDA page names two periods for its table of income limits: October 1, 2025 to September 30, 2026 in the text,
  and October 1, 2026 to September 30, 2027 in the title.
- **Block 6** speaks of work requirements and of non-citizens. The page says that it isn't updated yet for the changes that the One
  Big Beautiful Bill Act of 2025 made there.
- The document row has no text, and block 1 is the head of the page.

## Checks

- A second reader read all nine sections in the annual editions and the rules without the days of the first, and found the same days
  or, for 271.1 and 271.9, the January 1 that follows the rule's day.
- Two readers judged the six blocks of the USDA page apart from each other, and both give a day to blocks 2, 3 and 5 and none to
  blocks 4 and 6.
- No landed rule cites one of the twelve rows or a row below one.

## Limits

- An annual edition shows the text of January 1. A change that was made and taken back between two editions doesn't show.
- The USDA day rests on one sentence for the whole page. The rules in the three blocks are older, and the period ends on September
  30, 2027.
- 271.2: retailers had to apply the rule of 2026 no later than November 4, 2026.
- The reader still doesn't see a struck last item or a struck paragraph without a label. For these sections that was checked apart:
  in the run of each, all editions print the same letters, and nothing follows the row's words.
