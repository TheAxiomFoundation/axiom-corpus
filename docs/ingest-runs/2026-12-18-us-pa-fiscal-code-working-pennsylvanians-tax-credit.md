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

The signed manifest identifies generator commit `4f2f628ccefe93c4e568b08363ddefd70e13a7e5`.
Use a disposable checkout at that commit for the extraction below. Keep the
generated files in place when switching back to the signed branch head. If
the publisher changes the bytes, stop and review the differences.

```bash
version=2026-12-18-fiscal-code-article-xvi-w2
scope=us-pa/statute/$version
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

## Upload the signed objects

The ingest is already signed. On the signed branch head, use the same shell
with the four generated files in place. If using the exact original files,
restore them under `data/corpus` and set `scope=us-pa/statute/2026-12-18-fiscal-code-article-xvi-w2`
before these checks. Use the trusted ingest public key for the guard.

```bash
uv run axiom-corpus-ingest guard-ingested --base-ref 5745f40f6 --head-ref HEAD
uv run axiom-corpus-ingest corpus verify --changed-since 5745f40f6 --json
```

Confirm that all four entries (source, inventory, provisions and coverage)
match the committed lock. An authorized R2 writer can then run the following.

```bash
uv run axiom-corpus-ingest corpus push "$scope"
uv run axiom-corpus-ingest corpus verify --remote --changed-since 5745f40f6 --json
```

Check that remote verification covers four entries with none missing. Preserve
the generator commit in Git history. Release selection, publication and
activation are separate operations.
