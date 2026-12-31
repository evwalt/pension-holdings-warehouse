"""Download the SEC filing catalog and cache submission text locally."""

import argparse
import json
import os
import re
import tempfile
import time
import urllib.request
from pathlib import Path

CIK = "0000919079"
RAW = Path(__file__).resolve().parent.parent / "data" / "raw"


def get(url):
    time.sleep(0.15)
    request = urllib.request.Request(url, headers={"User-Agent": os.environ["SEC_USER_AGENT"]})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def write_atomic(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(content)
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def fetch(raw_dir):
    raw_dir = Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    catalog = raw_dir / "filings.json"
    cached = json.loads(catalog.read_text()) if catalog.exists() else []
    filings = {record["accessionNumber"]: record for record in cached}
    submissions = json.loads(get(f"https://data.sec.gov/submissions/CIK{CIK}.json"))["filings"]
    feeds = [submissions["recent"]]
    for archive in submissions["files"]:
        feeds.append(json.loads(get("https://data.sec.gov/submissions/" + archive["name"])))
    fields = ("form", "filingDate", "reportDate", "accessionNumber")
    for feed in feeds:
        for values in zip(*(feed[field] for field in fields), strict=True):
            form, _, _, accession = values
            if form in ("13F-HR", "13F-HR/A"):
                filings[accession] = dict(zip(fields, values, strict=True))
    if any(not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession) for accession in filings):
        raise ValueError("invalid accession in filing catalog")
    for accession in filings:
        target = raw_dir / f"{accession}.txt"
        if not target.exists():
            url = f"https://www.sec.gov/Archives/edgar/data/{int(CIK)}/{accession}.txt"
            write_atomic(target, get(url))
    write_atomic(catalog, json.dumps(list(filings.values()), indent=2).encode())
    return len(filings)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--raw-dir", type=Path, default=RAW)
    print(fetch(cli.parse_args().raw_dir), "filings")
