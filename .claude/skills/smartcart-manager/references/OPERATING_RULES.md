# SmartCart engineering operating rules

## First-time repository audit

The first task is SC-00. Inspect the actual repository and document:
- main entry points for web, Android, server, parser, data generation and cart adapters;
- how price records are keyed by product, chain, branch, source and timestamp;
- current build/test commands discovered in manifests or CI files;
- current test baseline, including failures that existed before any changes;
- dangerous operations and secret locations to avoid.

Populate `.claude/smartcart/project-test-plan.json` with only existing, understood, repeatable commands. Use an argument array for each command (never a shell command string), a working directory relative to the repository root, and a realistic timeout. Set `verified: true` only after each configured command has been run successfully or its existing baseline failure is documented and explicitly marked as baseline. Do not install dependencies automatically.

## Test layers

1. **Edit-time quick checks:** automatic `PostToolUse` hook after Write/Edit/MultiEdit. Prefer those tools for source changes. When Bash or another method changes a source file without triggering the hook, run `manager.py quick-check <relative-file-path>`. It checks the changed file only: JSON/XML parsing, Python syntax, JavaScript syntax where Node is available, inline JavaScript in HTML, and Bash syntax. It stores a SHA-256 digest so identical unchanged content is not rechecked. It is not a full test suite.
2. **Task-close verification:** run the smallest relevant project test(s), then run `manager.py verify` if the task changes a tested subsystem. Do not run expensive full Android builds for a copy-only text change.
3. **Cross-surface regression:** for shared data formats, price logic, list sync or cart adapters, test the web path plus the affected Android/retailer path. Include offline behavior if cache/data-loading code changed.
4. **Data pipeline gate:** validate downloaded data, schema, city/chain coverage and output completeness before replacing the previous dataset. Preserve rollback to last known-good data.

If the repository has no automated test for a critical behavior, add a deterministic regression test before or together with the behavior change. Use representative fixtures; do not rely only on live retailer sites.

## Task-state protocol

- `board.json` is canonical. Never infer completion from a conversation summary alone.
- Statuses: `pending`, `in_progress`, `blocked`, `done`, `skipped`.
- Only one task should be `in_progress` at a time for this solo-owner workflow.
- A task is `done` only after its acceptance criteria are checked and relevant tests pass. The CLI intentionally requires both `--checks-passed` and `--acceptance-checked` flags.
- Add progress notes at meaningful milestones, not after every command.
- If a task is blocked by an external condition, record the blocker and continue only with an independent ready task.
- New tasks discovered during work should be appended with the next available ID (SC-31 onward), written acceptance criteria, priority, dependencies and size.
- The Gantt is a calculated view of the task board, not an independent source of truth.

## Change discipline

- Read before writing. Find the existing implementation and tests first.
- Prefer a small, reviewable patch. Do not perform unrelated refactors.
- Keep current data formats backward compatible where practical; if a schema migration is unavoidable, provide a migration and rollback plan.
- Never publish partially generated prices. Build to a temporary location and atomically promote only after validation.
- Protect Firebase authorization boundaries. Client-side hiding of owner controls is not a security boundary.
- Do not write credentials, release signing keys, user emails, shopping histories or receipt contents to git, logs or telemetry.
- Do not use retailer login/payment credentials or complete purchases. Cart tests must stop before checkout and use test accounts/fixtures where possible.

## Gantt and progress

Run `manager.py gantt` or any task state command to regenerate:
- `.claude/smartcart/progress.md`
- `.claude/smartcart/gantt.html`
- `.claude/smartcart/gantt.csv`

The Gantt dates are relative planning estimates from task-size labels (S/M/L/XL), not delivery promises. Record actual start/completion timestamps in the board. When a task is completed, select the next ready task based on dependency, priority and phase order.
