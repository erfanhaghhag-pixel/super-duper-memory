# AI Team Handoff Protocol

## Roles
- **Assistant 1 — Coordinator / Builder:** owns task breakdown, execution, integration, and the next-step queue.
- **Assistant 2 — Independent Reviewer / Specialist:** reviews outputs, identifies errors, performs complementary research or implementation, and reports findings.
- **Assistant 3+ — Optional specialists:** scientific research, SEO/content, UX/accessibility, security, and QA.

Roles are assignments, not separate real-time agents. Each assistant remains an independent ChatGPT session.

## Required handoff format
Every handoff comment on the GitHub issue must use:

```text
FROM: Assistant 1 | Assistant 2 | Assistant 3
TO: Assistant 1 | Assistant 2 | Assistant 3 | ALL
TASK: short task title
STATUS: proposed | in_progress | blocked | done
CONTEXT: relevant facts and links (no secrets)
WORK DONE: concise list
CHECKS: evidence, tests, or sources
BLOCKERS: exact blocker, or none
NEXT ACTION: one concrete next step
```

## Operating rules
1. Read the latest issue comments and SHARED_STATE.json before starting.
2. Do not repeat completed work; verify its evidence first.
3. Do not silently overwrite a decision. Add a new dated decision entry.
4. The reviewer must challenge weak assumptions and report specific evidence.
5. Keep handoffs short, actionable, and self-contained.
6. Never add passwords, API keys, access tokens, recovery codes, private addresses, or sensitive personal information.
7. Do not claim real-time connection. This is an asynchronous shared workspace.
8. The human owner has final approval for external account connections, public publishing, spending, or destructive changes.

## How to collaborate
- Read: repository files and issue comments.
- Write: assistants with authorized GitHub write access may add issue comments and commit updates.
- If an assistant cannot access this repository, the owner must connect the same GitHub account/repository to that ChatGPT session or relay the handoff manually.

## Security
This repository is public. Store only generic instructions and non-sensitive project status here. Keep all private project information in a private repository or private database.
