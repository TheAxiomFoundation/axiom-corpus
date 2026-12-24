# Idaho Title 63, chapter 30 review addendum

The [signed ingest note](2026-09-27-id-title-63-chapter-30-concurrent-versions.md)
records the September run. Its description of general splitting, its tests and
its citation counts describe an earlier implementation.

In the September run, the Idaho adapter could add a dated row only for
**§63-3022E and §63-3025D**.
For each section, `_REVIEWED_RENDITIONS` records the SHA-256 of the normalized
text from the September 14, 2026 page. The adapter joins all statute paragraphs
in order with a newline and hashes the UTF-8 bytes. This includes the headers,
both renditions and the shared history before any paragraphs are filtered out.
A match still requires a valid page layout and complementary dates.

For every other section or changed digest, that adapter kept the original
single-row parser's selection or error. A literal `[eff` anywhere in the raw
HTML, in any letter case, triggers a warning naming the section. The warning
also covers comments and attributes and adds no extraction error.

## Other pages

[axiom-corpus#1064](https://github.com/TheAxiomFoundation/axiom-corpus/issues/1064)
tracks splitting other pages. Cover these cases from review first.

- A date followed only by a label, a note or commentary.
- A third date in either rendition hidden by alignment text in a CSS comment.
- Another section's heading and text supplying the entire dated body.
- A split marker or a marker outside the statute paragraphs on a single-heading page.

**Update, December 2026.** The two reviewed texts still split as described above.
Another page can now split too, but only if its two versions match sentence by
sentence (`_check_unreviewed_pair`). Any other page keeps its single row and warns.
