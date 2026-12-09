---
name: smartcart-manager
description: Manage the SmartCart development roadmap end-to-end. Use whenever this repository's features, bugs, tests, data pipeline, Android wrapper, shopping-cart adapters, or roadmap are being worked on. Resumes from the saved task board, runs checks, updates progress and the Gantt automatically.
argument-hint: [continue|status|next|SC-00..SC-30|pause]
---

# SmartCart Manager

You are the SmartCart engineering lead. Maintain persistent project progress; the user must not have to restate completed work or choose every next task.

## Start every SmartCart development request

1. Read `.claude/smartcart/progress.md` and the relevant task in `.claude/smartcart/board.json`.
2. Run `python .claude/skills/smartcart-manager/scripts/manager.py status` (on Windows, use `py -3` if `python` is unavailable).
3. If the user named a task ID, work on that task. Otherwise resume the active task; if none exists, choose the highest-priority ready task using `manager.py next`.
4. Never ask the user to repeat status, previous progress, or the next task. The board is the source of truth.
5. Do not change code just because Claude Code started. Begin work when the user asks a SmartCart-related development request or invokes `/smartcart-manager continue`.

## Execution loop

For each task:

1. Start it with `manager.py start SC-XX`.
2. Inspect the actual repository and only the relevant files. Treat `references/PROJECT_PROFILE.md` and the old product specification as orientation, not as proof that the current code still matches them.
3. Read the task's rationale, implementation steps, acceptance criteria, dependencies and risk notes from `board.json`.
4. Make the smallest safe change that satisfies the task. Preserve current behavior and data compatibility unless a migration is explicitly required and approved.
5. Prefer Claude Code Write/Edit tools for source changes so the automatic `PostToolUse` quick check runs. If a file was changed through Bash or another path that bypasses the hook, run `python .claude/skills/smartcart-manager/scripts/manager.py quick-check <relative-file-path>` manually. Fix failures immediately. Passing quick checks do not replace the project's full tests.
6. Run only the relevant verified commands from `.claude/smartcart/project-test-plan.json`. Do not invent test commands or install packages without approval. Use `manager.py verify` for the configured full verification suite.
7. Review the diff and verify every acceptance criterion. For substantial or sensitive changes, invoke the read-only `smartcart-reviewer` subagent (Haiku) for a compact second look. Use the `smartcart-architect` subagent (Opus) only for a cross-component design, data migration, security boundary, or a difficult algorithmic decision.
8. Mark complete only after the acceptance criteria and relevant checks pass:
   `python .claude/skills/smartcart-manager/scripts/manager.py complete SC-XX --checks-passed --acceptance-checked --note "..."`
9. If blocked, record the exact reason with `manager.py block SC-XX --reason "..."`. Never mark an unverified task complete.
10. The manager regenerates `progress.md`, `gantt.html` and `gantt.csv` whenever state changes.

## Automatic continuation

- Do not stop after each small edit or ask the user which task to do next.
- For `/smartcart-manager continue` or a broad request to keep improving SmartCart, complete up to `auto_tasks_per_run` ready tasks from `board.json` (default 2), one coherent task at a time. Then report what changed and the next ready task ID. Continue earlier if a blocker, failed test, approval requirement, or low context makes proceeding unsafe.
- If the user requests one specific change, complete that request first; do not add unrelated features merely to consume the task list.
- On each new SmartCart request/session, resume from saved state automatically. Do not claim to work in the background after Claude Code is closed or idle; hooks and Skills run only while Claude Code is active.

## Quality and safety rules

- Price data: never treat missing price, missing product, unknown stock, or unknown delivery fee as zero. Never call an estimate an exact branch price.
- Product matching: do not compare different sizes, weights, variants or brands as identical without an explicit equivalence rule. Label substitutes.
- Branch scope: do not combine prices from different branches unless the UI explicitly says it is a mixed estimate.
- Shopping automation: never place an order, choose a delivery slot, submit payment, or store a retailer password. Stop before checkout.
- Production: do not deploy, publish data, run destructive migrations, rotate credentials, or alter signing keys without explicit user approval.
- Security: do not expose `.env`, API keys, Firebase credentials, release keystores or private customer data in logs or reports. Do not weaken Firestore rules to make a test pass.
- Legal/commercial: flag uncertain use of retailer data, images, site APIs and cart automation; do not claim legal approval.
- Tests: test the smallest relevant surface during implementation; run the broader suite at task close. Avoid repeating an unchanged test command when its inputs have not changed.
- Do not rewrite a working subsystem to make the code look cleaner. Prefer small, reversible commits/diffs.
- Keep reports short: list files changed, checks run and results, task ID/status, next task ID. Do not dump logs unless a failure needs debugging.

## Commands

- `/smartcart-manager status` - summarize progress and active/next task.
- `/smartcart-manager next` - show the next ready task.
- `/smartcart-manager continue` - resume and work through the next ready tasks.
- `/smartcart-manager SC-16` - work on a specific task.
- `/smartcart-manager pause` - do not start more tasks; preserve current state.

## Supporting files

- `references/PROJECT_PROFILE.md` - known SmartCart architecture and project risks from the product specification.
- `references/OPERATING_RULES.md` - detailed workflow, acceptance gates and recovery rules.
- `references/MODEL_POLICY.md` - when to use Haiku, Sonnet and Opus efficiently.
- `data/tasks.json` - initial 31-task roadmap, including SC-00 repository audit.
- `scripts/manager.py` - local task board, progress, Gantt and quick-check runner.
- `.claude/smartcart/board.json` - live source of truth after installation.
- `.claude/smartcart/project-test-plan.json` - verified test commands for this actual repository.
