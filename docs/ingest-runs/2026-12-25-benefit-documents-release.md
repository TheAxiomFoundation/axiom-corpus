# 2026-12-25: the benefit documents release

`us-rulespec-2026-12-25-benefit-documents` is a pin release for rulespec-us. Of the 912 scopes of
`us-rulespec-2026-12-25-student-loans`, which rulespec-us pins today, it carries 910. It takes two out and
adds the 46 below.

**One scope goes: `us/statute/2026-07-15-hr6644-current-law-r2026-07-19-expression-date`.** Its 39 rows of
titles 12 and 42 of the U.S. Code come from a bill comparison, and a new release may not select such text.
They hold the law before Public Law 119-101 of July 11, 2026, which changed 37 of the 39 texts.

**Two scopes with the House's text come in its place**, through Public Law 119-162, for 38 of the 39
sections:

- `us/statute/2026-12-25-usc-119-162-title-12-housing-act-sections`
- `us/statute/2026-12-25-usc-119-162-title-42-housing-act-sections`

[Their run note](2026-12-25-usc-119-162-housing-act-sections.md) lists the sections. The 39th is 42 U.S.C.
1437a. The release keeps it as it was, in `us/statute/2026-07-19-rulespec-title-42-consolidated`: the
House's text, but from before Public Law 119-101.

**So this release changes text that rule files cite.** 39 rule files of rulespec-us cite the 39 rows. When
the pin moves here, some of them no longer agree with the text. They have to follow later, encoded again
from the current law. The act became law on July 11, 2026, and its new 42 U.S.C. 5304(b)(7) took effect only
on October 1, 2026. rulespec-us issue 4032 lists the rules that are wrong because of the act.

**Before the pin moves here,** rulespec-us needs 17 pending waiver records on its main branch: for 12 files
that pass today and for 5 whose present waiver no longer fits. A waiver can only become active if it was
pending there before.

**The IRS amounts for 2027 change their cut.** `us/guidance/2026-12-19-irs-rev-proc-2026-35` holds Revenue Procedure 2026-35 by
the pages of the PDF, and some sentences and tables run over a page end. It goes.
`us/guidance/2026-12-25-irs-rev-proc-2026-35-sections` holds the same PDF by the sections that the
document itself numbers, so each section is whole. No rule file of rulespec-us cites the pages.
[Its run note](2026-12-25-irs-rev-proc-2026-35-sections.md) says more.

**One scope says when two student loan provisions began:**
`us/statute/2026-12-25-pl-119-21-section-82001-student-loans`. It holds section 82001(d) and (f) of Public
Law 119-21, which add 20 U.S.C. 1087e(q) and change 20 U.S.C. 1098e. No rule file of rulespec-us cites its
paths. With it, a rule made from 1087e(q) can start on July 1, 2026, and one made from a part of 1098e that
the act changed can start on July 4, 2025.
[Its run note](2026-12-25-pl-119-21-section-82001-student-loans.md)
says where the days are printed.

**One scope says since when 26 U.S.C. 643(a) has its current words:**
`us/statute/2026-12-25-pl-104-188-section-1906-trust-definitions`. It holds section 1906(b) and (d)(2)
of Public Law 104-188. No rule file of rulespec-us cites its paths. With it, a rule made from subsection (a) as
one unit can start on August 20, 1996. A rule for the whole of section 643 mustn't take that day, because (i)
changed in 2010. [Its run note](2026-12-25-pl-104-188-section-1906-trust-definitions.md) says more.

`us-rulespec-2026-12-25-table-numbers` has the same base and swaps three regulation scopes. Those swaps
aren't here. A later release can take both. `manifests/selector-lineage-baseline.yaml` records that the line
goes on through this release.

Pull requests 1213, 1214 and 1215 stored 39 of the other 41 scopes, and their run notes describe them. Two
were stored before:

- `us-in/manual/2026-10-06-w6-tanf-ccdf-manual-in` holds chapters 3000 and 3400 of Indiana's manual with the
  SNAP amounts of October 2026.
- `us-tx/manual/2026-07-13-tx-twh-c120` holds section C-120 of the Texas Works Handbook with the amounts of
  October 2025 to September 2026. The new edition stands beside it.

| Scope |
| --- |
| `us/guidance/2026-12-25-hud-rents` |
| `us/guidance/2026-12-25-irs-rev-proc-2026-35-sections` |
| `us/regulation/2026-12-25-ecfr-title-24-part-960` |
| `us/regulation/2026-12-25-ed-student-aid-title-34-part-668` |
| `us/regulation/2026-12-25-usda-school-meals-title-7-part-210` |
| `us/regulation/2026-12-25-usda-school-meals-title-7-part-220` |
| `us/rulemaking/2026-12-25-ed-need-analysis` |
| `us/rulemaking/2026-12-25-hud-fair-market-rents-fy2027` |
| `us/statute/2026-12-25-olrc-usc-7-612c` |
| `us/statute/2026-12-25-pl-104-188-section-1906-trust-definitions` |
| `us/statute/2026-12-25-pl-119-21-section-82001-student-loans` |
| `us/statute/2026-12-25-usc-119-162-title-12-housing-act-sections` |
| `us/statute/2026-12-25-usc-119-162-title-42-housing-act-sections` |
| `us-ak/manual/2026-12-25-dpa-snap-manual-issue-2026-04` |
| `us-ak/manual/2026-12-25-snap-fy2027-state-documents` |
| `us-ar/guidance/2026-12-25-ar-ade-school-breakfast` |
| `us-ar/statute/2026-12-25-ar-general-assembly-school-breakfast` |
| `us-ca/guidance/2026-12-25-cpuc-california-lifeline` |
| `us-ca/policy/2026-12-25-cdss-acl-25-36` |
| `us-ca/regulation/2026-12-25-cpuc-california-lifeline` |
| `us-co/statute/2026-12-25-co-general-assembly-school-meals` |
| `us-co/statute/2026-12-25-co-olls-crs-title-22` |
| `us-co/statute/2026-12-25-olls-crs-title-26` |
| `us-dc/guidance/2026-12-25-dhs-snap-monthly-benefit` |
| `us-dc/guidance/2026-12-25-snap-fy2027-state-documents` |
| `us-de/guidance/2026-12-25-snap-fy2027-state-documents` |
| `us-il/manual/2026-12-25-snap-fy2027-state-documents` |
| `us-in/manual/2026-10-06-w6-tanf-ccdf-manual-in` |
| `us-ks/guidance/2026-12-25-curb-lifeline` |
| `us-ks/manual/2026-12-25-snap-fy2027-state-documents` |
| `us-ks/policy/2026-12-25-dcf-csfp-state-plan` |
| `us-ks/statute/2026-12-25-ksrevisor-telecommunications-us-ks-chapter-66-article-20` |
| `us-ma/statute/2026-12-25-malegislature-mgl-chapter-117a` |
| `us-md/manual/2026-12-25-snap-fy2027-state-documents` |
| `us-mi/manual/2026-12-25-mdhhs-snap-income-limits-and-issuance` |
| `us-mi/manual/2026-12-25-snap-fy2027-state-documents` |
| `us-mt/manual/2026-12-25-snap-fy2027-state-documents` |
| `us-nc/manual/2026-12-25-snap-fy2027-state-documents` |
| `us-nv/guidance/2026-12-25-snap-fy2027-state-documents` |
| `us-ok/policy/2026-12-25-okdhs-snap-disaster-limits` |
| `us-or/guidance/2026-12-25-puc-oregon-lifeline` |
| `us-tx/manual/2026-07-13-tx-twh-c120` |
| `us-tx/manual/2026-12-25-hhs-snap-allotment-charts` |
| `us-tx/manual/2026-12-25-snap-fy2027-state-documents` |
| `us-tx/regulation/2026-12-25-puct-lifeline-service-program` |
| `us-wa/statute/2026-12-25-wa-legislature-rcw-28a-235` |

`scripts/repro/us_rulespec_2026_12_25_benefit_documents.py` prints the selector again.
