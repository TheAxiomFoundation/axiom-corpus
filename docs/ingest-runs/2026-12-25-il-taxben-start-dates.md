# Israeli tax and insurance law: start dates and flagged lines

Date: 2026-12-25. Branch `claude/il-start-dates`. Manifest:
`manifests/il-taxben-start-dates-openlaw.yaml`. Scope:
`il/statute/2026-12-25-il-taxben-start-dates`.

The scope holds the same four laws as `il/statute/2026-09-29-il-taxben-contributions`, from
the same captured files. No word of the law changes. Twenty-nine rows get a start date, and
five rows get flags on lines that the page prints wrongly.

## Why

The consolidations on he.wikisource.org print the date of the consolidation. A few sections
name a day in their own words, but no field on a row gave the day from which its whole wording
applies. axiom-encode refuses a start date that the row does not support. Its
date check was run on 15 of these rows on 24 December 2026. Each supported only the date of
the consolidation, 24 May, 8 June or 15 June 2026, so none could be encoded for 2025 or early
2026.

## What a start date means here

`effective_date` is the first day from which the **whole** wording of the row applies: the
latest start among the amendments that made it. A part of the row can be older. For example,
the 3% rate in section 121ב of the Ordinance dates from 2017, but the row starts on 1 January
2025, when subsection (א1) was added. `effective_basis` names the act, the page and the parts
that matter, and says whether the day is printed or inferred.

Where more than one day can be defended, the manifest uses the later one, so that no rule
answers for a day on which part of the wording did not apply:

| Row | Day used | Other day | Why |
|---|---|---|---|
| Ordinance, 33א | 2009-01-01 | 2008-01-01 | A temporary rule for 2005 to 2008 could end early. When it did rests on reports, not on the act |
| Ordinance, 36 | 1978-04-01 | 1977-10-01 | Only half of the credit counted for tax year 1977 |
| National Insurance, 2 | 2000-01-01 | 1995-10-01 | A paragraph for 1999, which the page shows as expired |
| National Insurance, 348 | 2018-09-01 | 2018-04-01 | The act applies to volunteers serving from the later day |

Sections 1 and 348 of the National Insurance Law go the other way on one point. The page adds
the last day of the temporary words on national-civic service, 31 August 2026, and an act of
31 March 2026 set that day. The start used is that of the law's own words. No amount depends
on it.

Some rows print permanent words beside temporary ones that stand in their place: section 39ב
of the Ordinance (temporary to 31 December 2027), and sections 340 and 340א and schedule J of
the National Insurance Law (temporary to 31 December 2026). There the start is that of the
temporary words. The permanent words do not apply until the temporary ones end, and a rule
must not use them before then.

## How the dates were made

1. Four AI agents read the acts in Sefer HaChukim, the gazette of laws, working back from the
   newest amendment that the page lists.
2. Four other AI agents each took another agent's dates, opened the pages again and looked for
   a later start. They found one date wrong, section 33א, and it was changed. For section 36 of
   the Ordinance and section 348 of the National Insurance Law they confirmed the acts and the
   pages with another day (1 October 1977 and 31 March 2026). The days used here were chosen
   afterwards, for the reasons above.
3. Two more agents checked every date, page, amount and flag in the finished manifest against
   the page images. They found four more misprints on the page, which are flagged now.
4. The text layer of the gazette's PDFs drops digits and swaps characters, so quotes, dates
   and numbers were taken from the page images. Some older acts were read in the text layer
   only.

No person has reviewed the dates.

**Not checked.** Not every older amendment of sections 40, 66, 120א and 120ב of the Ordinance,
sections 1 and 68 of the National Insurance Law and section 14 of the Health Insurance Law was
opened. Acts published after the page's own date were looked for by title, and some of them by
a text search. For schedule J, orders in Kovetz HaTakanot were not searched. No act was found
that removes two amounts from section 120א, which the page does not have.

## Lines the page prints wrongly

The rows keep the page's lines, and `source_defects` flags them.

**Schedule J (לוח י׳) of the National Insurance Law.** Three columns of rates by branch do not
add up to their printed totals. With the gazette's rates they do. The totals on the page are
right.

| Column, for an employee | Branch | Page | Gazette | Source |
|---|---|---|---|---|
| Rate above the bracket, both tables | Unemployment | 0.33 | 0.37 | SH 2382, p. 756 |
| The same | Insolvency | 0.04 | 0.06 | The same |
| The same | Long-term care | 0.28 | 0.33 | The same |
| Deduction from the wage above the bracket, both tables | Old age and survivors | 1.52 | 3.85 | SH 2023, p. 813 |
| Rate up to the bracket, permanent table | Maternity | 0.16 | 0.15 | SH 2023, p. 813 |
| The same | Children | 1.47 | 1.32 | The same |
| The same | Old age and survivors | 1.67 | 1.52 | The same |

The page's 0.33, 0.04 and 0.28 are the rates for 2014 (SH 2429, p. 266). Its 0.16, 1.47 and
1.67 are the rates from August 2009 to March 2011 (SH 2203, p. 259).

| Column, for an employee | Sum of the page's rates | Printed total |
|---|---|---|
| Rate above the bracket, both tables | 14.39 | 14.50 |
| The same, with the work-injury rate for 2024 to 2027 | 14.49 | 14.60 |
| Deduction from the wage above the bracket, both tables | 4.67 | 7.00 |
| Rate up to the bracket, permanent table | 4.16 | 3.85 |
| The same, with the work-injury rate for 2024 to 2027 | 4.26 | 3.95 |

`test_the_flagged_rates_are_what_keeps_schedule_j_from_adding_up` does the sums. With the
gazette's rates, every column of both tables gives its printed total.

An agent compared every other rate in the two tables with the acts and found no other
difference. In the table for 2025 and 2026, the heading of the deduction column for pay above
the bracket still says 60% of the average wage. SH 3384, section 19(6), p. 396, changed those
words "everywhere" in the schedule from 1 January 2026. Section 20 of that act amends the
temporary table itself and does not repeat the change, so that it reaches this table is a
reading.

**Section 342(ה)(3) and (4) of the National Insurance Law.** The page says column ה׳ of
schedule J. SH 2023, section 66(3), p. 809, changed it to column ד׳.

**Smaller ones, in the words.** None changes a figure.

- Section 1 of the National Insurance Law, rule (4) for updating the basic amount: the page
  leaves out the word for "previous" (SH 2691, p. 164, and SH 2932, section 18(1), p. 69).
- Section 340א(א)(1) of the same law: a letter is missing (SH 3347, section 5, p. 176).
- Section 121ב(ה) of the Ordinance: three words are printed twice (SH 3342, section 1(2),
  p. 150).

axiom-encode does not read `source_defects`, so whoever encodes these rows must be told.

## Extraction

```
uv run --extra dev axiom-corpus-ingest extract-il-openlaw --base data/corpus --version 2026-12-25-il-taxben-start-dates --manifest manifests/il-taxben-start-dates-openlaw.yaml --source-dir data/corpus/sources/il/statute/2026-12-25-il-taxben-start-dates/openlaw
```

1,633 rows, and coverage is complete. A test compares them with the released scope: apart from
the version, the ids and the snapshot paths, only the 29 dates and the flags on five rows
differ.

### Check against the encoder

axiom-encode's `start_basis` function, at main `f51a148c8`, was run on each of the 29 rows and
on the 2025 text of section 121. It was given the row's start date, the days before and after
it, 1 January of 2024 to 2027 and the row's other dates. It accepts all 30 start dates, with
the basis `metadata`, and it still accepts the consolidation's date. It refuses every other
day tried. This ran the date function alone. No encoder run was made.

## Section 121 for 2025

This change also signs `il/statute/2026-12-24-il-ito-section-121-2025`, prepared in
[pull request 1184](https://github.com/TheAxiomFoundation/axiom-corpus/pull/1184). Its run note
listed a source for the 35% band as still missing. **It is still missing, for the top of the
band.** The 2025 text prints the rate, 35%, and the end of the band below it, 269,280. Its own
line for the band is a misprint: from 560,280 to 542,160.

The 2026 text of section 121(א)(2), in the other scope, prints 560,280 as the top. That does not
prove the top for 2025. The 2026 act (SH 3511, section 5, p. 416) replaced the whole line, and
its words do not say which of the two amounts was new. Section 120ב(ה)(1) stops the yearly
adjustment for 2025 to 2027, and the act changed other amounts all the same. A Knesset
committee record says that the top stayed as it was. The run note
`docs/ingest-runs/2026-12-24-il-ito-section-121-2025.md` cites it, and it is not in the corpus.

So a rule cannot take the top of the 35% band for 2025 from this release alone. A source for it
has to be added first.

## Release

`manifests/releases/il-rulespec-2026-12-25.json` selects the two scopes and succeeds
`il-rulespec-2026-09-29`. Nothing is activated.
