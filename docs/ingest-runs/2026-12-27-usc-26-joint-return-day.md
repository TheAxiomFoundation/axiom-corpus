# 2026-12-27: the first day of 26 U.S.C. 7701(a)(38), the definition of a joint return

Rules on credits, exemptions and filing status ask whether a joint return is made. The law defines the term once, in section 7701(a)(38): "a single return made jointly
under section 6013 by a husband and wife". The row had no first day, so a rule on it could start only in July 2026.

| Scope | Rows | What it holds |
| --- | ---: | --- |
| `us/statute/2026-07-17-hr6644-dependency-closure-title-26-title-26-r2026-07-18-dedup-r2026-12-27-7701-a-38-day` | 115 | section 7701, as in the older scope of the same name without the last part |

It takes the place of the older scope, which holds section 7701 alone. Every row keeps its words, its source and its place. Only the row of (a)(38) and its inventory
item gain `effective_date` and `effective_basis`.

## The day: January 1, 1983

The House prints both sentences under section 7701, in the file that the older scope already holds:

- "Subsec. (a)(38). Pub. L. 97–248, § 201(d)(10), formerly § 201(c)(10), added par. (38) relating to joint return."
- "Amendment by section 201(d)(10) of Pub. L. 97–248 applicable to taxable years beginning after Dec. 31, 1982, see section 201(e)(1) of Pub. L. 97–248, set out as a note
  under section 5 of this title."

**Two paragraphs had the number 38 in 1982.** The same act added another one in section 336(a), on persons residing outside the United States. Public Law 97-448 made that
one (39). The definition of a joint return kept its number, and the House's notes show no later change of it.

## The other rows

- **They have no day,** as before. A rule on section 7701 as a whole or on another part of it finds none here.
- **The text is from release point 119-102.** The law's words are the same at 119-162. The two files differ only in one typing error ("an+d") and in the House's footnotes.

## Rebuild

```
python -m scripts.repro.us_usc_26_joint_return_day
```

It needs the locked older scope and nothing from the publisher. With `--out FOLDER` it writes elsewhere. `tests/test_us_usc_26_joint_return_day.py` reads the paragraph and
both notes from the House's file without the corpus's reader, compares every row and item with the older scope, and builds the scope again to the same bytes.
