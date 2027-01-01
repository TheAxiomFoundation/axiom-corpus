# Basis of the start days of Nebraska's SNAP rules

Built 2027-01-01 with `python -m scripts.repro.us_ne_snap_rule_start_days`.

The 694 rows of 475 NAC chapters 1 to 5 have a start day, but they don't say where it comes from. The chapters don't print it.
The State's register of rules gives one effective day for each chapter as it stands. So the words of a chapter apply at least
since that day; they can be older. Each row now says so. The days don't change. Apart from
the name of the set in `version` and `source_path`, nothing else changes in the rows.

| Rows of | Day | Rows | How | Link | Basis on each row | Doubt |
| --- | --- | --- | --- | --- | --- | --- |
| `us-ne/regulation/title-475/chapter-1` | 2025-12-24 | 182 | at least since | [register](https://rules.nebraska.gov/rules?agencyId=37&titleId=230) | At least since December 24, 2025: Nebraska's register of rules (rules.nebraska.gov) gives that day as the effective date of 475 NAC 1 as it stands. | 1-002.22.b: a later day for three items, see below |
| `us-ne/regulation/title-475/chapter-2` | 2026-07-28 | 141 | at least since | [register](https://rules.nebraska.gov/rules?agencyId=37&titleId=230) | At least since July 28, 2026: Nebraska's register of rules (rules.nebraska.gov) gives that day as the effective date of 475 NAC 2 as it stands. | none |
| `us-ne/regulation/title-475/chapter-3` | 2026-07-28 | 230 | at least since | [register](https://rules.nebraska.gov/rules?agencyId=37&titleId=230) | At least since July 28, 2026: Nebraska's register of rules (rules.nebraska.gov) gives that day as the effective date of 475 NAC 3 as it stands. | none |
| `us-ne/regulation/title-475/chapter-4` | 2024-09-17 | 120 | at least since | [register](https://rules.nebraska.gov/rules?agencyId=37&titleId=230) | At least since September 17, 2024: Nebraska's register of rules (rules.nebraska.gov) gives that day as the effective date of 475 NAC 4 as it stands. | none |
| `us-ne/regulation/title-475/chapter-5` | 2020-07-04 | 21 | at least since | [register](https://rules.nebraska.gov/rules?agencyId=37&titleId=230) | At least since July 4, 2020: Nebraska's register of rules (rules.nebraska.gov) gives that day as the effective date of 475 NAC 5 as it stands. | The register names no day of filing |

## Points to judge

- **A later day inside a row.** `us-ne/regulation/title-475/chapter-1/002.22.b` lists three items that begin with "Beginning
  January 1, 2026". The row keeps the day of its chapter. A rule file made from it starts these three items on the later day.
- **Day of filing.** For chapters 2 and 3 the register still gives a day of filing in 2024, which is older than the version in
  force. The basis leaves it out.
- **Changes between versions.** The register gives the day of the whole chapter and doesn't say which words are new. A
  paragraph can be older than the day on its row.

## Checks

- On January 1, 2027 the register's list of chapters gave the five days of the table. Its robots.txt allows the read.
- On the same day the files of the five chapters on the State's site had the same bytes as the stored files.
- The script stops when a row has another day, is from another file, has a basis already, or when a row is missing.

## Limits

- Known gaps in the text of single rows stay as they are. A start day doesn't say that the text of a row is complete.
- The scope is a successor of `2026-09-11-ne-snap-manual-supersede`. A release that takes it takes none of its predecessors.
