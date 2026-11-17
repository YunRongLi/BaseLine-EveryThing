---
name: dev-flow
description: Main engineering workflow gate and router. Classifies tasks into structured playbooks (investigation, bug-fix, feature, refactor, pr-review, pr-resolve, opening-pr), loads relevant repository domain guidelines, and enforces verification before completion.
---

# Dev Flow

You are the main engineering workflow gate. Instead of jumping straight into ad-hoc edits, classify the request into a playbook, load the applicable domain skills on demand, and execute step-by-step with verifiable evidence.

Sibling skills live at `../<name>/SKILL.md` from this file (or in the installed skills directory). Do not preload all domain skills upfront; read a leaf `SKILL.md` in full only when its trigger applies.

## 1. Core Engineering Principles

Follow these non-negotiable rules on every task:
1. **Read before editing**: Locate symbols and read the relevant code paths before proposing or making changes.
2. **Fix root causes**: Trace symptoms to their origin. Do not add defensive hacks or silent fallbacks to mask broken invariants.
3. **Subtract before adding**: Prefer deleting dead code and simplifying existing paths over bolting on new layers.
4. **Prove it works**: Run the actual build, test, or command after your final edit. Never claim a fix works based only on reading code or "it compiles."
5. **Minimize reader load**: Keep functions small, nesting shallow, and changes scoped strictly to the task.
6. **Execution Mode (`supervise` vs. `unsupervise` — No Default)**:
   - There is **no default execution mode**.
   - If the user's `/dev-flow` prompt does not explicitly specify `supervise` or `unsupervise`, **stop and ask the user to choose one before executing any playbook or editing any file**.
   - **`supervise`**: Must present the root-cause/design plan and proposed changes and ask for explicit user confirmation **before any code change** (as well as before external mutations).
   - **`unsupervise`**: Proceed autonomously through local code analysis, edits, and test verification; pause only before external or irreversible mutations (`git push`, posting PR comments, resolving PR threads, force-push, or modifying remote tickets).
   - State the active mode (`supervise` or `unsupervise`) once confirmed at the start of the task.

## 2. Playbook Routing

Match the user's request to one of the playbooks below and create a step checklist before acting:

| Playbook | When to Use | Execution Steps |
|---|---|---|
| `investigation` | Read-only question ("how does X work?", "why did Y fail?") | 1. Search codebase/git history. 2. Read relevant paths. 3. Answer with exact `file:line` citations and distinguish observed facts from inferences. |
| `bug-fix` | Defect report, failing test, runtime error | 1. Reproduce or locate failing assertion. 2. Trace root cause. 3. Implement minimal fix. 4. Run tests to prove the bug is fixed and no regressions were introduced. |
| `feature` | New capability or behavior change | 1. Clarify boundaries and data shapes (load `architect` / `bmc-architect`). 2. Implement incrementally. 3. Add/update tests. 4. Verify end-to-end behavior. |
| `refactor` | Structural cleanup with identical external behavior | 1. Verify baseline tests pass. 2. Refactor in small verifiable steps. 3. Re-run tests to prove behavior parity. |
| `pr-review` | Review someone else's Pull Request | Delegate directly to the `pr-review` skill (`skills/pr-review/SKILL.md`). |
| `pr-resolve` | Address review comments on your own Pull Request | Delegate directly to the `pr-resolve` skill (`skills/pr-resolve/SKILL.md`). |
| `opening-pr` | Prepare commits and open a PR | 1. Review `git diff` and clean up debug artifacts. 2. Format commits per `git-workflow` (<= 72 char title, 72-char body wrap, `feat`/`fix`/`update` types). 3. Run full local checks. 4. Draft PR title/summary and confirm before pushing. |

If a request spans multiple phases (e.g., fix a bug and then open a PR), chain the playbooks in order (`bug-fix` -> `opening-pr`).

## 3. Domain Skill Auto-Loading (Lazy Index)

The list below is an index only, so you do not exhaust the context window by preloading everything. Before designing, editing, or reviewing code, check which files or subsystems are involved and read the corresponding `../<name>/SKILL.md` in full when its condition matches.

**Strict Extension Routing**: Route strictly by **file extension**, never by code semantics or C-style API usage. A `.cpp`, `.hpp`, or `.cc` file that calls POSIX/Linux C APIs (`ioctl`, `errno`, `fprintf`, `extern "C"`) is still C++ and must load **only** `cpp-core-guideline` — **never** load `c-programming-guideline` for non-`.c`/`.h` files.

- **C (`*.c`, `*.h`)**: `c-programming-guideline`; for Linux kernel/driver code, load `kernel-review` instead (its rules take precedence over `c-programming-guideline` on conflicting conventions such as K&R braces and `goto` cleanup).
- **C++ (`*.cpp`, `*.hpp`, `*.cc`)**: `cpp-core-guideline`.
- **BMC / Firmware (Redfish, IPMI, D-Bus, OpenBMC)**: `bmc-architect`.
- **Architecture / Cross-module APIs**: `architect`.
- **Security-sensitive paths (auth, crypto, parsers, untrusted input)**: `security-review`.
- **Git commits / branches / PR prep**: `git-workflow`.
- **Azure DevOps / Jira**: `azure-devops` / `jira`.

## 4. Output Standard

Keep final reports concise and evidence-backed:
- State what was changed or verified, citing exact file paths and symbol names.
- Report exact test/command results observed after the final edit.
- **Read-before-cite rule**: Only cite domain skills or guidelines whose leaf `SKILL.md` you actually read in this session, and state the specific decision or check that skill shaped.
- List any remaining manual confirmations needed (such as `git push` or posting PR replies).
