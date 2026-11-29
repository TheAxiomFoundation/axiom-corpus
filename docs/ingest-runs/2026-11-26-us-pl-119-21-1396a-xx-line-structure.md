# 42 U.S.C. 1396a(xx) as quoted in Pub. L. 119-21, one element per line

Date: 2026-11-26
Branch `fix/pl-119-21-xx-line-structure`, cut from `origin/main` (075c5cdd8, after #996).

`us/statute/2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained`
holds 42 U.S.C. 1396a(xx), the community engagement requirement that Pub. L. 119-21
§ 71119(a) adds to the Social Security Act, and its paragraphs (1) to (11): 12 rows. Every
body is one line. This run builds its successor,
`us/statute/2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained-r2026-11-26-line-structure`,
from the same retained USLM bytes, with one structural element per line and without the
Statutes at Large page markers, margin notes and amendatory quotes. It keeps the 12 citation
paths.

Nothing is signed, locked, pushed, published or activated, and no tracked selector is added
or edited (see "Signing (TODO)" and "Release lines").

## Problem

The released rows come from `scripts/extract_pl119_21_medicaid_community_engagement.py`
(#150), carried unchanged into the `-r2026-07-15-self-contained` successor. Its
`_normalized_text` joins every `itertext()` part of the USLM `quotedContent` with a space and
collapses whitespace, so each body is one line holding:

- the eight Statutes at Large page markers `139 STAT. 307` to `139 STAT. 314`, mid-sentence
  where a printed page ends (`… subject to the succeeding provisions of this subsection, 139
  STAT. 307 a State shall provide …`);
- the eleven `<sidenote>` margin notes (16 printed lines, such as `Deadline.` before the (1)
  heading and `Determination. Criteria. Regulations.` inside "paragraph (3)");
- the amendatory open quote that USLM keeps inside each quoted `<num>` (`“(1)`), 111 of them
  in the root body, and the closing quote that ends the quotation;
- the row's own number and heading (`“(xx) Community Engagement Requirement for Applicable
  Individuals.—`, `“(1) Deadline. In general.—`).

The root body is 19,151 characters with no line break. axiom-encode's
`recognize_source_structure` finds no outline in it (0 branches, with `origin/main` and with
the fix under "Encoder outline"), so the rulespec-us module for `us/statute/42/1396a/xx`
cannot be checked against its source unit.

## What changes

| | `…-r2026-07-15-self-contained` | `…-r2026-11-26-line-structure` |
| --- | --- | --- |
| Rows | 12: `us/statute/42/1396a/xx`, `…/xx/1` … `…/xx/11` | the same 12, same order |
| Root body | 19,151 characters, 1 line | 18,643 characters, 111 lines: `(1) In general.— Except as provided …`, `(A) in the case of …`, … |
| Paragraph bodies | one line each, starting `“(k) <heading>` | the paragraph's chapeau or content, then one line per descendant; equal to its block of the root body without the `(k) <heading>` prefix |
| Page markers, margin notes | in the text | dropped from the text; kept in `metadata.statutes_at_large` and `metadata.margin_notes` |
| Quotes | `“` before every quoted number; `”` at the end; `‘ applicable individual ’` | no amendatory quotes; inner quotes as printed (`‘applicable individual’`) |
| Lineage | none | `successor_of_version`, `successor_of_source_path`, `verification_source_paths` |
| Source | `uslm/PLAW-119publ21.xml`, sha256 `762ae9af…6dea` | the same bytes, copied |

Every other field is the released row's: `id`, `parent_id`, `parent_citation_path` (the root
stays parentless), `heading`, `kind`, `level`, `ordinal`, `identifiers`, `citation_label`,
`legal_identifier`, `source_url`, `source_format`, `source_id`, `expression_date` 2025-07-04
and `source_as_of` 2025-08-14. The released metadata keys stay, with the same values, and the
inventory metadata equals the row metadata, as in the released scope.

## Source

`sources/us/statute/<version>/uslm/PLAW-119publ21.xml` is copied byte for byte from the
released scope after its SHA-256 is checked against the released inventory:
`762ae9af06640f023ddb9eb6f474ff7cfa275691de338d4fd985cfb04a7b6dea`, 2,787,974 bytes, git blob
`b1c54570db39b3d8d440c0954490018a115f4a9d` (both Pub. L. 119-21 lock files name it). No
publisher traffic.

## How the text is read

`axiom_corpus.corpus.uslm_quoted_content.render_structural_element` renders one USLM
structural element from the verified quotation. It supports subsection, paragraph,
subparagraph, clause, subclause, item and subitem elements.

- The row's own `<num>` and `<heading>` are not in its body (the `extract-usc` convention,
  `_BODY_SKIP_TAGS`). The renderer checks for duplicates, children inside the number, and
  unsupported markup inside the heading before omitting them. Its chapeau or content is the
  first line.
- Each descendant structural element starts its own line: its number, its heading if any,
  and its chapeau or content, joined with one space. A `<continuation>` raises
  `UslmRenderError`. This quotation has none.
- `<page>` and `<sidenote>` become metadata. In text blocks and headings, each marker's tail
  stays in the text and its offset points to the next printed character. Markers in the
  row's own heading have body offset zero. The only unspaced join allowed across a marker is
  `.` followed by `—` across a `<sidenote>` within a heading. A page marker at the same
  boundary raises even if a sidenote is beside it. Each note records the text within its
  `<p>` children. A nonblank `<p>` tail is outside the paragraph and raises.
- A leading `“` is stripped from each rendered `<num>`. The closing `”` is stripped from the
  selected last text node of `quotedContent`, which can be text in a number or heading. In
  this quotation it ends (11)(D)(ii). The `.` after the quotation is outside it. The body
  retains the other quotes as printed, including 6 `‘` and 15 `’`.
- Text nodes are concatenated as the source has them and whitespace collapses to one space.
  The released builder's space-join had put spaces inside the six quoted terms
  (`‘ applicable individual ’`); the successor prints them as the source does.
- `drop_space_before_punctuation` removes a space before `,`, `.`, `;` or `:`, as the released
  builder did. The source has one: `Internal Revenue Code of 1986 .` at the end of (2)(G).

`UslmRenderError` covers unsupported structural and inline elements, nonblank text outside a
text block, ambiguous marker boundaries, nested markers, margin note text outside `<p>`, a
page identifier outside the `/us/stat/<volume>/<page>` format, and a missing selected closing
quote. It also refuses `<sup>` and `<sub>`, which can carry meaning such as the fraction in
section 10310(3)(D)'s `1<sup>3</sup>⁄<sub>32</sub>-inch cotton`.

One element is printed run-in: subclause (6)(A)(ii)(I) (`class="inline"`, its number `(I)`
without a quote) follows `“(ii)` on the printed line. Following the one-element-per-line rule,
the successor gives `(ii)` a line of its own and starts `(I) provide such individual …` on the
next. See "Open questions".

## Known limits

The renderer is verified only for Pub. L. 119-21 section 71119(a)'s quotation inserting
42 U.S.C. 1396a(xx), and only for the 12 renders the build makes from it. Outside the
exclusions at the end of this paragraph, the public function returns only those 12 renders:
each comes from a fresh parse of a serialization whose fingerprint is listed, with the label
path and closing slot taken from that parse and the punctuation setting from the quotation's
`VERIFIED_QUOTATIONS` record, so the caller chooses only which checked row it gets. The
function checks each argument's type before it reads the argument's fields or compares it,
lists the quotation's elements with a walk that calls none of their methods, checks each
node's type before it reads the node's fields, and refuses a quotation holding anything but
plain elements, strings and dicts before serializing it. So neither the checks nor the
serialization call a method the caller defined. A call it refuses raises
`UslmRenderError`: the checks raise it themselves, and the function converts any other
`Exception` raised while it checks its arguments into `UslmRenderError`. Exceptions outside
`Exception` (`KeyboardInterrupt`, `SystemExit` and other `BaseException` subclasses)
propagate unchanged; a call at the interpreter's recursion limit can raise
`RecursionError`; and Python's own argument binding raises `TypeError` for a missing, extra
or unknown argument before the function runs.

The guard covers what the caller passes as arguments. Code that runs during the call
without being reached through a method of an argument is outside it: a tracing, profiling
or monitoring hook (`sys.settrace`, `sys.setprofile`, `sys.monitoring`), a `gc.callbacks`
entry, a finalizer or weakref callback, a signal handler, another thread, and any change to
this module, the standard library or the standard library's state, such as a namespace
registered with `ET.register_namespace` or the pure-Python ElementTree in place of the C
one. Such code can rewrite the guard's own variables. In round 12 a `sys.setprofile` hook
edited the guard's private parse as the render began, and the call returned text that is
none of the 12 renders; profile, trace, monitoring and `gc.callbacks` hooks also passed
round 11's paragraph swap. No check inside the function can hold against such code, so the
12-render scope holds for calls made without it.

It accepts only:

- as `quotation`, an object of exact type `ET.Element` (no subclass) whose tag is an exact
  `str` naming `<quotedContent>`, every node of which is an exact `ET.Element` with an exact
  `str` tag, text and tail that are `None` or exact `str`, and attributes in an exact `dict`
  of exact `str` names and values, and whose canonical XML fingerprint is listed in
  `VERIFIED_QUOTATIONS`;
- as `element`, an object of exact type `ET.Element` that sits, by identity, at the
  position of one of the quotation's listed rows (here subsection (xx) and its paragraphs
  (1) to (11)) among the quotation's elements in document order. The guard takes that
  list before serializing and, as a backstop, refuses the call if the element objects or
  their order differ afterwards. It does not check the element's own tag, attributes or
  text: it renders the row at that position in the parse, so a caller who changes the
  element before the call gets the checked render of that row or a refusal;
- as `label_path`, an exact `tuple` of exact `str` values equal to the row's own path;
- as `closing_slot`, what `last_text_slot(quotation)` returns for the verified quotation:
  an exact two-item `tuple` whose node is, by identity, the caller's element at the
  closing node's position in the parse, and whose slot name is an exact `str` equal to
  the parse's. The guard computes the slot from the parse and never calls
  `last_text_slot` on the caller's tree, so a slot saved earlier is accepted even when
  `last_text_slot` would now raise on that tree;
- as `drop_space_before_punctuation`, the recorded value, here `True`.

It serializes the quotation once, fingerprints the canonical form of that string and renders
the matching row of a fresh parse of the same string, with the label path and closing slot
taken from the parse, so nothing of the caller's tree reaches the render. A quotation
holding any other object (a subclassed element, string or dict, a `QName` attribute value,
a comment kept in the tree) raises `UslmRenderError` before it is serialized. A quotation
whose serialization has the verified canonical form, such as one with a CR where the law
has an LF (XML parsing reads both as LF), gets the checked render. A quotation with no
canonical XML (a control character in its text) raises `UslmRenderError`. These checks
make five failure patterns found outside the verified quotation unreachable through the
public function.

- With `drop_space_before_punctuation`, `.25` can fuse with a preceding label as `(A).25`.
- A margin note between a period and an em dash mid-heading can join them as `5 p.m.— filing`.
- A foreign-namespace `<page>` or `<sidenote>` can divert body text into metadata.
- A `<br/>` inside a margin-note paragraph can fuse the note's lines.
- A page marker nested in a margin note can set the next row's starting page through
  `page_in_effect`.

The marker guard refuses `Shall pay<page/>.` with punctuation normalization enabled.
The renderer also refuses `<num>` with an inline child.

`page_in_effect` is not a render and has no scope guard. The root and paragraph (1) start
before the quotation's first page marker, so their `page_start` (139 Stat. 306) comes from a
marker outside the quotation, which the fingerprint does not cover. The build pins it through
the SHA-256 of the whole law (`762ae9af…`).

## Metadata for pages and margin notes

The corpus has no convention for Statutes at Large pages or margin notes (`documents.py` uses
`page_start`/`page_end` for PDF pages of a document). Row metadata is a free mapping, so this
run proposes two nested keys:

- `statutes_at_large`: `volume` 139, `page_start` (the page in effect where the element
  starts: the last `<page>` before it in the document), `page_end` (its last page marker, or
  `page_start`), and `page_breaks`: `[{page, identifier, offset}]`, one per marker inside the
  element, `offset` being where the new page's text starts in the row's body. The root runs
  139 Stat. 306 to 314.
- `margin_notes`: `[{notes, label_path, offset}]`, one per `<sidenote>`: its printed lines,
  the label path of the element it sits in from `xx` (`xx/3/B/i`), and the body offset of the
  next printed character. The root has all 11; each paragraph row has its own.

## Checks the build makes

The build renders only subsection (xx) from section 71119(a)'s quotation and its 11 direct
paragraphs. Provisions and inventory contain only those 12 rows, and coverage is computed
from the same 12 citation paths. The retained USLM artifact is a raw byte-for-byte copy of
the full law.

`scripts/repro/us_pl_119_21_1396a_xx_line_structure.py build` writes nothing unless:

- the released inventory and provisions list the 12 paths, all from the one USLM file whose
  SHA-256 is `762ae9af…`;
- each row's own number is `“(<label>)` and its heading is the released heading (the released
  root heading leaves out the `.—` that its paragraph headings keep);
- each body preserves the released word tokens in order, with the row's own number and
  heading, page markers, margin notes, descendant open quotes and closing quote removed
  at their XML positions. The comparison accounts for the spacing inside single quotation
  marks and rejects changes such as `shall provide` becoming `shallprovide`.
- the closing quote ends the root and (11) and no other row;
- the quoted subsection's 111 label paths, in document order, equal those of codified
  42 U.S.C. 1396a(xx) in the OLRC title 42 XML of release point 119-103
  (`sources/us/statute/2026-10-06-w6-federal-usc-closure-title-42/olrc/xml_usc42@119-103.zip`,
  sha256 `28eaf347…7388`, locked in that scope, which the pin line selects). The codified text
  differs editorially (`section 1315 of this title` for `section 1115`, `this subchapter` for
  `this title`, bracketed notes), so only the structure is compared. The path is recorded in
  `verification_source_paths`; the bytes are not copied into this scope.

```bash
uv run --extra dev python scripts/repro/us_pl_119_21_1396a_xx_line_structure.py build --base data/corpus
```

`--olrc-zip` reads the OLRC zip from another place (its SHA-256 is still checked). This run
fetched only the released scope, so it pointed `--olrc-zip` at the content cache's object for
`28eaf347…`; the default path is fetched like any locked input.

## Encoder outline

`recognize_source_structure(body, corpus_citation_path="us/statute/42/1396a/xx")` on the
successor root body (111 lines):

| axiom-encode | Branches | By depth | Lines not starting a branch |
| --- | ---: | --- | ---: |
| `origin/main` 681c323bf (0.2.2403) | 93 | 1: 11, 2: 49, 3: 33 | 18: every item and subitem, `(aa)` … `(ee)`, `(AA)`, `(BB)` |
| same, with an uncommitted fix for subclause, item and subitem levels (in progress, not on `main`) | 111 | 1: 11, 2: 25, 3: 30, 4: 24, 5: 19, 6: 2 | 0 |

The USLM has 11 paragraphs, 25 subparagraphs, 30 clauses, 24 subclauses, 19 items and
2 subitems. With the fix, the recognized paths equal the USLM label paths (the encoder
lowercases labels). On `main` the corpus side is complete and the 18 missing branches are the
encoder's; promotion under `--require-complete-source-unit` needs the encoder fix.

## Release lines

53 tracked selectors on `main` select the released scope, among them rulespec-us's pin line
up to its newest cut, #996's `us-rulespec-2026-11-14-cms-smd-26-006` (cut on
`us-rulespec-2026-11-24-tier1-source-text`). A
successor selector swaps it for this one and changes nothing else: the citation set is the
same 12 paths (`test_the_swap_keeps_the_release_citation_set`), so release-wide citation
uniqueness cannot change. Never select both: validation rejects the pair with 12
`duplicate_release_citation` errors (`test_selecting_the_base_with_its_successor_is_rejected`).
Two selectors cut from one predecessor are a fork that `manifests/selector-lineage-baseline.yaml`
must record (`docs/release-gate-policy.md#selector-lineage`), so the swap is cut from the line's
newest selector. This change adds no selector.

## Checks run

On `origin/main` 075c5cdd8 with this branch's files, with only the released scope fetched
(`corpus fetch us/statute/2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained`,
4 files from the cache, each sha256 equal to its lock entry):

- `pytest tests/test_uslm_quoted_content.py tests/test_us_pl_119_21_1396a_xx_line_structure.py`
  (`AXIOM_CORPUS_PARTIAL_TESTS=1`): 28 passed, with
  `test_structure_matches_the_codified_subsection_at_release_point_119_103` deselected because
  it reads the closure scope's zip from `data/corpus`. That test's body was run separately
  with the zip path pointed at the content cache's object (same SHA-256): passed.
- The build rewrites the scope byte for byte (two builds into scratch bases and the
  `data/corpus` build agree on every file).
- `axiom-corpus-ingest coverage … --version <this version> --write`: complete, 12 / 12; it
  writes only the git-ignored coverage file, unchanged.
- `axiom-corpus-ingest content-check` scans locked scopes only; `release_policy.scan_scope`,
  its scanner, on the unlocked successor: no findings (the released scope: none either).
- `axiom-corpus-ingest validate-release --strict-warnings` on scratch selectors under
  `complete-expression-dates-v1` (not committed): the successor alone, ok with 0 issues; the
  released scope alone, ok; both, 12 `duplicate_release_citation` errors.
- `ruff check` and `ruff format --check` on the new files, `mypy src/axiom_corpus/corpus
  --ignore-missing-imports` (108 files) and `mypy` on the script: clean.
- Not run: the whole-repository pytest suite and `validate-release` on a full swapped pin-line
  selector (both need every scope fetched).

### Round 6 verification

The offline build reproduced all four successor artifacts byte for byte. The retained USLM
has no page markers in quoted headings. Comparing `833c34ad2` and the round 6 renderer across
384 quotations and 2,579 structural elements yielded the same 2,493 render records, 42
refusals on supported tags, and 44 unsupported-tag rejections in each punctuation mode. The
comparison included the body, metadata, quote counters, and refusal messages.
The two focused pytest files passed all 60 tests in one process.

### Round 7 verification

The offline build produced the same four artifact hashes. In a comparison against
`4986bc143`, the unguarded implementation changed two of 2,579 structural candidates
in both punctuation modes. It now refuses the superscript and subscript markup in the
quoted paragraph (2) in section 10310(3)(D) and the quoted subsection (a) in section
70111(a). The public function rejected all 383 other quotations in the retained law.
The two focused pytest files passed all 70 tests in one process.

### Round 8 verification

The offline build produced the same four artifact hashes: provisions `0caee250b8429c6d…`,
inventory `a8098351996d3743…`, coverage `e1bdcc637b006d0d…` and USLM `762ae9af06640f02…`.
Of the 112 structural elements in the verified quotation, each passed with its own label
path, `closing_slot=last_text_slot(quotation)` and `drop_space_before_punctuation=True`,
exactly (xx) and (xx)(1) to (xx)(11) rendered, and each render equalled the `render_rows`
row. A sweep of all 384 quotations in the retained law, 2,535 structural elements (the
elements `_structural_nodes` yields; rounds 6 and 7 also counted the 44 unsupported-tag
candidates, for 2,579), each called with both punctuation modes, returned those same 12 renders (all with
`drop_space_before_punctuation=True`) and raised `UslmRenderError` for the other 5,058
calls. The two focused pytest files passed all 82 tests in one process; ruff, ruff format
and mypy reported nothing.

### Round 9 verification

Round 8's review (head `3254e48d3`) confirmed all ten checks it was asked to run, and found
three calls outside them: a tuple subclass whose `__ne__` always returns False passed as
`label_path` returned paragraph (11) labelled as (10); a `str` subclass whose `split()`
lies, placed in the text of (11)(A)'s number, returned (11) with `(Z)` for `(A)`; and a
`QName` attribute value raised `TypeError`. The guard now requires plain types and renders
a fresh parse of the fingerprinted serialization, with its own label path. The first probe
raises `UslmRenderError`; the other two, and a CR in place of an LF, return exactly the
checked (11) and (1) renders. Tests pin each case. The offline build produced the same four
artifact hashes, the whole-law sweep again returned exactly the 12 checked renders, and the
two focused pytest files passed all 87 tests in one process; ruff, ruff format and mypy
reported nothing.

### Round 10 verification

Round 9's review (head `88253ef79`) found every successful call returned a checked render,
and four refused calls that leaked an exception other than `UslmRenderError`: a 5,001-digit
integer in `label_path` (`ValueError` while formatting the refusal), a `str` subclass with a
raising `__repr__` in `label_path`, a quotation tag of a `str` subclass with a raising
`rsplit`, and an attribute value whose `__contains__` raised an exception with a raising
`__repr__`. The refusal for a wrong `label_path` now formats only the row's own path, the
quotation's tag must be an exact `str`, the serialization refusal no longer formats the
error, and `render_structural_element` converts any other `Exception` raised while
checking into `UslmRenderError`. Tests pin each case, and one forces an internal helper to raise to
pin the conversion. The offline build produced the same four artifact hashes, the
whole-law sweep again returned exactly the 12 checked renders (the other 5,058 calls
raised `UslmRenderError`), and the two focused pytest files passed all 91 tests in one
process; ruff, ruff format and `mypy` on the module reported nothing.

### Round 11 changes

Round 10's review (head `a61b3b5e8`) ran every check it was asked to and found no call that
returned text other than the 12 checked renders. It found three gaps in what the note
claimed. An attribute value whose `__contains__` raises `KeyboardInterrupt` or another
`BaseException` subclass propagates that exception, not `UslmRenderError`. A call at the
recursion limit raised `RecursionError`. And identity was checked against the caller's tree
after serialization, so an attribute value that replaced the quotation's first child
during serialization let a node of the replacement, with an unsupported tag, pass as row
(11); the call still returned the checked (11) render, from the parse. The function now
takes the quotation's element objects before serializing and refuses the call if those
objects or their order differ afterwards. It still matches an element only by its
position: a change to the element's own tag, attributes or text, during serialization or
before it, leaves the call returning the checked render of the row at that position, or
a refusal. The review also noted two behaviours the note now states: Python's argument
binding raises `TypeError` for a missing, extra or unknown argument before the function
runs, and a closing slot saved earlier is accepted even when `last_text_slot` would now
raise on the caller's tree, since the guard computes the slot from the parse. The note
and docstring now limit the exception guarantee to `Exception` and name the three cases
outside it. Tests pin the re-entrant replacement and the `KeyboardInterrupt` case.
The offline build produced the same four artifact hashes, the whole-law sweep again returned
exactly the 12 checked renders (the other 5,058 calls raised `UslmRenderError`), and the
two focused pytest files passed all 93 tests in one process; ruff, ruff format and `mypy`
on the corpus package reported nothing.

### Round 12 changes

Round 11's review (head `c38b24318`) did not finish: the review lane's content filter
stopped both attempts partway. Before the second stopped, it reported that a text callback
could put two swapped paragraphs back in order only while the quotation was serialized, so
that the original paragraph (2) object was accepted as paragraph (1). Reproduced at
`c38b24318`: with paragraphs (1) and (2) swapped in the caller's tree, a `str` subclass in
the subsection number's text put them back in order when serialization reached it, and one
in paragraph (3)'s number swapped them again. The serialization matched the listed
fingerprint, the element list was the same before and after, and the paragraph (2) object,
at row (1)'s position, got row (1)'s checked render. The call returned only a checked
render, but the fingerprint covered a state the caller's tree held only during
serialization.

The guard now refuses, before serializing, any quotation with a node that is not an exact
`ET.Element` or whose tag, text, tail, attribute dict, or attribute names or values are not
exact `str` and `dict` (`_is_plain_node`). It checks each node's type before reading its
fields, and serializing a tree of those types calls none of the caller's methods, so,
outside the exclusions in "Known limits", the fingerprint covers the tree as the caller
passed it. The before-and-after element check
stays as a backstop. `str` subclass text and `QName` attribute values, which round 9 let
through to the checked render, are now refused, and so is a comment, whose tag is the
`ET.Comment` function. Tests: round 11's swap and the earlier re-entrant replacement are
refused with none of their methods called; a recording `str`, `dict` or element subclass
put in the text, tail, attribute name, attribute value, attribute dict, tag or children of
the quotation, its subsection, paragraph (11)'s number or the last node is refused with
none of its methods called (round 13 widened what these record); the backstop and the propagation of `KeyboardInterrupt` are
driven by replacing an internal function. The offline build produced the same four
artifact hashes, the whole-law sweep returned exactly the 12 checked renders (the other
5,058 calls raised `UslmRenderError`), and the two focused pytest files passed all 123
tests in one process, on AC power; ruff, ruff format and `mypy` on the corpus package
reported nothing.

### Round 13 changes

Round 12, at `15780d2be`, found no operation on an argument that runs a method the caller
defined. The 112-element walk, round 11's swap, the whole-law sweep and the four artifact
hashes held, and a sweep of 437 nodes with 8 non-plain changes each raised
`UslmRenderError` with no subclass method called. Round 12 asked for the documentation to
name what the guard does not cover. A `sys.setprofile` hook that edited the guard's private
parse as the render began made the call return text that is none of the 12 renders, and
profile, trace, `sys.monitoring` and `gc.callbacks` hooks each let round 11's paragraph swap
through. These hooks run caller code during the call without calling any method of an
argument, and they can rewrite the guard's own variables, so no check inside the function
holds against them. Refusing every call while a hook is set was not adopted: coverage tools
and debuggers set the same hooks, so the guard would refuse every render they observe.

The changes are to documentation and tests only:

- "Known limits" and the `render_structural_element` docstring state the exclusion as a
  class: code that runs during the call without being reached through a method of an
  argument. The hooks, `gc.callbacks`, finalizers and weakref callbacks, signal handlers,
  other threads and standard-library state (`ET.register_namespace`, the pure-Python
  ElementTree) are named as examples.
- The 12-render and fingerprint statements now say they hold outside those exclusions. The
  punctuation setting is described as coming from the quotation's `VERIFIED_QUOTATIONS`
  record, and the type-check statement says the guard lists the quotation's elements, with
  a walk that calls none of their methods, before it checks each node.
- The recording subclasses now record attribute lookup (`__getattribute__`) and each
  comparison, hashing, iteration, copy and string method that a check or the serialization
  could call. A new test shows that they record such calls. All 28 recording cases still
  record none.

The two focused pytest files passed all 124 tests in one process, on AC power; ruff, ruff
format and `mypy src/axiom_corpus/corpus --ignore-missing-imports` (as CI runs it) reported
nothing. The render path's code is unchanged.

## Open questions

1. Run-in subclause (6)(A)(ii)(I): keep `(ii)` on its own line (as built), or print
   `(ii) (I) provide …` as the Statutes at Large do. The encoder reads either; one element per
   line keeps every label at a line start.
2. Metadata key names `statutes_at_large` and `margin_notes` are a proposal; no corpus
   convention exists.
3. `verification_source_paths` names a file of another locked scope. The Montana successor
   copied its verification renditions into its own sources; copying the 18,161,900-byte zip
   here would make this scope carry its own evidence at no R2 cost (the object exists), but
   every fetch of the scope would then bring the zip.

## Signing (TODO)

Not done in this change. From `docs/corpus-storage.md` "Ingest": build the scope under
`data/corpus`, then sign from a clean tracked tree; `--lock --push` writes the scope's lock,
clones its files into the cache and uploads the objects R2 lacks (the source object,
`762ae9af…`, is already locked by the released scope):

```bash
uv run --extra dev python scripts/repro/us_pl_119_21_1396a_xx_line_structure.py build --base data/corpus
AXIOM_CORPUS_INGEST_PRIVATE_KEY="$(agent-secret get agent/axiom-corpus-ingest-private-key)" \
uv run --extra dev axiom-corpus-ingest sign-ingest-manifest \
  --repo . --base data/corpus \
  --jurisdiction us --document-class statute \
  --version 2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained-r2026-11-26-line-structure \
  --command 'uv run --extra dev python scripts/repro/us_pl_119_21_1396a_xx_line_structure.py build --base data/corpus (run note: docs/ingest-runs/2026-11-26-us-pl-119-21-1396a-xx-line-structure.md)' \
  --lock --push
```

One commit then carries
`.axiom/ingest-manifests/us/statute/2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained-r2026-11-26-line-structure.json`
and
`.axiom/corpus-locks/us/statute/2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained-r2026-11-26-line-structure.json`;
`axiom-corpus-ingest guard-ingested --base-ref origin/main` verifies it. After that,
`content-check us/statute/<this version>` scans the locked scope.
