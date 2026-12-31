# The manual row that Arizona's October 2026 medical deduction replaces

**Status, December 31, 2026: unused, refused form.** The set was never built, signed or uploaded, and this branch has no pull request. In a carry run over all signed files, a target on the old page's `block-2` refused 9 signed files of that page (`block-3`, `-4`, `-5`, `-7` to `-12`).

**Decision:** the amendment binding for the Arizona medical rows is dropped, not postponed: the October edition's `block-3` is encoded as its own file, and the row's metadata quotes the State's notice. No row of the October edition gets a binding after a file of that edition is signed, unless a carry run proves 0 refusals first.

Built with `python -m scripts.repro.us_az_smd_amendment_target`.

## Why

The held edition of manual page FAA5.I03E prints the standard medical deduction of $145 in its `block-2`. Two rows of
`us-az/manual/2026-12-25-snap-fy2027-state-documents` print the new amount of $160, but no field tied them to the held row. An
encoder that reads the held row alone doesn't see them.

## Result

A successor of that scope with three new fields (`amends`, `amendment_target`, `amendment_basis`) on two rows. The target of both is
`us-az/manual/des/faa5/na-medical-expenses-and-deduction/block-2`.

| Row | What it prints |
| --- | --- |
| `us-az/manual/des/archived-policy/2026-09-14-whats-changed/block-2` | the new amount of $160, in place of $145 |
| `us-az/manual/des/faa5/na-medical-expenses-and-deduction--edition-2026-10/block-3` | the new edition's table, with the new limit of $195 |

No text changes. A release takes the successor in place of its predecessor, never both.

## Limits

- Neither row gets a commencement day, because neither prints a full one: the notice says "the budget month of 10/2026", and the
  page prints no start.
- The notice doesn't print the limit of $195. It stands in the new edition's table only.
- The notice also prints a new mileage rate. It gets no target, because no held row prints the older rate.
- The conditions in `block-2` of the new edition get no start day here. The page's own words say only when it was last revised.
