---
name: pr-review
description: Structured Pull Request review workflow for Azure DevOps (via azure-devops ado.py) and GitHub (via gh CLI). Inspects diffs, applies repository domain guidelines, verifies locally when possible, drafts categorized findings, and waits for user confirmation before posting.
---

# Pull Request Review (`pr-review`)

Use this skill to perform a thorough, evidence-backed code review on someone else's Pull Request and prepare review comments and a vote.

## 1. Platform Detection and PR Discovery

Read [platform-detection.md](../dev-flow/references/platform-detection.md) in full to resolve the hosting platform (`Azure DevOps` via `ado.py` or `GitHub` via `gh` CLI) from `git remote -v` and run the read-only discovery commands (`pr --assigned` / `gh pr list --search "review-requested:@me"`, then fetch PR summary and diff).

If the user did not specify a PR ID, list the open assigned PRs and ask which one to review (or proceed if there is only one obvious target).

## 2. Load Applicable Domain Guidelines

Inspect the list of changed files and read the full `../<name>/SKILL.md` only for matching guidelines before evaluating the diff (do not preload unrelated skills, and only cite guidelines you actually read in this session).

**Strict Extension Routing**: Match strictly by **file extension**, not by C-style API usage inside the file. Never load `c-programming-guideline` for `.cpp`/`.hpp`/`.cc` files even if they use `ioctl`, `errno`, `fprintf`, or `extern "C"`; route those exclusively to `cpp-core-guideline`.
- `*.c`, `*.h` -> `c-programming-guideline` (or `kernel-review` for Linux kernel/driver code, which takes precedence over `c-programming-guideline` on conflicting rules such as K&R braces and `goto` cleanup)
- `*.cpp`, `*.hpp`, `*.cc` -> `cpp-core-guideline`
- Firmware / BMC / Redfish / IPMI / D-Bus -> `bmc-architect`
- System boundaries / module interfaces -> `architect`
- Auth, input validation, memory/crypto, external data -> `security-review`

## 3. Deep Review Checklist

Evaluate the diff against these dimensions:
1. **Correctness & Edge Cases**: Off-by-one errors, null/error handling, resource leaks, race conditions, idempotency.
2. **Architecture & Scope**: Are changes minimal and cohesive? Do they respect module boundaries without leaking abstractions?
3. **Security**: Check against CWE-699 categories (buffer/integer bounds, injection, privilege/access checks, credential handling).
4. **Tests & Verification**: Do tests assert observable behavior rather than implementation details? Are failure paths covered?
5. **Local Verification (when checked out)**: If the PR branch is available locally, run relevant build/test commands to confirm whether the code actually builds and passes.

**Empirical Verification for Hardware/Firmware Claims:** When a review finding hinges on hardware, firmware, wire/byte-protocol, register/device-ID, or endianness behavior, do not raise or endorse it on the authority of a code comment, a PR description, or a bot/sanity verdict alone. Those describe *intent*; confirm the actual *behavior* against the running system or device first. A confident static-analysis conclusion that has not been checked against ground truth is a likely candidate for a wrong finding.

Do not nitpick formatting already enforced by linters, and do not invent issues without citing exact `file:line` evidence from the diff.

## 4. Draft Review Output

Present the review to the user structured into four sections:
- **Summary**: 2-3 sentences on what the PR does and overall readiness.
- **Critical (Must Fix)**: Correctness bugs, security issues, data loss risks, or broken invariants. Include `file:line`, impact, and concrete fix suggestion.
- **Suggestions**: Maintainability, simplification, or test coverage improvements.
- **Questions**: Ambiguities or design assumptions that need author clarification.
- **Recommended Vote**: `approve`, `suggestions` (approve with suggestions), `wait` (wait for author), or `reject`.

## 5. Human-in-the-Loop Gate (Mandatory)

**Never post comments or cast a vote without explicit user confirmation.**

After presenting the draft review, ask the user which comments to post and whether to submit the recommended vote. Only after confirmation, execute the platform mutation commands defined in [platform-detection.md](../dev-flow/references/platform-detection.md) (Section 3, Safe Reply and Mutation Transport — never interpolate comment text into a shell command string).
