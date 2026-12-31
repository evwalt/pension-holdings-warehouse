"""Parse submission text without interpreting it as instructions."""

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from statistics import median
from xml.parsers import expat

UNSIGNED = r"(?:\d[\d,]*(?:\.\d+)?|\.\d+)"
NUMBER = rf"(?:[+-]?{UNSIGNED}|\({UNSIGNED}\))"
NUMERIC = re.compile(NUMBER + r"\Z")
TAG = re.compile(r"<(?:[\w.-]+:)?infoTable(?:\s[^<>]*?)?>", re.IGNORECASE)
CUSIP = r"[0-9A-Z*@#]{9}"
POSITION = re.compile(
    rf"(?='?(?P<cusip>{CUSIP})\s+(?P<value>{NUMBER})\s+(?P<shares>{NUMBER})"
    r"(?=\s|$|SH|PRN))"
)
DETAILS = re.compile(
    r"(?:(?P<share_type>SH|PRN)\s*)?(?:(?P<put_call>PUT|CALL)\s*)?"
    r"(?P<discretion>SOLE|DEFINED|OTHER|DFND|OTR|SHARED)(?=\s|$)", re.IGNORECASE
)
THOUSANDS = re.compile(r"\b(?:in thousands|x\s*\$?1,?000|in\s*\$?1,?000)\b", re.IGNORECASE)
XML_FIELDS = ("nameofissuer", "titleofclass", "cusip", "value", "sshprnamt",
              "sshprnamttype", "putcall", "investmentdiscretion", "sole", "shared", "none")


def number(text):
    if not NUMERIC.fullmatch(text):
        raise ValueError("invalid numeric field")
    return Decimal(text.replace(",", "").replace("(", "-").removesuffix(")"))


def row(fields):
    fields = [field.strip() if field is not None else "" for field in fields]
    issuer, title, cusip, value, shares, share_type, put_call, discretion, *votes = fields
    if not issuer or not cusip:
        raise ValueError("missing issuer or CUSIP")
    return [issuer, title or None, cusip.removeprefix("'").upper(), number(value), number(shares),
            share_type.upper() or None, put_call.upper() or None, discretion.upper() or None,
            *(vote or None for vote in votes)]


def tab_row(line):
    fields = line.split("\t")
    # One layout inserts empty spacer columns around the share amount.
    if len(fields) >= 11 and not fields[4].strip() and not fields[6].strip():
        fields = fields[:4] + [fields[5]] + fields[7:]
    if len(fields) < 6:
        raise ValueError("too few tab columns")
    fields.extend([""] * (12 - len(fields)))
    issuer, title, cusip, value, shares, share_type, put_call, discretion, _, *votes = fields
    if len(votes) != 3:
        raise ValueError("unexpected tab columns")
    return row([issuer, title, cusip, value, shares, share_type, put_call, discretion, *votes])


def fixed_row(line, columns, legacy):
    # The SGML markers anchor the class and CUSIP boundaries. Later reports
    # shift these boundaries between filings and sometimes between pages.
    class_start, cusip_start = columns[:2]
    matches = (match for match in POSITION.finditer(line, max(class_start, cusip_start - 14))
               if legacy or DETAILS.match(line[match.end("shares"):].lstrip()))
    match = min(matches, key=lambda item: abs(item.start() - cusip_start), default=None)
    if not match or abs(match.start() - cusip_start) > 14:
        raise ValueError("unreadable fixed-width position")
    tail = line[match.end("shares"):].lstrip()
    title = line[class_start:match.start()].removesuffix("'")
    fields = [line[:class_start].strip().removeprefix("* "), title,
              match["cusip"], match["value"], match["shares"]]
    if legacy:
        return row(fields + [None] * 6)
    details = DETAILS.match(tail)
    remainder = tail[details.end():]
    tokens = list(re.finditer(r"\S+", remainder))
    votes = [None, None, None]
    if len(tokens) >= 3:
        votes = [token.group() for token in tokens[-3:]]
    elif len(tokens) == 1 and details["discretion"].upper() == "SOLE":
        # The compact SOLE layout omits both blank voting columns.
        votes[0] = tokens[0].group()
    elif tokens and len(columns) >= 11:
        offset = len(line) - len(remainder)
        # Match the final digit to the nearest voting column. The original
        # markers give column starts, and the numeric fields are right aligned.
        ends = columns[9:] + [columns[-1] + max(4, columns[-1] - columns[-2])]
        for token in tokens:
            index = min(range(3), key=lambda j: abs(offset + token.end() - ends[j]))
            if votes[index] is not None:
                raise ValueError("ambiguous voting fields")
            votes[index] = token.group()
    elif tokens:
        votes[:len(tokens)] = [token.group() for token in tokens]
    return row(fields + [details["share_type"], details["put_call"], details["discretion"], *votes])


def text_rows(lines):
    rows, rejected, header = [], [], []
    mode = None
    columns = []
    legacy = False
    previous_line = 0
    for line_no, line in enumerate(lines, 1):
        clean = line.strip()
        lower = clean.lower()
        if lower.startswith("<table>"):
            mode = "text_tab" if "<c>" in lower else "header"
            legacy = False
        elif lower.startswith("</table>"):
            mode = None
        elif mode and lower.startswith("<s>"):
            columns = [match.start() for match in re.finditer(r"<c>", line, re.IGNORECASE)]
            mode = "text_legacy" if legacy else "text_fixed"
        elif mode and ("cusip" in lower or "1,000" in lower or "1000" in lower) and re.search(
            r"\b(?:class|security|prn amt|discretion|cusip|description)\b", lower
        ) and not re.search(r"\t'?[A-Z0-9]{9}\t", line):
            header.append(clean)
            legacy |= "sum(market" in lower
        elif mode in ("text_tab", "text_fixed", "text_legacy") and clean:
            if mode == "text_tab" and (
                lower.startswith(("column 1", "title of", "(000s)", "(x$")) or "voting authority" in lower
            ):
                continue
            if clean.startswith("<") or not clean.strip(" -=_"):
                continue
            try:
                if mode == "text_tab":
                    values = tab_row(line)
                else:
                    if (len(columns) == 11 and rows and previous_line == line_no - 1
                            and not line[columns[1]:].strip()):
                        # A wrapped label occupies only the issuer and class fields.
                        previous = rows[-1][2]
                        for field, extra in enumerate((line[:columns[0]], line[columns[0]:])):
                            if extra.strip():
                                previous[field] = " ".join(filter(None, [previous[field], extra.strip()]))
                        previous_line = line_no
                        continue
                    values = fixed_row(line, columns, legacy)
                rows.append((line_no, mode, values))
                previous_line = line_no
            except ValueError as error:
                rejected.append((line_no, line, str(error)))
    return rows, rejected, "\n".join(header)


def xml_block(payload, offset):
    rows, rejected = [], []
    lines = payload.splitlines()
    fields, stack = {}, []
    start = None
    parser = expat.ParserCreate(namespace_separator=" ")

    def reject_doctype(*_):
        raise ValueError("unexpected XML doctype")

    def open_tag(name, _):
        nonlocal start
        stack.append(name.rsplit(" ", 1)[-1].lower())
        if stack[-1] == "infotable":
            start = parser.CurrentLineNumber
            fields.clear()

    def content(value):
        if start is not None and stack[-1] in XML_FIELDS:
            fields[stack[-1]] = fields.get(stack[-1], "") + value

    def close_tag(_):
        nonlocal start
        if stack.pop() == "infotable":
            try:
                values = row([fields.get(key) for key in XML_FIELDS])
                rows.append((offset + start, "xml", values))
            except ValueError as error:
                raw = "\n".join(lines[start - 1:parser.CurrentLineNumber])
                rejected.append((offset + start, raw, str(error)))
            start = None

    parser.StartDoctypeDeclHandler = reject_doctype
    parser.StartElementHandler = open_tag
    parser.CharacterDataHandler = content
    parser.EndElementHandler = close_tag
    try:
        parser.Parse(payload, True)
    except (expat.ExpatError, ValueError):
        return [], [(offset + 1, payload, "invalid XML information table")]
    return rows, rejected


def xml_rows(text):
    rows, rejected = [], []
    for block in re.finditer(r"<XML>\s*(.*?)\s*</XML>", text, re.IGNORECASE | re.DOTALL):
        if TAG.search(block[1]):
            parsed, refused = xml_block(block[1], text.count("\n", 0, block.start(1)))
            rows.extend(parsed)
            rejected.extend(refused)
    return rows, rejected


def find(text, pattern):
    match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
    return match[1].strip() if match else None


def xml_field(text, name):
    return find(text, rf"<(?:[\w.-]+:)?{name}>\s*([^<]+)")


def parse_date(value):
    if value:
        for layout in ("%Y%m%d", "%m-%d-%Y", "%m/%d/%Y", "%B %d, %Y", "%b %d, %Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(value.rstrip('. "'), layout).date()
            except ValueError:
                pass
    return None


def unit_evidence(rows, header, filed):
    if not rows:
        return None, "no holdings", None
    if rows[0][1] == "xml":
        whole = filed >= date(2023, 1, 3)
        return (1 if whole else 1000), "XML filing date and SEC reporting convention", None
    prices = [abs(fields[3] / fields[4]) for _, _, fields in rows
              if fields[3] and fields[4] and fields[5] in ("SH", None)]
    price = median(prices) if prices else None
    thousands_label = bool(THOUSANDS.search(header))
    if len(prices) >= 10 and price >= 2:
        reason = "implied share price in dollars"
        if thousands_label:
            reason += " conflicts with thousands label"
        return 1, reason, price
    if thousands_label:
        return 1000, "thousands label consistent with implied share price", price
    if len(prices) >= 10 and price < 2:
        return 1000, "implied share price requires scaling by 1000", price
    return (1 if filed >= date(2023, 1, 3) else 1000), "filing date convention", price


@dataclass
class Submission:
    metadata: tuple
    rows: list
    rejected: list


def parse(filing, text):
    accession = filing["accessionNumber"]
    filed = date.fromisoformat(filing["filingDate"])
    reported = date.fromisoformat(filing["reportDate"])
    sec_period = parse_date(find(text, r"^CONFORMED PERIOD OF REPORT:\s*(\d{8})"))
    xml_period = parse_date(xml_field(text, "periodOfReport"))
    cover = parse_date(xml_field(text, "reportCalendarOrQuarter") or find(
        text, r"Report for the Calendar Year or Quarter Ended:[ \t]*([^\r\n]+)"
    ))
    if TAG.search(text):
        rows, rejected = xml_rows(text)
        header = ""
    else:
        rows, rejected, header = text_rows(text.splitlines())
    stated_count = xml_field(text, "tableEntryTotal") or find(
        text, rf"information table entry total[^:\n]*:[ \t]*({NUMBER})"
    )
    stated_value = xml_field(text, "tableValueTotal") or find(
        text, rf"information table values? total[^:\n]*:[ \t]*\$?[ \t]*({NUMBER})"
    )
    stated = number(stated_value) if stated_value else None
    summary_label = find(text, r"information table values? total([^\n]*(?:\n[ \t-]+\n[^\n]*)?)")
    scale, reason, median_price = unit_evidence(rows, header + "\n" + (summary_label or ""), filed)
    stated_scale = scale if stated is not None else None
    stated_reason = "same unit as holdings" if stated_scale else None
    if stated and scale and rows[0][1] != "xml":
        parsed = sum(values[3] for _, _, values in rows)
        ratio = abs(parsed / stated)
        if Decimal("0.00095") <= ratio <= Decimal("0.00105") and scale == 1000:
            stated_scale, stated_reason = 1, "stated total is about 1000 times the row sum"
        elif 950 <= ratio <= 1050 and scale == 1:
            stated_scale, stated_reason = 1000, "stated total is about 1/1000 of the row sum"
    amendment = xml_field(text, "amendmentType")
    restates = bool(re.search(r"\[\s*x\s*\]\s*is a restatement", text, re.IGNORECASE))
    adds = bool(re.search(r"\[\s*x\s*\]\s*adds new holdings", text, re.IGNORECASE))
    amendment_note = None
    if filing["form"] == "13F-HR":
        kind = "original"
    elif amendment:
        kind = {"RESTATEMENT": "restatement", "NEW HOLDINGS": "addition"}.get(amendment.upper(), "unknown")
    elif restates and adds:
        kind, amendment_note = "restatement", "both boxes marked; full-size table used as restatement"
    elif restates or adds:
        kind = "restatement" if restates else "addition"
    else:
        kind = "unknown"
    digest = None
    if rows:
        # Ignore physical lines and row order when comparing filing payloads.
        signatures = sorted(repr(tuple(v.normalize() if isinstance(v, Decimal) else v for v in values))
                            for _, _, values in rows)
        digest = sha256("\n".join(signatures).encode()).hexdigest()
    return Submission(
        (accession, filing["form"], filed, reported, sec_period, xml_period, cover, kind,
         amendment_note, int(number(stated_count)) if stated_count else None, stated,
         scale, reason, median_price, stated_scale, stated_reason, digest),
        [(accession, line, *values, fmt) for line, fmt, values in rows],
        [(accession, *rejection) for rejection in rejected],
    )
