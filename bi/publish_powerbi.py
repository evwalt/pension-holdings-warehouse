"""Publish a Power BI semantic model and report to a workspace through the Fabric REST API.

Position detail is limited to recent quarters so that the import model stays small.
Quarter totals and filing reconciliation cover every filing.
Set POWERBI_TOKEN and POWERBI_WORKSPACE_ID before running.
"""

import base64
import json
import os
import time
import urllib.error
import urllib.request
import zlib
from datetime import date

import duckdb

from holdings.warehouse import DUCKDB_PATH

FABRIC = "https://api.fabric.microsoft.com/v1"
NAME = "Pension Holdings"
DETAIL_START = date(2021, 6, 30)
TYPES = {"string": "type text", "dateTime": "type date", "double": "type number", "int64": "Int64.Type"}
DETAIL = "select distinct {key} from warehouse.fact_holding where quarter_end >= ?"
TABLES = {
    "fact_holding": (
        ("select quarter_end, security_key, issuer_key, value_usd::double, shares::double "
        "from warehouse.fact_holding where quarter_end >= ?"),
        {"quarter_end": "dateTime", "security_key": "string", "issuer_key": "string",
         "value_usd": "double", "shares": "double"},
    ),
    "dim_security": (
        ("select security_key, cusip, title_of_class from warehouse.dim_security "
        f"where security_key in ({DETAIL.format(key='security_key')})"),
        {"security_key": "string", "cusip": "string", "title_of_class": "string"},
    ),
    "dim_issuer": (
        ("select issuer_key, issuer_name from warehouse.dim_issuer "
        f"where issuer_key in ({DETAIL.format(key='issuer_key')})"),
        {"issuer_key": "string", "issuer_name": "string"},
    ),
    "dim_quarter": (
        "select quarter_end, calendar_year, quarter_number from warehouse.dim_quarter",
        {"quarter_end": "dateTime", "calendar_year": "int64", "quarter_number": "int64"},
    ),
    "quarter_summary": (
        ("select quarter_end, position_count, quarter_value_usd::double, top_10_weight "
        "from warehouse.mart_concentration"),
        {"quarter_end": "dateTime", "position_count": "int64", "quarter_value_usd": "double",
         "top_10_weight": "double"},
    ),
    "filing_reconciliation": (
        ("select accession, filing_date, form, parsed_count, stated_count, reconciliation_status "
        "from warehouse.filing_reconciliation"),
        {"accession": "string", "filing_date": "dateTime", "form": "string", "parsed_count": "int64",
         "stated_count": "int64", "reconciliation_status": "string"},
    ),
}
LATEST = "VAR LatestQuarter = CALCULATE(MAX(fact_holding[quarter_end]), ALL(fact_holding)) RETURN "
AT_LATEST = "CALCULATE([Holding value USD], dim_quarter[quarter_end] = LatestQuarter)"
MEASURES = {
    "fact_holding": [
        ("Holding value USD", "SUM(fact_holding[value_usd])", "$#,0"),
        ("Latest value USD", LATEST + AT_LATEST, "$#,0"),
        ("Latest weight", LATEST + f"DIVIDE({AT_LATEST}, CALCULATE([Holding value USD], "
         "dim_quarter[quarter_end] = LatestQuarter, REMOVEFILTERS(dim_issuer), REMOVEFILTERS(dim_security)))", "0.0%"),
        ("Latest change USD", LATEST + f"{AT_LATEST} - CALCULATE([Holding value USD], "
         "dim_quarter[quarter_end] = EOMONTH(LatestQuarter, -3))", "$#,0;-$#,0"),
    ],
    "quarter_summary": [
        ("Reported value USD", "SUM(quarter_summary[quarter_value_usd])", "$#,0"),
        ("Top 10 weight", "AVERAGE(quarter_summary[top_10_weight])", "0.0%"),
    ],
    "filing_reconciliation": [("Filings", "COUNTROWS(filing_reconciliation)", "0")],
}


def rows(cursor, sql):
    result = cursor.execute(sql, [DETAIL_START] if "?" in sql else []).fetchall()
    return [[v.isoformat() if isinstance(v, date) else v for v in row] for row in result]


def expression(data, columns):
    packer = zlib.compressobj(9, zlib.DEFLATED, -15)
    packed = base64.b64encode(packer.compress(json.dumps(data).encode()) + packer.flush()).decode()
    names = ", ".join(f'"{name}"' for name in columns)
    types = ", ".join(f'{{"{name}", {TYPES[kind]}}}' for name, kind in columns.items())
    return (f'let Source = Table.FromRows(Json.Document(Binary.Decompress(Binary.FromText("{packed}", '
            f"BinaryEncoding.Base64), Compression.Deflate)), {{{names}}}), "
            f'Typed = Table.TransformColumnTypes(Source, {{{types}}}, "en-US") in Typed')


def model():
    with duckdb.connect(os.environ.get("DUCKDB_PATH", DUCKDB_PATH), read_only=True) as cursor:
        tables = [{
            "name": name,
            "columns": [{"name": column, "dataType": kind, "sourceColumn": column, "summarizeBy": "none",
                         **({"formatString": "yyyy-mm-dd"} if kind == "dateTime" else {}),
                         **({"isHidden": True} if column.endswith("_key") else {})}
                        for column, kind in columns.items()],
            "measures": [{"name": title, "expression": dax, "formatString": style}
                         for title, dax, style in MEASURES.get(name, [])],
            "partitions": [{"name": name, "mode": "import",
                            "source": {"type": "m", "expression": expression(rows(cursor, sql), columns)}}],
        } for name, (sql, columns) in TABLES.items()]
    links = [("fact_holding", "dim_quarter", "quarter_end"), ("fact_holding", "dim_security", "security_key"),
             ("fact_holding", "dim_issuer", "issuer_key"), ("quarter_summary", "dim_quarter", "quarter_end")]
    return {"compatibilityLevel": 1567, "model": {
        "culture": "en-US", "defaultPowerBIDataSourceVersion": "powerBI_V3", "tables": tables,
        "relationships": [{"name": f"{many}_{one}", "fromTable": many, "fromColumn": key,
                           "toTable": one, "toColumn": key} for many, one, key in links]}}


def visual(name, kind, title, box, roles, order=None):
    """Return one report visual. Each role maps to (table, field, is_measure) entries."""
    fields = [field for entries in roles.values() for field in entries]
    alias = {table: f"t{i}" for i, table in enumerate(dict.fromkeys(table for table, _, _ in fields))}

    def ref(field):
        table, column, measure = field
        return {"Measure" if measure else "Column": {
            "Expression": {"SourceRef": {"Source": alias[table]}}, "Property": column}}

    query = {"Version": 2, "From": [{"Name": a, "Entity": t, "Type": 0} for t, a in alias.items()],
             "Select": [{**ref(field), "Name": f"{field[0]}.{field[1]}"} for field in fields]}
    if order:
        query["OrderBy"] = [{"Direction": order[1], "Expression": ref(order[0])}]
    x, y, width, height = box
    literal = {"expr": {"Literal": {"Value": f"'{title}'"}}}
    show = {"expr": {"Literal": {"Value": "true"}}}
    config = {"name": name, "layouts": [{"id": 0, "position": {"x": x, "y": y, "z": 0, "width": width, "height": height}}],
              "singleVisual": {"visualType": kind, "projections": {
                  role: [{"queryRef": f"{t}.{c}"} for t, c, _ in entries] for role, entries in roles.items()},
                  "prototypeQuery": query, "drillFilterOtherVisuals": True,
                  "vcObjects": {"title": [{"properties": {"show": show, "text": literal}}]}}}
    return {"x": x, "y": y, "z": 0, "width": width, "height": height, "config": json.dumps(config), "filters": "[]"}


def report():
    quarter = ("dim_quarter", "quarter_end", False)
    issuer = ("dim_issuer", "issuer_name", False)
    value, latest = ("quarter_summary", "Reported value USD", True), ("fact_holding", "Latest value USD", True)
    weight, change = ("fact_holding", "Latest weight", True), ("fact_holding", "Latest change USD", True)
    top10, filings = ("quarter_summary", "Top 10 weight", True), ("filing_reconciliation", "Filings", True)
    status = ("filing_reconciliation", "reconciliation_status", False)
    visuals = [
        visual("latestValue", "card", "Reported value, latest quarter", (20, 20, 400, 120), {"Values": [latest]}),
        visual("latestChange", "card", "Change from prior quarter", (440, 20, 400, 120), {"Values": [change]}),
        visual("filings", "card", "Filings loaded since 1999", (860, 20, 400, 120), {"Values": [filings]}),
        visual("valueTrend", "lineChart", "Reported value by quarter", (20, 155, 620, 265),
               {"Category": [quarter], "Y": [value]}, (quarter, 1)),
        visual("weightTrend", "lineChart", "Weight of the ten largest positions", (660, 155, 600, 265),
               {"Category": [quarter], "Y": [top10]}, (quarter, 1)),
        visual("holdings", "tableEx", "Holdings by issuer, latest quarter", (20, 435, 780, 270),
               {"Values": [issuer, latest, weight, change]}, (latest, 2)),
        visual("reconciliation", "barChart", "Filings by reconciliation result", (820, 435, 440, 270),
               {"Category": [status], "Y": [filings]}, (filings, 2)),
    ]
    return {"config": json.dumps({"version": "5.50", "themeCollection": {}, "activeSectionIndex": 0}),
            "layoutOptimization": 0, "sections": [{
                "name": "overview", "displayName": "Holdings overview", "ordinal": 0, "displayOption": 1,
                "width": 1280, "height": 720, "config": "{}", "filters": "[]", "visualContainers": visuals}]}


def call(method, url, body=None):
    request = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body else None, headers={
        "Authorization": f"Bearer {os.environ['POWERBI_TOKEN']}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            text = response.read()
            return dict(response.headers), json.loads(text) if text else {}
    except urllib.error.HTTPError as error:
        raise SystemExit(f"{method} {url.split('?')[0]}: {error.code} {error.read().decode()[:600]}") from error


def create(kind, parts):
    base = f"{FABRIC}/workspaces/{os.environ['POWERBI_WORKSPACE_ID']}/{kind}"
    definition = {"parts": [{"path": path, "payloadType": "InlineBase64",
                             "payload": base64.b64encode(json.dumps(content).encode()).decode()}
                            for path, content in parts.items()]}
    existing = [item["id"] for item in call("GET", base)[1]["value"] if item["displayName"] == NAME]
    if existing:
        headers, _ = call("POST", f"{base}/{existing[0]}/updateDefinition", {"definition": definition})
    else:
        headers, _ = call("POST", base, {"displayName": NAME, "definition": definition})
    while location := headers.get("Location"):
        time.sleep(3)
        headers, state = call("GET", location)
        if state.get("status") == "Failed":
            raise SystemExit(json.dumps(state)[:800])
        if state.get("status") == "Succeeded":
            break
    return next(item["id"] for item in call("GET", base)[1]["value"] if item["displayName"] == NAME)


def main():
    model_id = create("semanticModels", {"definition.pbism": {"version": "1.0"}, "model.bim": model()})
    print("semantic model", model_id)
    report_id = create("reports", {"definition.pbir": {"version": "1.0", "datasetReference": {"byConnection": {
        "connectionString": None, "pbiServiceModelId": None, "pbiModelVirtualServerName": "sobe_wowvirtualserver",
        "pbiModelDatabaseName": model_id, "name": "EntityDataSource", "connectionType": "pbiServiceXmlaStyleLive"}}},
        "report.json": report()})
    print("report", report_id)


if __name__ == "__main__":
    main()
