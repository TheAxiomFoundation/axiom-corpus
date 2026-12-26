# 2026-12-26: Colorado Amendment 87 of 2026, graduated income tax

Scope: `us-co/statute/2026-12-26-co-amendment-87`, 16 rows, 13 of them with text. Manifest:
`manifests/us-co-initiated-measure-amendment-87-2026.yaml`.

Source: final text of Initiative 2025-2026 #195, Colorado Secretary of State,
`https://www.sos.state.co.us/pubs/elections/Initiatives/titleBoard/filings/2025-2026/195Final.pdf` (246,911
bytes, 7 pages, sha256 `d08086dae40c7ba3ba70ae265a097976d42e7c0ab1235f0bf2940d10cdb36802`).

## It is law, not a ballot text

- **Number.** The Secretary of State's page of the 2026 ballot lists "Amendment 87" as "Initiative #195 -
  Graduated Income Tax" and links this file.
- **Vote.** The statewide abstract of votes, certified by the Secretary of State on November 27, 2026, says
  "Amendment 87 (PASSED)", Yes 1,372,882 (51.72 %), No 1,281,592 (48.28 %), on file page 47:
  `https://www.coloradosos.gov/pubs/elections/Results/2026/2026GeneralStateAbstractofResultsCast.pdf` (sha256
  `c06d706ca799776278401abaefd15d20512bd8fa2f869ed5c005538801bc4549`).
- **Majority.** The state's ballot information booklet, page 10, says "Passes with a majority vote". The 55
  percent rule for constitutional amendments does not count for a measure that only repeals constitutional text.
- **Current law.** The Legislative Council Staff's forecast of December 2026, page 9, is "based on current law"
  and counts the amendment from tax year 2027.

## Commencement

The new rates count "with respect to taxable years commencing on or after January 1, 2027". That day stands in
the text and is the `commencement_date` of the rows of sections 3 and 4. The measure has no effective date of its
own. Under article V, section 1(4)(a) of the constitution an approved measure takes effect from the Governor's
declaration of the vote, not later than thirty days after the vote has been canvassed. The declaration was not
found on a site that could be read, so no row names its day.

## The rows

| Document of the scope | Rows | Changes |
| --- | --- | --- |
| `us-co/statute/initiated-measures/2026/amendment-87` | `page-1` to `page-7` | the whole measure, also article X, section 20(8)(a), and C.R.S. 24-77-103.3 |
| `us-co/statute/initiated-measures/2026/amendment-87-section-3` | `1.7-c`, `1.8-a`, `1.8-b`, `2` | C.R.S. 39-22-104: (1.7)(c), (1.8), (2) |
| `us-co/statute/initiated-measures/2026/amendment-87-section-4` | `1-d-i-k`, `1-d-i-l` | C.R.S. 39-22-301: (1)(d)(I)(K), (1)(d)(I)(L) |

- **Struck words.** The rows of the pages mark the three deletions with `[-` and `-]`: "at one rate, excluding
  refund tax credits or voter-approved tax credits," and "tax or" in the constitution, and "or" in 39-22-104(2).
  The rows of section 3 leave the struck "or" out, so they read as the law does after the change.
- **New words** are in capitals, as printed.
- `amendment_targets` names the changed parts and not the whole section, because the measure says nothing about
  the other parts.
- The rows stand under `initiated-measures` because the measure is not in a volume of the session laws yet.

## Comparison

All words of the measure agree with the text in the ballot information booklet, pages 80 to 85, which writes its
deletions out in words. They are the same three.

Rebuild: `extract-official-documents` with the manifest above.
