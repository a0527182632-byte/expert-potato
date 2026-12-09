# Model routing policy - minimize cost without weakening quality

Claude Code model aliases can resolve to different model versions depending on Anthropic, Bedrock, Google Cloud or another provider. Use aliases rather than pinning a version number unless the user explicitly requests a pinned version. Check `claude --version` and `/model` if a model is unavailable.

## Default routing

| Work | Model | Rule |
|---|---|---|
| Normal implementation, bug fixes, tests, UI changes, parser work | `sonnet` | Default workhorse. Use for most SmartCart development. |
| Small status summaries, log triage, read-only checklist review, test-output condensation | `haiku` subagent | Keep tasks narrow; return only findings and file/line references. |
| Architecture across several subsystems, price-matching algorithm design, data migrations, Firebase security boundaries, severe unexplained production bug | `opus` subagent or main session | Use only when the cost of a wrong design is high. Return a decision memo, then switch implementation back to Sonnet. |
| Long planning followed by coding | `opusplan` main-session alias, when available | Uses Opus for planning and Sonnet for execution in supported Claude Code versions. |

## Practical commands

- Set the usual main session model once: `/model sonnet`.
- For a complex architectural task: `/model opus` to reason through the design, then `/model sonnet` for implementation.
- Where available, `/model opusplan` is a convenient plan-then-execute mode.
- The `smartcart-reviewer` subagent is configured with `model: haiku`.
- The `smartcart-architect` subagent is configured with `model: opus` and is read-only.

## Cost controls

- Do not call Opus for routine edits, formatting, ordinary tests, status updates or short log summaries.
- Do not spawn a subagent for every task. Use the Haiku reviewer only for multi-file, data-sensitive or security-sensitive changes, or when local tests fail unexpectedly.
- Use Opus only when at least one trigger above applies. Ask it for a concise design/decision, not a second implementation.
- Keep subagent results short; do not paste full logs into the main context.
- Prefer targeted `grep`/`read` over reading the whole repository. Read the changed files and their direct callers/tests.
- Use compact closeout reports: task ID, files changed, checks run, results, next task.
- Do not rerun an unchanged full test suite after every file write. The edit-time hook is intentionally cheap; full tests run at task close.

## Important limitation

A Skill cannot silently switch the active main conversation model on its own. It can route delegated subagents by their `model` field, and it can instruct the developer to use `/model` or `opusplan` at the correct stage. Do not claim automatic main-session model switching unless the user configures a Claude Code feature that explicitly supports it.
