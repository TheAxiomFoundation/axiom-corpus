"""South Carolina retains exactly the listed pages it reached, including failed loads."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import pytest
import requests
from hypothesis import example, given, settings
from hypothesis import strategies as st

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.coverage import ProvisionCoverageReport
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.state_adapters.south_carolina import (
    SOUTH_CAROLINA_SOURCE_FORMAT,
    extract_south_carolina_code,
)
from axiom_corpus.corpus.states import StateStatuteExtractReport
from axiom_corpus.corpus.supabase import deterministic_provision_id


def _expected_sc_provision(item, version, ordinal):
    """Full record for a successful synthetic page, independent of the extractor."""
    meta = item.metadata
    title = meta["title"]
    parent = None
    label = f"S.C. Code Title {title}"
    source_id = f"title-{title}"
    identifiers = {"south_carolina:title": title}
    if "chapter" in meta:
        parent = f"us-sc/statute/title-{title}"
        label += f", Chapter {meta['chapter']}"
        source_id += f"-chapter-{meta['chapter']}"
        identifiers["south_carolina:chapter"] = meta["chapter"]
    if "section" in meta:
        parent += f"/chapter-{meta['chapter']}"
        label = f"S.C. Code Section {meta['section']}"
        source_id = f"section-{meta['section']}"
        identifiers["south_carolina:section"] = meta["section"]
    return ProvisionRecord(
        jurisdiction="us-sc",
        document_class="statute",
        version=version,
        citation_path=item.citation_path,
        id=deterministic_provision_id(item.citation_path, version),
        parent_citation_path=parent,
        parent_id=deterministic_provision_id(parent, version) if parent else None,
        ordinal=ordinal,
        level=len(identifiers) - 1,
        kind=meta["kind"],
        identifiers=identifiers,
        metadata=meta,
        heading="Example",
        body="Text." if "section" in meta else None,
        citation_label=label,
        legal_identifier=label,
        source_id=source_id,
        source_url=item.source_url,
        source_path=item.source_path,
        source_format=item.source_format,
        source_as_of="2026-05-09",
        expression_date="2026-05-09",
    )


@settings(max_examples=60, deadline=None)
@example(titles=[{2: None, 1: None}, {1: None}], only_chapter=None, limit=None)
@example(titles=[{2: None}, {1: None}], only_chapter=1, limit=1)
@example(titles=[{1: requests.Timeout}], only_chapter=None, limit=None)
@example(titles=[ValueError, {}, {1: None}], only_chapter=None, limit=None)
@example(titles=[requests.Timeout, {1: None}], only_chapter=1, limit=None)
@example(
    titles=[{1: requests.Timeout, 2: None, 3: ValueError}, ValueError], only_chapter=None, limit=1
)
@example(titles=[{}, {1: None}, {1: ValueError, 2: None}], only_chapter=1, limit=None)
@given(
    titles=st.one_of(
        st.lists(st.dictionaries(st.integers(1, 3), st.none(), min_size=1), min_size=1, max_size=5),
        st.lists(
            st.one_of(
                st.dictionaries(
                    st.integers(1, 3), st.sampled_from([None, ValueError, requests.Timeout])
                ),
                st.sampled_from([ValueError, requests.Timeout]),
            ),
            min_size=1,
            max_size=5,
        ),
    ),
    only_chapter=st.one_of(st.none(), st.integers(1, 3)),
    limit=st.one_of(st.none(), st.integers(1, 6)),
)
def test_south_carolina_listing_coverage(titles, only_chapter, limit):
    # Each title is a load exception or a map of chapter numbers to load outcomes.
    version = "2026-05-09"
    if only_chapter or limit:
        version += "-us-sc"
    if only_chapter:
        version += f"-chapter-{only_chapter}"
    if limit:
        version += f"-limit-{limit}"
    base = "https://example.test/code/"
    prefix = f"sources/us-sc/statute/{version}/{SOUTH_CAROLINA_SOURCE_FORMAT}"
    master = "".join(
        f'<a href="/code/title{t}.php">Title {t}</a> - Example<br>'
        for t in range(1, len(titles) + 1)
    ).encode()
    master_key = f"{prefix}/statmast.html"
    sources = {master_key: master}
    responses = {base + "statmast.php": Mock(content=master)}
    items, records, gaps, errors = [], [], [], []
    sections = 0
    for t, chapters in enumerate(titles, 1):
        if sections == limit:
            break
        url = f"{base}title{t}.php"
        title = SourceInventoryItem(
            f"us-sc/statute/title-{t}",
            url,
            master_key,
            SOUTH_CAROLINA_SOURCE_FORMAT,
            hashlib.sha256(master).hexdigest(),
            {"kind": "title", "title": str(t)},
        )
        if not isinstance(chapters, dict):
            responses[url] = chapters("offline")
            errors.append(f"title {t}: offline")
            items.append(title)
            gaps.append(title.citation_path)
            continue

        # Repeat the links. Ordinals count unique chapters before filtering.
        listing = "".join(
            f'<p>CHAPTER {c} - Example <a href="/code/t{t:02d}c{c:03d}.php">HTML</a></p>'
            for c in chapters
        )
        page = f"<html>{listing}{listing}</html>".encode()
        key = f"{prefix}/title-{t}.html"
        sources[key] = page
        responses[url] = Mock(content=page)
        title = replace(title, source_path=key, sha256=hashlib.sha256(page).hexdigest())
        if not chapters or (only_chapter and only_chapter not in chapters):
            errors.append(f"title {t}: no chapters selected")
            if only_chapter is None:
                items.append(title)
                gaps.append(title.citation_path)
            continue

        title = replace(
            title,
            metadata={
                **title.metadata,
                "index_source_path": master_key,
                "index_sha256": hashlib.sha256(master).hexdigest(),
            },
        )
        items.append(title)
        records.append(_expected_sc_provision(title, version, t))
        for ordinal, (c, failure) in enumerate(chapters.items(), 1):
            if sections == limit or (only_chapter and c != only_chapter):
                continue
            url = f"{base}t{t:02d}c{c:03d}.php"
            chapter = replace(
                title,
                citation_path=f"{title.citation_path}/chapter-{c}",
                source_url=url,
                metadata={"kind": "chapter", "title": str(t), "chapter": str(c)},
            )
            if failure:
                responses[url] = failure("offline")
                errors.append(f"title {t} chapter {c}: offline")
                items.append(chapter)
                gaps.append(chapter.citation_path)
                continue
            numbers = [f"{t}-{c}-10", f"{t}-{c}-20"]
            body = "".join(f"<p>SECTION {n}. Example</p><p>Text.</p>" for n in numbers).encode()
            key = f"{prefix}/title-{t}/chapter-{c}.html"
            sources[key] = body
            responses[url] = Mock(content=body)
            chapter = replace(chapter, source_path=key, sha256=hashlib.sha256(body).hexdigest())
            items.append(chapter)
            records.append(_expected_sc_provision(chapter, version, ordinal))
            for index, number in enumerate(numbers, 1):
                if sections == limit:
                    break
                section = replace(
                    chapter,
                    citation_path=f"us-sc/statute/{number}",
                    metadata={**chapter.metadata, "kind": "section", "section": number},
                )
                items.append(section)
                records.append(_expected_sc_provision(section, version, index))
                sections += 1

    with (
        TemporaryDirectory() as tmp,
        patch.object(requests.Session, "get", side_effect=responses.values()) as get,
    ):
        store = CorpusArtifactStore(Path(tmp))
        options = {
            "version": "2026-05-09",
            "base_url": base,
            "only_chapter": only_chapter,
            "limit": limit,
            "request_attempts": 1,
            "request_delay_seconds": 0,
        }
        if not records:
            with pytest.raises(ValueError) as exc:
                extract_south_carolina_code(store, **options)
            assert str(exc.value) == "no South Carolina provisions extracted: " + "; ".join(errors)
            assert [call.args[0] for call in get.call_args_list] == list(responses)
            return
        report = extract_south_carolina_code(store, **options)
        assert [call.args[0] for call in get.call_args_list] == list(responses)
        assert {
            str(p.relative_to(store.root)): p.read_bytes()
            for p in (store.root / "sources").rglob("*")
            if p.is_file()
        } == sources
        assert json.loads(report.inventory_path.read_bytes()) == {
            "items": [i.to_mapping() for i in items]
        }
        assert [json.loads(line) for line in report.provisions_path.read_bytes().splitlines()] == [
            record.to_mapping() for record in records
        ]
        coverage = ProvisionCoverageReport(
            "us-sc",
            "statute",
            version,
            len(items),
            len(records),
            len(records),
            tuple(sorted(gaps)),
            (),
        )
        assert json.loads(report.coverage_path.read_bytes()) == coverage.to_mapping()
        assert report == StateStatuteExtractReport(
            jurisdiction="us-sc",
            title_count=sum(r.kind == "title" for r in records),
            container_count=sum(r.kind == "chapter" for r in records),
            section_count=sections,
            provisions_written=len(records),
            inventory_path=store.inventory_path("us-sc", "statute", version),
            provisions_path=store.provisions_path("us-sc", "statute", version),
            coverage_path=store.coverage_path("us-sc", "statute", version),
            coverage=coverage,
            source_paths=tuple(store.root / path for path in sources),
            skipped_source_count=len(errors),
            errors=tuple(errors),
        )


@pytest.mark.parametrize("with_overlay", [False, True])
def test_south_carolina_no_provisions_includes_errors(tmp_path, with_overlay):
    master = b'<a href="/code/title1.php">Title 1</a> - One<br><a href="/code/title2.php">Title 2</a> - Two'
    responses = [Mock(content=master), ValueError("missing"), Mock(content=b"<html></html>")]
    options = {}
    message = "no South Carolina provisions extracted"
    if with_overlay:
        overlay = (
            b"<p>(A1, R1, H1)</p>"
            b"<p>SECTION 1. Section 1-1-10 of the S.C. Code is amended by adding:</p>"
            b"<p>Example.</p>"
        )
        responses.insert(0, Mock(content=overlay))
        options = {"session_law_url": "https://example.test/act", "session_law_section": "1-1-10"}
        message = "South Carolina session-law overlay targets were not extracted: 1-1-10"
    with (
        patch.object(requests.Session, "get", side_effect=responses),
        pytest.raises(ValueError) as exc,
    ):
        extract_south_carolina_code(
            CorpusArtifactStore(tmp_path), version="v1", request_delay_seconds=0, **options
        )
    assert str(exc.value) == f"{message}: title 1: missing; title 2: no chapters selected"
