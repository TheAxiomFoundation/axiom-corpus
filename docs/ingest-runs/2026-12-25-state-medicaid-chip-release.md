# 2026-12-25: State texts on Medicaid and CHIP eligibility

`us-rulespec-2026-12-25-state-medicaid-chip` is a pin release for rulespec-us. It carries the 961 scopes of
`us-rulespec-2026-12-25-state-snap-amounts` and adds the 59 at the end of this note. It swaps and removes nothing,
so a rule file that is signed against the base finds every text that it quotes unchanged.

All 59 were stored, signed and locked before this release. Nothing was fetched for it.

## What comes in

**55 scopes hold State manuals, rules and income tables** on who can get Medicaid or CHIP, for 35 States and the
District of Columbia. All come from the States' own sites. `us-rulespec-2026-10-13-w7-bundle-gaps-union` selects
all 55 too.

**Four scopes hold State plans** with the federal approvals of their amendments, from medicaid.gov. Rule files
need them to say when an old income limit ended:

| Document | What it prints |
| --- | --- |
| DC-25-0013, District of Columbia | parents and caretakers from 216 to 133 percent, and the adult group above 133 percent ends, from January 1, 2026 |
| ND-24-0101, North Dakota | children in the Medicaid expansion that CHIP pays for, from 170 to 200 percent, from January 1, 2024 |
| RI-26-0001, Rhode Island | parents and caretakers at 133 percent, from January 1, 2026 |
| CT-24-0025, Connecticut | parents and caretakers from 155 to 133 percent, from October 1, 2024 |

The first doesn't print the adults' old limit, and the third doesn't print the parents' old limit.

For each of the four plans two scopes are stored. This release takes the later one, `-r2026-10-13-hollow-roots`,
which repairs the index pages of the first ([its run note](2026-10-13-hollow-root-successors.md)).

Two more pages of that kind are in the State manuals:

- Arizona's MA0615 prints 225 percent for KidsCare, the State's CHIP, with amounts from March 1, 2024.
- Tennessee's 015.035 prints 250 percent for pregnant women from January 1, 2024.

Alaska's AK-24-0001, Iowa's IA-25-0019 and Connecticut's notice on HUSKY A were in the base already.

For North Dakota the release adds the Medicaid manual and the CHIP plan, and no SNAP text.

## What stays out

`us-md/regulation/2026-09-10-chip-state-eligibility-manual` and
`us-or/regulation/2026-09-10-chip-state-eligibility-manual` stay out. The base holds a row for the whole
collection of each State's rules, `us-md/regulation` and `us-or/regulation`, and every row of these two scopes
stands below it. No row of theirs is in the base.

The three swaps of `us-rulespec-2026-12-25-table-numbers` wait too, because they change text that rule files
quote.

## Before you use the texts

- **Dates.** Most manuals print no date for the whole, so their rows carry the day on which they were stored. That
  isn't the day on which a rule began. A State may have changed its text since September 2026.
- **Page navigation.** 81 rows in seven scopes have known content findings, 68 of them in Washington's manual. They
  hold menus or links in place of rules, or no text. `manifests/release-content-baseline.json` lists them.
- **The same text twice.** At least 47 blocks of 400 characters or more also stand in the base under another path:
  16 of South Carolina, 13 of Connecticut, 13 of Mississippi, four of Minnesota and one of North Dakota. South
  Carolina's scope is wholly a repeat. All 72 rows have the text that
  `us-sc/guidance/2026-09-14-msp-income-standards` holds, dated March 1, 2026 there and September 15, 2026 here.
- **The same file twice.** The base also holds 24 of the source files, byte for byte, in other scopes: 13 of
  Connecticut, three of Mississippi, two each of Massachusetts and Minnesota, and one each of Indiana, Nevada,
  New Jersey and South Carolina.

## What I compared

No added row has the path of a row in the base, and none stands above or below one. The base has 116 scopes of
the same States and classes. I read the rows of 76. For the other 40 I took the paths from their source
manifests, or from the scope that they were made from.

| Scope |
| --- |
| `us-ak/manual/2026-09-10-chip-state-eligibility-manual` |
| `us-ak/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-az/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-co/regulation/2026-09-10-chip-state-eligibility-manual` |
| `us-ct/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-ct/policy/2026-09-13-medicaid-state-plan-r2026-10-13-hollow-roots` |
| `us-dc/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-dc/policy/2026-09-13-medicaid-state-plan-r2026-10-13-hollow-roots` |
| `us-de/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-de/regulation/2026-09-10-chip-state-eligibility-manual` |
| `us-hi/regulation/2026-09-10-chip-state-eligibility-manual` |
| `us-ia/manual/2026-09-10-chip-state-eligibility-manual` |
| `us-ia/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-id/policy/2026-09-15-medicaid-income-table-2026` |
| `us-in/manual/2026-09-10-chip-state-eligibility-manual` |
| `us-in/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-ky/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-ky/regulation/2026-09-10-chip-state-eligibility-manual` |
| `us-la/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-ma/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-md/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-me/policy/2026-09-15-chip-income-premium-table-2026` |
| `us-me/regulation/2026-09-10-chip-state-eligibility-manual` |
| `us-me/regulation/2026-09-10-medicaid-state-eligibility-manual` |
| `us-mn/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-ms/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-nc/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-nd/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-nd/policy/2026-09-13-chip-state-plan-r2026-10-13-hollow-roots` |
| `us-ne/regulation/2026-09-10-chip-state-eligibility-manual` |
| `us-ne/regulation/2026-09-13-medicaid-state-eligibility-manual` |
| `us-nh/regulation/2026-09-10-chip-state-eligibility-manual` |
| `us-nj/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-nm/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-nm/regulation/2026-09-10-chip-state-eligibility-manual` |
| `us-nv/manual/2026-09-10-chip-state-eligibility-manual` |
| `us-nv/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-ny/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-ok/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-ok/regulation/2026-09-10-chip-state-eligibility-manual` |
| `us-pa/manual/2026-09-10-chip-state-eligibility-manual` |
| `us-pa/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-ri/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-ri/policy/2026-09-13-medicaid-state-plan-r2026-10-13-hollow-roots` |
| `us-ri/regulation/2026-09-10-chip-state-eligibility-manual` |
| `us-sc/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-sc/policy/2026-09-15-chip-income-premium-table-2026` |
| `us-sd/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-sd/regulation/2026-09-10-chip-state-eligibility-manual` |
| `us-tn/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-tn/regulation/2026-09-10-chip-state-eligibility-manual` |
| `us-tx/manual/2026-09-10-chip-state-eligibility-manual` |
| `us-ut/manual/2026-09-10-chip-state-eligibility-manual` |
| `us-ut/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-vt/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-vt/regulation/2026-09-10-chip-state-eligibility-manual` |
| `us-wa/manual/2026-09-10-chip-state-eligibility-manual` |
| `us-wa/manual/2026-09-10-medicaid-state-eligibility-manual` |
| `us-wi/manual/2026-09-10-medicaid-state-eligibility-manual` |

`scripts/repro/us_rulespec_2026_12_25_state_medicaid_chip.py` prints the selector again.
