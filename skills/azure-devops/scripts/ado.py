#!/usr/bin/env python3
"""
Azure DevOps CLI Tool for AI Agents and Engineers.
Authentication strictly uses Azure CLI ('az login') OAuth 2.0 Bearer tokens (Zero-PAT policy).
Adheres strictly to no-icons and no-emojis output rules.
Supports multi-profile, multi-domain environments and assigned reviewer filtering.
"""

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Optional

# Ensure lib directory is in sys.path
SCRIPT_DIR = Path(__file__).resolve().parent
LIB_DIR = SCRIPT_DIR / "lib"
if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))

from lib.auth import AzureCliAuthProvider
from lib.client import AzureDevOpsClient
from lib.config import ProfileConfig, ToolConfig
from lib.exceptions import AdoAuthError, AdoError, AdoNotFoundError
from lib.formatter import (
    PRAgentMarkdownReporter,
    PRTerminalFormatter,
    WIAgentMarkdownReporter,
    WITerminalFormatter,
)
from lib.pull_requests import (
    PR_STATE_VALUES,
    THREAD_FILTER_STATUS_VALUES,
    PullRequestService,
    parse_iso_datetime,
)
from lib.work_items import WI_STATE_VALUES, WorkItemService


def get_client(
    config: ToolConfig,
    org: Optional[str] = None,
    project: Optional[str] = None,
    profile_name: Optional[str] = None,
) -> AzureDevOpsClient:
    active_profile = config.get_active_profile(profile_override=profile_name, project_override=project)
    target_org = org or active_profile.organization or config.organization
    if not target_org:
        print("Error: Azure DevOps organization is not configured.", file=sys.stderr)
        print("Configure organization via 'ado config --set organization=<URL>' or set ADO_ORGANIZATION env var.", file=sys.stderr)
        sys.exit(1)

    target_proj = project or active_profile.project or config.project or None
    cfg_dir = active_profile.azure_config_dir or config.azure_config_dir or None
    tenant = active_profile.tenant or config.tenant or None
    resource_id = active_profile.resource_id or config.resource_id or None

    auth_provider = AzureCliAuthProvider(
        azure_config_dir=cfg_dir,
        tenant=tenant,
        resource_id=resource_id,
    )
    return AzureDevOpsClient(organization=target_org, project=target_proj, auth_provider=auth_provider)


def cmd_config(args: argparse.Namespace, config: ToolConfig) -> int:
    profile_target = getattr(args, "profile", None)

    if args.set:
        target_obj = config
        if profile_target:
            if profile_target not in config.profiles:
                config.profiles[profile_target] = ProfileConfig()
            target_obj = config.profiles[profile_target]

        for item in args.set:
            if "=" not in item:
                print(f"Error: Invalid configuration format '{item}'. Use key=value.", file=sys.stderr)
                return 1
            key, val = item.split("=", 1)
            key = key.strip()
            val = val.strip()

            if hasattr(target_obj, key):
                if key == "projects":
                    target_obj.projects = [p.strip() for p in val.split(",") if p.strip()]
                else:
                    setattr(target_obj, key, val)
                print(f"Set {key} = {val}")
            elif key == "active_profile":
                config.active_profile = val
                print(f"Set active_profile = {val}")
            else:
                print(f"Error: Unknown configuration key '{key}'.", file=sys.stderr)
                return 1

        if args.local:
            saved_path = config.save_local()
            print(f"Configuration saved locally to {saved_path}")
        else:
            saved_path = config.save_global()
            print(f"Configuration saved globally to {saved_path}")
        return 0

    # Display configuration
    resolved_profile = config.get_active_profile(profile_override=profile_target)
    print("Azure DevOps Skill Configuration:")
    print("-" * 50)
    print(f"Active Profile  : {profile_target or config.active_profile}")
    if config.profiles:
        print(f"Available Profiles: {', '.join(config.profiles.keys())}")
    print(f"Organization    : {resolved_profile.organization or config.organization or '(Not configured)'}")
    print(f"Azure Config Dir: {resolved_profile.azure_config_dir or config.azure_config_dir or '(Default)'}")
    print(f"Default Project : {resolved_profile.project or config.project or '(Not configured)'}")
    projects_display = resolved_profile.projects or config.projects
    print(f"Projects List   : {', '.join(projects_display) if projects_display else '(Empty)'}")
    print(f"Author / User   : {config.get_author() or '(Not detected)'}")
    print(f"Download Dir    : {config.download_dir}")
    print(f"Output Dir      : {config.output_dir}")
    print("-" * 50)
    return 0


def cmd_pr(args: argparse.Namespace, config: ToolConfig) -> int:
    profile_name = getattr(args, "profile", None)
    active_profile = config.get_active_profile(profile_override=profile_name, project_override=args.project)
    client = get_client(config, org=args.org, project=args.project, profile_name=profile_name)
    pr_service = PullRequestService(client)

    if args.list or not args.pr_id:
        pr_state = getattr(args, "state", "active") or "active"
        since = getattr(args, "since", None)
        until = getattr(args, "until", None)
        limit = getattr(args, "limit", None)

        try:
            min_dt = parse_iso_datetime(since, end_of_day=False) if since else None
            max_dt = parse_iso_datetime(until, end_of_day=True) if until else None
            if min_dt and max_dt and min_dt > max_dt:
                raise ValueError("--since must be earlier than or equal to --until.")
        except ValueError as e:
            print(f"Error: Invalid date filter: {str(e)}", file=sys.stderr)
            return 1

        author_filter = args.author.strip() if args.author else None
        reviewer_filter = args.reviewer.strip() if getattr(args, "reviewer", None) else None
        creator_id = None
        reviewer_id = None

        current_user = pr_service.get_current_user()

        if args.mine:
            if current_user and current_user.get("id"):
                creator_id = current_user.get("id")
                author_filter = (
                    current_user.get("customDisplayName")
                    or current_user.get("providerDisplayName")
                    or config.get_author()
                )
            elif config.get_author():
                author_filter = config.get_author()

        if getattr(args, "assigned", False):
            if current_user and current_user.get("id"):
                reviewer_id = current_user.get("id")
            elif config.get_author():
                reviewer_filter = config.get_author()

        projects_to_query = []
        if args.project:
            projects_to_query = [args.project]
        elif active_profile.projects:
            projects_to_query = list(active_profile.projects)
        elif active_profile.project:
            projects_to_query = [active_profile.project]
        elif config.projects:
            projects_to_query = list(config.projects)
        elif config.project:
            projects_to_query = [config.project]
        else:
            projects_to_query = [None]

        all_prs = []
        seen_ids = set()

        for proj in projects_to_query:
            try:
                prs = pr_service.list_pull_requests(
                    project=proj,
                    creator_id=creator_id,
                    reviewer_id=reviewer_id,
                    status=pr_state,
                    top=limit,
                    min_time=since,
                    max_time=until,
                )
                for p in prs:
                    if p.id not in seen_ids:
                        if not creator_id and author_filter and not p.matches_author(author_filter):
                            continue
                        if not reviewer_id and reviewer_filter and not p.has_reviewer(reviewer_filter):
                            continue
                        seen_ids.add(p.id)
                        all_prs.append(p)
            except Exception as e:
                print(f"Warning: Failed querying PRs for project '{proj}': {str(e)}", file=sys.stderr)

        if args.json:
            out_list = [
                {
                    "id": p.id,
                    "title": p.title,
                    "status": p.status,
                    "creation_date": p.creation_date,
                    "author": p.created_by,
                    "project": p.project_name,
                    "repo": p.repository_name,
                    "source": p.source_branch,
                    "target": p.target_branch,
                    "url": p.web_url,
                }
                for p in all_prs
            ]
            print(json.dumps(out_list, indent=2))
        else:
            filter_desc = None
            if getattr(args, "assigned", False):
                filter_desc = "assigned to current user as reviewer"
            elif author_filter:
                filter_desc = f"for author '{author_filter}'"
            elif reviewer_filter:
                filter_desc = f"for reviewer '{reviewer_filter}'"
            print(
                PRTerminalFormatter.format_pr_list(
                    all_prs,
                    author_filter=author_filter,
                    filter_desc=filter_desc,
                    state=pr_state,
                )
            )
        return 0

    # Specific PR inspection
    pr_id = int(args.pr_id)
    try:
        pr = pr_service.get_pull_request(pr_id, project=args.project)
    except AdoError as e:
        print(f"Error fetching Pull Request #{pr_id}: {str(e)}", file=sys.stderr)
        return 1

    # Check for direct review actions on PR
    if getattr(args, "vote", None):
        try:
            pr_service.set_vote(
                pr_id=pr.id,
                vote=args.vote,
                repository_id=pr.repository_id,
                project=pr.project_name,
            )
            print(f"Successfully submitted review vote '{args.vote}' on PR #{pr.id}.")
        except Exception as e:
            print(f"Error submitting review vote: {str(e)}", file=sys.stderr)
            return 1
        if (
            not getattr(args, "reply", None)
            and not getattr(args, "comment", None)
            and not getattr(args, "comment_file", None)
            and not args.for_agent
            and not args.json
        ):
            return 0

    if getattr(args, "comment", None) or getattr(args, "comment_file", None):
        if getattr(args, "comment", None) and getattr(args, "comment_file", None):
            print("Error: --comment and --comment-file are mutually exclusive.", file=sys.stderr)
            return 1
        if getattr(args, "thread", None):
            print("Error: --thread cannot be used when creating a new comment thread (use --reply instead).", file=sys.stderr)
            return 1

        comment_text = getattr(args, "comment", None)
        comment_file = getattr(args, "comment_file", None)
        if comment_file:
            try:
                with open(comment_file, "r", encoding="utf-8") as f:
                    comment_text = f.read()
            except OSError as e:
                print(f"Error reading comment file '{comment_file}': {str(e)}", file=sys.stderr)
                return 1

        status = getattr(args, "status", None) or "active"
        try:
            res = pr_service.create_thread(
                pr_id=pr.id,
                comment_text=comment_text,
                repository_id=pr.repository_id,
                status=status,
                file_path=getattr(args, "file", None),
                line=getattr(args, "line", None),
                end_line=getattr(args, "end_line", None),
                side=getattr(args, "side", "right") or "right",
                project=pr.project_name,
            )
            thread_id = res.get("id")
            location = ""
            if getattr(args, "file", None):
                location = f" on {args.file}"
                if getattr(args, "line", None) is not None:
                    end_l = getattr(args, "end_line", None)
                    location += f":{args.line}" if end_l is None or end_l == args.line else f":{args.line}-{end_l}"
            print(f"Successfully created Thread #{thread_id}{location} on PR #{pr.id}.")
        except Exception as e:
            print(f"Error creating review thread: {str(e)}", file=sys.stderr)
            return 1
        if not getattr(args, "reply", None) and not args.for_agent and not args.json:
            return 0

    if getattr(args, "reply", None):
        if not getattr(args, "thread", None):
            print("Error: --thread <id> is required when replying to a review thread.", file=sys.stderr)
            return 1
        status = "fixed" if getattr(args, "resolve", False) else getattr(args, "status", None)
        try:
            pr_service.reply_to_thread(
                pr_id=pr.id,
                thread_id=int(args.thread),
                comment_text=args.reply,
                repository_id=pr.repository_id,
                status=status,
                project=pr.project_name,
            )
            msg = f"Successfully posted reply to Thread #{args.thread} on PR #{pr.id}."
            if status:
                msg += f" (Status updated to {status})"
            print(msg)
        except Exception as e:
            print(f"Error posting reply to review thread: {str(e)}", file=sys.stderr)
            return 1
        if not args.for_agent and not args.json:
            return 0

    # Fetch rich context
    comments_only = getattr(args, "comments_only", False)
    if not comments_only:
        try:
            pr.commits = pr_service.get_commits(
                pr_id=pr.id,
                repository_id=pr.repository_id,
                project=pr.project_name,
            )
        except Exception:
            pr.commits = []

        try:
            pr.changed_files = pr_service.get_changed_files(
                pr_id=pr.id,
                repository_id=pr.repository_id,
                project=pr.project_name,
            )
        except Exception:
            pr.changed_files = []
    else:
        pr.commits = []
        pr.changed_files = []

    thread_status_filter = getattr(args, "thread_status", None)
    fetch_active_only = not args.all and thread_status_filter is None
    try:
        threads = pr_service.get_threads(
            pr_id=pr.id,
            repository_id=pr.repository_id,
            project=pr.project_name,
            active_only=fetch_active_only,
        )
    except Exception as e:
        print(f"Warning: Error fetching review threads: {str(e)}", file=sys.stderr)
        threads = []

    if thread_status_filter and thread_status_filter != "all":
        threads = [t for t in threads if t.normalized_status == thread_status_filter]

    if getattr(args, "thread", None) and not getattr(args, "reply", None):
        target_tid = int(args.thread)
        threads = [t for t in threads if t.id == target_tid]
        if not threads:
            print(f"Thread #{target_tid} not found on PR #{pr.id}.")
            return 0

    if getattr(args, "human", False):
        threads = [t for t in threads if t.is_human_thread]
    elif getattr(args, "bots", False):
        threads = [t for t in threads if t.is_bot_thread]

    if args.json:
        threads_data = [
            {
                "id": t.id,
                "status": t.status,
                "type": "human" if t.is_human_thread else "bot",
                "file_path": t.file_path,
                "line_start": t.line_start,
                "line_end": t.line_end,
                "comments": [
                    {
                        "author": c.author_name,
                        "author_name": c.author_name,
                        "author_email": c.author_email,
                        "author_details": {
                            "displayName": c.author_name,
                            "uniqueName": c.author_email,
                            "id": c.author_id,
                        },
                        "is_bot": c.is_bot,
                        "date": c.published_date,
                        "content": c.content,
                    }
                    for c in t.human_comments
                ],
            }
            for t in threads
        ]
        if comments_only:
            print(json.dumps(threads_data, indent=2))
            return 0

        out_data = {
            "id": pr.id,
            "title": pr.title,
            "description": pr.description,
            "project": pr.project_name,
            "repository": pr.repository_name,
            "source_branch": pr.source_branch,
            "target_branch": pr.target_branch,
            "author": pr.created_by,
            "reviewers": [
                {
                    "name": r.get("displayName"),
                    "vote": r.get("vote", 0),
                    "required": r.get("isRequired", False),
                }
                for r in pr.reviewers
            ],
            "commits": pr.commits,
            "changed_files": pr.changed_files,
            "url": pr.web_url,
            "threads": threads_data,
        }
        print(json.dumps(out_data, indent=2))
        return 0

    agent_prompt_md = PRAgentMarkdownReporter.generate_agent_prompt(
        pr=pr,
        threads=threads,
        active_only=not args.all,
        comments_only=comments_only,
    )

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(agent_prompt_md)
        print(f"Review prompt saved to: {out_path}")

    if args.for_agent:
        print(agent_prompt_md)
    elif getattr(args, "compact", False):
        print(PRTerminalFormatter.format_threads_summary(pr, threads))
    else:
        print(PRTerminalFormatter.format_threads_terminal(pr, threads, comments_only=comments_only))

    return 0


def cmd_wi(args: argparse.Namespace, config: ToolConfig) -> int:
    profile_name = getattr(args, "profile", None)
    client = get_client(config, org=args.org, project=args.project, profile_name=profile_name)
    wit_service = WorkItemService(client)

    if args.mine:
        limit = getattr(args, "limit", 25)
        if limit is None:
            limit = 25
        if limit <= 0:
            print("Error: --limit must be a positive integer.", file=sys.stderr)
            return 1
        try:
            items = wit_service.list_my_work_items(
                project=args.project or config.project,
                item_type=args.type,
                state=getattr(args, "state", "active") or "active",
                top=limit,
            )
        except Exception as e:
            print(f"Error querying assigned work items: {str(e)}", file=sys.stderr)
            return 1

        if args.json:
            out_list = [
                {
                    "id": item.id,
                    "title": item.title,
                    "state": item.state,
                    "type": item.work_item_type,
                    "project": item.project,
                    "assigned_to": item.assigned_to,
                    "attachments": len(item.attachments),
                }
                for item in items
            ]
            print(json.dumps(out_list, indent=2))
        else:
            print(WITerminalFormatter.format_work_item_list(items))
        return 0

    if not args.work_item_id:
        print("Error: Work Item ID or --mine required.", file=sys.stderr)
        return 1

    try:
        work_item_id = int(args.work_item_id)
        include_comments = not getattr(args, "no_comments", False)
        include_relations = not getattr(args, "no_relations", False)
        work_item = wit_service.get_work_item(
            work_item_id,
            include_comments=include_comments,
            include_relations=include_relations,
        )
    except Exception as e:
        print(f"Error retrieving Work Item #{args.work_item_id}: {str(e)}", file=sys.stderr)
        return 1

    # Optional attachment download
    if args.download and work_item.attachments:
        target_dir = Path(args.output_dir or config.download_dir) / f"wi_{work_item.id}"
        print(f"Downloading {len(work_item.attachments)} attachments to {target_dir}...")
        downloaded = wit_service.download_attachments(work_item, target_dir)
        for d in downloaded:
            print(f"  - Downloaded: {d.name}")

    if args.json:
        out_data = {
            "id": work_item.id,
            "title": work_item.title,
            "state": work_item.state,
            "type": work_item.work_item_type,
            "project": work_item.project,
            "assigned_to": work_item.assigned_to,
            "description": work_item.description,
            "repro_steps": work_item.repro_steps,
            "tags": work_item.tags,
            "attachments": [{"name": a.name, "url": a.url} for a in work_item.attachments],
            "related_items": [
                {
                    "id": r.id,
                    "relation": r.relation_name,
                    "title": r.title,
                    "type": r.work_item_type,
                    "state": r.state,
                    "url": r.web_url,
                }
                for r in work_item.related_items
            ],
            "comments": [
                {
                    "id": c.id,
                    "author": c.author,
                    "date": c.published_date,
                    "text": c.text,
                }
                for c in work_item.comments
            ],
            "url": work_item.web_url,
        }
        print(json.dumps(out_data, indent=2))
        return 0

    if args.for_agent:
        md = WIAgentMarkdownReporter.generate_agent_prompt(work_item)
        print(md)
    else:
        print(WITerminalFormatter.format_work_item(work_item))

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(WIAgentMarkdownReporter.generate_agent_prompt(work_item))
        print(f"\nWork item document saved to: {out_path}")

    return 0


def cmd_download(args: argparse.Namespace, config: ToolConfig) -> int:
    profile_name = getattr(args, "profile", None)
    client = get_client(config, org=args.org, profile_name=profile_name)
    dest_path = Path(args.output) if args.output else Path("./downloaded_file")

    print(f"Downloading from {args.url} to {dest_path}...")
    try:
        client.download_file(args.url, dest_path)
        print(f"Saved: {dest_path}")
        return 0
    except Exception as e:
        print(f"Download error: {str(e)}", file=sys.stderr)
        return 1


def cmd_reply(args: argparse.Namespace, config: ToolConfig) -> int:
    profile_name = getattr(args, "profile", None)
    client = get_client(config, org=args.org, project=args.project, profile_name=profile_name)

    if args.type == "wi":
        wit_service = WorkItemService(client)
        try:
            wit_service.add_comment(int(args.id), args.comment)
            print(f"Successfully posted comment to Work Item #{args.id}.")
            return 0
        except Exception as e:
            print(f"Error posting comment to Work Item: {str(e)}", file=sys.stderr)
            return 1
    elif args.type == "pr":
        if not args.thread:
            print("Error: --thread is required when replying to a PR.", file=sys.stderr)
            return 1
        pr_service = PullRequestService(client)
        status = "fixed" if getattr(args, "resolve", False) else getattr(args, "status", None)
        try:
            pr_service.reply_to_thread(
                pr_id=int(args.id),
                thread_id=int(args.thread),
                comment_text=args.comment,
                repository_id=args.repo,
                status=status,
                project=args.project,
            )
            msg = f"Successfully posted reply to Thread #{args.thread} on PR #{args.id}."
            if status:
                msg += f" (Status updated to {status})"
            print(msg)
            return 0
        except Exception as e:
            print(f"Error posting reply to PR thread: {str(e)}", file=sys.stderr)
            return 1

    print(f"Error: Unsupported reply type '{args.type}'. Use 'wi' or 'pr'.", file=sys.stderr)
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ado",
        description="Azure DevOps CLI interface for coding agents and engineers (Zero-PAT policy).",
    )
    parser.add_argument("--profile", help="Active configuration profile to use")
    subparsers = parser.add_subparsers(dest="command", help="Available subcommands")

    # Config
    p_config = subparsers.add_parser("config", help="View or modify Azure DevOps configurations")
    p_config.add_argument("--profile", help="Profile to view, activate, or modify")
    p_config.add_argument("--set", action="append", help="Set key=value configuration item")
    p_config.add_argument("--local", action="store_true", help="Save configuration locally to .ado.json")

    # PR
    p_pr = subparsers.add_parser("pr", help="Inspect pull requests and review comments")
    p_pr.add_argument("pr_id", nargs="?", help="Pull Request ID to inspect")
    p_pr.add_argument("--profile", help="Active configuration profile to use")
    p_pr.add_argument("--list", action="store_true", help="List active pull requests")
    p_pr.add_argument("--mine", action="store_true", help="Filter pull requests created by current user")
    p_pr.add_argument("--assigned", action="store_true", help="Filter pull requests where current user is assigned as reviewer")
    p_pr.add_argument("--author", help="Filter pull requests by author name, email, or alias")
    p_pr.add_argument("--reviewer", help="Filter pull requests by reviewer name, email, or alias")
    p_pr.add_argument(
        "--state",
        choices=list(PR_STATE_VALUES),
        default="active",
        help="Filter pull requests by lifecycle state (default: active)",
    )
    p_pr.add_argument("--since", help="Filter pull requests created on or after date/time (YYYY-MM-DD or ISO-8601)")
    p_pr.add_argument("--until", help="Filter pull requests created on or before date/time (YYYY-MM-DD or ISO-8601)")
    p_pr.add_argument("--limit", type=int, help="Maximum number of pull requests to return per project")
    p_pr.add_argument("--project", help="Override Azure DevOps project")
    p_pr.add_argument("--org", help="Override Azure DevOps organization URL")
    p_pr.add_argument("--all", action="store_true", help="Include resolved and closed comment threads")
    p_pr.add_argument(
        "--thread-status",
        choices=list(THREAD_FILTER_STATUS_VALUES),
        help="Filter review threads by normalized status (all, active, pending, resolved, wontfix, closed)",
    )
    p_pr.add_argument(
        "--comments",
        "--threads",
        dest="comments_only",
        action="store_true",
        help="Display only review threads and comments (skips commits and changed files)",
    )
    p_pr.add_argument(
        "--compact",
        action="store_true",
        help="Display concise single-line tabular summary of review threads",
    )
    p_pr.add_argument(
        "--human",
        action="store_true",
        help="Filter review threads to only those containing human comments",
    )
    p_pr.add_argument(
        "--bots",
        "--bot",
        dest="bots",
        action="store_true",
        help="Filter review threads to only automated bot/scanner findings",
    )
    p_pr.add_argument("--comment", help="Create a new review comment thread on the PR")
    p_pr.add_argument("--comment-file", help="Read new review comment thread markdown from a UTF-8 file")
    p_pr.add_argument("--file", help="File path in the PR to anchor the new comment thread (used with --comment/--comment-file)")
    p_pr.add_argument("--line", type=int, help="Start line number for an inline comment thread (requires --file)")
    p_pr.add_argument("--end-line", type=int, help="End line number for a multi-line inline comment thread (requires --line)")
    p_pr.add_argument("--side", choices=["right", "left"], default="right", help="Diff side for inline line comments (default: right)")
    p_pr.add_argument("--reply", help="Post a reply comment to a review thread")
    p_pr.add_argument("--thread", help="Thread ID to reply to")
    p_pr.add_argument("--resolve", action="store_true", help="Mark review thread as resolved/fixed")
    p_pr.add_argument("--status", help="Update thread status (active, fixed, closed, wontfix)")
    p_pr.add_argument("--vote", help="Submit review vote (approve, suggestions, wait, reject, reset)")
    p_pr.add_argument("--for-agent", action="store_true", help="Output agent-ready prompt directly to stdout")
    p_pr.add_argument("--json", action="store_true", help="Output raw JSON data")
    p_pr.add_argument("--out", help="Save markdown prompt to specified path")

    # Work Item
    p_wi = subparsers.add_parser("wi", help="Inspect work items and download attachments")
    p_wi.add_argument("work_item_id", nargs="?", help="Work Item ID")
    p_wi.add_argument("--profile", help="Active configuration profile to use")
    p_wi.add_argument("--mine", action="store_true", help="List work items assigned to current user")
    p_wi.add_argument(
        "--type",
        "-t",
        help="Filter work items by type or alias (e.g. Bug, Issue, Task, Feature, PBI, 'User Story')",
    )
    p_wi.add_argument(
        "--state",
        choices=list(WI_STATE_VALUES),
        default="active",
        help="Filter work items by state (default: active)",
    )
    p_wi.add_argument("--limit", type=int, default=25, help="Maximum number of work items to return (default: 25)")
    p_wi.add_argument("--download", action="store_true", help="Download all attachments attached to work item")
    p_wi.add_argument("--for-agent", action="store_true", help="Output agent-ready prompt directly to stdout")
    p_wi.add_argument("--json", action="store_true", help="Output raw JSON data")
    p_wi.add_argument("--no-comments", action="store_true", help="Exclude discussion comments from output")
    p_wi.add_argument("--no-relations", action="store_true", help="Exclude related work items from output")
    p_wi.add_argument("--project", help="Override Azure DevOps project")
    p_wi.add_argument("--org", help="Override Azure DevOps organization URL")
    p_wi.add_argument("--output-dir", help="Directory where attachments should be downloaded")
    p_wi.add_argument("--out", help="Save markdown prompt to specified path")

    # Download
    p_dl = subparsers.add_parser("download", help="Stream download a file from Azure DevOps")
    p_dl.add_argument("url", help="Attachment download URL")
    p_dl.add_argument("--profile", help="Active configuration profile to use")
    p_dl.add_argument("--output", "-o", required=True, help="Destination local file path")
    p_dl.add_argument("--org", help="Override Azure DevOps organization URL")

    # Reply
    p_rep = subparsers.add_parser("reply", help="Submit a comment or reply")
    p_rep.add_argument("id", help="Target Work Item ID or Pull Request ID")
    p_rep.add_argument("--profile", help="Active configuration profile to use")
    p_rep.add_argument("--type", choices=["wi", "pr"], default="wi", help="Target type: wi or pr")
    p_rep.add_argument("--comment", required=True, help="Comment content text")
    p_rep.add_argument("--thread", help="Thread ID (required for PR replies)")
    p_rep.add_argument("--resolve", action="store_true", help="Mark review thread as resolved/fixed")
    p_rep.add_argument("--status", help="Update thread status (active, fixed, closed, wontfix)")
    p_rep.add_argument("--repo", help="Repository ID/Name (auto-resolved from PR ID if omitted)")
    p_rep.add_argument("--project", help="Project name (optional, auto-resolved if omitted)")
    p_rep.add_argument("--org", help="Override Azure DevOps organization URL")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 0

    config = ToolConfig.load()

    try:
        if args.command == "config":
            return cmd_config(args, config)
        elif args.command == "pr":
            return cmd_pr(args, config)
        elif args.command == "wi":
            return cmd_wi(args, config)
        elif args.command == "download":
            return cmd_download(args, config)
        elif args.command == "reply":
            return cmd_reply(args, config)
    except AdoAuthError as e:
        print(f"\nAuthentication Error:\n{str(e)}", file=sys.stderr)
        return 1
    except AdoError as e:
        print(f"\nAzure DevOps API Error: {str(e)}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"\nUnexpected Error: {str(e)}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
