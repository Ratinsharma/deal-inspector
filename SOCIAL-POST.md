I built something useful.

Deal Inspector — an open-source AI skill that runs forensic MEDDPICC scoring on B2B deals. Free, public repo, no email capture.

→ https://github.com/Ratinsharma/deal-inspector

Install:

— Claude.ai: paste the URL above, it installs itself
— Claude Code: git clone + run install.ps1 (Windows) or install.sh (Mac/Linux)
— Manual: download SKILL.md from the repo, drop it into ~/.claude/skills/

Then say "inspect this deal" and paste your notes.

What it does:

— MEDDPICC scored 0/1/2 on evidence, not sentiment (/16)
— 9 silent-killer checks that never appear in CRM fields
— Commit / Best Case / Omit verdict + realistic close date
— One next action + drafted message + trap-door question
— Multi-deal mode: portfolio view + systemic leak detection

What it will NOT do:

— Fabricate a contact, quote, or date in any drafted message. It marks [CONFIRM] where you must supply it.
— Give partial credit for enthusiasm. Sentiment is scored as absent.

Best way to test it: paste a deal you lost last quarter. See if it names the reason before you tell it.

That's the test that made me trust it.

Tell me what it misses — I'll ship v2.
