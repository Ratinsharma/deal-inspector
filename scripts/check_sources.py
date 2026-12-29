#!/usr/bin/env python3
"""Check that every quote, number, date and ID in a draft exists in its sources.

    python scripts/check_sources.py draft.md --sources notes.md answers/ report.json

It proves that a figure or quote was not made up. It does not prove that the
draft uses it correctly: a real number in a wrong sentence still passes.

A line that contains [calc] is a declared calculation. It is listed for a person
to check, not failed. Whole numbers from 0 to 12 without a unit are ignored.
Exit code: 0 nothing untraced, 1 something untraced, 2 cannot run.
"""
import argparse
import json
import re
import sys
import unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path

MONTHS = {m: i + 1 for i, m in enumerate(
    "january february march april may june july august september october november december".split())}
MONTHS.update({m[:3]: n for m, n in list(MONTHS.items())})
MONTHS["sept"] = 9
MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})(?!\d)")
DMY = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{MON}\b\.?,?(?:\s+(\d{{4}}))?", re.I)
MDY = re.compile(rf"\b{MON}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?", re.I)
SLASH = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
ID = re.compile(r"\b(?=[A-Za-z0-9-]*\d)(?=[A-Za-z0-9-]*[A-Za-z])[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*\b")
NUM = re.compile(
    r"(?P<cur>[$€£¥₹]|\b(?:USD|EUR|GBP|INR|CHF|AUD|CAD)\s?)?\s?"
    r"(?<![\w.,])(?P<n>\d{1,3}(?:[,\u00a0\u202f ]\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"\s?(?P<suf>%|percent\b|per cent\b|k\b|m\b|bn\b|million\b|billion\b|thousand\b)?", re.I)
SCALE = {"k": 1000, "thousand": 1000, "m": 10**6, "million": 10**6, "bn": 10**9, "billion": 10**9}
IGNORED_IDS = re.compile(r"^(?:q[1-4]|h[12]|fy\d{2,4}|\d+(?:st|nd|rd|th|x|k|m|bn))$", re.I)


def clean(text):
    """Make typography comparable without changing any word or digit."""
    text = unicodedata.normalize("NFKC", text)
    for a, b in {"“": '"', "”": '"', "„": '"', "«": '"', "»": '"', "’": "'", "‘": "'",
                 "–": "-", "—": "-", "‑": "-", "−": "-", "…": "..."}.items():
        text = text.replace(a, b)
    return re.sub(r"\*\*|__|`|(?<!\w)[*_](?=\w)|(?<=\w)[*_](?!\w)", "", text)


def squash(text):
    return re.sub(r"\s+", " ", re.sub(r"(?m)^\s*>\s?", "", text)).strip().casefold()


def take_dates(line):
    """Return the dates in a line, and the line with those dates blanked out."""
    found = []

    def keep(year, month, day, raw):
        found.append((int(year) if year else None, month, int(day), raw.strip()))
        return " "

    line = ISO.sub(lambda m: keep(m[1], int(m[2]), m[3], m[0]), line)
    line = SLASH.sub(lambda m: both_ways(int(m[1]), int(m[2]), int(m[3]), m[0], found), line)
    line = DMY.sub(lambda m: keep(m[3], MONTHS[m[2].lower()], m[1], m[0]), line)
    line = MDY.sub(lambda m: keep(m[3], MONTHS[m[1].lower()], m[2], m[0]), line)
    return found, line


def both_ways(a, b, year, raw, found):
    """03/04/2026 may mean 3 April or March 4, so keep each reading that is a real date."""
    found += [(year, month, day, raw) for day, month in {(a, b), (b, a)} if 1 <= month <= 12 and 1 <= day <= 31]
    return " "


def take_quotes(raw):
    """Text in quotation marks, 12 characters or more. Curly marks pair by shape, straight ones in turn."""
    quotes = re.findall(r"“([^”\n]*)”", raw)
    parts = re.sub(r"“[^”\n]*”", " ", raw).split('"')
    if len(parts) % 2:
        quotes += parts[1::2]
    return [clean(q) for q in quotes if len(q.strip()) >= 12]


def take_numbers(line):
    out = []
    for m in NUM.finditer(line):
        try:
            value = Decimal(re.sub(r"[,\s]", "", m["n"]))
        except InvalidOperation:
            continue
        suffix = (m["suf"] or "").lower()
        value *= SCALE.get(suffix, 1)
        unit = "%" if suffix in ("%", "percent", "per cent") else "money" if m["cur"] else ""
        out.append((value.normalize(), unit, m[0].strip()))
    return out


def load(paths):
    texts = {}
    for path in map(Path, paths):
        files = sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path]
        for file in files:
            texts[str(file)] = clean(file.read_text(encoding="utf-8-sig", errors="replace"))
    return texts


def check(draft, sources):
    """Compare a draft (str) with sources ({name: cleaned text})."""
    flat = {name: squash(text) for name, text in sources.items()}
    numbers, dates, ids = {}, set(), set()
    for text in sources.values():
        for line in text.splitlines():
            found, rest = take_dates(line)
            for year, month, day, _ in found:
                dates.update({(year, month, day), (None, month, day)})
            ids.update(i.casefold() for i in ID.findall(line))
            for value, unit, _ in take_numbers(rest):
                numbers.setdefault(value, set()).add(unit)
    problems, declared, counted = [], [], 0
    for no, original in enumerate(draft.splitlines(), 1):
        for quote in take_quotes(original):
            counted += 1
            parts = [squash(p) for p in re.split(r"\[?\.\.\.\]?", quote) if p.strip()]
            if not any(in_order(parts, text) for text in flat.values()):
                problems.append({"line": no, "kind": "quote", "text": quote})
        raw = clean(original)
        if "[calc]" in raw.lower():
            declared.append({"line": no, "text": raw.strip()})
            continue
        line = re.sub(r"^\s*(?:#+\s*)?(?:[-*+]\s+)?(?:\d+[.)]\s+)?", "", raw)
        line = re.sub(r"https?://\S+", " ", line)
        found, line = take_dates(line)
        readings = {}
        for year, month, day, text in found:
            readings.setdefault(text, []).append((year, month, day))
        for text, options in readings.items():
            counted += 1
            if not dates & set(options):
                problems.append({"line": no, "kind": "date", "text": text})
        for token in ID.findall(line):
            if IGNORED_IDS.match(token):
                continue
            counted += 1
            if token.casefold() not in ids:
                problems.append({"line": no, "kind": "id", "text": token})
        for value, unit, text in take_numbers(ID.sub(" ", line)):
            if not unit and value == value.to_integral_value() and 0 <= value <= 12:
                continue
            counted += 1
            units = numbers.get(value)
            if units is None or (unit and "" not in units and unit not in units):
                problems.append({"line": no, "kind": "number", "text": text})
    return {"checked": counted, "untraced": problems, "declared_calculations": declared}


def in_order(parts, text):
    at = 0
    for part in parts:
        at = text.find(part.strip(" .,;:!?"), at)
        if at < 0:
            return False
        at += len(part)
    return bool(parts)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("draft")
    ap.add_argument("--sources", nargs="+", required=True, help="files or folders the draft may draw on")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        sources = load(args.sources)
        draft = Path(args.draft).read_text(encoding="utf-8-sig")
    except OSError as error:
        print(f"Cannot run: {error}", file=sys.stderr)
        return 2
    sources.pop(str(Path(args.draft)), None)
    result = check(draft, sources)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        for p in result["untraced"]:
            print(f"line {p['line']}: {p['kind']} not in any source: {p['text']}")
        for d in result["declared_calculations"]:
            print(f"line {d['line']}: declared calculation, check by hand: {d['text']}")
        print(f"{result['checked']} items checked, {len(result['untraced'])} not traced to a source.")
    return 1 if result["untraced"] else 0


if __name__ == "__main__":
    sys.exit(main())
