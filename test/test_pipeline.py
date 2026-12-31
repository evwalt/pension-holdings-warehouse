import json
import os
import subprocess
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from bi.export import export
from holdings.flow import filing_deadline
from holdings.parser import parse
from holdings.warehouse import ROOT, connect, load

CUSIP = "123456782"
SECOND_CUSIP = "123456790"
ORIGINAL = "0000000001-24-000001"
RESTATE = "0000000001-24-000002"
ADD = "0000000001-24-000003"
NEXT = "0000000001-24-000004"


def filing(accession=ORIGINAL, filed="2024-05-01", reported="2024-03-31", form="13F-HR"):
    return {"accessionNumber": accession, "filingDate": filed, "reportDate": reported, "form": form}


def tab(*lines, header=""):
    return "<TABLE>\t<C>\n" + header + "\n" + "\n".join(lines) + "\n</TABLE>\n"


def fixed(columns, *lines, header="TITLE OF CLASS  CUSIP   VALUE (x$1000)"):
    markers = ""
    for offset in columns:
        markers = markers.ljust(offset) + ("<S>" if not markers else "<C>")
    return f"<TABLE>\n{header}\n{markers}\n" + "\n".join(lines) + "\n</TABLE>\n"


def xml(positions, amendment=None, namespace=False):
    p = "t:" if namespace else ""
    xmlns = ' xmlns:t="urn:synthetic"' if namespace else ""
    summary = (
        f"<tableEntryTotal>{len(positions)}</tableEntryTotal>"
        f"<tableValueTotal>{sum(item[2] for item in positions)}</tableValueTotal>"
    )
    if amendment:
        summary += f"<amendmentType>{amendment}</amendmentType>"
    rows = []
    for issuer, cusip, value in positions:
        fields = {
            "nameOfIssuer": issuer, "titleOfClass": "COM", "cusip": cusip, "value": value,
            "sshPrnamt": 10, "sshPrnamtType": "SH", "investmentDiscretion": "SOLE",
            "Sole": 10, "Shared": 0, "None": 0,
        }
        content = "".join(f"<{p}{key}>{val}</{p}{key}>\n" for key, val in fields.items())
        rows.append(f"<{p}infoTable>\n{content}</{p}infoTable>")
    return f"{summary}\n<XML>\n<{p}informationTable{xmlns}>\n" + "\n".join(rows) + f"\n</{p}informationTable>\n</XML>"


@pytest.mark.parametrize("line", [
    f"Sample Works\tCOM\t{CUSIP}\t61\t100\tSH\t\tSOLE\t\t100",
    f"Sample Works\tCOM\t{CUSIP}\t61\t \t100\t \tSH\t\tSOLE\t\t100",
])
def test_tab_layouts(line):
    data = tab(line, "unreadable position", header="CUSIP\tTITLE OF CLASS")
    result = parse(filing(filed="2006-05-01"), data)
    assert result.rows == [
        (ORIGINAL, 3, "Sample Works", "COM", CUSIP, Decimal(61), Decimal(100),
         "SH", None, "SOLE", "100", None, None, "text_tab")
    ]
    assert result.rejected[0][1:3] == (4, "unreadable position")


def test_compact_fixed_layout():
    columns = [0, 20, 29, 42, 53, 63, 67, 73, 86, 95]
    data = fixed(columns, f"{'Sample Works':20}{'LONGCLASS':9}{CUSIP}    1,250  5,000 SH  SOLE  5,000")
    result = parse(filing(filed="2008-05-01"), data)
    assert not result.rejected
    assert result.rows[0][2:9] == ("Sample Works", "LONGCLASS", CUSIP, 1250, 5000, "SH", None)
    assert result.rows[0][10:13] == ("5,000", None, None)


def test_full_fixed_layout_with_wrapping():
    columns = [0, 19, 38, 49, 60, 69, 73, 78, 89, 96, 105, 114]
    data = fixed(columns,
                 f"{'Sample Works':19}{'COMMON STOCK':19}{CUSIP}    (1.50)   (200) SH PUT SOLE   0  -200  0",
                 " " * 19 + "CLASS A", " " * 19 + "VOTING")
    result = parse(filing(filed="2011-05-01"), data)
    assert not result.rejected
    assert result.rows[0][3:13] == (
        "COMMON STOCK CLASS A VOTING", CUSIP, Decimal("-1.50"), -200, "SH", "PUT", "SOLE", "0", "-200", "0"
    )


def test_vendor_layout_without_voting():
    columns = [0, 20, 31, 44, 55, 66]
    data = fixed(columns, f"{'Sample Works':20}{'COM':11}'{CUSIP}    1,250  5,000  '41",
                 header="Security Name   Security Description   CUSIP Number SUM(MARKETVALB)")
    result = parse(filing(filed="2007-11-01"), data)
    assert not result.rejected
    assert result.rows[0][5:] == (1250, 5000, None, None, None, None, None, None, "text_legacy")


@pytest.mark.parametrize("namespace", [False, True])
def test_xml_layout(namespace):
    result = parse(filing(), xml([("Sample Works", CUSIP, 150)], namespace=namespace))
    assert not result.rejected
    assert result.rows[0][1] == 4
    assert result.rows[0][2:10] == ("Sample Works", "COM", CUSIP, 150, 10, "SH", None, "SOLE")
    assert result.metadata[11] == 1


def test_bad_xml_row_preserves_text():
    result = parse(filing(), xml([("Sample Works", CUSIP, 150)]).replace("<value>150</value>", "<value>?</value>"))
    assert not result.rows
    assert "<value>?</value>" in result.rejected[0][2]


def test_text_summary_unit_can_differ():
    line = f"Sample Works\tCOM\t{CUSIP}\t125\t5000\tSH\t\tSOLE"
    data = "Form 13F Information Table Values Total: 125000\n" + tab(*([line] * 12))
    data = data.replace("125000", "1500000")
    result = parse(filing(filed="2006-05-01"), data)
    assert result.metadata[11] == 1000
    assert result.metadata[14] == 1


def test_late_original():
    quarter = date(2024, 3, 31)
    assert filing_deadline(date(2024, 5, 16), {}) == (quarter, date(2024, 5, 15), "overdue")
    assert filing_deadline(date(2024, 5, 16), {quarter: date(2024, 5, 17)})[-1] == "overdue"
    assert filing_deadline(date(2024, 5, 20), {quarter: date(2024, 5, 16)})[-1] == "filed_late"


def test_offline_synthetic_build(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    raw.mkdir()
    filings = [
        filing(),
        filing(RESTATE, "2024-05-02", form="13F-HR/A"),
        filing(ADD, "2024-05-03", form="13F-HR/A"),
        filing(NEXT, "2024-08-01", "2024-06-30"),
    ]
    (raw / "filings.json").write_text(json.dumps(filings))
    tables = [
        xml([("Sample Works", CUSIP, 150)]),
        xml([("Sample Works", CUSIP, 100), ("Sample Works", CUSIP, 120)], "RESTATEMENT"),
        xml([("Another Works", SECOND_CUSIP, 200)], "NEW HOLDINGS", namespace=True),
        xml([("New Sample Works", CUSIP, 350)]),
    ]
    for record, submission in zip(filings, tables, strict=True):
        (raw / (record["accessionNumber"] + ".txt")).write_text(submission)
    monkeypatch.setenv("DUCKDB_PATH", str(tmp_path / "sample.duckdb"))
    for _ in range(2):
        assert load(raw) == {"filings": 4, "holdings": 5, "quarantine": 0}
    env = dict(os.environ, DBT_SEND_ANONYMOUS_USAGE_STATS="false", DBT_LOG_PATH=str(tmp_path / "logs"))
    dbt = Path(sys.executable).with_name("dbt")
    completed = subprocess.run([str(dbt), "build", "--profiles-dir", ".", "--target-path", str(tmp_path / "target"),
                                "--warn-error"], cwd=ROOT, env=env, capture_output=True, text=True, check=False)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    with connect("duckdb") as cursor:
        assert cursor.execute("select count(*) from raw.holdings").fetchone() == (5,)
        facts = cursor.execute("""
            select quarter_end, cusip, value_usd, source_rows
            from warehouse.fact_holding order by quarter_end, cusip
        """).fetchall()
        assert facts == [
            (date(2024, 3, 31), CUSIP, 220, 2), (date(2024, 3, 31), SECOND_CUSIP, 200, 1),
            (date(2024, 6, 30), CUSIP, 350, 1),
        ]
        history = cursor.execute("select count(*) from warehouse.dim_security where cusip = ?", [CUSIP]).fetchone()
        assert history == (2,)
        changes = cursor.execute("""
            select change_usd from warehouse.mart_holding_change
            where quarter_end = date '2024-06-30' order by cusip
        """).fetchall()
        assert changes == [(130,), (-200,)]
    output = tmp_path / "export"
    export(output)
    assert (output / "fact_holding.csv").read_text().count("\n") == 4


def test_fetch_uses_cached_submission_and_merges_archive(tmp_path, monkeypatch):
    from scripts import fetch

    cached = filing()
    archived = filing(RESTATE, "2024-05-02", form="13F-HR/A")
    fields = {key: [value] for key, value in cached.items()}
    archive = {key: [value] for key, value in archived.items()}
    (tmp_path / "filings.json").write_text(json.dumps([cached]))
    (tmp_path / f"{ORIGINAL}.txt").write_bytes(b"cached")
    calls = []

    def get(url):
        calls.append(url.rsplit("/", 1)[-1])
        responses = {
            f"CIK{fetch.CIK}.json": json.dumps({
                "filings": {"recent": fields, "files": [{"name": "archive.json"}]}
            }).encode(),
            "archive.json": json.dumps(archive).encode(),
            f"{RESTATE}.txt": b"amendment",
        }
        return responses[calls[-1]]

    monkeypatch.setattr(fetch, "get", get)
    assert fetch.fetch(tmp_path) == 2
    assert calls == [f"CIK{fetch.CIK}.json", "archive.json", f"{RESTATE}.txt"]
    assert json.loads((tmp_path / "filings.json").read_text()) == [cached, archived]
    assert (tmp_path / f"{ORIGINAL}.txt").read_bytes() == b"cached"
    assert (tmp_path / f"{RESTATE}.txt").read_bytes() == b"amendment"
