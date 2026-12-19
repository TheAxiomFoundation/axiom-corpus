# DC FY2027 LIHEAP benefit matrix

[DOEE](https://doee.dc.gov/liheap) links the [September 29, 2026 attachment](https://doee.dc.gov/sites/default/files/dc/sites/doee/documents/DC%20DOEE%20-%20FY27%20LIHEAP%20Benefit%20Matrix_9.29.26.docx).
The attachment date identifies the document revision. Keep FY2026 separately.
The FY2027 document and its one text block give two inventory records.
The FY2027 manifest opts into `extraction.docx_run_join: exact` from #1071.
This preserves amounts split across formatting runs in the Word tables.
Default spacing breaks all six Step 1 limits even when citation coverage
is complete. Other documents keep their existing join mode.

The source prints `$140.592` with a period. Preserve that punctuation in the
corpus and confirm the amount with the publisher before numerical use.

## Reproduce from a clean checkout

The signed manifest identifies generator commit `b2f3cde7a4f9f675f3acc68c3859ab6fde45248f`.
Use a disposable checkout at that commit for the extraction below. Keep the
generated files in place when switching back to the signed branch head. If
the publisher changes the bytes, stop and review the differences.

```bash
version=2026-12-18-liheap-benefit-matrix-fy2027
scope=us-dc/policy/$version
uv run axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version "$version" --manifest manifests/us-dc-liheap-benefit-matrix-fy2027.yaml
uv run axiom-corpus-ingest coverage --base data/corpus \
  --source-inventory "data/corpus/inventory/$scope.json" \
  --provisions "data/corpus/provisions/$scope.jsonl" \
  --jurisdiction us-dc --document-class policy --version "$version" --write
uv run python - <<'PY'
import hashlib, json, re, zipfile
from pathlib import Path
from lxml import etree

base = Path("data/corpus")
scope = "us-dc/policy/2026-12-18-liheap-benefit-matrix-fy2027"
source = next((base / "sources" / scope).rglob("*.docx"))
assert hashlib.sha256(source.read_bytes()).hexdigest() == (
    "f4c62df5d9f002ea2016ad26b2c7f7b62014db0da6f7cc78384398c4585ebaca"
), "Publisher file changed. Review the new source before signing."
rows = [json.loads(s) for s in (base / "provisions" / (scope + ".jsonl")).read_text().splitlines()]
assert len(rows) == 2 and rows[1]["citation_path"].endswith("/fy2027/block-1")
body = rows[1]["body"]
with zipfile.ZipFile(source) as z:
    doc = etree.fromstring(z.read("word/document.xml"))
ns = {"w": doc.nsmap["w"]}
_, limits, benefits = doc.findall(".//w:tbl", ns)

def cells(table):
    return [
        ["".join(c.xpath(".//w:t/text()", namespaces=ns)).strip()
         for c in r.findall("w:tc", ns)]
        for r in table.findall("w:tr", ns)
    ]

expected = [x for row in cells(limits) for x in row if x.startswith("$")]
step = body.split("Step 1:", 1)[1].split("Step 2:", 1)[0]
assert len(expected) == 6 and re.findall(r"\$[0-9.,]+", step) == expected
expected_rows = cells(benefits)[1:]
parts = re.split(r"(?=(?:SF|MF) \| [0-9]+ \| [1-4] \|)", body)[1:]
actual_rows = [[v.strip() for v in row.split("|")] for row in parts]
assert len(expected_rows) == 56 and all(len(row) == 13 for row in expected_rows)
assert actual_rows == expected_rows
print("6 Step 1 limits and 728 benefit cells match the source.")
PY
```

## Upload the signed objects

The ingest is already signed. On the signed branch head, use the same shell
with the four generated files in place. If using the exact original files,
restore them under `data/corpus` and set `scope=us-dc/policy/2026-12-18-liheap-benefit-matrix-fy2027`
before these checks. Use the trusted ingest public key for the guard.

```bash
uv run axiom-corpus-ingest guard-ingested --base-ref 43671050c --head-ref HEAD
uv run axiom-corpus-ingest corpus verify --attest --changed-since 43671050c --json
```

Confirm that all four entries (source, inventory, provisions and coverage)
match the committed lock. An authorized R2 writer can then run the following.

```bash
uv run axiom-corpus-ingest corpus push "$scope"
uv run axiom-corpus-ingest corpus verify --remote --changed-since 43671050c --json
```

Check that remote verification covers four entries with none missing. Preserve
the generator commit in Git history. Release selection, publication and
activation are separate operations.
