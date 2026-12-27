"""North Carolina's chart MA-3321: monthly Medicaid income limits from April 1, 2026.

The scope is read again from its locked page, and every line of the chart must be there.
"""

import json
from pathlib import Path

from axiom_corpus.corpus.artifacts import CorpusArtifactStore, sha256_bytes
from axiom_corpus.corpus.documents import extract_official_documents

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/corpus"
VERSION = "2026-12-26-medicaid-magi-income-limits"
ROWS = f"provisions/us-nc/manual/{VERSION}.jsonl"
DIGEST = "87dec8d172d6f527f05c2761bf1589818f63e90fa5a53021601daea7d8bd172c"
DOCUMENT = "us-nc/manual/dhb/medicaid/ma-3321"
# Read from a picture of the page: the label, family sizes 1 to 10, each further person. A band
# has its two ends in each cell.
CHART = """\
133% MXP-N 1769 2399 3028 3658 4288 4917 5547 6176 6806 7435 630
196% MPW 2607 3535 4463 5390 6318 7246 8174 9101 10,029 10,957 928
195% MAF-D 2594 3517 4440 5363 6286 7209 8132 9055 9978 10,901 923
194%- 211% MIC-1<1 2581.01- 2807 3499.01- 3806 4417.01- 4804 5335.01- 5803 6254.01- 6802 7172.01- 7800 8090.01- 8799 9009.01- 9798 9927.01- 10,797 10,845.01- 11,795 919.01- 999
194% MIC-N <1 2581 3499 4417 5335 6254 7172 8090 9009 9927 10,845 919
141%- 211% MIC-1 (Age 1-5) 1876.01- 2807 2543.01- 3806 3211.01- 4804 3878.01- 5803 4545.01- 6802 5213.01- 7800 5880.01- 8799 6548.01- 9798 7215.01- 10,797 7882.01- 11,795 668.01- 999
141% MIC-N (Age 1-5) 1876 2543 3211 3878 4545 5213 5880 6548 7215 7882 668
107%- 211% MIC-1 (Age 6-18) 1424.01- 2807 1930.01- 3806 2437.01- 4804 2943.01- 5803 3449.01- 6802 3956.01- 7800 4462.01- 8799 4969.01- 9798 5475.01- 10,797 5982.01- 11,795 507.01- 999
107% MIC-N (Age 6-18) 1424 1930 2437 2943 3449 3956 4462 4969 5475 5982 507
MAF-C/N 434 569 667 744 824 901 975 1036 1096 1169 78
185% TMA 2461 3337 4212 5088 5964 6839 7715 8591 9466 10,342 876
5% Disregard 66.50 90.17 113.83 137.50 161.17 184.83 208.50 232.17 255.83 279.50 22.92
"""


def test_a_reading_of_the_locked_page_gives_the_locked_rows(tmp_path: Path) -> None:
    extract_official_documents(
        CorpusArtifactStore(tmp_path),
        manifest_path=ROOT / "manifests/us-nc-medicaid-magi-income-limits.yaml",
        version=VERSION,
    )
    for base in (tmp_path, CORPUS):
        assert sha256_bytes((base / ROWS).read_bytes()) == DIGEST, base


def test_the_row_holds_the_chart_line_by_line() -> None:
    lines = (CORPUS / ROWS).read_text(encoding="utf-8").split("\n")
    document, chart = (json.loads(line) for line in lines if line)
    assert document["citation_path"] == DOCUMENT
    assert chart["citation_path"] == f"{DOCUMENT}/income-limits"
    assert document["expression_date"] == chart["expression_date"] == "2026-04-01"
    first, head, *table, last = (line for line in chart["body"].split("\n") if line)
    assert first.endswith("Effective: APRIL 1, 2026")
    assert head.split(" | ") == ["", *map(str, range(1, 11)), "Add’l"]
    assert table == CHART.splitlines()
    assert last == "REVISED 4/1/2026"
