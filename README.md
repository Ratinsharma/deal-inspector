# Deal Inspector

**A pipeline review that has to balance. This Claude Skill reconciles this week's CRM export with last week's, so no deal slips, shrinks or disappears without someone saying so.**

Auditors do not accept a closing balance until it rolls forward from the opening one. Sales teams rarely ask that of a pipeline. This Skill does.

## What you get

From a [fictional 140-deal pipeline](evals/pipeline):

```text
|                | EUR        | GBP        |
| opening        | 4410100.00 | 1437600.00 |
| new            |  153200.00 |   79400.00 |
| reopened       |   56800.00 |          0 |
| won            | -149400.00 |          0 |
| lost           | -119200.00 |          0 |
| gone           |  -15900.00 |          0 |   in last week's export, missing from this one
| amount changed |  -10500.00 |   -4000.00 |
| closing        | 4325100.00 | 1513000.00 |
| difference     |       0.00 |       0.00 |
```

Then Claude reads what the numbers cannot tell you: which few deals need you today, what to ask each buyer, and what answer would count as progress.

It works on a single deal too. Paste your notes and say **"inspect this deal."** See [a simple purchase](examples/smb-owner-purchase.md), [enthusiasm without evidence](examples/weak-smb-opportunity.md) and [a complex purchase](examples/complex-purchase.md).

## Claude judges. Code counts.

| The script | Claude |
|---|---|
| Finds overdue, unscheduled, duplicate and unsupported commit deals | Decides which of them matter, and why |
| Totals each currency and never adds them together | Asks for the exchange rate if you need one figure |
| Refuses to guess whether 03/04/2026 is April or March | Asks you |
| Calls a missing deal "gone", never "lost" | Asks what happened to it |
| Checks each figure and deal in the finished review against the export | Fixes what it flags |

## Install

```bash
npx skills add Ratinsharma/deal-inspector
```

Then say: **"Review my pipeline"** and attach a CSV from HubSpot, Salesforce, Pipedrive or a spreadsheet. The scripts need Python 3.9 or later and nothing else.

`install.sh` and `install.ps1` copy only the single-deal review. For pipeline exports, use the command above.

## Try the script on its own

```bash
git clone https://github.com/Ratinsharma/deal-inspector && cd deal-inspector
python scripts/inspect_pipeline.py evals/pipeline/pipeline-2026-10-13.csv \
  --previous evals/pipeline/pipeline-2026-10-06.csv \
  --as-of 2026-10-13 --period-end 2026-10-31 --stale-days 21
```

## Does it work?

[What was tested, and what was not](docs/EVALUATION.md). The script found every planted problem in 25 generated pipelines. In a small comparison, Claude without the Skill found the same changes, but reported a different GBP total each time it ran. With the Skill, the total was the same and reconciled to zero.

Local re-run on 2027-01-02, Windows, Python 3.11.9. Counts are from that run. It does not score deals or predict a close.

```bash
python tools/check_repo.py
```

`PASS: skill packaging, metadata, twelve development cases, four worked examples, and relative links` (exit 0)

```bash
python tests/test_pipeline.py
```

`Ran 17 tests in 1.306s` then `OK` (exit 0)

```bash
python tests/test_installers.py
```

`Ran 28 tests in 93.743s` then `OK (skipped=2)` (exit 0). Both skips: `WinError 1314`, symlink privilege not held. Those tests stay in the file.

## Limits

- It reads what the CRM says. A blank field may be poor record-keeping, not a bad deal.
- It does not score deals or predict a close.
- The scripts send nothing anywhere, but Claude reads their output. Remove customer details you are not allowed to share.

More: [how to use it](docs/USAGE.md), [qualification reference](docs/MEDDPICC.md), [changes](CHANGELOG.md). Proposed GitHub description, not applied: [docs/GITHUB-LISTING.md](docs/GITHUB-LISTING.md).

[MIT](LICENSE). Built with Claude by [Ratin Sharma](https://github.com/Ratinsharma).
