# PR Platform Detection and Safe Command Reference

Both `pr-review` and `pr-resolve` resolve the hosting platform from `git remote -v` before running any PR query or mutation.

## 1. Detect Hosting Platform

Run `git remote -v` and match the target remote URL:

- **Azure DevOps**: Matches `dev.azure.com` or `*.visualstudio.com`.
  - Tool: `python ../azure-devops/scripts/ado.py` (relative to the `skills/` directory; requires active `az login`, Zero-PAT).
- **GitHub**: Matches `github.com`.
  - Tool: `gh` CLI (requires active `gh auth status`).

If multiple remotes exist (e.g., `origin` and `upstream`), check which remote hosts the target PR branch or ask the user if ambiguous.

## 2. Read-Only Discovery Commands

### Azure DevOps (`ado.py`)
- Discover PRs assigned to you (for review):
  ```bash
  python ../azure-devops/scripts/ado.py pr --assigned
  ```
- Discover your own active PRs (for resolving comments):
  ```bash
  python ../azure-devops/scripts/ado.py pr --mine
  ```
- Inspect PR summary, files, and threads:
  ```bash
  python ../azure-devops/scripts/ado.py pr <pr_id>
  python ../azure-devops/scripts/ado.py pr <pr_id> --human --comments
  python ../azure-devops/scripts/ado.py pr <pr_id> --for-agent
  ```

### GitHub (`gh`)
- Discover PRs requesting your review:
  ```bash
  gh pr list --search "review-requested:@me"
  ```
- Discover your own active PRs or current branch PR:
  ```bash
  gh pr view --json number,url,title,headRefName
  gh pr list --author "@me"
  ```
- Inspect PR metadata, diff, and review comments:
  ```bash
  gh pr view <pr_id>
  gh pr diff <pr_id>
  gh api repos/{owner}/{repo}/pulls/<pr_id>/comments
  ```

## 3. Safe Reply and Mutation Transport (No Shell Interpolation)

Never interpolate review or reply text into a shell command string (prevents quote-escaping bugs and command injection via backticks or `$()`). Only execute mutations after explicit user confirmation.

### Azure DevOps (`ado.py`)
Because `ado.py` currently accepts `--reply` as a CLI argument, invoke it via an argument array (e.g., Python `subprocess.run([...])` with `shell=False`):
```python
subprocess.run([
    "python", "../azure-devops/scripts/ado.py", "pr", "<pr_id>",
    "--reply", reply_text, "--thread", "<thread_id>", "--resolve"
], check=True)
```
Omit `"--resolve"` when posting a comment without resolving the thread. For reviewer votes:
```bash
python ../azure-devops/scripts/ado.py pr <pr_id> --vote <approve|suggestions|wait|reject>
```

### GitHub (`gh`)
Write the comment or reply body to a temporary file or JSON payload and pass it via `--body-file` or `--input`:
```bash
# Submit PR review
gh pr review <pr_id> --comment --body-file <review.md>

# Reply to an existing review comment thread
gh api --method POST "repos/{owner}/{repo}/pulls/<pr_id>/comments/<comment_id>/replies" --input <payload.json>
```
