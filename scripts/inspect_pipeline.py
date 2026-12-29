#!/usr/bin/env python3
"""Check a CRM pipeline export, and reconcile it with an earlier one.

    python scripts/inspect_pipeline.py now.csv --as-of 2026-10-13
    python scripts/inspect_pipeline.py now.csv --previous last_week.csv \\
        --as-of 2026-10-13 --period-end 2026-10-31 --stale-days 21

Every number in the output comes from the export. The script reports what the
fields say. It does not score deals or predict a close: that needs the notes.

It refuses to guess. Dates such as 03/04/2026 are not read until the file shows
which way round they are, or you pass --dates. Currencies are never added
together. A deal missing from the new export is "gone", not "lost".
"""
import argparse
import csv
import io
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

# Column names used by common HubSpot, Salesforce and Pipedrive exports, best match first.
ALIASES = {
    "id": ["record id", "opportunity id", "deal id", "deal - id", "opp id", "id"],
    "name": ["deal name", "opportunity name", "deal - title", "name", "title", "deal", "opportunity"],
    "account": ["account name", "associated company (primary)", "associated company", "deal - organization",
                "company name", "organization", "company", "account"],
    "owner": ["deal owner", "opportunity owner", "deal - owner", "owner name", "owner"],
    "stage": ["deal stage", "stage", "deal - stage", "stage name"],
    "status": ["deal - status", "status"],
    "amount": ["amount", "deal - value", "deal value", "value", "acv", "arr"],
    "currency": ["currency", "amount currency", "deal currency code", "deal currency", "currency iso code",
                 "deal - currency of value", "opportunity currency"],
    "close": ["close date", "expected close date", "deal - expected close date"],
    "next_step": ["next step", "next steps"],
    "next_date": ["next activity date", "next step date", "deal - next activity date", "next meeting"],
    "last_activity": ["last activity date", "last activity", "deal - last activity date", "last contacted"],
    "contacts": ["number of associated contacts", "number of contacts", "deal - people", "contact count", "contacts"],
    "category": ["forecast category", "forecast category name", "forecast"],
}
DATE_FIELDS = ("close", "next_date", "last_activity")
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
WON, LOST = re.compile(r"\bwon\b", re.I), re.compile(r"\blost\b", re.I)
SYMBOLS = {"€": "EUR", "$": "USD", "£": "GBP", "₹": "INR", "¥": "JPY"}


class Stop(Exception):
    """The file cannot be checked safely."""


# ---------- reading ----------
def read_rows(path):
    raw = Path(path).read_bytes()
    for encoding in ("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    first = text.split("\n", 1)[0]
    delimiter = max(",;\t", key=first.count)
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    while rows and not any(c.strip() for c in rows[0]):
        rows.pop(0)
    if len(rows) < 2:
        raise Stop(f"{path}: no data rows found")
    return [h.strip() for h in rows[0]], rows[1:]


def match_columns(headers, overrides):
    lower = [h.casefold() for h in headers]
    columns = {}
    for field, names in ALIASES.items():
        if field in overrides:
            if overrides[field].casefold() not in lower:
                raise Stop(f"--map {field}: no column named {overrides[field]!r}")
            columns[field] = lower.index(overrides[field].casefold())
            continue
        for name in names:
            if name in lower:
                columns[field] = lower.index(name)
                break
    return columns


def date_order(values):
    """'dmy' or 'mdy' when the values prove it, 'none' if no slash dates, else 'unclear'."""
    dmy = mdy = seen = False
    for value in values:
        m = re.match(r"\s*(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b", value)
        if m:
            seen = True
            dmy, mdy = dmy or int(m[1]) > 12, mdy or int(m[2]) > 12
    if dmy and mdy:
        raise Stop("The file mixes day-first and month-first dates. Fix the export, then run again.")
    return "dmy" if dmy else "mdy" if mdy else "unclear" if seen else "none"


def parse_date(value, order):
    """A date, None for blank, or False when it cannot be read safely."""
    value = value.strip()
    if not value or value in ("-", "—", "N/A", "n/a"):
        return None
    try:
        if m := re.match(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", value):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := re.match(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b", value):
            if order not in ("dmy", "mdy"):
                return False
            day, month = (m[1], m[2]) if order == "dmy" else (m[2], m[1])
            year = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
            return date(year, int(month), int(day))
        if m := re.match(r"(\d{1,2})[ -]([A-Za-z]{3})[a-z]*\.?,?[ -](\d{4})", value):
            return date(int(m[3]), MONTHS.index(m[2].lower()) + 1, int(m[1]))
        if m := re.match(r"([A-Za-z]{3})[a-z]*\.? (\d{1,2}),? (\d{4})", value):
            return date(int(m[3]), MONTHS.index(m[1].lower()) + 1, int(m[2]))
    except ValueError:
        pass
    return False


def decimal_mark(values):
    """Which character is the decimal mark, when the values prove it."""
    comma = point = unsure = False
    for value in values:
        v = re.sub(r"[^\d.,]", "", value)
        if "," in v and "." in v:
            comma, point = comma or v.rfind(",") > v.rfind("."), point or v.rfind(".") > v.rfind(",")
        elif re.search(r",\d{1,2}$|\.\d{3}\.\d{3}", v):
            comma = True
        elif re.search(r"\.\d{1,2}$|,\d{3},\d{3}", v):
            point = True
        elif re.fullmatch(r"\d{1,3}[.,]\d{3}", v):
            unsure = True
    if comma and point:
        raise Stop("The amount column mixes 1,234.56 and 1.234,56 styles. Fix the export, then run again.")
    return "comma" if comma else "point" if point else "unclear" if unsure else "point"


def parse_amount(value, mark):
    v = re.sub(r"[^\d.,-]", "", value)
    if not re.search(r"\d", v):
        return None
    if mark == "unclear" and re.fullmatch(r"-?\d{1,3}[.,]\d{3}", v):
        return False
    v = v.replace(".", "").replace(",", ".") if mark == "comma" else v.replace(",", "")
    try:
        return Decimal(v)
    except ArithmeticError:
        return False


def load(path, args):
    headers, rows = read_rows(path)
    columns = match_columns(headers, args.map)
    for needed in ("stage",):
        if needed not in columns and "status" not in columns:
            raise Stop(f"{path}: no stage or status column. Name it with --map stage='Your column'.")
    get = lambda row, f: row[columns[f]].strip() if f in columns and columns[f] < len(row) else ""
    order = args.dates or date_order([get(r, f) for r in rows for f in DATE_FIELDS])
    mark = args.decimal or decimal_mark([get(r, "amount") for r in rows])
    deals, notes, unread = [], [], Counter()
    for number, row in enumerate(rows, 2):
        if not any(c.strip() for c in row):
            continue
        deal = {f: get(row, f) for f in ALIASES}
        deal["row"] = number
        for f in DATE_FIELDS:
            deal[f + "_raw"], deal[f] = deal[f], parse_date(deal[f], order)
            if deal[f] is False:
                unread[f] += 1
                deal[f] = None
                deal[f + "_unread"] = True
        raw_amount = deal["amount"]
        deal["amount"] = parse_amount(raw_amount, mark)
        if deal["amount"] is False:
            unread["amount"] += 1
            deal["amount"], deal["amount_unread"] = None, True
        symbol = next((SYMBOLS[c] for c in raw_amount if c in SYMBOLS), "")
        deal["currency"] = deal["currency"].upper() or symbol or "not stated"
        stage_text = f"{deal['status']} {deal['stage']}"
        deal["state"] = ("won" if WON.search(stage_text) or deal["stage"] in args.won
                         else "lost" if LOST.search(stage_text) or deal["stage"] in args.lost else "open")
        deal["key"] = deal["id"] or f"{deal['account']} / {deal['name']}".strip(" /")
        deal["label"] = deal["id"] or deal["name"] or deal["account"] or f"row {number}"
        deals.append(deal)
    if order == "unclear":
        notes.append(f"{path}: slash dates could be day-first or month-first, so {sum(unread[f] for f in DATE_FIELDS)} "
                     "dates were not read. Run again with --dates dmy or --dates mdy.")
    elif any(unread[f] for f in DATE_FIELDS):
        notes.append(f"{path}: {sum(unread[f] for f in DATE_FIELDS)} dates could not be read and were left out of date checks.")
    if unread["amount"]:
        notes.append(f"{path}: {unread['amount']} amounts such as 1.234 or 1,234 could be read two ways or not at all, and "
                     "are left out of totals. Run again with --decimal point or --decimal comma.")
    if "id" not in columns:
        notes.append(f"{path}: no ID column, so deals are matched by account and name. A renamed deal will look new.")
    deals, dup_findings = remove_duplicates(deals)
    return {"path": str(path), "headers": headers, "columns": {f: headers[i] for f, i in columns.items()},
            "deals": deals, "notes": notes, "duplicates": dup_findings, "dates": order, "decimal": mark}


COMPARED = ("name", "account", "stage", "status", "amount", "currency", "close", "category", "owner")


def remove_duplicates(deals):
    groups, kept, findings = defaultdict(list), [], []
    for deal in deals:
        groups[deal["key"]].append(deal)
    for key, group in groups.items():
        if len(group) == 1:
            kept.append(group[0])
            continue
        rows = [d["row"] for d in group]
        clash = [f for f in COMPARED if len({str(d[f]) for d in group}) > 1]
        if clash:
            findings.append(finding("duplicate_conflict", group[0], f"rows {rows} share this ID but differ in "
                            f"{', '.join(clash)}; left out of totals until someone picks the right row", rows=rows))
        else:
            findings.append(finding("duplicate_same", group[0], f"rows {rows} are the same deal; counted once", rows=rows))
            kept.append(group[0])
    return kept, findings


# ---------- checks ----------
def finding(rule, deal, detail, **extra):
    amount = deal.get("amount")
    return {"rule": rule, "deal": deal["label"], "account": deal["account"] or deal["name"], "row": deal["row"],
            "amount": str(amount) if isinstance(amount, Decimal) else None, "currency": deal["currency"], "detail": detail, **extra}


def check_deals(book, args):
    has, out = book["columns"], list(book["duplicates"])
    live = [d for d in book["deals"] if d["state"] == "open"]
    for d in live:
        problems = []

        def add(rule, detail):
            problems.append(rule)
            out.append(finding(rule, d, detail))

        if d["close"] and d["close"] < args.as_of:
            add("close_date_passed", f"open, but the close date {d['close']} passed {(args.as_of - d['close']).days} days ago")
        elif not d["close"] and not d.get("close_unread") and "close" in has:
            add("no_close_date", "open with no close date")
        if "next_step" in has and not d["next_step"] and not (d["next_date"] and d["next_date"] >= args.as_of):
            add("no_next_step", "no next step and no future activity recorded")
        if d["next_date"] and d["next_date"] < args.as_of:
            add("next_activity_passed", f"next activity {d['next_date']} is already past")
        if d["next_date"] and d["close"] and d["next_date"] > d["close"] >= args.as_of:
            add("next_activity_after_close", f"next activity {d['next_date']} is after the close date {d['close']}")
        if args.stale_days is not None and d["last_activity"]:
            quiet = (args.as_of - d["last_activity"]).days
            if quiet > args.stale_days:
                add("quiet", f"last activity {d['last_activity']}, {quiet} days ago")
        if "contacts" in has and d["contacts"].isdigit() and int(d["contacts"]) <= 1:
            add("single_contact", f"{d['contacts']} contact recorded")
        if d["amount"] is None and not d.get("amount_unread") and "amount" in has:
            add("no_amount", "no amount recorded")
        if re.fullmatch(args.commit, d["category"], re.I):
            weak = [p for p in problems if p in ("close_date_passed", "no_close_date", "no_next_step", "next_activity_passed", "quiet")]
            if d["close"] and args.period_end and d["close"] > args.period_end:
                weak.append("closes after the period")
            if weak:
                out.append(finding("commit_not_supported", d, f"forecast as {d['category']}, but: {', '.join(weak)}"))
    for d in book["deals"]:
        if d["state"] == "won" and d["close"] and d["close"] > args.as_of:
            out.append(finding("won_with_future_close_date", d, f"won, but dated {d['close']}; it may report in the wrong period"))
    twins = defaultdict(list)
    for d in live:
        if d["account"] and d["amount"]:
            twins[(d["account"].casefold(), d["amount"], d["currency"])].append(d)
    for group in twins.values():
        if len(group) > 1:
            out.append(finding("possible_duplicate", group[0], "same account and amount as "
                       + ", ".join(d["label"] for d in group[1:]) + "; both are counted, check whether they are one deal"))
    return out


def commits(book, args):
    """Every open commit deal, so a person can see whether the stage fits the promise."""
    return [{"deal": d["label"], "account": d["account"] or d["name"], "owner": d["owner"], "stage": d["stage"], "currency": d["currency"],
             "amount": str(d["amount"]) if d["amount"] is not None else None, "close": str(d["close"] or ""), "next_step": d["next_step"],
             "next_date": str(d["next_date"] or ""), "last_activity": str(d["last_activity"] or "")}
            for d in sorted(book["deals"], key=lambda d: d["close"] or date.max) if d["state"] == "open" and re.fullmatch(args.commit, d["category"], re.I)]


def bulk_shift(before, after):
    """Dates that all moved by the same number of days point to a sync or a bulk edit, not to selling."""
    old, notes = {d["key"]: d for d in before["deals"]}, []
    for field, name in (("last_activity", "last activity"), ("next_date", "next activity"), ("close", "close")):
        moves = Counter((d[field] - old[d["key"]][field]).days for d in after["deals"] if d["key"] in old and d[field] and old[d["key"]][field])
        days, count = max(((k, v) for k, v in moves.items() if k), key=lambda kv: kv[1], default=(0, 0))
        if count >= 10 and count > sum(moves.values()) / 2:
            notes.append(f"{count} of {sum(moves.values())} {name} dates moved by exactly {days} days since the earlier export. "
                         "That looks like a sync or a bulk edit, so do not read those dates as real activity.")
    return notes


def total(deals):
    return sum((d["amount"] for d in deals if d["amount"] is not None), Decimal(0))


def totals(book, args):
    live, result = [d for d in book["deals"] if d["state"] == "open"], {}
    for currency in sorted({d["currency"] for d in live}):
        group = [d for d in live if d["currency"] == currency]
        amount = total(group)
        entry = {"open_deals": len(group), "open_amount": str(amount), "without_amount": sum(d["amount"] is None for d in group)}
        if amount > 0:
            top = max((d for d in group if d["amount"] is not None), key=lambda d: d["amount"])
            entry["largest"] = {"deal": top["label"], "account": top["account"], "amount": str(top["amount"]),
                                "share_percent": str((top["amount"] / amount * 100).quantize(Decimal("0.1")))}
        if args.period_end:
            due = [d for d in group if d["close"] and args.as_of <= d["close"] <= args.period_end]
            late = [d for d in group if d["close"] and d["close"] < args.as_of]
            entry["due_in_period"] = {"deals": len(due), "amount": str(total(due))}
            entry["close_date_already_passed"] = {"deals": len(late), "amount": str(total(late))}
        if "category" in book["columns"]:
            entry["by_category"] = {}
            for name in sorted({d["category"] for d in group}):
                mine = [d for d in group if d["category"] == name]
                line = entry["by_category"][name or "(blank)"] = {"deals": len(mine), "amount": str(total(mine))}
                if args.period_end:
                    due = [d for d in mine if d["close"] and args.as_of <= d["close"] <= args.period_end]
                    line["due_in_period"] = {"deals": len(due), "amount": str(total(due))}
        result[currency] = entry
    return result


def movement(before, after, args):
    """Roll the open pipeline forward from one export to the next. Each currency must reconcile to zero."""
    conflicted = {f["deal"] for b in (before, after) for f in b["duplicates"] if f["rule"] == "duplicate_conflict"}
    old = {d["key"]: d for d in before["deals"] if d["label"] not in conflicted}
    new = {d["key"]: d for d in after["deals"] if d["label"] not in conflicted}
    lines = defaultdict(lambda: defaultdict(Decimal))
    changes, unchanged = [], 0
    worth = lambda d: d["amount"] or Decimal(0)
    note = lambda kind, d, detail, **x: changes.append({"change": kind, **{k: v for k, v in finding("", d, detail, **x).items() if k != "rule"}})
    for key in list(old) + [k for k in new if k not in old]:
        a, b = old.get(key), new.get(key)
        if a and a["state"] == "open":
            lines[a["currency"]]["opening"] += worth(a)
        if b and b["state"] == "open":
            lines[b["currency"]]["closing"] += worth(b)
        if a is None:
            if b["state"] == "open":
                lines[b["currency"]]["new"] += worth(b)
                note("new", b, "not in the earlier export")
            continue
        if a["state"] == "open" and b is None:
            lines[a["currency"]]["gone"] -= worth(a)
            note("gone", a, "in the earlier export, missing from this one; ask why before calling it lost", row_in="earlier export")
        elif a["state"] == "open" and b["state"] != "open":
            lines[a["currency"]][b["state"]] -= worth(a)
            changed = f", amount now {b['amount']}" if b["amount"] != a["amount"] else ""
            note(b["state"], a | {"row": b["row"]}, f"was open in {a['stage']}{changed}")
        elif a["state"] != "open" and b and b["state"] == "open":
            lines[b["currency"]]["reopened"] += worth(b)
            note("reopened", b, f"was {a['state']} in the earlier export")
        elif a["state"] == "open":
            touched = False
            if a["currency"] != b["currency"]:
                lines[a["currency"]]["currency_changed"] -= worth(a)
                lines[b["currency"]]["currency_changed"] += worth(b)
                note("currency_changed", b, f"{a['currency']} to {b['currency']}")
                touched = True
            elif a["amount"] != b["amount"]:
                lines[b["currency"]]["amount_changed"] += worth(b) - worth(a)
                note("amount_changed", b, f"{a['amount'] if a['amount'] is not None else 'blank'} to {b['amount'] if b['amount'] is not None else 'blank'}")
                touched = True
            if a["close"] and b["close"] and a["close"] != b["close"]:
                days = (b["close"] - a["close"]).days
                left = bool(args.period_end and a["close"] <= args.period_end < b["close"])
                note("pushed_out" if days > 0 else "pulled_in", b, f"close date {a['close']} to {b['close']}, {abs(days)} days "
                     + ("later" if days > 0 else "earlier") + ("; it left the period" if left else ""), left_period=left)
                touched = True
            if (a["next_step"] or a["next_date"]) and not (b["next_step"] or b["next_date"]):
                note("next_step_removed", b, "had a next step in the earlier export, has none now")
                touched = True
            if a["stage"] != b["stage"]:
                note("stage_changed", b, f"{a['stage']} to {b['stage']}")
                touched = True
            unchanged += not touched
    order = ("opening", "new", "reopened", "won", "lost", "gone", "amount_changed", "currency_changed", "closing")
    forward = {}
    for currency, line in sorted(lines.items()):
        entry = {k: str(line[k]) for k in order}
        entry["difference"] = str(sum(line[k] for k in order[:-1]) - line["closing"])
        forward[currency] = entry
    return {"roll_forward": forward, "changes": changes, "open_in_both_with_no_change": unchanged}


# ---------- output ----------
def markdown(report):
    out = [f"# Pipeline checks as of {report['as_of']}", ""]
    out += [f"> {n}" for n in report["notes"]] + ([""] if report["notes"] else [])
    out.append("Not checked, because the export has no such column: " + (", ".join(report["not_in_export"]) or "nothing") + ".")
    for currency, t in report["totals"].items():
        out += ["", f"## {currency}", f"- Open: {t['open_deals']} deals, {t['open_amount']}"
                + (f" ({t['without_amount']} without an amount)" if t["without_amount"] else "")]
        if "due_in_period" in t:
            out.append(f"- Due by {report['period_end']}: {t['due_in_period']['deals']} deals, {t['due_in_period']['amount']}")
            out.append(f"- Close date already passed: {t['close_date_already_passed']['deals']} deals, {t['close_date_already_passed']['amount']}")
        if "largest" in t:
            out.append(f"- Largest: {t['largest']['deal']} {t['largest']['account']}, {t['largest']['amount']}, {t['largest']['share_percent']}% of open {currency}")
        for name, c in t.get("by_category", {}).items():
            due = f"; due in the period: {c['due_in_period']['deals']} deals, {c['due_in_period']['amount']}" if "due_in_period" in c else ""
            out.append(f"- {name}: {c['deals']} deals, {c['amount']}{due}")
    if report["commit_deals"]:
        out += ["", "## Commit deals", "", "| Deal | Amount | Stage | Closes | Next step | Last activity |", "|---|---:|---|---|---|---|"]
        out += [f"| {c['deal']} {c['account']} | {c['amount'] or 'none'} {c['currency']} | {c['stage']} | {c['close'] or 'none'} | "
                f"{' '.join((c['next_step'], c['next_date'])).strip() or 'none'} | {c['last_activity'] or 'none'} |" for c in report["commit_deals"]]
    if "movement" in report:
        m = report["movement"]
        out += ["", "## Roll-forward", "", "| | " + " | ".join(m["roll_forward"]) + " |", "|---|" + "---:|" * len(m["roll_forward"])]
        for key in ("opening", "new", "reopened", "won", "lost", "gone", "amount_changed", "currency_changed", "closing", "difference"):
            out.append(f"| {key.replace('_', ' ')} | " + " | ".join(v[key] for v in m["roll_forward"].values()) + " |")
        out += ["", f"## Changes ({len(m['changes'])}); {m['open_in_both_with_no_change']} open deals did not change", ""]
        out += [f"- {c['change']}: {c['deal']} {c['account']}, {c['amount'] or 'no amount'} {c['currency']}: {c['detail']}" for c in m["changes"]]
    out += ["", f"## Findings ({len(report['findings'])})", ""]
    out += [f"- {f['rule']}: {f['deal']} {f['account']}, {f['amount'] or 'no amount'} {f['currency']} (row {f['row']}): {f['detail']}" for f in report["findings"]]
    return "\n".join(out) + "\n"


def build(args):
    book = load(args.export, args)
    report = {"as_of": str(args.as_of), "period_end": str(args.period_end) if args.period_end else None,
              "columns_used": book["columns"], "read_as": {"dates": book["dates"], "decimal_mark": book["decimal"]},
              "notes": book["notes"], "not_in_export": [f for f in ALIASES if f not in book["columns"] and f != "status"],
              "totals": totals(book, args), "commit_deals": commits(book, args), "findings": check_deals(book, args)}
    if args.stale_days is None and "last_activity" in book["columns"]:
        report["notes"].append("Quiet deals were not checked: no --stale-days was given, and a fair limit depends on the team.")
    if args.previous:
        before = load(args.previous, args)
        report["notes"] += before["notes"] + bulk_shift(before, book)
        report["movement"] = movement(before, book, args)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("export")
    ap.add_argument("--previous", help="an earlier export of the same pipeline")
    ap.add_argument("--as-of", required=True, type=date.fromisoformat, help="review date, YYYY-MM-DD")
    ap.add_argument("--period-end", type=date.fromisoformat, help="last day of the forecast period")
    ap.add_argument("--stale-days", type=int, help="the team's own limit for a quiet deal")
    ap.add_argument("--dates", choices=("dmy", "mdy"), help="order of dates such as 03/04/2026")
    ap.add_argument("--decimal", choices=("point", "comma"))
    ap.add_argument("--commit", default="commit|committed", help="forecast category names that mean commit, joined by |")
    ap.add_argument("--won", action="append", default=[], help="a stage name that means won")
    ap.add_argument("--lost", action="append", default=[], help="a stage name that means lost")
    ap.add_argument("--map", action="append", default=[], metavar="FIELD=COLUMN", help="fields: " + ", ".join(ALIASES))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        args.map = dict(m.split("=", 1) for m in args.map)
        if set(args.map) - set(ALIASES):
            raise Stop("--map accepts these fields: " + ", ".join(ALIASES))
        report = build(args)
    except (Stop, OSError, ValueError) as error:
        print(f"Cannot check this safely: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, ensure_ascii=False) if args.json else markdown(report), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
