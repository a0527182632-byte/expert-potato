#!/usr/bin/env python3
"""Local state, task board, Gantt and lightweight quality gates for SmartCart."""
from __future__ import annotations
import argparse
import datetime as dt
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parents[1]
TASK_TEMPLATE = SKILL_DIR / "data" / "tasks.json"
VALID_STATUSES = {"pending", "in_progress", "blocked", "done", "skipped"}
SIZE_DAYS = {"S": 0.5, "M": 1.0, "L": 2.0, "XL": 3.0}
PRIORITY_ORDER = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


def now_iso() -> str:
    return dt.datetime.now().astimezone().replace(microsecond=0).isoformat()


def find_root(explicit: str | None = None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if not root.exists():
            raise SystemExit(f"Project path does not exist: {root}")
        return root
    env_root = os.environ.get("CLAUDE_PROJECT_DIR")
    if env_root:
        candidate = Path(env_root).resolve()
        if candidate.exists():
            return candidate
    cwd = Path.cwd().resolve()
    for candidate in [cwd, *cwd.parents]:
        if (candidate / ".claude" / "smartcart" / "board.json").exists():
            return candidate
        if (candidate / ".git").exists():
            return candidate
    return cwd


def paths(root: Path) -> dict[str, Path]:
    state_dir = root / ".claude" / "smartcart"
    return {
        "state_dir": state_dir,
        "board": state_dir / "board.json",
        "test_plan": state_dir / "project-test-plan.json",
        "progress": state_dir / "progress.md",
        "gantt_html": state_dir / "gantt.html",
        "gantt_csv": state_dir / "gantt.csv",
        "events": state_dir / "events.jsonl",
        "quick_checks": state_dir / "quick-checks.json",
        "logs": state_dir / "logs",
    }


def atomic_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def load_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit(f"Invalid JSON in {path}: {exc}")


def initialize(root: Path) -> dict[str, Path]:
    p = paths(root)
    p["state_dir"].mkdir(parents=True, exist_ok=True)
    p["logs"].mkdir(parents=True, exist_ok=True)
    if not p["board"].exists():
        if not TASK_TEMPLATE.exists():
            raise SystemExit(f"Missing task template: {TASK_TEMPLATE}")
        tasks = load_json(TASK_TEMPLATE, [])
        board = {
            "schema_version": 1,
            "project": "SmartCart",
            "created_at": now_iso(),
            "updated_at": now_iso(),
            "plan_start_date": dt.date.today().isoformat(),
            "active_task": None,
            "auto_tasks_per_run": 2,
            "tasks": tasks,
            "events": [],
            "notes": ["התקדמות נשמרת כאן. אין צורך למסור ל-Claude מחדש מה הושלם."]
        }
        atomic_json(p["board"], board)
    else:
        board = load_json(p["board"], {})
        current_ids = {t.get("id") for t in board.get("tasks", [])}
        template_tasks = load_json(TASK_TEMPLATE, [])
        added = 0
        for t in template_tasks:
            if t.get("id") not in current_ids:
                board.setdefault("tasks", []).append(t)
                added += 1
        if added:
            board["updated_at"] = now_iso()
            atomic_json(p["board"], board)
    if not p["test_plan"].exists():
        atomic_json(p["test_plan"], {
            "schema_version": 1,
            "setup_required": True,
            "verified": False,
            "commands": [],
            "notes": "Claude must inspect the actual repository and populate only test/build commands that already exist. Do not invent commands or install dependencies without approval."
        })
    refresh(root)
    return p


def load_board(root: Path) -> tuple[dict[str, Any], dict[str, Path]]:
    p = initialize(root)
    board = load_json(p["board"], {})
    validate_board(board)
    return board, p


def validate_board(board: dict[str, Any]) -> None:
    tasks = board.get("tasks", [])
    ids = [t.get("id") for t in tasks]
    if len(ids) != len(set(ids)):
        raise SystemExit("Task board contains duplicate task IDs")
    known = set(ids)
    for task in tasks:
        if task.get("status") not in VALID_STATUSES:
            raise SystemExit(f"Invalid status for {task.get('id')}: {task.get('status')}")
        missing = set(task.get("dependencies", [])) - known
        if missing:
            raise SystemExit(f"{task.get('id')} has unknown dependencies: {', '.join(sorted(missing))}")


def log_event(p: dict[str, Path], board: dict[str, Any], event: dict[str, Any]) -> None:
    event = {"at": now_iso(), **event}
    board.setdefault("events", []).append(event)
    # Keep the state compact; full history is persisted separately.
    board["events"] = board["events"][-100:]
    with p["events"].open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def priority_key(task: dict[str, Any]) -> tuple[int, int, str]:
    p = str(task.get("priority", "P2"))[:2]
    phase_order = 0 if "שלב 0" in task.get("phase", "") else 1 if "שלב 1" in task.get("phase", "") else 2 if "שלב 2" in task.get("phase", "") else 3
    return (PRIORITY_ORDER.get(p, 9), phase_order, task.get("id", ""))


def ready_tasks(board: dict[str, Any]) -> list[dict[str, Any]]:
    tasks = board.get("tasks", [])
    by_id = {t["id"]: t for t in tasks}
    ready = []
    for task in tasks:
        if task.get("status") not in {"pending", "in_progress"}:
            continue
        if all(by_id.get(dep, {}).get("status") == "done" for dep in task.get("dependencies", [])):
            ready.append(task)
    return sorted(ready, key=priority_key)


def write_board(root: Path, board: dict[str, Any], p: dict[str, Path]) -> None:
    board["updated_at"] = now_iso()
    validate_board(board)
    atomic_json(p["board"], board)
    refresh(root, board=board, p=p)


def business_days(start: dt.date, days: float) -> tuple[dt.date, dt.date]:
    units = max(1, int(round(days * 2)))  # half-day units
    cursor = start
    first = cursor
    last = cursor
    for _ in range(units):
        while cursor.weekday() >= 5:
            cursor += dt.timedelta(days=1)
        last = cursor
        if _ % 2 == 1:
            cursor += dt.timedelta(days=1)
    while cursor.weekday() >= 5:
        cursor += dt.timedelta(days=1)
    return first, last


def schedule_tasks(board: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    try:
        start = dt.date.fromisoformat(board.get("plan_start_date") or dt.date.today().isoformat())
    except Exception:
        start = dt.date.today()
    cursor = start
    scheduled = []
    for task in board.get("tasks", []):
        duration = SIZE_DAYS.get(task.get("size", "M"), 1.0)
        planned_start, planned_end = business_days(cursor, duration)
        planned_units = max(1, int(round(duration * 2)))
        end_for_next = planned_end + dt.timedelta(days=1)
        while end_for_next.weekday() >= 5:
            end_for_next += dt.timedelta(days=1)
        cursor = end_for_next
        task_copy = dict(task)
        task_copy["planned_start"] = planned_start.isoformat()
        task_copy["planned_end"] = planned_end.isoformat()
        task_copy["duration_days"] = duration
        task_copy["schedule_start_units"] = max(0, (planned_start - start).days)
        task_copy["schedule_span_days"] = max(1, (planned_end - planned_start).days + 1)
        scheduled.append(task_copy)
    total_days = max([t["schedule_start_units"] + t["schedule_span_days"] for t in scheduled] or [5])
    return scheduled, max(5, total_days)


def generate_gantt(root: Path, board: dict[str, Any], p: dict[str, Path]) -> None:
    scheduled, total_days = schedule_tasks(board)
    done = sum(1 for t in board["tasks"] if t["status"] == "done")
    blocked = sum(1 for t in board["tasks"] if t["status"] == "blocked")
    active = sum(1 for t in board["tasks"] if t["status"] == "in_progress")
    pct = round(100 * done / max(1, len(board["tasks"])))
    week_count = max(1, (total_days + 6) // 7)
    week_headers = "".join(f'<span>שבוע {i+1}</span>' for i in range(week_count))
    rows = []
    csv_rows = ["id,phase,title,status,progress,priority,planned_start,planned_end,dependencies"]
    for t in scheduled:
        start_pct = t["schedule_start_units"] / total_days * 100
        width_pct = t["schedule_span_days"] / total_days * 100
        status = t.get("status", "pending")
        status_label = {"pending":"ממתינה", "in_progress":"בתהליך", "blocked":"חסומה", "done":"הושלמה", "skipped":"דולגה"}.get(status, status)
        bar_class = {"pending":"pending", "in_progress":"active", "blocked":"blocked", "done":"done", "skipped":"skipped"}.get(status, "pending")
        progress = int(t.get("progress", 0) or 0)
        if status == "done": progress = 100
        title = html.escape(t.get("title", ""))
        tid = html.escape(t.get("id", ""))
        phase = html.escape(t.get("phase", ""))
        start_date, end_date = t["planned_start"], t["planned_end"]
        rows.append(
            f'<tr><td class="task"><b>{tid}</b><span>{title}</span><small>{phase}</small></td>'
            f'<td class="status status-{bar_class}">{status_label}<small>{progress}%</small></td>'
            f'<td class="timeline"><div class="track"><div class="plan {bar_class}" style="left:{start_pct:.3f}%;width:{width_pct:.3f}%">'
            f'<div class="fill" style="width:{progress}%"></div><span>{start_date} → {end_date}</span></div></div></td></tr>'
        )
        deps = ";".join(t.get("dependencies", []))
        csv_rows.append(",".join('"'+str(x).replace('"','""')+'"' for x in [t["id"], t["phase"], t["title"], status, progress, t["priority"], start_date, end_date, deps]))
    css = """
    :root{font-family:Arial,'Segoe UI',sans-serif;color:#1f2937;background:#f7f8fa}
    *{box-sizing:border-box}body{margin:0;padding:28px;direction:rtl}.wrap{max-width:1400px;margin:auto}
    h1{font-size:26px;margin:0 0 6px}.muted{color:#64748b}.stats{display:flex;gap:10px;flex-wrap:wrap;margin:18px 0}.stat{background:white;border:1px solid #e2e8f0;border-radius:12px;padding:12px 16px;min-width:130px}.stat b{display:block;font-size:22px}.panel{background:white;border:1px solid #e2e8f0;border-radius:14px;padding:14px;margin:14px 0;overflow:auto}
    table{border-collapse:separate;border-spacing:0;width:100%;min-width:950px}th,td{padding:10px;border-bottom:1px solid #edf0f3;text-align:right;vertical-align:middle}th{background:#f8fafc;position:sticky;top:0;z-index:2}.task{width:310px}.task b{display:block;color:#0f766e}.task span{display:block;font-weight:600}.task small,.status small{display:block;color:#64748b;margin-top:4px;font-size:11px}.status{width:100px;font-weight:600}.status-done{color:#15803d}.status-active{color:#1d4ed8}.status-blocked{color:#b91c1c}.timeline{min-width:500px}.track{height:34px;position:relative;border-radius:7px;overflow:hidden;background:repeating-linear-gradient(to left,#f8fafc 0,#f8fafc calc(14.285% - 1px),#e2e8f0 calc(14.285% - 1px),#e2e8f0 14.285%)}.plan{position:absolute;top:4px;height:26px;border-radius:5px;background:#cbd5e1;overflow:hidden;min-width:8px}.plan .fill{height:100%;background:#0f766e}.plan.active{background:#bfdbfe}.plan.active .fill{background:#2563eb}.plan.blocked{background:#fecaca}.plan.blocked .fill{background:#dc2626}.plan.done{background:#bbf7d0}.plan.done .fill{background:#16a34a}.plan.skipped{background:#e5e7eb}.plan span{position:absolute;inset:0;color:#0f172a;font-size:10px;line-height:26px;text-align:center;white-space:nowrap;mix-blend-mode:multiply}.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:#475569;margin-top:8px}.dot{display:inline-block;width:10px;height:10px;border-radius:3px;margin-left:4px}.foot{font-size:12px;color:#64748b;margin-top:14px;line-height:1.6}
    """
    html_doc = f'''<!doctype html><html lang="he" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SmartCart - Gantt</title><style>{css}</style><body><div class="wrap">
    <h1>SmartCart | גאנט והתקדמות</h1><div class="muted">נוצר אוטומטית מתוך board.json · עדכון אחרון: {html.escape(board.get("updated_at", "לא ידוע"))}</div>
    <div class="stats"><div class="stat"><b>{pct}%</b><span>התקדמות כללית</span></div><div class="stat"><b>{done}/{len(board["tasks"])}</b><span>משימות שהושלמו</span></div><div class="stat"><b>{active}</b><span>בתהליך</span></div><div class="stat"><b>{blocked}</b><span>חסומות</span></div></div>
    <div class="panel"><table><thead><tr><th>משימה</th><th>סטטוס</th><th>לוח זמנים מתוכנן (ימי עבודה משוערים)</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
    <div class="legend"><span><i class="dot" style="background:#bbf7d0"></i>הושלמה</span><span><i class="dot" style="background:#bfdbfe"></i>בתהליך</span><span><i class="dot" style="background:#cbd5e1"></i>ממתינה</span><span><i class="dot" style="background:#fecaca"></i>חסומה</span></div>
    <p class="foot">משך המשימות הוא אומדן תכנון לפי היקף S/M/L/XL, לא התחייבות לתאריך מסירה. הגאנט מחושב מחדש בכל שינוי סטטוס. תאריכי התוכנית אינם כוללים זמני המתנה לאישורים, ספקים או צדדים שלישיים.</p></div></div></body></html>'''
    p["gantt_html"].write_text(html_doc, encoding="utf-8")
    p["gantt_csv"].write_text("\ufeff" + "\n".join(csv_rows) + "\n", encoding="utf-8")


def generate_progress(root: Path, board: dict[str, Any], p: dict[str, Path]) -> None:
    tasks = board.get("tasks", [])
    counts = {s: sum(1 for t in tasks if t.get("status") == s) for s in VALID_STATUSES}
    pct = round(100 * counts["done"] / max(1, len(tasks)))
    active = next((t for t in tasks if t.get("status") == "in_progress"), None)
    ready = [t for t in ready_tasks(board) if not active or t["id"] != active["id"]]
    lines = [
        "# SmartCart · מצב פרויקט",
        f"עודכן: {board.get('updated_at', now_iso())}",
        f"התקדמות: {pct}% ({counts['done']}/{len(tasks)} משימות)",
        f"ממתינות: {counts['pending']} | בתהליך: {counts['in_progress']} | חסומות: {counts['blocked']} | דולגו: {counts['skipped']}",
        "",
        "## המשימה הפעילה",
    ]
    if active:
        lines += [f"- **{active['id']} · {active['title']}**", f"- התקדמות מדווחת: {active.get('progress',0)}%", f"- התחילה: {active.get('started_at') or 'לא תועד'}"]
    else:
        lines.append("- אין כרגע משימה פעילה.")
    lines += ["", "## המשימה הבאה הזמינה"]
    if ready:
        t = ready[0]
        lines += [f"- **{t['id']} · {t['title']}**", f"- עדיפות: {t['priority']}", f"- תנאי השלמה: {t['acceptance']}"]
    else:
        lines.append("- אין משימות זמינות כרגע; בדוק חסימות ותלויות.")
    lines += ["", "## קבצי מצב", "- `.claude/smartcart/board.json` הוא מקור האמת לסטטוס.", "- `.claude/smartcart/gantt.html` הוא הגאנט המתעדכן.", "- `.claude/smartcart/events.jsonl` הוא יומן אירועים.", "- `.claude/smartcart/project-test-plan.json` מכיל רק פקודות בדיקה שאומתו."]
    p["progress"].write_text("\n".join(lines) + "\n", encoding="utf-8")


def refresh(root: Path, board: dict[str, Any] | None = None, p: dict[str, Path] | None = None) -> None:
    p = p or paths(root)
    board = board or load_json(p["board"], {})
    if not board:
        return
    generate_progress(root, board, p)
    generate_gantt(root, board, p)


def status_text(board: dict[str, Any]) -> str:
    tasks = board.get("tasks", [])
    counts = {s: sum(1 for t in tasks if t.get("status") == s) for s in VALID_STATUSES}
    pct = round(100 * counts["done"] / max(1, len(tasks)))
    active = next((t for t in tasks if t.get("status") == "in_progress"), None)
    ready = [t for t in ready_tasks(board) if not active or t["id"] != active["id"]]
    lines = [f"SmartCart: {pct}% ({counts['done']}/{len(tasks)} הושלמו); בתהליך {counts['in_progress']}; חסומות {counts['blocked']}. "]
    if active:
        lines.append(f"פעילה: {active['id']} · {active['title']} ({active.get('progress',0)}%).")
    if ready:
        lines.append(f"הבאה: {ready[0]['id']} · {ready[0]['title']}.")
    else:
        lines.append("אין כרגע משימה מוכנה לביצוע.")
    lines.append("מקור המצב: .claude/smartcart/board.json; הגאנט: .claude/smartcart/gantt.html.")
    return " ".join(lines)


def get_task(board: dict[str, Any], task_id: str) -> dict[str, Any]:
    for task in board.get("tasks", []):
        if task.get("id") == task_id:
            return task
    raise SystemExit(f"Unknown task: {task_id}")


def command_status(root: Path) -> None:
    board, _ = load_board(root)
    print(status_text(board))


def command_next(root: Path) -> None:
    board, _ = load_board(root)
    ready = ready_tasks(board)
    if not ready:
        print("אין כרגע משימה זמינה. בדוק חסימות ותלויות.")
        return
    t = ready[0]
    print(f"{t['id']} | {t['priority']} | {t['title']}\n\nלמה: {t['why']}\n\nלבצע: {t['implementation']}\n\nתנאי השלמה: {t['acceptance']}\n\nתלויות: {', '.join(t.get('dependencies', [])) or 'אין'}")


def start_task(root: Path, task_id: str) -> None:
    board, p = load_board(root)
    task = get_task(board, task_id)
    if task["status"] == "done":
        raise SystemExit(f"{task_id} is already done")
    if task["status"] == "blocked":
        raise SystemExit(f"{task_id} is blocked. Unblock it first.")
    active = next((t for t in board["tasks"] if t["status"] == "in_progress" and t["id"] != task_id), None)
    if active:
        raise SystemExit(f"Another task is active: {active['id']}. Complete or block it first.")
    by_id = {t["id"]: t for t in board["tasks"]}
    pending_deps = [d for d in task.get("dependencies", []) if by_id[d]["status"] != "done"]
    if pending_deps:
        raise SystemExit(f"Dependencies are not complete: {', '.join(pending_deps)}")
    if task["status"] != "in_progress":
        task["status"] = "in_progress"
        task["started_at"] = now_iso()
        task["progress"] = max(1, int(task.get("progress", 0)))
        log_event(p, board, {"type":"task_started", "task_id":task_id})
    board["active_task"] = task_id
    write_board(root, board, p)
    print(f"התחלת {task_id}: {task['title']}")


def progress_task(root: Path, task_id: str, percent: int, note: str | None) -> None:
    if not 0 <= percent <= 99:
        raise SystemExit("Progress must be between 0 and 99. Use complete for 100%.")
    board, p = load_board(root)
    task = get_task(board, task_id)
    if task["status"] not in {"in_progress", "pending"}:
        raise SystemExit("Only pending or active tasks can receive progress updates")
    active = next((t for t in board["tasks"] if t["status"] == "in_progress" and t["id"] != task_id), None)
    if active:
        raise SystemExit(f"Another task is active: {active['id']}. Complete or block it first.")
    task["status"] = "in_progress"
    task["progress"] = percent
    task.setdefault("notes", [])
    if note:
        task["notes"].append({"at":now_iso(), "text":note})
    board["active_task"] = task_id
    log_event(p, board, {"type":"progress", "task_id":task_id, "progress":percent, "note":note})
    write_board(root, board, p)
    print(f"עודכנה {task_id}: {percent}%")


def complete_task(root: Path, task_id: str, note: str | None, checks_passed: bool, acceptance_checked: bool) -> None:
    if not checks_passed or not acceptance_checked:
        raise SystemExit("Refusing to mark complete: pass --checks-passed and --acceptance-checked only after actually verifying both.")
    board, p = load_board(root)
    task = get_task(board, task_id)
    by_id = {t["id"]: t for t in board["tasks"]}
    pending_deps = [d for d in task.get("dependencies", []) if by_id[d]["status"] != "done"]
    if pending_deps:
        raise SystemExit(f"Cannot complete task with unfinished dependencies: {', '.join(pending_deps)}")
    task["status"] = "done"
    task["progress"] = 100
    task["completed_at"] = now_iso()
    task.setdefault("notes", [])
    if note:
        task["notes"].append({"at":now_iso(), "text":note})
    if board.get("active_task") == task_id:
        board["active_task"] = None
    log_event(p, board, {"type":"task_completed", "task_id":task_id, "checks_passed":True, "acceptance_checked":True, "note":note})
    write_board(root, board, p)
    print(f"הושלמה {task_id}. הגאנט והתקדמות הפרויקט עודכנו.")


def block_task(root: Path, task_id: str, reason: str) -> None:
    board, p = load_board(root)
    task = get_task(board, task_id)
    task["status"] = "blocked"
    task.setdefault("notes", []).append({"at":now_iso(), "text":"חסומה: " + reason})
    if board.get("active_task") == task_id:
        board["active_task"] = None
    log_event(p, board, {"type":"task_blocked", "task_id":task_id, "reason":reason})
    write_board(root, board, p)
    print(f"{task_id} סומנה כחסומה: {reason}")


def unblock_task(root: Path, task_id: str, note: str | None) -> None:
    board, p = load_board(root)
    task = get_task(board, task_id)
    if task["status"] != "blocked":
        raise SystemExit(f"{task_id} is not blocked")
    task["status"] = "pending"
    task.setdefault("notes", []).append({"at":now_iso(), "text":"הוסרה חסימה. " + (note or "")})
    log_event(p, board, {"type":"task_unblocked", "task_id":task_id, "note":note})
    write_board(root, board, p)
    print(f"החסימה של {task_id} הוסרה.")


def add_note(root: Path, task_id: str, note: str) -> None:
    board, p = load_board(root)
    task = get_task(board, task_id)
    task.setdefault("notes", []).append({"at":now_iso(), "text":note})
    log_event(p, board, {"type":"note", "task_id":task_id, "note":note})
    write_board(root, board, p)
    print(f"הערה נשמרה ב-{task_id}.")


class InlineScriptCollector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.current: list[str] | None = None
        self.scripts: list[str] = []
        self.ignore = False
    def handle_starttag(self, tag, attrs):
        if tag.lower() == "script":
            attrs_dict = dict(attrs)
            self.ignore = bool(attrs_dict.get("src")) or attrs_dict.get("type", "").lower() in {"application/json", "application/ld+json", "importmap"}
            self.current = [] if not self.ignore else None
    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)
    def handle_endtag(self, tag):
        if tag.lower() == "script" and self.current is not None:
            content = "".join(self.current).strip()
            if content:
                self.scripts.append(content)
            self.current = None
            self.ignore = False


def run_one_quick_check(path: Path, root: Path) -> tuple[bool, str]:
    suffix = path.suffix.lower()
    if path.name.lower() in {".env", "id_rsa", "id_ed25519"} or any(x in path.name.lower() for x in ["secret", "credential", "service-account", "keystore"]):
        return True, "skipped-sensitive"
    if any(part in {".git", "node_modules", ".venv", "venv", "build", "dist", ".gradle"} for part in path.parts):
        return True, "skipped-generated"
    if not path.exists() or not path.is_file():
        return True, "skipped-missing"
    if path.stat().st_size > 12 * 1024 * 1024:
        return True, "skipped-large-file"
    if suffix == ".json":
        try:
            json.loads(path.read_text(encoding="utf-8-sig"))
            return True, "JSON תקין"
        except Exception as exc:
            return False, f"JSON parse error: {exc}"
    if suffix == ".xml":
        try:
            ET.fromstring(path.read_bytes())
            return True, "XML תקין"
        except Exception as exc:
            return False, f"XML parse error: {exc}"
    if suffix == ".py":
        try:
            source = path.read_text(encoding="utf-8-sig")
            compile(source, str(path), "exec")
            return True, "Python syntax תקין"
        except Exception as exc:
            return False, f"Python syntax error: {exc}"
    if suffix in {".js", ".mjs", ".cjs"}:
        node = shutil.which("node")
        if not node:
            return True, "Node.js לא מותקן; בדיקת JS דולגה"
        result = subprocess.run([node, "--check", str(path)], capture_output=True, text=True, timeout=8)
        return result.returncode == 0, (result.stdout + result.stderr).strip() or "JavaScript syntax תקין"
    if suffix == ".html":
        try:
            content = path.read_text(encoding="utf-8-sig")
            parser = InlineScriptCollector()
            parser.feed(content)
            parser.close()
        except Exception as exc:
            return False, f"HTML parse error: {exc}"
        node = shutil.which("node")
        if node:
            for index, script in enumerate(parser.scripts, 1):
                with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as temp:
                    temp.write(script)
                    temp_path = temp.name
                try:
                    result = subprocess.run([node, "--check", temp_path], capture_output=True, text=True, timeout=8)
                    if result.returncode != 0:
                        return False, f"Inline JavaScript #{index}: {(result.stdout + result.stderr).strip()}"
                finally:
                    Path(temp_path).unlink(missing_ok=True)
        return True, f"HTML נקרא תקין; {len(parser.scripts)} סקריפטים inline נבדקו" if node else "HTML נקרא תקין; Node.js לא מותקן ולכן JS inline לא נבדק"
    if suffix in {".sh", ".bash"}:
        bash = shutil.which("bash")
        if not bash:
            return True, "bash לא מותקן; בדיקת shell דולגה"
        result = subprocess.run([bash, "-n", str(path)], capture_output=True, text=True, timeout=8)
        return result.returncode == 0, (result.stdout + result.stderr).strip() or "Shell syntax תקין"
    return True, "no-quick-check-for-extension"


def hook_check(root: Path) -> None:
    try:
        event = json.load(sys.stdin)
    except Exception:
        return
    tool_input = event.get("tool_input") or {}
    files = []
    one = tool_input.get("file_path") or tool_input.get("filePath")
    if one:
        files.append(one)
    for item in tool_input.get("edits", []) if isinstance(tool_input.get("edits"), list) else []:
        if isinstance(item, dict):
            candidate = item.get("file_path") or item.get("filePath")
            if candidate:
                files.append(candidate)
    if not files:
        return
    p = initialize(root)
    check_state = load_json(p["quick_checks"], {}) or {}
    failed = []
    seen = set()
    for raw in files:
        try:
            candidate = Path(raw).expanduser()
            if not candidate.is_absolute():
                candidate = (root / candidate).resolve()
            else:
                candidate = candidate.resolve()
            if candidate in seen:
                continue
            seen.add(candidate)
            try:
                candidate.relative_to(root.resolve())
            except ValueError:
                continue
            data = candidate.read_bytes() if candidate.exists() else b""
            digest = hashlib.sha256(data).hexdigest()
            key = str(candidate.relative_to(root.resolve()))
            if check_state.get(key, {}).get("sha256") == digest:
                continue
            ok, message = run_one_quick_check(candidate, root)
            check_state[key] = {"sha256":digest, "at":now_iso(), "ok":ok, "message":message}
            if not ok:
                failed.append(f"{key}: {message}")
        except Exception as exc:
            failed.append(f"{raw}: quick-check internal error: {exc}")
    atomic_json(p["quick_checks"], check_state)
    if failed:
        msg = "SMARTCART QUICK CHECK FAILED. Fix before marking task complete:\n" + "\n".join(failed)
        output = {"hookSpecificOutput":{"hookEventName":"PostToolUse","additionalContext":msg}}
        print(json.dumps(output, ensure_ascii=False))


def verify_tests(root: Path, full_output: bool = True) -> int:
    p = initialize(root)
    plan = load_json(p["test_plan"], {})
    if not plan or plan.get("setup_required") or not plan.get("verified"):
        print("בדיקות הפרויקט המלאות עדיין לא הוגדרו/אומתו. SC-00 צריך למפות פקודות קיימות ולמלא project-test-plan.json.")
        return 2
    commands = plan.get("commands", [])
    if not commands:
        print("לא הוגדרו בדיקות קיימות. יש לתעד זאת בתוכנית הבדיקות ולהשאיר שער תחביר פעיל.")
        return 2
    log_path = p["logs"] / f"verify-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}.log"
    overall = 0
    with log_path.open("w", encoding="utf-8") as log:
        for entry in commands:
            name = entry.get("name", "unnamed")
            cmd = entry.get("cmd")
            cwd_rel = entry.get("cwd", ".")
            timeout = int(entry.get("timeout_seconds", 300))
            if not isinstance(cmd, list) or not cmd or not all(isinstance(x, str) for x in cmd):
                print(f"SKIP {name}: cmd must be a non-empty argument list")
                overall = 1
                continue
            workdir = (root / cwd_rel).resolve()
            try:
                workdir.relative_to(root.resolve())
            except ValueError:
                print(f"BLOCK {name}: cwd escapes project root")
                overall = 1
                continue
            log.write(f"\n=== {name}: {cmd} (cwd={cwd_rel}) ===\n")
            try:
                proc = subprocess.run(cmd, cwd=workdir, capture_output=True, text=True, timeout=timeout, shell=False)
                output = (proc.stdout or "") + (proc.stderr or "")
                log.write(output)
                log.write(f"\nEXIT={proc.returncode}\n")
                if proc.returncode:
                    overall = 1
                    print(f"FAIL {name} (exit {proc.returncode})")
                    if full_output:
                        print(output[-5000:])
                else:
                    print(f"PASS {name}")
            except subprocess.TimeoutExpired as exc:
                overall = 1
                log.write(f"TIMEOUT after {timeout}s: {exc}\n")
                print(f"TIMEOUT {name} after {timeout}s")
            except FileNotFoundError as exc:
                overall = 1
                log.write(f"COMMAND NOT FOUND: {exc}\n")
                print(f"MISSING {name}: {exc}")
    print(f"לוג בדיקות: {log_path.relative_to(root)}")
    return overall


def manual_quick_check(root: Path, relative_path: str) -> int:
    candidate = Path(relative_path).expanduser()
    if not candidate.is_absolute():
        candidate = (root / candidate).resolve()
    else:
        candidate = candidate.resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        print("BLOCK: file path is outside the project root")
        return 2
    ok, message = run_one_quick_check(candidate, root)
    print(("PASS " if ok else "FAIL ") + f"{candidate.relative_to(root)}: {message}")
    return 0 if ok else 1


def session_brief(root: Path) -> None:
    board, _ = load_board(root)
    ready = ready_tasks(board)
    active = next((t for t in board["tasks"] if t["status"] == "in_progress"), None)
    counts = {s: sum(1 for t in board["tasks"] if t["status"] == s) for s in VALID_STATUSES}
    pct = round(100 * counts["done"] / max(1, len(board["tasks"])))
    parts = [f"SMARTCART_STATE: {pct}% complete ({counts['done']}/{len(board['tasks'])}); active={active['id'] if active else 'none'}; blocked={counts['blocked']}. "]
    if active:
        parts.append(f"Continue active task {active['id']}: {active['title']}; progress {active.get('progress',0)}%. ")
    elif ready:
        parts.append(f"Next ready task: {ready[0]['id']}: {ready[0]['title']}. ")
    parts.append("When a SmartCart development request arrives, read the SmartCart manager skill and resume from this saved board; do not ask user to restate progress. Do not modify code merely because a session started.")
    print("".join(parts))


def main() -> int:
    parser = argparse.ArgumentParser(description="SmartCart progress, Gantt and local checks")
    parser.add_argument("--project", help="Project root; defaults to Claude project directory/current repo")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    sub.add_parser("status")
    sub.add_parser("next")
    sub.add_parser("session-brief")
    sub.add_parser("gantt")
    qc = sub.add_parser("hook-check")
    qc.add_argument("--stdin", action="store_true")
    quick = sub.add_parser("quick-check"); quick.add_argument("file_path")
    start = sub.add_parser("start"); start.add_argument("task_id")
    prog = sub.add_parser("progress"); prog.add_argument("task_id"); prog.add_argument("percent", type=int); prog.add_argument("--note")
    done = sub.add_parser("complete"); done.add_argument("task_id"); done.add_argument("--note"); done.add_argument("--checks-passed", action="store_true"); done.add_argument("--acceptance-checked", action="store_true")
    block = sub.add_parser("block"); block.add_argument("task_id"); block.add_argument("--reason", required=True)
    unblock = sub.add_parser("unblock"); unblock.add_argument("task_id"); unblock.add_argument("--note")
    note = sub.add_parser("note"); note.add_argument("task_id"); note.add_argument("text")
    verify = sub.add_parser("verify"); verify.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    root = find_root(args.project)
    if args.command == "hook-check":
        hook_check(root); return 0
    if args.command == "quick-check": return manual_quick_check(root, args.file_path)
    if args.command == "init":
        initialize(root); print(f"SmartCart manager initialized in {root / '.claude' / 'smartcart'}"); return 0
    if args.command == "status": command_status(root); return 0
    if args.command == "next": command_next(root); return 0
    if args.command == "session-brief": session_brief(root); return 0
    if args.command == "gantt":
        board, p = load_board(root); refresh(root, board, p); print(p["gantt_html"]); return 0
    if args.command == "start": start_task(root, args.task_id); return 0
    if args.command == "progress": progress_task(root, args.task_id, args.percent, args.note); return 0
    if args.command == "complete": complete_task(root, args.task_id, args.note, args.checks_passed, args.acceptance_checked); return 0
    if args.command == "block": block_task(root, args.task_id, args.reason); return 0
    if args.command == "unblock": unblock_task(root, args.task_id, args.note); return 0
    if args.command == "note": add_note(root, args.task_id, args.text); return 0
    if args.command == "verify": return verify_tests(root, full_output=not args.quiet)
    return 1

if __name__ == "__main__":
    raise SystemExit(main())
