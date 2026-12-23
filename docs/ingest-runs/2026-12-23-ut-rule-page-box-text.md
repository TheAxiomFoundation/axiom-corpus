# Two Utah rule sections that ended at a page end

Date: 2026-12-23 (America/New_York). Branch `claude/ut-fep-239-full-section`, cut from `main` 8cb726ce1.

The [eRules address repair of 2026-10-20](2026-10-20-ut-erules-url-repair.md) recorded that the stored body of Utah
Admin. Code R986-200-239 stops after (2)(a). This run corrects the reader and the two released rows that it cut.

## Cause

Utah serves a rule as converted HTML in which each printed page is a box of its own. `segmentation: anchor_range` read
only the siblings of its start element, so a section ended at the end of the page it starts on. The reader now goes on
in document order until the stop element. A stop element that does not follow the start is an error. A range without a
stop element is unchanged.

## Other scopes that use the reader

Every range of the 21 manifests with `anchor_range` was read with the old and the new code from its retained file.

| result | ranges |
| --- | --- |
| changed | R986-200-239, R414-304-9, and the first range of `be-excise-alcohol-justel-current-law` |
| no retained file on this machine | `be-lgaf-1939-12-19-justel-current-amount-articles`, `us-wi-statutes-49-77` |
| equal | all others |

The Belgian row (Article 5 of the beer excise law) lacks only its last 313 characters, the list of amendment references.
No rate or rule text is lost. It is not changed here.

## Scopes

| scope | rows | changed body |
| --- | ---: | --- |
| `us-ut/regulation/2026-07-04-ut-fep-r986-239-r2026-07-17-dedup-r2026-12-23-page-box-text` | 1 | R986-200-239: 594 to 3,756 characters |
| `us-ut/regulation/2026-12-19-hhapi-ut-r2026-12-23-page-box-text` | 2 | R414-304-9: 5,771 to 8,316 characters |

`python -m scripts.repro.ut_admin_rule_page_box_successors --key KEY` builds each scope from the retained page of its
predecessor. Nothing was downloaded. Row identities and citation paths do not change. Both bodies are pinned by hash,
and each new body starts with the old one. The new R986-200-239 body has the same 665 words, in the same order, as that
section in the whole-rule row of `2026-07-02-ut-fep-official-documents`.

R986-200-239 now has the 50 percent deductions of (2)(b) and (5)(a), the dependent care deduction, the net income test
and the payment rule. A landed rule in rulespec-us encodes only (1) and (2)(a) of this section.

No release selector uses these scopes yet.
