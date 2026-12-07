"""Roll the LIHEAP state-plan manifests forward one fiscal year.

Each new manifest copies the previous year's manifest for the same jurisdiction
(extraction settings, metadata) and changes only what the fiscal year changes:
the URL, title, source_id, citation path, expression date and report period.
The new URL is the one the ACF LIHEAP Clearinghouse index links; a plan that is
posted but not yet linked (found by the source watcher's next-year probe) is
taken from the plain URL pattern after a HEAD check returns 200.

    uv run python scripts/roll_liheap_state_plan_manifests.py --fiscal-year 2027 \
        --version 2026-12-06-liheap-plan-fy2027

Primary official source: https://liheapch.acf.gov/stateplans.htm. TLS verification
stays on; the server omits its intermediate, so the CA bundle is certifi plus
data/certs/entrust-dv-tls-issuing-rsa-ca-2.pem.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import html
import re
import sys
import tempfile
from pathlib import Path

import certifi
import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
INDEX = "https://liheapch.acf.gov/stateplans.htm"
BASE = "https://liheapch.acf.gov"
INTERMEDIATE = ROOT / "data" / "certs" / "entrust-dv-tls-issuing-rsa-ca-2.pem"
USER_AGENT = "axiom-corpus/0.1 (source discovery)"


def ca_bundle() -> str:
    with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as handle:
        handle.write(Path(certifi.where()).read_text() + "\n" + INTERMEDIATE.read_text())
    return handle.name


def listed_plans(fy: int, bundle: str) -> dict[str, tuple[str, str]]:
    resp = requests.get(INDEX, headers={"User-Agent": USER_AGENT}, timeout=60, verify=bundle)
    resp.raise_for_status()
    plans: dict[str, tuple[str, str]] = {}
    for href, text in re.findall(r'href="([^"]+)"[^>]*>(.*?)</a>', resp.text, re.S):
        match = re.search(rf"/docs/{fy}/state-plans/([A-Z]{{2}})_Plan_{fy}\.pdf$", href)
        if match and match.group(1) not in plans:
            name = re.sub(r"<[^>]+>", "", html.unescape(text)).strip()
            plans[match.group(1)] = (name, href if href.startswith("http") else BASE + href)
    return plans


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--fiscal-year", type=int, required=True)
    parser.add_argument("--version", required=True, help="scope version for the new manifests")
    parser.add_argument("--source-as-of", default=dt.date.today().isoformat())
    args = parser.parse_args()
    fy, prior = args.fiscal_year, args.fiscal_year - 1
    bundle = ca_bundle()
    listed = listed_plans(fy, bundle)
    written, missing = [], []
    for prior_path in sorted((ROOT / "manifests").glob(f"us-*-liheap-state-plan-fy{prior}.yaml")):
        old = yaml.safe_load(prior_path.read_text())
        (doc,) = old["documents"]
        jur = doc["jurisdiction"]
        code = jur.removeprefix("us-").upper()
        if code in listed:
            _, url = listed[code]
            discovered = f"manual-review:source-watch; index {INDEX}"
        else:
            url = f"{BASE}/docs/{fy}/state-plans/{code}_Plan_{fy}.pdf"
            head = requests.head(url, headers={"User-Agent": USER_AGENT}, timeout=60, verify=bundle)
            if head.status_code != 200 or "pdf" not in head.headers.get("content-type", ""):
                missing.append((jur, head.status_code))
                continue
            discovered = f"source-watch next-year probe (HTTP 200, {args.source_as_of}); not yet linked from {INDEX}"
        new = copy.deepcopy(doc)
        name = doc["title"].split(" LIHEAP Detailed Model Plan")[0]
        new.update(
            {
                "source_id": f"{jur}-acf-liheap-plan-fy{fy}",
                "title": f"{name} LIHEAP Detailed Model Plan, FY {fy}",
                "source_url": url,
                "source_as_of": args.source_as_of,
                "expression_date": f"{prior}-10-01",
                "citation_path": f"{jur}/policy/acf/liheap-plan/fy{fy}",
            }
        )
        new["metadata"].update(
            {
                "fiscal_year": str(fy),
                "report_period": f"{prior}-10-01 to {fy}-09-30",
                "discovered_via": discovered,
                "prior_fiscal_year_manifest": prior_path.relative_to(ROOT).as_posix(),
            }
        )
        out = ROOT / "manifests" / f"{jur}-liheap-state-plan-fy{fy}.yaml"
        out.write_text(
            yaml.safe_dump(
                {"version": args.version, "documents": [new]},
                sort_keys=False,
                allow_unicode=True,
                width=120,
            )
        )
        written.append(out.name)
    print(f"wrote {len(written)} manifests; not published: {missing}")
    return 0 if written else 1


if __name__ == "__main__":
    sys.exit(main())
