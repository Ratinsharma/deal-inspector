# Changelog

## 3.0.0 (2026-12-29)

### Added

- `scripts/inspect_pipeline.py` checks a CRM export and reconciles it with an earlier one.
- `scripts/check_sources.py` flags any figure, date, quote or deal in a review that is not in its sources.
- A fictional 140-deal pipeline with planted problems and a separate answer key.

### Changed

- Pipeline reviews from a file now use the script. Single-deal reviews work as before.
- Maintenance scripts moved from `scripts/` to `tools/`.

## 2.0.0 — Unreleased draft (2026-10-14)

This describes the v2 working change set, not a release announcement or a claim that validation gates have passed. Check published evaluation and compatibility results before relying on a supported-platform claim.

### Changed

- Reworked qualification around SMB buying evidence, fit, pursuit, and grounded forecast posture.
- Replaced numeric forecast thresholds and unsupported timing rules with explicit uncertainty and buying-process reasoning.
- Defined concise inspection, previous-review updates, and compact pipeline review.
- Added buyer adoption risk, pilot success criteria, price-objection diagnosis, and observable next-action outcomes.
- Clarified portable copy-paste use, Claude Code installation, privacy, and evaluation.
- Updated contribution and issue templates for safe reproductions and honest test reporting.

### Compatibility

Recommendations and output differ from v1. Do not compare old qualification totals with v2 judgments or interpret them as win probabilities. Legacy-file cleanup must be explicit; reinstalling must preserve unrelated skills.

## 1.0.0

Initial repository version with a MEDDPICC-based instruction skill, sample inputs, and installation scripts.
