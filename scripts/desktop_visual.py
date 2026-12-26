#!/usr/bin/env python3
"""Render a fixed, fully intercepted desktop fixture and check local PNG baselines."""
from __future__ import annotations

import argparse
import io
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from ai_team_hub import __version__, core, tasks

UI = ROOT / "ai_team_hub" / "ui"
ORIGIN = "http://desktop.invalid"
STAMP = "2025-04-16T08:30:00+00:00"
SIZES = [(1440, 900), (1920, 1080), (1366, 768)]
TABS = ("roles", "tasks", "models", "sync", "ops", "triage")


def sample() -> dict:
    """Synthetic inputs only. Use the same pure role and dependency logic as the Hub."""
    a = {"provider": "demo-east", "model": "Orbit", "effort": "high"}
    b = {"provider": "demo-west", "model": "Lumen", "effort": "medium"}
    long_note = (
        "本周将把旧目录与新版接口并行核验。先逐项检查文件总数、来源和批次时间，再由验收岗抽查缺失记录。"
        "若仍有冲突，保留上一批目录，暂缓覆盖。\n\n"
        "请在签收前核对新加入的两项字段是否允许为空，确认后把结果附在交付文件里，供后续任务复用。"
    )
    roles, config = [], []
    for i, (rid, name) in enumerate([("lead", "技术总监"), ("data", "数据与调度"), ("research", "方法研究"),
                                     ("dev", "接口开发"), ("qa", "复现与验收")]):
        primary, alternate = (a, b) if i % 2 == 0 else (b, a)
        role = core.normalize_role({"role_id": rid, "category": rid, "display_name": name,
                                    "model_binding": primary, "model_fallbacks": [alternate]})
        config.append(role)
        rt = {"generation": 2 + i, "status": "active", "live_title": f"{name} · G{2 + i}",
              "active_model": primary, "executed_model": "" if rid == "qa" else primary["model"],
              "thread_id": rid, "thread_link": f"[{name}](t3-thread://demo/{rid})",
              "run_count": 9 + i, "item_count": 328 + 29 * i, "transcript_kb": 216, "updated_at": STAMP,
              "summary": long_note if not i else role["mission"], "compaction_count": int(not i),
              "milestone_ready": not i, "starred": False}
        roles.append({**role, "runtime": rt, "health": core.compute_health(role, rt),
                      "model_scope": "local", "project_model_binding": primary})
    jobs, counts = tasks.enrich_tasks([
        {"id": f"T-{idx:03d}", "owner_role": owner, "title": title, "description": desc,
         "priority": "P0" if idx == 1 else "P1", "status": status, "created_at": STAMP,
         "updated_at": STAMP, "blocked_by": ["T-001"] if status == "open" else []}
        for idx, (owner, title, desc, status) in enumerate([
            ("data", "签收新版样本目录", "按来源逐项核对记录数量和时间范围。", "in_progress"),
            ("lead", "分离批次签收流程", long_note, "open"),
            ("research", "对照两版基准结果", "检查计算结果的差异。", "open"),
            ("dev", "接入新版检索服务", "切换前完成索引比对。", "open"),
            ("qa", "验证报告导出", "核对表头、单位和字符编码。", "done"),
        ], start=1)
    ])
    messages = [
        {"id": f"M-{i}", "subject": subject, "from_role": owner, "to_role": "lead", "kind": "task",
         "at": STAMP, "body": body, "evidence": "reports/" + "reference-dataset-" * 5 + "summary.json", "acked": False}
        for i, (owner, subject, body) in enumerate([
            ("data", "签收清单需要补充字段说明", long_note),
            ("research", "对照实验的样本已准备好", "等待目录签收后复跑。"),
            ("qa", "导出测试结果", "三个文件均可打开，字段顺序一致。")
        ])
    ]
    peer = {"peer_slug": "index-team", "owner_name": "索引组", "director_display_name": "技术总监",
            "updated_at": STAMP, "digest": {"branch": "feature/search", "head_short": "a3f77d4",
                                           "tracked_modified_files": ["src/search.py"], "ai_note": "已准备迁移清单。"}}
    profile = {"peer_slug": "catalog", "owner_name": "目录组", "director_role_id": "lead"}
    tree = {"branch": "main", "head_short": "bd45e0a", "is_main": True, "path": "/example/catalog",
            "dirty_count": 0, "last_commit_subject": "更新接口说明",
            "matched_roles": [{"role_id": "lead", "display_name": "技术总监"}]}
    roles[0]["worktree_status"] = tree
    schedule = {"title": "核验目录增量", "enabled": True, "owner_display_name": "数据与调度",
                "schedule_label": "每天 08:00", "last_run_status": "succeeded",
                "thread_id": "daily", "thread_title": "目录检查", "run_count": 5}
    return {
        "project_key": "sample", "project_name": "目录工作台", "project_root": "/example/catalog",
        "config": {"roles": config, "triage": {"fallback_role_id": "lead"}}, "roles": roles,
        "summary": {"total_roles": 5, "permanent_count": 5, "active_count": 5, "handoff_alert_count": 1,
                    "blocked_task_count": 3, "unread_inbox_count": 3, "contract_count": 1,
                    "worktree_count": 1, "scheduled_task_count": 1, "enabled_schedule_count": 1},
        "worktree_radar": {"is_git": True, "default_branch": "main", "worktrees": [tree],
                           "summary": {"total": 1, "dirty_worktrees": 0, "behind_main_worktrees": 0}},
        "schedule_radar": {"available": True, "tasks": [schedule], "summary": {"total": 1, "enabled": 1}},
        "tasks": jobs, "task_summary": counts, "inboxes": messages, "events": [], "pending_actions": [],
        "contracts": [{"id": "C-01", "name": "目录清单", "summary": "每个来源保留一项签收记录。",
                       "version": "v2", "owner_role": "data", "consumers": ["dev", "research"], "status": "agreed"}],
        "peer_profile": profile, "sync_status": {"peers": [peer], "local_ref": "refs/ai-team/peers/catalog",
                                                 "has_local_ref": True, "ref_commit": "bd45e0a"},
        "sync_tickets": [{"id": "Q-001", "from_peer": "index-team", "to_peer": "catalog", "status": "open",
                          "round_count": 1, "max_rounds": 2, "subject": "旧目录保留多久？",
                          "messages": [{"body": "建议新旧版本同时保留一周，方便比对。", "at": STAMP}]}],
        "sync_ticket_summary": {"open_for_me": 1}, "categories": core.ROLE_CATEGORIES,
        "context_tiers": core.CONTEXT_TIERS, "default_models": core.DEFAULT_MODELS,
        "model_catalog": {"updated_at": STAMP, "models": [{**x, "efforts": [x["effort"]]} for x in (a, b)],
                          "partial": []},
        "model_watch": {"updated_at": STAMP, "status": "ok", "tracked": 5, "alerts": []},
        "model_health": [{**m, "remaining_percent": remaining, "status": "available", "until": 1744876800}
                         for m, remaining in ((a, 63), (b, 81))],
    }


def capture() -> dict[str, bytes]:
    from playwright.sync_api import sync_playwright

    project = sample()
    hub = {"version": __version__, "projects": [{"project_key": "sample", "project_name": project["project_name"],
                                               "summary": project["summary"], "initialized": True}]}
    replies = {"/api/hub": hub, "/api/projects/sample": project,
               "/api/projects/sample/inbox": {"messages": project["inboxes"]}}
    assets = {"/": "index.html", "/app.css": "app.css", "/app.js": "app.js", "/favicon.ico": "app_icon.ico",
              "/app-icon.png": "app_icon.png", "/manifest.webmanifest": "manifest.webmanifest"}
    errors, shots = [], {}

    def serve(route):
        url = urlsplit(route.request.url)
        if f"{url.scheme}://{url.netloc}" == ORIGIN and route.request.method == "GET":
            if url.path in replies:
                return route.fulfill(json=replies[url.path])
            if url.path in assets:
                return route.fulfill(path=UI / assets[url.path])
        errors.append(f"Unexpected {route.request.method} {url.path}")
        route.abort()

    with sync_playwright() as pw:
        options = [pw.chromium.executable_path, shutil.which("google-chrome"), shutil.which("chromium"),
                   "C:/Program Files/Google/Chrome/Application/chrome.exe"]
        binary = next((p for p in options if p and Path(p).is_file()), None)
        if not binary:
            raise RuntimeError("No browser found. Run python -m playwright install chromium")
        browser = pw.chromium.launch(executable_path=binary)
        print(f"Chromium {browser.version} at {binary}")
        page = browser.new_page(locale="zh-CN", timezone_id="UTC", reduced_motion="reduce",
                                device_scale_factor=1, service_workers="block")
        page.set_default_timeout(5000)
        page.route("**/*", serve)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.clock.set_fixed_time(datetime.fromisoformat(STAMP))
        for width, height in SIZES:
            page.set_viewport_size({"width": width, "height": height})
            for theme in ("light", "dark"):
                page.goto(f"{ORIGIN}/?theme={theme}&tab=roles")
                page.locator("button[data-role-select]").first.wait_for()
                for tab in TABS:
                    name = f"{tab}-{theme}-{width}x{height}.png"
                    page.locator(f'[data-tab="{tab}"]').click()
                    panel = page.locator(f"#panel-{tab}")
                    panel.wait_for()
                    page.mouse.move(0, 0)
                    page.evaluate("document.fonts.ready")
                    if errors or page.locator("#toast").is_visible():
                        raise RuntimeError(f"{name}: {errors or page.inner_text('#toast')}")
                    if page.locator("html").get_attribute("data-theme") != theme:
                        raise RuntimeError(f"{name}: incorrect theme")
                    if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
                        raise RuntimeError(f"{name}: horizontal page overflow")
                    if tab == "roles":
                        visible = panel.locator("button[data-role-select]").evaluate_all("""buttons => buttons.filter(b => {
                            const r = b.getBoundingClientRect();
                            return r.width && r.height && r.top >= 0 && r.bottom <= innerHeight
                                && r.left >= 0 && r.right <= innerWidth
                                && b.contains(document.elementFromPoint(r.x + r.width / 2, r.bottom - 1));
                        }).length""")
                        if visible != 5:
                            raise RuntimeError(f"{name}: only {visible} of 5 roles in viewport")
                    shots[name] = page.screenshot(animations="disabled", caret="hide")
                    if errors:
                        raise RuntimeError(f"{name}: {errors}")
        browser.close()
    return shots


def check(root: Path, shots: dict[str, bytes], *, update: bool) -> list[str]:
    baseline = root / "baseline"
    if update:
        baseline.mkdir(parents=True, exist_ok=True)
        for name, png in shots.items():
            (baseline / name).write_bytes(png)
        return []
    missing = [name for name in shots if not (baseline / name).is_file()]
    if missing:
        raise FileNotFoundError(f"Missing {baseline / missing[0]}. Review the UI, then run with --update.")
    from PIL import Image, ImageChops

    issues, report = [], None
    for name, png in shots.items():
        with Image.open(baseline / name) as ref, Image.open(io.BytesIO(png)) as current:
            if ref.size == current.size:
                delta = ImageChops.difference(ref.convert("RGB"), current.convert("RGB"))
                red, green, blue = delta.split()
                mask = ImageChops.lighter(ImageChops.lighter(red, green), blue)
                count = mask.width * mask.height - mask.histogram()[0]
                if not count:
                    continue
                reason = f"{count} pixel{'s' if count != 1 else ''} changed at {mask.getbbox()}"
                diff = mask.point(lambda v: 255 if v else 0)
            else:
                reason, diff = f"size changed from {ref.size} to {current.size}", None
            if report is None:
                report = Path(tempfile.mkdtemp(prefix="changes-", dir=root))
            (report / name).write_bytes(png)
            if diff is not None:
                diff.save(report / f"{Path(name).stem}.diff.png")
            issues.append(f"{report / name}: {reason}")
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=Path.home() / ".ai-team-hub" / "desktop-visual")
    parser.add_argument("--update", action="store_true", help="Replace local baselines after visual review")
    args = parser.parse_args()
    root = args.base_dir.expanduser().resolve()
    if not args.update and not (root / "baseline").is_dir():
        parser.error(f"No baseline at {root}. Run with --update to create it.")
    try:
        import PIL  # noqa: F401 - fail before starting the browser if Pillow is missing
        from playwright.sync_api import Error as BrowserError
    except ImportError as error:
        parser.error(f"{error}. Install optional development tools with python -m pip install playwright Pillow")
    try:
        shots = capture()
        issues = check(root, shots, update=args.update)
    except (RuntimeError, OSError, BrowserError) as error:
        parser.error(str(error))
    if issues:
        print("\n".join(issues), file=sys.stderr)
        return 1
    print(f"{'Recorded' if args.update else 'Matched'} {len(shots)} screenshots in {root / 'baseline'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
