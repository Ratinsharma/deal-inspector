"""Build a fictional pipeline with planted problems and an answer key.

The key is written down as each problem is planted. It never uses
inspect_pipeline.py, so the script and the key can disagree.
"""
import csv
import json
import random
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).parent
NOW, BEFORE, END = date(2026, 10, 13), date(2026, 10, 6), date(2026, 10, 31)
STAGES = ["Discovery", "Evaluation", "Proposal", "Contract sent"]
A = "Alder Birch Cedar Dune Ember Fjord Grove Harbour Inlet Juniper Kestrel Larch Moor North Orchard Pebble Quarry Ridge Slate Tarn".split()
B = "Foods Logistics Clinics Tools Print Studios Energy Freight Legal Supply".split()
HEAD = ["Record ID", "Deal Name", "Associated Company", "Deal owner", "Deal Stage", "Amount", "Currency", "Close Date",
        "Next step", "Next Activity Date", "Last Activity Date", "Number of Associated Contacts", "Forecast category"]


def build(seed=11, count=140):
    r = random.Random(seed)
    names = [f"{a} {b}" for a in A for b in B]
    r.shuffle(names)
    now, before = [], []
    key = {k: [] for k in ("close_date_passed", "no_next_step", "quiet", "commit_not_supported", "duplicate_conflict", "duplicate_same",
                           "new", "gone", "won", "lost", "pushed_out", "left_period", "amount_changed", "stage_changed", "reopened", "next_step_removed", "won_with_future_close_date")}
    for i in range(count):
        did = str(90210000 + i * 37)
        cur = r.choices(["EUR", "GBP", "USD"], [6, 3, 1])[0]
        d = {"id": did, "company": names[i], "owner": r.choice(["Aoife", "Marek", "Priya"]), "stage": r.choice(STAGES),
             "amount": Decimal(r.randrange(20, 900) * 100), "cur": cur, "close": NOW + timedelta(r.randrange(1, 75)),
             "step": r.choice(["Demo with operations", "Send draft agreement", "Security questions", "Pricing call", "Reference call"]),
             "next": NOW + timedelta(r.randrange(1, 10)), "last": NOW - timedelta(r.randrange(0, 14)), "people": r.randrange(2, 6),
             "cat": r.choice(["Pipeline", "Best case"])}
        now.append(d)
        before.append(dict(d, last=d["last"] - timedelta(7), next=d["next"] - timedelta(7)))
    pool = list(range(count))
    r.shuffle(pool)
    take = lambda n: [pool.pop() for _ in range(n)]
    late, nostep, quiet = take(7), take(9), take(8)
    for i in late:
        now[i]["close"] = before[i]["close"] = NOW - timedelta(r.randrange(2, 40))
    for i in nostep:
        now[i]["step"], now[i]["next"] = "", None
    for i in quiet:
        now[i]["last"] = NOW - timedelta(r.randrange(25, 70))
        before[i]["last"] = now[i]["last"]
    commit_bad = late[:2] + nostep[:2] + quiet[:1]
    for i in commit_bad + take(6):
        now[i]["cat"] = before[i]["cat"] = "Commit"
        if i not in commit_bad:
            now[i]["close"] = before[i]["close"] = NOW + timedelta(r.randrange(3, 17))
    key["close_date_passed"], key["no_next_step"], key["quiet"] = ([now[i]["id"] for i in g] for g in (late, nostep, quiet))
    key["commit_not_supported"] = [now[i]["id"] for i in commit_bad]
    for i in take(6):   # pushed from inside the period to outside it
        before[i]["close"], now[i]["close"] = END - timedelta(r.randrange(0, 12)), END + timedelta(r.randrange(5, 60))
        key["pushed_out"].append(now[i]["id"]); key["left_period"].append(now[i]["id"])
    for i in take(4):   # pushed, but already outside the period
        before[i]["close"], now[i]["close"] = END + timedelta(5), END + timedelta(r.randrange(20, 60))
        key["pushed_out"].append(now[i]["id"])
    for i in take(5):
        before[i]["amount"] = now[i]["amount"] + Decimal(r.choice([-1500, 2500, 4000]))
        key["amount_changed"].append(now[i]["id"])
    for i in take(6):
        now[i]["stage"], before[i]["stage"] = "Proposal", "Evaluation"
        key["stage_changed"].append(now[i]["id"])
    for i in take(4):
        now[i]["stage"] = "Closed won"; key["won"].append(now[i]["id"])
    for i in take(3):
        now[i]["stage"] = "Closed lost"; key["lost"].append(now[i]["id"])
    for i in take(1):
        before[i]["stage"] = "Closed lost"; key["reopened"].append(now[i]["id"])
    drop_before, drop_now = take(5), take(3)
    key["new"], key["gone"] = [now[i]["id"] for i in drop_before], [now[i]["id"] for i in drop_now]
    key["next_step_removed"] = [now[i]["id"] for i in nostep]     # every one of them had a step last week
    key["won_with_future_close_date"] = list(key["won"])         # planted deals close after the review date
    clash, same = take(1)[0], take(1)[0]
    key["duplicate_conflict"], key["duplicate_same"] = [now[clash]["id"]], [now[same]["id"]]
    rows_now = [d for i, d in enumerate(now) if i not in drop_now]
    rows_before = [d for i, d in enumerate(before) if i not in drop_before]
    # Totals, added up here from the planted records and not by the script under test.
    open_now = [d for d in rows_now if not d["stage"].startswith("Closed") and d is not now[clash]]
    key["open_totals"] = {c: {"deals": sum(d["cur"] == c for d in open_now), "amount": str(sum((d["amount"] for d in open_now if d["cur"] == c), Decimal(0)))} for c in ("EUR", "GBP", "USD")}
    rows_now.append(dict(now[clash], amount=now[clash]["amount"] + 7000))
    rows_now.append(dict(now[same]))
    return rows_now, rows_before, key


def write(path, rows):
    fmt = lambda d: d.strftime("%d/%m/%Y") if d else ""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HEAD)
        for d in rows:
            w.writerow([d["id"], f"{d['company']} new business", d["company"], d["owner"], d["stage"], f"{d['amount']:,.2f}", d["cur"], fmt(d["close"]),
                        d["step"], fmt(d["next"]), fmt(d["last"]), d["people"], d["cat"]])


if __name__ == "__main__":
    now, before, key = build()
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
    write(out / "pipeline-2026-10-13.csv", now)
    write(out / "pipeline-2026-10-06.csv", before)
    (out / "answer-key.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
