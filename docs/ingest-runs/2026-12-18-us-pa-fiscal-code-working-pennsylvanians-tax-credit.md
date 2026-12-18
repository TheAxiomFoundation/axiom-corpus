# Pennsylvania Working Pennsylvanians Tax Credit

The [Fiscal Code](https://www.palegis.us/statutes/unconsolidated/law-information/view-statute?act=176&iFrame=true&sessInd=0&smthLwInd=0&txtType=HTM&yr=1929)
contains Article XVI-W.2 in Act 176 of 1929. The six sections were added by
[Act 45 of 2025](https://www.palegis.us/statutes/unconsolidated/law-information?ActNum=45&SessInd=0&SessYr=2025).
The expression date records the legislature's August 31, 2026 HTML revision.
Section 1606-W.2 gives the applicability language.

The manifest starts after the legislature's section markers to skip the table
of contents and stops before Article XVI-X. Expect a document root and six
sections. The existing Tax Reform Code Article III and HB 416 scopes stay intact.

## Reproduce from a clean checkout

```bash
version=2026-12-18-fiscal-code-article-xvi-w2
scope=us-pa/statute/$version
cmd="uv run axiom-corpus-ingest extract-official-documents --base data/corpus --version $version --manifest manifests/us-pa-fiscal-code-working-pennsylvanians-tax-credit.yaml"
uv run axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version "$version" --manifest manifests/us-pa-fiscal-code-working-pennsylvanians-tax-credit.yaml
uv run axiom-corpus-ingest coverage --base data/corpus \
  --source-inventory "data/corpus/inventory/$scope.json" \
  --provisions "data/corpus/provisions/$scope.jsonl" \
  --jurisdiction us-pa --document-class statute --version "$version" --write
uv run python - <<'PY'
import json, re
from pathlib import Path
from lxml import html

base = Path("data/corpus")
scope = "us-pa/statute/2026-12-18-fiscal-code-article-xvi-w2"
source = next((base / "sources" / scope).rglob("*.html"))
root = html.fromstring(source.read_bytes())
assert root.xpath('//meta[@name="revised"]/@content')[0].startswith("2026-08-31")
records = [json.loads(s) for s in (base / "provisions" / (scope + ".jsonl")).read_text().splitlines()]
assert len(records) == 7
for i, row in enumerate(records[1:], 1):
    number = f"160{i}-W.2"
    marker = f"19290176u{number}s"
    start, = root.xpath('//div[@class="Comment" and text()=$marker]', marker=marker)
    paragraphs = []
    for sibling in start.itersiblings():
        if sibling.get("class") == "Comment":
            break
        if sibling.tag == "p":
            paragraphs.append(sibling.text_content())
    text = " ".join(" ".join(paragraphs).split())
    assert row["citation_path"] == records[0]["citation_path"] + "/section-" + number.lower()
    assert " ".join(row["body"].split()) == text
    assert text.startswith(f"Section {number}. ")
    assert text.endswith(f"({number} added Nov. 12, 2025, P.L.156, No.45)")
    assert len(re.findall(r"Section 160[1-6]-W\.2\.", text)) == 1
print("All six Fiscal Code sections match the source and include their history notes.")
PY
```

## Finish the ingest

Only after review of the source and generated files, run in the same shell
with the authorized ingest signer and R2 writer configured.

```sh
uv run axiom-corpus-ingest sign-ingest-manifest --base data/corpus \
  --jurisdiction us-pa --document-class statute --version "$version" \
  --command "$cmd" --lock --push
uv run axiom-corpus-ingest corpus verify --remote --changed-since 5745f40f6
```

Expect four objects under this scope (source, inventory, provisions and
coverage). Commit the signed manifest and lock together, then run
`guard-ingested` against the branch base with the trusted public key.
Confirm the guard covers the new files. Release selection, publication and
activation are separate operations.
