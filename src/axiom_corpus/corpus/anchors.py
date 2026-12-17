"""Provision anchors — a derived, rebuildable leaf-level annotation layer.

Ratified 2026-07-04 (``docs/granularity-policy-proposal.md`` §4, "the annotation
layer is a real table that goes to the drafted leaves"). One
:class:`ProvisionAnchor` row per drafted leaf, keyed by its **citation path**,
carrying char offsets into an *asserted* parent provision, the leaf text as a
verified-derived column (byte-equal to the parent slice), extraction provenance,
and a confidence field.

Why a separate layer at all
---------------------------
``corpus.provisions`` stores structure at exactly the depth the official source
*asserts* (the assertion frontier): USLM statutes assert to paragraph/clause,
eCFR asserts only to the section, manuals assert to the block/page. Paragraph
hierarchy *inside* a CFR section is indentation typography, not identified nodes
— two reasonable parsers disagree about where ``(d)(6)(iii)`` ends, and baking
that judgement into ``uuid5(citation_path)`` identity would make a heuristic
load-bearing for every grounding, claim, and staleness pin. So sub-frontier
structure lives here as **re-derivable annotation**: a wrong span is a
re-derivation; a wrong identity is a migration across every consumer.
(Amended 2026-12-03: an eCFR paragraph that eCFR's own published paragraph
blocks confirm may also become a provision row; see
``docs/granularity-policy-proposal.md`` §6 and
:mod:`axiom_corpus.corpus.ecfr_paragraphs`. This layer is unchanged.)

Disciplines (enforced by this module and its tests)
---------------------------------------------------
* **Derived and rebuildable** from ``(provisions x extractor version)``. A
  boundary correction is a rebuild plus a parent-hash re-check, never a
  migration.
* **Byte-equal gate**: ``anchor.text`` must equal
  ``parent.body[char_start:char_end]`` exactly. Corrupting an offset fails
  verification.
* **Label-at-head gate**: the printed label (``(d)``, ``(6)``, ``(iii)``,
  ``(A)``) must appear at the span head.
* **The leaf path is the stable key** (paths are printed labels — a boundary
  fix changes offsets, not the key). Groundings of record cite
  ``(asserted provision id, leaf path, span)``, never an anchor-row surrogate.
* **Confidence** distinguishes ``machine_asserted`` (a span pass-through from a
  deeper provision the publisher already asserts) from ``label_inferred`` (a
  span the extractor inferred from printed-label typography).

How a printed label gets its depth
----------------------------------
The stored body keeps labels but not the italics that tell CFR's fifth and
sixth levels (``(1)``, ``(i)``) from its second and third, so one label can fit
at more than one depth. :func:`_build_tree` places each line-leading label by
**sequence continuity**: it goes where it is the next label of an open sibling
sequence (or the first label of a new one), and when that holds at more than
one depth, where the following label also continues the outline. A label run
in after a heading or chained onto another label (``(d)(1)``) is taken only as
a first child. A label that continues no open sequence is left as text of the
paragraph it sits in. Invariants the tests enforce: accepted labels tile the
body in document order; a child's span lies inside its parent's; sibling
labels of one form strictly increase below the top level.
"""

from __future__ import annotations

import enum
import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.models import ProvisionRecord

# --------------------------------------------------------------------------- #
# Constants                                                                     #
# --------------------------------------------------------------------------- #

#: Bumped when the generation algorithm changes such that offsets could move.
#: The table is rebuildable from (provisions x this version); the pair is the
#: cache key for a rebuild. Any change to :func:`generate_anchors` output for
#: identical input MUST bump this.
EXTRACTOR_VERSION = "provision-anchors/2.0.1"

CONFIDENCE_MACHINE_ASSERTED = "machine_asserted"
CONFIDENCE_LABEL_INFERRED = "label_inferred"
_CONFIDENCE_VALUES = frozenset(
    {CONFIDENCE_MACHINE_ASSERTED, CONFIDENCE_LABEL_INFERRED}
)

_STATUS_ACTIVE = "active"

#: ``metadata.paragraph_unit_rules`` of the eCFR paragraph rows made by
#: :mod:`axiom_corpus.corpus.ecfr_paragraphs`. Such a row is a span of its
#: section row (``metadata.assertion_frontier``), so it is anchored from its
#: recorded offsets, never parsed again as if it were a section of its own.
ECFR_PARAGRAPH_UNIT_RULES_PREFIX = "ecfr-paragraph-units/"
#: The rule versions such rows may name.
ECFR_PARAGRAPH_UNIT_RULES_VERSIONS = frozenset({f"{ECFR_PARAGRAPH_UNIT_RULES_PREFIX}1.0.0"})
#: Metadata keys only those rows carry. (``parent_body_sha256``, ``char_start``
#: and ``confidence`` are not among them: the inferred paragraph rows of the
#: July recovery scope carry them too.)
ECFR_PARAGRAPH_UNIT_METADATA_KEYS = (
    "paragraph_unit_rules",
    "paragraph_evidence",
    "own_char_end",
    "own_char_spans",
    "contains_flush_paragraph",
)

# Roman-numeral (lowercase) recognizer for i..xxxix, used to disambiguate a
# lowercase alpha label from a lowercase roman label by outline context.
_ROMAN_LOWER = re.compile(r"^(?:x{0,3})(?:ix|iv|v?i{0,3})$")
_ROMAN_UPPER = re.compile(r"^(?:X{0,3})(?:IX|IV|V?I{0,3})$")

# A printed paragraph label token as it appears at a span head: "(d)", "(6)",
# "(iii)", "(A)". Alphanumeric, 1-6 chars, parenthesized.
_LABEL_TOKEN = re.compile(r"\(([A-Za-z0-9]{1,6})\)")

# A *strong* paragraph head: a label at start-of-body or immediately after a
# newline (eCFR flattens each labeled paragraph onto its own line), OR inline
# after an em-dash / en-dash (eCFR runs the first child onto the parent line,
# e.g. "(6) Shelter costs—(i) Homeless shelter deduction."). Strong heads are
# always treated as structure.
_HEAD = re.compile(r"(?:\A|\n|[—–])\s*(\([A-Za-z0-9]{1,6}\))")

# A *weak* (candidate) inline head: a label after sentence-terminal
# punctuation (". " / ": " / "? "), e.g. eCFR's inline first child
# "(iii) Standard utility allowances. (A) A State agency may use…" or, under a
# question heading, "(d) How is income defined? (1) Income means…". This is
# ambiguous with cross-references ("paragraph (d)(6)(ii)(C)") and parentheticals
# ("(standards)", "phone: (410) 786-4132"), so a weak head is only accepted
# during tree building when it opens the first child of the currently open node
# — never on its own.
_WEAK_HEAD = re.compile(r"[.:?]\s*(\([A-Za-z0-9]{1,4}\))")

# A *chained* head: a label printed directly after another head's label, with at
# most one space between them — "(d)(1) Text", "(2)(i) Text", "(8) (i) Text".
# eCFR prints a paragraph that has no text of its own this way: the paragraph
# opens straight into its first child. Like a weak head it is only a candidate;
# :func:`_build_tree` accepts it only as the first child of the head it follows,
# and only if that head was itself kept.
_CHAINED_HEAD = re.compile(r"[ \t]?(\([A-Za-z0-9]{1,6}\))")

# A head that stands for a run of paragraphs: "(d)-(h) [Reserved]". The node
# keeps the first label; the last one is where its sibling sequence resumes,
# so the "(i)" that follows is the next paragraph, not a gap.
_RANGE_END = re.compile(r"[ \t]?(?:-|through)[ \t]?\(([A-Za-z0-9]{1,6})\)")

# Text that, right after a run of labels, makes the run a citation of other
# paragraphs rather than the start of one: "(d)(1)(i) of this section",
# "(c)(1)(i)(A) through (C)", "(1) and (2) of this section". eCFR text never
# opens a paragraph this way, but a reference can still land at a line start
# or after a colon ("See: (1)(i) of this section").
_REFERENCE_TAIL = re.compile(
    r"[ \t]*(?:"
    r"of\s+(?:(?:this|that)\s+(?:section|paragraph|part|subpart|subchapter|chapter|title)\b"
    r"|(?:paragraphs?|sections?|parts?|subparts?)\b|§)"
    r"|(?:through|thru)\b"
    r"|(?:and|or|to|and/or)\s+\("
    r"|in\s+(?:this|that)\s+(?:paragraph|section|part|subpart)\b"
    r"|[,;]\s*(?:and\s+|or\s+)?\("
    r"|\)"
    r")"
)


# --------------------------------------------------------------------------- #
# Data model                                                                    #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class ProvisionAnchor:
    """One drafted leaf inside an asserted parent provision.

    ``citation_path`` is the stable key. ``parent_provision_id`` /
    ``parent_citation_path`` name the asserted row this leaf lives in;
    ``char_start`` / ``char_end`` are byte offsets (Python ``str`` indices, which
    are code points — ASCII regulatory text makes these equal) into
    ``parent`` body; ``text`` is the verified-derived slice.
    """

    citation_path: str
    parent_provision_id: str
    parent_citation_path: str
    char_start: int
    char_end: int
    text: str
    label: str
    depth: int
    confidence: str = CONFIDENCE_LABEL_INFERRED
    status: str = _STATUS_ACTIVE
    extractor_version: str = EXTRACTOR_VERSION
    #: sha256 of the parent body at generation time. A parent edit changes this
    #: hash and triggers a re-check on rebuild.
    parent_body_sha256: str = ""
    jurisdiction: str | None = None
    document_class: str | None = None
    version: str | None = None
    ordinal: int | None = None
    metadata: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.confidence not in _CONFIDENCE_VALUES:
            raise ValueError(
                f"confidence must be one of {sorted(_CONFIDENCE_VALUES)}; "
                f"got {self.confidence!r}"
            )
        if self.char_start < 0 or self.char_end < self.char_start:
            raise ValueError(
                f"invalid span [{self.char_start}, {self.char_end}) for "
                f"{self.citation_path!r}"
            )

    @property
    def span(self) -> tuple[int, int]:
        return (self.char_start, self.char_end)

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> ProvisionAnchor:
        return cls(
            citation_path=str(data["citation_path"]),
            parent_provision_id=str(data["parent_provision_id"]),
            parent_citation_path=str(data["parent_citation_path"]),
            char_start=int(data["char_start"]),
            char_end=int(data["char_end"]),
            text=str(data["text"]),
            label=str(data["label"]),
            depth=int(data["depth"]),
            confidence=str(data.get("confidence", CONFIDENCE_LABEL_INFERRED)),
            status=str(data.get("status", _STATUS_ACTIVE)),
            extractor_version=str(data.get("extractor_version", EXTRACTOR_VERSION)),
            parent_body_sha256=str(data.get("parent_body_sha256", "")),
            jurisdiction=data.get("jurisdiction"),
            document_class=data.get("document_class"),
            version=data.get("version"),
            ordinal=data.get("ordinal"),
            metadata=(
                dict(data["metadata"])
                if isinstance(data.get("metadata"), Mapping)
                else None
            ),
        )

    def to_mapping(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "citation_path": self.citation_path,
            "parent_provision_id": self.parent_provision_id,
            "parent_citation_path": self.parent_citation_path,
            "char_start": self.char_start,
            "char_end": self.char_end,
            "text": self.text,
            "label": self.label,
            "depth": self.depth,
            "confidence": self.confidence,
            "status": self.status,
            "extractor_version": self.extractor_version,
            "parent_body_sha256": self.parent_body_sha256,
        }
        for key in ("jurisdiction", "document_class", "version", "ordinal"):
            value = getattr(self, key)
            if value is not None:
                out[key] = value
        if self.metadata:
            out["metadata"] = self.metadata
        return out


# --------------------------------------------------------------------------- #
# Parsing                                                                        #
# --------------------------------------------------------------------------- #


def body_sha256(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


@dataclass
class _Head:
    """A printed label occurrence at a paragraph head."""

    offset: int  # index of the '(' character
    token: str  # label token without parens, e.g. "d", "6", "iii", "A"
    weak: bool = False  # inline candidate; accept only if outline-valid
    chained: bool = False  # follows another head's label; first child or nothing
    through: str | None = None  # last label of a range head: "(d)-(h)" → "h"


def _scan_heads(body: str) -> list[_Head]:
    """Return every paragraph-head label occurrence, in document order.

    Emits *strong* heads (line-leading or em/en-dash inline first children),
    *weak* inline candidates (a label after ". ", ": " or "? "), and the *chained*
    labels printed directly after either ("(d)(1)"). A run of labels followed
    by a reference phrase ("(d)(1) of this section") is a citation and emits
    nothing. A candidate at an offset already claimed is dropped; weak and
    chained heads are only accepted by :func:`_build_tree` when they open the
    first child of the node they follow, which filters out the remaining
    cross-references and parentheticals.
    """
    # eCFR marks captions and label-bearing heading lines as evidence
    # blocks. Mask the whole line so initial and inline strong/weak labels cannot
    # become heads. Equal-length spaces keep every offset relative to the
    # original body.
    body = re.sub(
        r"(?m)^\[(?:(?:Table|Image) caption|Heading): [^\n]*\]$",
        lambda match: " " * len(match.group()),
        body,
    )
    claimed: set[int] = set()
    heads: list[_Head] = []

    def add_run(offset: int, token: str, *, weak: bool) -> None:
        end = offset + len(token) + 2
        through = None if weak else _RANGE_END.match(body, end)
        chain: list[re.Match[str]] = []
        if through is not None:
            end = through.end()
        else:
            while (chained := _CHAINED_HEAD.match(body, end)) is not None:
                chain.append(chained)
                end = chained.end(1)
        claimed.add(offset)
        if _REFERENCE_TAIL.match(body, end):
            return
        heads.append(
            _Head(
                offset=offset,
                token=token,
                weak=weak,
                through=through.group(1) if through else None,
            )
        )
        for chained in chain:
            if chained.start(1) in claimed:
                break
            claimed.add(chained.start(1))
            heads.append(
                _Head(offset=chained.start(1), token=chained.group(1)[1:-1], chained=True)
            )

    for match in _HEAD.finditer(body):
        add_run(match.start(1), match.group(1)[1:-1], weak=False)
    for match in _WEAK_HEAD.finditer(body):
        if match.start(1) not in claimed:
            add_run(match.start(1), match.group(1)[1:-1], weak=True)
    heads.sort(key=lambda h: h.offset)
    return heads


def _token_forms(token: str) -> frozenset[str]:
    """The outline *forms* a token could take.

    A token can be ambiguous: 'i' is both a lowercase-alpha and a lowercase
    roman numeral; 'A'/'B'/... uppercase alpha vs uppercase roman ('I','V','X').
    We return the candidate set; :func:`_build_tree` resolves by outline order.
    A letter label is one letter, or one letter repeated ("(aa)" follows
    "(z)"); any other run of letters is a roman numeral or not a label at all.
    """
    if token.isdigit():
        return frozenset({"digit"})
    if not token.isalpha() or not (token.islower() or token.isupper()):
        return frozenset({"other"})
    case = "lower" if token.islower() else "upper"
    forms: set[str] = set()
    if len(set(token)) == 1:
        forms.add(f"alpha_{case}")
    if (_ROMAN_LOWER if case == "lower" else _ROMAN_UPPER).match(token):
        forms.add(f"roman_{case}")
    return frozenset(forms or {"other"})


# The CFR / common-law outline order. A child's form is the next form after its
# parent's form. We use this to (a) infer depth and (b) disambiguate roman vs
# alpha. Statutes (USLM-flattened) and manuals reuse the same ladder.
_OUTLINE_LADDER: tuple[str, ...] = (
    "alpha_lower",  # (a)
    "digit",  # (1)
    "roman_lower",  # (i)
    "alpha_upper",  # (A)
    "digit",  # (1)   (repeats)
    "alpha_lower",  # (a)   (repeats)
    "roman_lower",  # (i)   (repeats)
    "alpha_upper",  # (A)   (repeats)
)

_ROMAN_VALUES = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}


def _label_ordinal(token: str, form: str) -> int | None:
    """Position of a label within its sequence: a→1, iv→4, C→3, 5→5, aa→27.

    Used to enforce that sibling labels increase monotonically within a parent —
    a new child whose ordinal is not greater than the previous sibling's means
    the outline restarted (a new list), so the node belongs at a different depth.
    Returns ``None`` when the token has no well-defined ordinal.
    """
    if form == "digit":
        try:
            return int(token)
        except ValueError:
            return None
    if form in ("alpha_lower", "alpha_upper") and len(set(token)) == 1:
        # (a)…(z), then (aa)…(zz): a list longer than the alphabet doubles up.
        return 26 * (len(token) - 1) + ord(token[0].lower()) - ord("a") + 1
    if form in ("roman_lower", "roman_upper"):
        total = 0
        prev = 0
        for ch in reversed(token.lower()):
            value = _ROMAN_VALUES.get(ch)
            if value is None:
                return None
            if value < prev:
                total -= value
            else:
                total += value
                prev = value
        return total or None
    return None


@dataclass
class _Node:
    token: str
    form: str
    offset: int  # '(' index
    depth: int  # 0-based outline depth
    parent: _Node | None
    through: str | None = None  # last label this node stands for, if a range
    children: list[_Node] = field(default_factory=list)
    end: int | None = None  # exclusive end of this node's span in body


def _expected_child_form(parent_form: str | None) -> str:
    if parent_form is None:
        return _OUTLINE_LADDER[0]
    try:
        idx = _OUTLINE_LADDER.index(parent_form)
    except ValueError:  # pragma: no cover - defensive
        return "alpha_lower"
    return _OUTLINE_LADDER[min(idx + 1, len(_OUTLINE_LADDER) - 1)]


def _resolve_form(token: str, candidate_forms: frozenset[str], want: str) -> str | None:
    """Pick the outline form for ``token`` given what the current context wants.

    Prefers an exact match to ``want`` (child position); otherwise falls back to
    the least-ambiguous single candidate.
    """
    if want in candidate_forms:
        return want
    # Sibling / ancestor case: prefer a non-roman alpha reading when the token is
    # unambiguous, else the sole candidate.
    non_ambig = candidate_forms - {"roman_lower", "roman_upper"}
    if len(candidate_forms) == 1:
        return next(iter(candidate_forms))
    if len(non_ambig) == 1:
        return next(iter(non_ambig))
    # Still ambiguous (e.g. bare 'i'): default to the outline ladder reading.
    return None


class _Fit(enum.Enum):
    """How a label extends the sibling sequence it would join."""

    CONSECUTIVE = "consecutive"  # the sequence's first label, or last + 1
    GAP = "gap"  # later than the last sibling, but not the next label
    RESTART = "restart"  # not later than the last sibling: a different list


def _sequence_fit(siblings: Sequence[_Node], token: str, form: str) -> _Fit:
    """Classify ``token`` against the same-form labels already in ``siblings``.

    Sibling labels of one form run in order (``(1),(2),(3)``; ``(a),(b)``). A
    label that is the next in that order is ``CONSECUTIVE``; so is the first
    label of a sequence (``1``, ``a``, ``i``, ``A``) where no sibling of that
    form exists yet. A label that skips ahead is a ``GAP``: legal (reserved or
    omitted paragraphs) but weaker evidence. A label not later than the last
    sibling is a ``RESTART`` — the outline began a different list, so the node
    belongs at another depth. Labels without a defined ordinal never restart a
    sequence and never count as consecutive.
    """
    ordinal = _label_ordinal(token, form)
    if ordinal is None:
        return _Fit.GAP
    last = next((node for node in reversed(siblings) if node.form == form), None)
    if last is None:
        return _Fit.CONSECUTIVE if ordinal == 1 else _Fit.GAP
    last_ordinal = _label_ordinal(last.token, last.form)
    if last_ordinal is None:
        return _Fit.GAP
    if last.through is not None:
        # "(d)-(h) [Reserved]" stands for (d) through (h).
        last_ordinal = max(last_ordinal, _label_ordinal(last.through, last.form) or 0)
    if ordinal == last_ordinal + 1:
        return _Fit.CONSECUTIVE
    return _Fit.GAP if ordinal > last_ordinal else _Fit.RESTART


@dataclass(frozen=True)
class _Placement:
    """One outline position a head could take: under ``stack[index]``, or top level."""

    index: int  # index into the open-node stack; -1 is the top level
    form: str
    continues: bool  # joins a sequence already begun there (False: would start one)


def _attach(
    head: _Head, placement: _Placement, stack: Sequence[_Node], roots: list[_Node]
) -> _Node:
    """Create the node for ``head`` at ``placement`` and add it to its siblings."""
    parent = stack[placement.index] if placement.index >= 0 else None
    node = _Node(
        token=head.token,
        form=placement.form,
        offset=head.offset,
        depth=parent.depth + 1 if parent is not None else 0,
        parent=parent,
        through=head.through,
    )
    (parent.children if parent is not None else roots).append(node)
    return node


def _open_child(
    head: _Head, placement: _Placement, stack: list[_Node], roots: list[_Node]
) -> _Node:
    """Attach ``head`` at ``placement``, close the nodes below it, and open it."""
    node = _attach(head, placement, stack, roots)
    del stack[placement.index + 1 :]
    stack.append(node)
    return node


def _first_child_form(token: str, forms: frozenset[str], parent: _Node) -> str | None:
    """The form ``token`` takes as the first label under ``parent``, if it is one.

    ``(1)`` under ``(a)``, ``(i)`` under ``(1)``, ``(A)`` under ``(i)``: the
    label must take the form ``parent``'s children take and be the first of
    that sequence.
    """
    want = _expected_child_form(parent.form)
    if _resolve_form(token, forms, want) != want:
        return None
    return want if _label_ordinal(token, want) == 1 else None


def _place_first_child(
    head: _Head, stack: list[_Node], roots: list[_Node], previous: _Node | None
) -> _Node | None:
    """Accept a weak or chained candidate as the open node's first child, or drop it.

    A candidate never closes an open node: if it does not fit here it is almost
    certainly a cross-reference or parenthetical. It must carry the first label
    of the open node's child sequence: "(d)(1)" and "(d) Heading. (1)" open
    (d)'s first child, whereas the "(2)" of a line-leading "(d)(2) of this
    section" is a reference. A chained candidate must also directly follow the
    head that opened that node.
    """
    if not stack or (head.chained and previous is not stack[-1]):
        return None
    form = _first_child_form(head.token, _token_forms(head.token), stack[-1])
    if form is None:
        return None
    return _open_child(
        head, _Placement(len(stack) - 1, form, continues=False), stack, roots
    )


def _strong_placements(
    token: str, forms: frozenset[str], stack: Sequence[_Node], roots: Sequence[_Node]
) -> tuple[list[_Placement], _Placement | None]:
    """Where a strong head's label could go: consecutive positions, and a fallback.

    Every open node whose children take this label's form is a candidate
    parent, and so is the top level. The first list holds the candidates where
    the label is ``CONSECUTIVE``, deepest first. The fallback is used when that
    list is empty: the deepest candidate where the label does not restart a
    list (a ``GAP``), or else the top level. ``None`` means the label continues
    no sequence the outline has open: it is not a paragraph head we can place.
    """
    consecutive: list[_Placement] = []
    fallback: _Placement | None = None
    for index in range(len(stack) - 1, -1, -1):
        want = _expected_child_form(stack[index].form)
        if _resolve_form(token, forms, want) != want:
            continue
        children = stack[index].children
        fit = _sequence_fit(children, token, want)
        continues = any(child.form == want for child in children)
        if fit is _Fit.CONSECUTIVE:
            consecutive.append(_Placement(index, want, continues))
        elif fit is _Fit.GAP and fallback is None:
            fallback = _Placement(index, want, continues)

    # The top level holds the section's own paragraph sequence: the ladder's
    # first form, or the form of the section's first paragraph where that
    # differs ("(1) … (2) …" with no lettered level). A label of any other form
    # that fits under no open node is an orphan — "(B)" with no "(i)" open, a
    # mislabelled "(xxiv)" after "(xxviii)" — and stays text of the open
    # paragraph rather than becoming a top-level node that would cut every open
    # paragraph short.
    ladder_form = _expected_child_form(None)
    if roots and roots[0].form in forms:
        top_form = roots[0].form
    elif not roots:
        # The section's first paragraph sets the top-level form: read an
        # ambiguous label as the form in which it opens a list, so a section
        # that is one "(i), (ii), (iii)" list is roman.
        openers = [
            form
            for form in _OUTLINE_LADDER
            if form in forms and _label_ordinal(token, form) == 1
        ]
        # A first label that opens no list in any form ("(ii)", "(v)", "(X)") is
        # read by what follows it (_first_label_reading). This is the reading
        # used when nothing after it decides, or both readings are confirmed at
        # once: a label of more than one character is read as roman, a single
        # letter as a letter.
        roman = next((form for form in forms if form.startswith("roman_")), None)
        if openers:
            top_form = openers[0]
        elif roman is not None and len(token) > 1:
            top_form = roman
        else:
            top_form = _resolve_form(token, forms, ladder_form) or min(forms)
    else:
        top_form = _resolve_form(token, forms, ladder_form) or min(forms)
    if not roots or top_form in (ladder_form, roots[0].form):
        top = _Placement(-1, top_form, continues=bool(roots))
        fit = _sequence_fit(roots, token, top_form)
        if fit is _Fit.CONSECUTIVE:
            consecutive.append(top)
        elif fallback is None and (not roots or len(forms) == 1):
            # A label that is also a roman numeral — "(i)", "(v)", "(ii)" —
            # reads as a letter only where it continues the letters ("(h)" →
            # "(i)", "(hh)" → "(ii)"), never across a gap: with no "(1)" open
            # it is far more often a list item printed one level short.
            fallback = top
    return consecutive, fallback


def _agreement_distance(
    head: _Head,
    placement: _Placement,
    stack: Sequence[_Node],
    roots: list[_Node],
    later_heads: Iterable[_Head],
) -> int | None:
    """How soon the heads after ``head`` confirm it belongs at ``placement``.

    Looks ahead as far as the next strong head and returns how many heads on
    the first confirmation comes (``None``: no confirmation). A chained label
    that directly follows ``head`` must open its first child; a weak candidate
    that would open its first child confirms; otherwise the next strong head
    confirms if it is ``CONSECUTIVE`` somewhere in the outline that results.
    """
    node = _attach(head, placement, stack, roots)
    try:
        trial = [*stack[: placement.index + 1], node]
        adjacent = True
        for distance, later in enumerate(later_heads):
            forms = _token_forms(later.token)
            if later.weak or later.chained:
                if later.chained and not adjacent:
                    continue
                if _first_child_form(later.token, forms, node) is not None:
                    return distance
                if later.chained:
                    return None
                adjacent = False
                continue
            if _strong_placements(later.token, forms, trial, roots)[0]:
                return distance
            return None
        return None
    finally:
        (node.parent.children if node.parent is not None else roots).pop()


def _first_label_reading(
    heads: Sequence[_Head],
    position: int,
    default: _Placement,
    forms: frozenset[str],
    stack: list[_Node],
    roots: list[_Node],
) -> _Placement:
    """Choose letter or roman for a section's first label when it opens no list.

    "(ii)" is the 35th letter or the second roman numeral; "(v)" the 22nd
    letter or the fifth numeral. Neither reading opens a list, so the label
    alone cannot decide. Each reading is tried with the heads that follow, and
    the one they confirm soonest wins. A label chained directly to this one
    ends the read: it confirms a reading or neither. Otherwise the read runs as
    far as the next strong head (line-leading, or run in after a dash):
    "(1)" or "(jj)" after "(ii)" confirms the letter, "(A)" or "(iii)" the
    numeral. Upper case has no roman level in the ladder, so "(A)" never
    confirms a roman "(II)". If neither is confirmed, or both are confirmed
    equally soon, ``default`` stands.
    """
    readings = [
        _Placement(-1, form, continues=False)
        for form in sorted(forms)
        if form.startswith(("alpha_", "roman_"))
    ]
    if len(readings) < 2:
        return default
    later = range(position + 1, len(heads))
    distances = [
        _agreement_distance(heads[position], reading, stack, roots, (heads[i] for i in later))
        for reading in readings
    ]
    confirmed = [(d, r) for d, r in zip(distances, readings, strict=True) if d is not None]
    if not confirmed:
        return default
    soonest = min(d for d, _ in confirmed)
    winners = [r for d, r in confirmed if d == soonest]
    return winners[0] if len(winners) == 1 else default


def _place_strong_head(
    heads: Sequence[_Head], position: int, stack: list[_Node], roots: list[_Node]
) -> _Node | None:
    """Attach the strong head ``heads[position]`` where its label continues the outline.

    The same printed label can belong at more than one depth: in CFR numbering
    the level below ``(A)`` is a numeral again, so a ``(3)`` after ``(B)`` is
    either (B)'s child or the next sibling of an enclosing ``(2)``; an ``(i)``
    after ``(h)(2)`` is either (2)'s first child or paragraph (i). Sequence
    continuity decides. The head goes where its label is ``CONSECUTIVE``. When
    it is consecutive at more than one position, the one the following heads
    confirm soonest wins (the deepest, if they confirm several equally soon);
    if they confirm none, a position that continues a sequence beats one that
    would start a list of a single item.
    Only when no position is consecutive does the head fall back to the deepest
    position where the label does not restart a list, and then the top level.
    A label that fits nowhere is dropped (returns ``None``).
    """
    head = heads[position]
    forms = _token_forms(head.token)
    consecutive, fallback = _strong_placements(head.token, forms, stack, roots)
    if not consecutive and fallback is not None and not roots:
        fallback = _first_label_reading(heads, position, fallback, forms, stack, roots)
    if not consecutive:
        return _open_child(head, fallback, stack, roots) if fallback else None
    if len(consecutive) > 1:
        distances = [
            _agreement_distance(
                head,
                placement,
                stack,
                roots,
                (heads[later] for later in range(position + 1, len(heads))),
            )
            for placement in consecutive
        ]
        soonest = min((d for d in distances if d is not None), default=None)
        consecutive = (
            [p for p, d in zip(consecutive, distances, strict=True) if d == soonest]
            if soonest is not None
            else [p for p in consecutive if p.continues] or consecutive
        )
    return _open_child(head, consecutive[0], stack, roots)


def _build_tree(body: str, heads: Sequence[_Head]) -> list[_Node]:
    """Assemble a paragraph tree from head occurrences using the outline ladder.

    Returns the list of top-level nodes. Each node's ``end`` is set to the start
    of the next sibling-or-shallower head (or end-of-body).
    """
    roots: list[_Node] = []
    # stack holds the current ancestor chain of open nodes.
    stack: list[_Node] = []
    # The node opened by the head just before this one, if that head was kept.
    previous: _Node | None = None

    for position, head in enumerate(heads):
        if head.weak or head.chained:
            previous = _place_first_child(head, stack, roots, previous)
        else:
            previous = _place_strong_head(heads, position, stack, roots)

    _assign_ends(body, roots)
    return roots


def _iter_nodes(roots: Sequence[_Node]) -> Iterator[_Node]:
    for root in roots:
        yield root
        yield from _iter_nodes(root.children)


def _assign_ends(body: str, roots: Sequence[_Node]) -> None:
    """Set each node's exclusive ``end`` offset.

    A node ends where the next head at the same or a shallower depth begins; the
    deepest last node ends at end-of-body. We compute this from the flat,
    document-ordered head list.
    """
    flat = sorted(_iter_nodes(roots), key=lambda n: n.offset)
    for i, node in enumerate(flat):
        end = len(body)
        for later in flat[i + 1 :]:
            if later.depth <= node.depth:
                end = later.offset
                break
        # Trim trailing whitespace from the span so byte-equality is stable.
        while end > node.offset and body[end - 1] in "\n\r\t ":
            end -= 1
        node.end = end


def _node_citation_path(parent_path: str, chain: Sequence[str]) -> str:
    return "/".join([parent_path, *chain])


# --------------------------------------------------------------------------- #
# Generation                                                                     #
# --------------------------------------------------------------------------- #


class AnchorVerificationError(ValueError):
    """Raised when a generated/loaded anchor fails a mechanical gate."""


def verify_anchor(anchor: ProvisionAnchor, parent_body: str) -> None:
    """Assert the two mechanical gates from the policy. Raises on failure.

    1. **Byte-equal**: ``parent_body[start:end] == anchor.text``.
    2. **Label-at-head**: the printed label appears at the span head.
    """
    if anchor.char_end > len(parent_body):
        raise AnchorVerificationError(
            f"{anchor.citation_path}: span end {anchor.char_end} exceeds parent "
            f"body length {len(parent_body)}"
        )
    slice_text = parent_body[anchor.char_start : anchor.char_end]
    if slice_text != anchor.text:
        raise AnchorVerificationError(
            f"{anchor.citation_path}: text is not byte-equal to parent slice "
            f"[{anchor.char_start}:{anchor.char_end}]"
        )
    head = anchor.text.lstrip()
    expected = f"({anchor.label})"
    if not head.startswith(expected):
        raise AnchorVerificationError(
            f"{anchor.citation_path}: printed label {expected} not at span head "
            f"(head begins {head[:16]!r})"
        )


def is_span_row(provision: ProvisionRecord) -> bool:
    """Whether ``provision`` is an eCFR paragraph row: a span of its section row.

    Fails closed: a row that carries any key only such rows carry (see
    ``ECFR_PARAGRAPH_UNIT_METADATA_KEYS``, or a ``corpus:span_of`` identifier)
    but no known ``paragraph_unit_rules`` raises, so it is neither treated as
    an ordinary row nor anchored as one.
    """
    metadata = provision.metadata or {}
    marked = [key for key in ECFR_PARAGRAPH_UNIT_METADATA_KEYS if key in metadata] + [
        key for key in (provision.identifiers or {}) if key == "corpus:span_of"
    ]
    if not marked:
        return False
    if metadata.get("paragraph_unit_rules") in ECFR_PARAGRAPH_UNIT_RULES_VERSIONS:
        return True
    raise ValueError(
        f"{provision.citation_path}: carries eCFR paragraph-unit keys {marked} but "
        f"paragraph_unit_rules is {metadata.get('paragraph_unit_rules')!r}"
    )


def _span_row_anchor(
    parent_provision: ProvisionRecord, row: ProvisionRecord
) -> tuple[int, int, ProvisionRecord, str, int]:
    """Locate an eCFR paragraph row in its section by its recorded offsets."""
    metadata = row.metadata or {}
    body = parent_provision.body or ""
    if metadata.get("assertion_frontier") != parent_provision.citation_path:
        raise AnchorVerificationError(
            f"{row.citation_path}: is a span of {metadata.get('assertion_frontier')!r}, "
            f"not of {parent_provision.citation_path!r}"
        )
    if metadata.get("parent_body_sha256") != body_sha256(body):
        raise AnchorVerificationError(
            f"{row.citation_path}: section body changed since the row was made"
        )
    start, end = int(metadata["char_start"]), int(metadata["char_end"])
    if body[start:end] != (row.body or ""):
        raise AnchorVerificationError(
            f"{row.citation_path}: recorded span is not the row body"
        )
    relative_path = row.citation_path.removeprefix(f"{parent_provision.citation_path}/")
    return (start, end, row, relative_path.rsplit("/", 1)[-1], relative_path.count("/"))


def generate_anchors_for_provision(
    provision: ProvisionRecord,
    *,
    confidence: str = CONFIDENCE_LABEL_INFERRED,
    include_intermediate: bool = True,
    min_depth: int = 0,
) -> list[ProvisionAnchor]:
    """Parse ``provision.body`` into a paragraph tree and emit anchors.

    Every emitted anchor is verified (byte-equal + label-at-head) before it is
    returned; a parse that would violate a gate raises rather than emitting a
    bad row.

    ``include_intermediate`` also emits ancestor paragraphs (``(d)``, ``(d)(6)``)
    so intermediate citation paths resolve, not only the deepest leaves.
    """
    if is_span_row(provision):
        raise ValueError(
            f"provision {provision.citation_path!r} is a span of "
            f"{(provision.metadata or {}).get('assertion_frontier')!r}; anchor that "
            "section instead"
        )
    body = provision.body or ""
    parent_id = provision.id
    if not parent_id:
        raise ValueError(
            f"provision {provision.citation_path!r} has no id; cannot anchor"
        )
    parent_path = provision.citation_path
    parent_hash = body_sha256(body)

    heads = _scan_heads(body)
    roots = _build_tree(body, heads)

    anchors: list[ProvisionAnchor] = []
    ordinal = 0

    def _emit(node: _Node, chain: list[str]) -> None:
        nonlocal ordinal
        path = _node_citation_path(parent_path, chain)
        end = node.end if node.end is not None else len(body)
        text = body[node.offset : end]
        if (include_intermediate or not node.children) and node.depth >= min_depth:
            anchor = ProvisionAnchor(
                citation_path=path,
                parent_provision_id=str(parent_id),
                parent_citation_path=parent_path,
                char_start=node.offset,
                char_end=end,
                text=text,
                label=node.token,
                depth=node.depth,
                confidence=confidence,
                parent_body_sha256=parent_hash,
                jurisdiction=provision.jurisdiction,
                document_class=provision.document_class,
                version=provision.version,
                ordinal=ordinal,
            )
            verify_anchor(anchor, body)
            anchors.append(anchor)
            ordinal += 1
        for child in node.children:
            _emit(child, [*chain, child.token])

    for root in roots:
        _emit(root, [root.token])

    # Hard invariant: the leaf path is the stable PRIMARY KEY, so no two anchors
    # may share a citation path. A collision means the paragraph parse is
    # ambiguous at that node; fail loudly rather than emit rows the DB would
    # reject (or, worse, silently dedupe).
    counts = Counter(a.citation_path for a in anchors)
    collisions = sorted(path for path, count in counts.items() if count > 1)
    if collisions:
        raise AnchorVerificationError(
            f"{parent_path}: duplicate anchor citation paths "
            f"(ambiguous paragraph parse): {collisions[:5]}"
        )
    return anchors


def generate_asserted_descendant_anchors(
    parent_provision: ProvisionRecord,
    descendants: Iterable[ProvisionRecord],
) -> list[ProvisionAnchor]:
    """Anchor publisher-identified descendants inside an asserted parent body.

    The descendant records must carry source identifiers below the parent's
    source identifier. Their normalized heading/body text mechanically locates
    the publisher-asserted node in the parent body, so the resulting spans are
    ``machine_asserted`` rather than typography-inferred.
    """
    body = parent_provision.body or ""
    parent_id = parent_provision.id
    parent_source_id = parent_provision.source_id
    if not parent_id:
        raise ValueError(
            f"parent provision {parent_provision.citation_path!r} has no id"
        )
    if not parent_source_id:
        raise ValueError(
            f"parent provision {parent_provision.citation_path!r} has no source id"
        )

    path_prefix = f"{parent_provision.citation_path}/"
    source_prefix = f"{parent_source_id}/"
    parent_hash = body_sha256(body)
    located: list[tuple[int, int, ProvisionRecord, str, int]] = []
    for descendant in descendants:
        if not descendant.citation_path.startswith(path_prefix):
            raise ValueError(
                f"{descendant.citation_path!r} is not below "
                f"{parent_provision.citation_path!r}"
            )
        if is_span_row(descendant):
            # The publisher-confirmed span is recorded on the row; it shares the
            # section's source id, so the source-id rule below does not apply.
            located.append(_span_row_anchor(parent_provision, descendant))
            continue
        if not descendant.source_id or not descendant.source_id.startswith(
            source_prefix
        ):
            raise ValueError(
                f"{descendant.citation_path}: source id "
                f"{descendant.source_id!r} is not below {parent_source_id!r}"
            )

        relative_path = descendant.citation_path.removeprefix(path_prefix)
        label = relative_path.rsplit("/", 1)[-1]
        parts = [f"({label})"]
        if descendant.heading:
            parts.append(descendant.heading)
        if descendant.body:
            parts.append(descendant.body)
        expected_text = re.sub(r"\s+", " ", " ".join(parts)).strip()
        start = body.find(expected_text)
        if start < 0:
            raise AnchorVerificationError(
                f"{descendant.citation_path}: asserted text not found in "
                f"{parent_provision.citation_path}"
            )
        if body.find(expected_text, start + 1) >= 0:
            raise AnchorVerificationError(
                f"{descendant.citation_path}: asserted text is ambiguous in "
                f"{parent_provision.citation_path}"
            )
        end = start + len(expected_text)
        depth = relative_path.count("/")
        located.append((start, end, descendant, label, depth))

    located.sort(key=lambda row: (row[0], -row[1], row[2].citation_path))
    anchors: list[ProvisionAnchor] = []
    for ordinal, (start, end, descendant, label, depth) in enumerate(located):
        anchor = ProvisionAnchor(
            citation_path=descendant.citation_path,
            parent_provision_id=str(parent_id),
            parent_citation_path=parent_provision.citation_path,
            char_start=start,
            char_end=end,
            text=body[start:end],
            label=label,
            depth=depth,
            confidence=CONFIDENCE_MACHINE_ASSERTED,
            parent_body_sha256=parent_hash,
            jurisdiction=parent_provision.jurisdiction,
            document_class=parent_provision.document_class,
            version=parent_provision.version,
            ordinal=ordinal,
            metadata={
                "source_id": descendant.source_id,
                "source_kind": descendant.kind,
            },
        )
        verify_anchor(anchor, body)
        anchors.append(anchor)
    return anchors


def anchor_for_stored_leaf(
    leaf_provision: ProvisionRecord,
    *,
    label_offset: int | None = None,
) -> ProvisionAnchor:
    """Build a single anchor for a leaf that is *already stored* as a provision.

    Used for block-grained sources (state manuals/regs) where the publisher's
    asserted frontier already has the leaf as its own row, but a consumer cites
    it by its *printed label* path (e.g. ``.../365/180/A``) rather than the
    stored slug. The anchor spans the printed-label paragraph inside the stored
    body so the label-keyed path resolves, and is marked ``machine_asserted``
    (the boundary is the publisher's, not inferred).

    ``label_offset`` overrides where the label starts (defaults to the first
    ``(<last-segment>)`` occurrence in the body, skipping any boilerplate
    prefix).
    """
    body = leaf_provision.body or ""
    parent_id = leaf_provision.id
    if not parent_id:
        raise ValueError(
            f"leaf provision {leaf_provision.citation_path!r} has no id"
        )
    label = leaf_provision.citation_path.rsplit("/", 1)[-1]
    needle = f"({label})"
    if label_offset is None:
        label_offset = body.find(needle)
    if label_offset < 0:
        raise AnchorVerificationError(
            f"{leaf_provision.citation_path}: printed label {needle} not found "
            f"in stored body"
        )
    text = body[label_offset:].rstrip()
    end = label_offset + len(text)
    anchor = ProvisionAnchor(
        citation_path=leaf_provision.citation_path,
        parent_provision_id=str(parent_id),
        parent_citation_path=leaf_provision.citation_path,
        char_start=label_offset,
        char_end=end,
        text=text,
        label=label,
        depth=0,
        confidence=CONFIDENCE_MACHINE_ASSERTED,
        parent_body_sha256=body_sha256(body),
        jurisdiction=leaf_provision.jurisdiction,
        document_class=leaf_provision.document_class,
        version=leaf_provision.version,
        ordinal=0,
    )
    verify_anchor(anchor, body)
    return anchor


def _scan_inline_numbered_run(text: str, base_offset: int) -> list[tuple[int, str]]:
    """Find a run-in numbered list ``(1) … (2) … (3)`` inside ``text``.

    Returns ``[(offset_in_parent, token), …]`` only if the numerals form a
    contiguous ``1, 2, 3, …`` sequence (a genuine enumeration, not a stray
    cross-reference). ``base_offset`` is added so offsets are parent-relative.
    Conservative by design: a broken sequence yields ``[]`` so we never mint
    leaves from ambiguous typography.
    """
    hits = [
        (m.start(), m.group(1))
        for m in re.finditer(r"\((\d{1,3})\)", text)
    ]
    if not hits:
        return []
    run: list[tuple[int, str]] = []
    expected = 1
    for offset, token in hits:
        if int(token) == expected:
            run.append((base_offset + offset, token))
            expected += 1
        else:
            break
    # Require at least two items to call it a list.
    return run if len(run) >= 2 else []


def generate_stored_leaf_anchors(
    leaf_provision: ProvisionRecord,
    *,
    label_offset: int | None = None,
    include_inline_children: bool = True,
) -> list[ProvisionAnchor]:
    """Anchor a stored block leaf plus any run-in numbered children.

    The stored leaf (e.g. ``.../365/180/A``) is emitted ``machine_asserted``
    (publisher boundary). If its body contains a contiguous run-in numbered
    list — ``(A) … eligible: (1) … (2) … (3) …`` — each item is additionally
    emitted as a ``label_inferred`` child (``.../365/180/A/1``), so a consumer
    citing the sub-item resolves. Each child spans from its ``(n)`` label to the
    next item (last runs to end-of-leaf). Every anchor is verified.
    """
    leaf = anchor_for_stored_leaf(leaf_provision, label_offset=label_offset)
    anchors = [leaf]
    if not include_inline_children:
        return anchors
    body = leaf_provision.body or ""
    run = _scan_inline_numbered_run(leaf.text, base_offset=leaf.char_start)
    if not run:
        return anchors
    parent_hash = body_sha256(body)
    for i, (offset, token) in enumerate(run):
        end = run[i + 1][0] if i + 1 < len(run) else leaf.char_end
        # Trim trailing whitespace / separators.
        while end > offset and body[end - 1] in "\n\r\t ;,":
            end -= 1
        child = ProvisionAnchor(
            citation_path=f"{leaf.citation_path}/{token}",
            parent_provision_id=leaf.parent_provision_id,
            parent_citation_path=leaf.parent_citation_path,
            char_start=offset,
            char_end=end,
            text=body[offset:end],
            label=token,
            depth=1,
            confidence=CONFIDENCE_LABEL_INFERRED,
            parent_body_sha256=parent_hash,
            jurisdiction=leaf_provision.jurisdiction,
            document_class=leaf_provision.document_class,
            version=leaf_provision.version,
            ordinal=i + 1,
        )
        verify_anchor(child, body)
        anchors.append(child)
    return anchors


def generate_anchors(
    provisions: Iterable[ProvisionRecord],
    *,
    target_citation_paths: Sequence[str] | None = None,
    confidence: str = CONFIDENCE_LABEL_INFERRED,
) -> list[ProvisionAnchor]:
    """Generate anchors for one or more asserted provisions.

    If ``target_citation_paths`` is given, only those provisions are parsed
    (and each must have a non-empty body). Provisions with empty bodies are
    skipped (nothing to anchor).
    """
    wanted = set(target_citation_paths) if target_citation_paths is not None else None
    out: list[ProvisionAnchor] = []
    for provision in provisions:
        if wanted is not None and provision.citation_path not in wanted:
            continue
        if not (provision.body or "").strip():
            continue
        if is_span_row(provision) and wanted is None:
            # A span of its section: the section's own parse covers it.
            continue
        out.extend(
            generate_anchors_for_provision(provision, confidence=confidence)
        )
    return out


# --------------------------------------------------------------------------- #
# Resolver                                                                        #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class AnchorResolution:
    """A resolved citation path → (provision id, leaf path, span)."""

    citation_path: str
    provision_id: str
    parent_citation_path: str
    span: tuple[int, int]
    match: str  # "exact" | "descendant" | "ancestor"
    anchor: ProvisionAnchor

    @property
    def text(self) -> str:
        return self.anchor.text


class AnchorResolver:
    """Resolve a citation path to ``(provision_id, span)`` over an anchor set.

    Fallback semantics (documented in ``docs/provision-anchors.md``):

    * **exact** — a leaf whose path equals the query. Preferred.
    * **descendant** — no exact leaf, but the query is an *ancestor* of stored
      leaves (e.g. query ``.../273/9/d`` when only ``.../d/6/iii`` was drafted).
      Resolves to the minimal span covering all matching descendants.
    * **ancestor** — no exact or descendant match, but a *prefix* of the query
      is a stored leaf (e.g. query ``.../d/6/iii/A`` drilling below the drafted
      frontier). Resolves to the deepest stored ancestor's span.

    A path that matches nothing returns ``None``.
    """

    def __init__(self, anchors: Iterable[ProvisionAnchor]) -> None:
        self._by_path: dict[str, ProvisionAnchor] = {}
        for anchor in anchors:
            # Last write wins is fine: identical paths must have identical spans
            # from a deterministic generator.
            self._by_path[anchor.citation_path] = anchor

    def __len__(self) -> int:
        return len(self._by_path)

    def paths(self) -> frozenset[str]:
        return frozenset(self._by_path)

    def resolve(self, citation_path: str) -> AnchorResolution | None:
        exact = self._by_path.get(citation_path)
        if exact is not None:
            return AnchorResolution(
                citation_path=citation_path,
                provision_id=exact.parent_provision_id,
                parent_citation_path=exact.parent_citation_path,
                span=exact.span,
                match="exact",
                anchor=exact,
            )

        prefix = citation_path + "/"
        descendants = [
            anchor
            for path, anchor in self._by_path.items()
            if path.startswith(prefix)
        ]
        if descendants:
            # Descendants exist, so the query is an ancestor of drafted leaves —
            # it is NOT a below-frontier drill, so the ancestor fallback does not
            # apply (mirrors the SQL RPC's `NOT EXISTS (descendant)` guard). A
            # shared span is only well defined when they all live in one parent
            # provision; otherwise the query is ambiguous and resolves to nothing.
            provision_ids = {a.parent_provision_id for a in descendants}
            if len(provision_ids) == 1:
                start = min(a.char_start for a in descendants)
                end = max(a.char_end for a in descendants)
                covering = min(descendants, key=lambda a: (a.char_start, -a.char_end))
                return AnchorResolution(
                    citation_path=citation_path,
                    provision_id=covering.parent_provision_id,
                    parent_citation_path=covering.parent_citation_path,
                    span=(start, end),
                    match="descendant",
                    anchor=covering,
                )
            return None

        # Ancestor fallback: walk up the query path looking for a stored leaf.
        # Only reached when the query has no descendants (a below-frontier drill).
        segments = citation_path.split("/")
        for cut in range(len(segments) - 1, 0, -1):
            candidate = "/".join(segments[:cut])
            anchor = self._by_path.get(candidate)
            if anchor is not None:
                return AnchorResolution(
                    citation_path=citation_path,
                    provision_id=anchor.parent_provision_id,
                    parent_citation_path=anchor.parent_citation_path,
                    span=anchor.span,
                    match="ancestor",
                    anchor=anchor,
                )
        return None


# --------------------------------------------------------------------------- #
# JSONL I/O                                                                       #
# --------------------------------------------------------------------------- #


def load_anchors(path: str | Path) -> tuple[ProvisionAnchor, ...]:
    """Read an anchors JSONL artifact (mirrors ``load_provisions``)."""
    p = Path(path)
    if not p.exists():
        return ()
    anchors: list[ProvisionAnchor] = []
    for line in p.read_text().splitlines():
        if not line.strip():
            continue
        anchors.append(ProvisionAnchor.from_mapping(json.loads(line)))
    return tuple(anchors)


def write_anchors_jsonl(
    path: str | Path, anchors: Iterable[ProvisionAnchor]
) -> int:
    """Write anchors as JSONL, one row per line, keys sorted for stable diffs."""
    rows = list(anchors)
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = "\n".join(
        json.dumps(anchor.to_mapping(), sort_keys=True, ensure_ascii=False)
        for anchor in rows
    )
    output_path.write_text(payload + ("\n" if rows else ""))
    return len(rows)


def verify_anchors_against_provisions(
    anchors: Iterable[ProvisionAnchor],
    provisions: Iterable[ProvisionRecord],
) -> None:
    """Re-run both mechanical gates for every anchor against its parent body.

    Also checks the parent-body hash matches (staleness guard): if a parent's
    body changed since generation, the anchor must be rebuilt, not trusted.
    """
    by_id = {p.id: p for p in provisions if p.id}
    by_path = {p.citation_path: p for p in provisions}
    for anchor in anchors:
        parent = by_id.get(anchor.parent_provision_id) or by_path.get(
            anchor.parent_citation_path
        )
        if parent is None:
            raise AnchorVerificationError(
                f"{anchor.citation_path}: parent provision "
                f"{anchor.parent_citation_path} not found for verification"
            )
        body = parent.body or ""
        verify_anchor(anchor, body)
        if anchor.parent_body_sha256 and anchor.parent_body_sha256 != body_sha256(
            body
        ):
            raise AnchorVerificationError(
                f"{anchor.citation_path}: parent body hash drifted; rebuild "
                f"anchors (stored {anchor.parent_body_sha256[:12]}, now "
                f"{body_sha256(body)[:12]})"
            )


def anchor_to_supabase_row(anchor: ProvisionAnchor) -> dict[str, Any]:
    """Serialize an anchor to a ``corpus.provision_anchors`` REST upsert row.

    The JSONL artifact keeps the clean field name ``text``; the DB column is
    ``anchor_text`` (``text`` is a Postgres type keyword). Rename at the DB
    boundary so the upsert payload matches the DDL exactly. ``metadata`` is jsonb
    and passes through; every other field maps 1:1.
    """
    row = anchor.to_mapping()
    row["anchor_text"] = row.pop("text")
    return row
