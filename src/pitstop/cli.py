"""The command line. Two audiences, and they need different things.

A human runs `init`, `load`, `status` and `doctor`, and wants to see the shape
of a run at a glance. The agent runs `brief`, `done` and `defer`, and wants
output it can act on without parsing prose. Everything the agent touches also
takes `--json`, because a tool that makes an agent regex its own status output
has built a parser bug into every run.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import shlex
import sys
from pathlib import Path
from typing import Any

from . import __version__, machine, queue, state
from . import install as installer
from .terminal import TerminalError, discover_owner, is_live, readiness

GREEN, YELLOW, RED, DIM, BOLD, OFF = "\033[32m", "\033[33m", "\033[31m", "\033[2m", "\033[1m", "\033[0m"

STATUS_COLOUR = {
    queue.DONE: GREEN,
    queue.FAILED: RED,
    queue.DEFERRED: YELLOW,
    queue.ACTIVE: BOLD,
    queue.PENDING: DIM,
}


def _colour(enabled: bool, code: str, text: str) -> str:
    return f"{code}{text}{OFF}" if enabled else text


def _root(args: argparse.Namespace) -> Path:
    return Path(args.root).resolve() if args.root else Path.cwd()


def _emit(args: argparse.Namespace, payload: dict[str, Any], human: str) -> int:
    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(human)
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    from . import demo

    try:
        manifest = (demo.SAMPLES / "tasks.json").read_text(encoding="utf-8")
        tasks = _parse_tasks(manifest, default_prompt=None)
        folder = demo.create(_root(args), tasks)
    except (OSError, ValueError, KeyError) as error:
        raise RuntimeError(f"could not prepare demo: {error}") from error
    return _ready(args, folder, len(tasks))


def _ready(args: argparse.Namespace, folder: Path, total: int) -> int:
    noun = "task" if total == 1 else "tasks"
    change_dir = f"  cd {shlex.quote(str(folder))}\n" if folder != Path.cwd() else ""
    message = (
        f"Ready in {folder} with {total} {noun} and local hooks. No model calls made.\n"
        f"{change_dir}  pitstop list    # review the queue\n"
        "  pitstop run     # launch `claude` in tmux and ask it to run `pitstop start`"
    )
    return _emit(args, {"root": str(folder), "total": total}, message)


def _briefing(args: argparse.Namespace) -> str:
    if args.briefing_file:
        return Path(args.briefing_file).read_text(encoding="utf-8")
    return args.briefing or ""


def cmd_setup(args: argparse.Namespace) -> int:
    """Load a complete queue before changing either settings or run state."""
    root = _root(args)
    tasks = (
        [_line_task(item, args.prompt_template) for item in args.task]
        if args.task
        else _read_tasks(args.file, args.prompt_template)
    )
    if not tasks:
        raise queue.QueueError("no tasks found. Add one task per line or use -t 'Your task'.")
    run = queue.new_run(briefing=_briefing(args), project=str(root))
    for task in tasks:
        queue.add(run, task)
    if args.dry_run:
        preview = [f"Preview for {root}. No files changed.", run["briefing"]]
        for i, task in enumerate(tasks, 1):
            preview.append(f"{i}. {task['prompt']}")
            if task["metadata"] and task["metadata"] != {"item": task["prompt"]}:
                preview.append(json.dumps(task["metadata"], ensure_ascii=False))
        return _emit(args, {"tasks": tasks, "briefing": run["briefing"], "total": len(tasks)}, "\n".join(preview))
    with state.locked(root):
        if state.exists(root):
            raise RuntimeError("a run already exists. Use `pitstop list` to review or `pitstop load` to append.")
        state.write(root, run)
        try:
            installer.install(installer.settings_path(root, scope="local"))
        except (OSError, RuntimeError):
            state.run_path(root).unlink(missing_ok=True)
            raise
    return _ready(args, root, len(tasks))


def cmd_run(args: argparse.Namespace) -> int:
    """Start Claude in an interactive pane, with normal permissions and an explicit prompt."""
    root = _root(args)
    run = state.read(root)
    if run["phase"] != machine.IDLE:
        raise RuntimeError(f"this queue is {run['phase']}. Check `pitstop status` before starting another.")
    if not run["tasks"]:
        raise RuntimeError("the queue is empty. Add tasks with `pitstop add` or `pitstop load`.")
    if all(installer.plan(installer.settings_path(root, scope=scope)) for scope in ("local", "project", "user")):
        raise RuntimeError("set up the hooks first with `pitstop install --scope local`.")
    return _launch(root, args.launcher, ["Run pitstop start and follow the brief."])


def cmd_chat(args: argparse.Namespace) -> int:
    import tempfile

    from . import chat

    _validate_auto_at(args.auto_at)
    with tempfile.TemporaryDirectory(prefix="pitstop-chat-") as private:
        return _session(args, chat.options(Path(private), args.auto_at))


def _session(args: argparse.Namespace, options: list[str]) -> int:
    import os

    previous = os.environ.get("PITSTOP_CHAT_SESSION")
    os.environ["PITSTOP_CHAT_SESSION"] = "1"
    try:
        return _launch(_root(args), args.launcher, options)
    finally:
        if previous is None:
            os.environ.pop("PITSTOP_CHAT_SESSION", None)
        else:
            os.environ["PITSTOP_CHAT_SESSION"] = previous


def cmd_focus(args: argparse.Namespace) -> int:
    from . import focus

    project = _root(args)
    if args.note is not None and not args.resume:
        raise RuntimeError("Use --note with --resume ID.")
    if args.list:
        rows = focus.list_tasks(project)
        text = "\n".join(f"{r['id']}  {r['status']:<10} {r['steps']:3} steps  {r['goal']}" for r in rows)
        return _emit(args, rows, text or "No saved focus tasks in this project.")
    if args.status:
        task = focus.inspect(project, args.status)
        return _emit(args, task, focus.describe(task))
    if args.forget:
        focus.forget(project, args.forget)
        return _emit(args, {"forgotten": args.forget}, f"Removed checkpoint {args.forget}.")
    if args.json:
        raise RuntimeError("--json is for --status or --forget.")
    threshold = focus.default_threshold() if args.auto_at is None else args.auto_at
    with focus.session(project, args.goal, args.resume, threshold, args.max_steps, args.note) as (key, options):
        print(f"Pitstop focus {key} · Check progress with `pitstop focus --status {key}`.", flush=True)
        result = _session(args, options)
    print(focus.describe(focus.inspect(project, key)))
    return result


def _launch(root: Path, launcher: str, arguments: list[str]) -> int:
    import os
    import shutil
    import subprocess

    claude, tmux = shutil.which(launcher), shutil.which("tmux")
    if not claude:
        raise RuntimeError(f"Claude Code launcher {launcher!r} not found. Check its path or use --launcher.")
    if not tmux:
        raise RuntimeError("install tmux for automatic clears, or use `pitstop start` for a manual run.")
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise RuntimeError("run this command in an interactive terminal so you can review Claude's requests.")
    # --root changes the child process's working directory.
    command = [os.path.abspath(claude), *arguments]
    if not os.environ.get("TMUX"):
        if os.environ.get("PITSTOP_CHAT_SESSION") == "1":
            # A server can predate this command, or outlive this session.
            # Set the marker only in the new pane, never in the server.
            env = os.environ.copy()
            del env["PITSTOP_CHAT_SESSION"]
            command = [tmux, "new-session", "/usr/bin/env", "PITSTOP_CHAT_SESSION=1", *command]
            return subprocess.run(command, cwd=root, check=False, env=env).returncode
        command = [tmux, "new-session", *command]
    return subprocess.run(command, cwd=root, check=False).returncode


def cmd_hook(args: argparse.Namespace) -> int:
    from . import hook

    if args.focus:
        try:
            from . import focus

            reply = focus.handle(args.focus, hook._payload())
        except Exception:
            reply = {"systemMessage": "Pitstop could not load the task. Check its status before resuming."}
        if reply:
            print(json.dumps(reply))
        return 0

    if args.direct:
        from . import chat

        with contextlib.suppress(Exception):
            reply = chat.direct(hook._payload(), args.auto_at)
            if reply:
                print(json.dumps(reply))
        return 0
    if args.chat:
        from . import chat

        reply = chat.handle(args.chat, hook._payload(), args.auto_at)
        if reply:
            print(json.dumps(reply))
        return 0
    return hook.main()


def cmd_integrate(args: argparse.Namespace) -> int:
    from . import integrate

    _validate_auto_at(args.auto_at)
    settings, skill = integrate.configure(_root(args), args.scope, auto_at=args.auto_at, remove=args.remove)
    if args.remove:
        print(f"Removed Pitstop Claude Code hooks from {settings}.")
        print(f"{'Kept modified' if skill.exists() else 'Removed managed'} skill at {skill}.")
    else:
        print(f"Installed Claude Code integration in {settings} and {skill}.")
    return 0


def _validate_auto_at(value: int | None) -> None:
    if value is not None and value <= 0:
        raise RuntimeError("--auto-at must be a positive token count.")


def cmd_init(args: argparse.Namespace) -> int:
    root = _root(args)
    if state.exists(root) and not args.force:
        print(f"a run already exists in {state.run_path(root)}; pass --force to replace it", file=sys.stderr)
        return 1
    run = queue.new_run(briefing=_briefing(args), project=str(root))
    try:
        machine.bind(run)
        bound = "bound to this pane"
    except TerminalError as error:
        bound = f"not bound ({error})"
    state.write(root, run)
    return _emit(
        args,
        {"run_id": run["run_id"], "root": str(root), "bound": bound},
        f"started run {run['run_id'][:8]} in {root}\n{bound}",
    )


def cmd_add(args: argparse.Namespace) -> int:
    root = _root(args)
    prompt = args.prompt
    if args.prompt_file:
        prompt = Path(args.prompt_file).read_text(encoding="utf-8")
    elif prompt is None and not sys.stdin.isatty():
        prompt = sys.stdin.read()
    if not prompt:
        print("a task needs --prompt, --prompt-file, or text on stdin", file=sys.stderr)
        return 1
    metadata = json.loads(args.metadata) if args.metadata else None
    with state.transaction(root) as run:
        task = queue.add(run, queue.new_task(args.title, prompt, metadata=metadata))
        total = len(run["tasks"])
    return _emit(args, task, f"added {task['id']}  {task['title']}  ({total} in queue)")


def cmd_load(args: argparse.Namespace) -> int:
    """Bulk load. JSON array, JSONL, or one task per line of plain text."""
    root = _root(args)
    tasks = _read_tasks(args.file, args.prompt_template)
    if not tasks:
        print("no tasks found in that file", file=sys.stderr)
        return 1
    with state.transaction(root) as run:
        for task in tasks:
            queue.add(run, task)
        total = len(run["tasks"])
    return _emit(
        args,
        {"added": len(tasks), "total": total},
        f"loaded {len(tasks)} tasks ({total} in queue)",
    )


def _read_tasks(file: str, template: str | None) -> list[dict[str, Any]]:
    raw = Path(file).read_text(encoding="utf-8") if file != "-" else sys.stdin.read()
    return _parse_tasks(raw, default_prompt=template)


def _line_task(item: str, template: str | None) -> dict[str, Any]:
    prompt = template.replace("{item}", item) if template else item
    return queue.new_task(item, prompt, metadata={"item": item})


def _parse_tasks(raw: str, *, default_prompt: str | None) -> list[dict[str, Any]]:
    text = raw.strip()
    if not text:
        return []
    if text.startswith("["):
        return [_task_from_object(item) for item in json.loads(text)]
    # In a checklist, only open boxes are tasks. Never queue headings or commentary.
    boxes = re.findall(r"^[ \t]*[-*+] +\[([ xX])\][ \t]+(.+?)\s*$", text, re.MULTILINE)
    if boxes:
        return [_line_task(item.strip(), default_prompt) for mark, item in boxes if mark == " "]
    tasks: list[dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("{"):
            tasks.append(_task_from_object(json.loads(line)))
            continue
        tasks.append(_line_task(line, default_prompt))
    return tasks


def _task_from_object(item: Any) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise queue.QueueError(f"expected a task object, got {type(item).__name__}")
    title = str(item.get("title") or item.get("name") or item.get("id") or "")
    prompt = str(item.get("prompt") or item.get("task") or item.get("instruction") or "")
    metadata = (
        item.get("metadata")
        if isinstance(item.get("metadata"), dict)
        else {
            key: value for key, value in item.items() if key not in {"title", "name", "prompt", "task", "instruction"}
        }
    )
    return queue.new_task(title, prompt, metadata=metadata)


def cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp_queue import serve

    if not args.root or not Path(args.root).is_absolute() or not Path(args.root).is_dir():
        raise RuntimeError("Pass --root /absolute/project before mcp to select one existing project.")
    serve(_root(args), args.include_brief)
    return 0


def cmd_brief(args: argparse.Namespace) -> int:
    run = state.read(_root(args))
    holding = machine.clear_is_owed(run)
    if getattr(args, "json", False):
        task = None if holding else queue.current(run)
        print(
            json.dumps(
                {"task": task, "briefing": run.get("briefing", ""), "hold": holding, "phase": run["phase"]},
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    print(queue.HOLD if holding else queue.brief(run))
    return 0


def _settle(args: argparse.Namespace, status: str, note: str) -> int:
    root = _root(args)
    with state.transaction(root) as run:
        identifier = args.task_id or (queue.current(run) or {}).get("id")
        if not identifier:
            print("no current task to settle", file=sys.stderr)
            return 1
        task = queue.settle(run, identifier, status, note)
        machine._record(run, "settled", f"{task['id']} {status}")
        phase = machine.prepare(run)
        machine.act(run)
        remaining = len(queue.remaining(run))
    human = f"{task['id']} {status}. {remaining} open."
    if phase in {machine.PREPARED, machine.CLEAR_SENT, machine.RESUME_PENDING}:
        human += "\nStop here and end your turn. This context is about to be cleared and the"
        human += "\nnext task arrives by itself. Do not run `pitstop brief` again."
    elif phase == machine.COMPLETE:
        human += "\nThe run is complete. Nothing is left open."
    return _emit(
        args, {"task": task, "phase": phase, "remaining": remaining, "stop_now": phase != machine.COMPLETE}, human
    )


def cmd_done(args: argparse.Namespace) -> int:
    return _settle(args, queue.DONE, args.note or "")


def cmd_fail(args: argparse.Namespace) -> int:
    return _settle(args, queue.FAILED, args.note or "")


def cmd_defer(args: argparse.Namespace) -> int:
    if not args.reason:
        print("--reason is required; an unexplained deferral reads as a silent drop", file=sys.stderr)
        return 1
    return _settle(args, queue.DEFERRED, args.reason)


def cmd_start(args: argparse.Namespace) -> int:
    """Begin the run in this context, without a clear. The first lap is free."""
    root = _root(args)
    with state.transaction(root) as run:
        if not run["tasks"]:
            print("the queue is empty; add tasks first", file=sys.stderr)
            return 1
        if run["phase"] not in {machine.IDLE, machine.ERROR, machine.COMPLETE}:
            print(f"this run is already in phase {run['phase']}", file=sys.stderr)
            return 1
        with contextlib.suppress(TerminalError):
            # Binding is best effort here: a run can be queued up outside tmux
            # and bound later by the first hook that does have a pane.
            machine.bind(run)
        for index, task in enumerate(run["tasks"]):
            if task["status"] in queue.OPEN_STATUSES:
                run["cursor"] = index
                break
        queue.start(run)
        run["phase"] = machine.RUNNING
        task = queue.current(run)
    print(queue.brief(run))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    root = _root(args)
    run = state.read(root)
    overview = queue.summary(run)
    timings = machine.handoff_times(run)
    overview["handoffs"] = timings
    if getattr(args, "json", False):
        overview["last_terminal_error"] = run.get("last_terminal_error")
        overview["last_hook_error"] = run.get("last_hook_error")
        overview["waiting_reason"] = run.get("waiting_reason")
        overview["waiting_seconds"] = round(machine.stalled_for(run), 1)
        overview["stalled"] = machine.is_stalled(run)
        print(json.dumps(overview, indent=2, sort_keys=True))
        return 0
    tty = sys.stdout.isatty()
    counts = overview["counts"]
    bar = _bar(run)
    print(
        f"{_colour(tty, BOLD, 'run')} {run['run_id'][:8]}   phase {_phase_label(tty, run['phase'])}   laps {overview['laps']}"
    )
    # Every status, always, even at zero. A line whose numbers do not add up
    # to the total makes a reader wonder what happened to the missing task,
    # and the answer was that `active` had nowhere to appear.
    tally = " · ".join(
        f"{counts[status]} {status}"
        for status in (queue.DONE, queue.ACTIVE, queue.PENDING, queue.DEFERRED, queue.FAILED)
    )
    print(f"{bar}  {tally}")
    if timings["samples"]:
        print(
            f"median handoff {timings['median_seconds']:.2f}s · last {timings['last_seconds']:.2f}s · {timings['samples']} measured"
        )
    task = queue.current(run)
    if task:
        print(f"\n{_colour(tty, BOLD, 'current')}  {task['id']}  {task['title']}")

    waiting = machine.stalled_for(run)
    if waiting:
        reason = run.get("waiting_reason", "unknown")
        colour, label = (RED, "stalled") if machine.is_stalled(run) else (DIM, "waiting")
        print(f"\n{_colour(tty, colour, label)} {_duration(waiting)}: {reason}")
        if machine.is_stalled(run):
            print("  nothing has been sent for a while. `pitstop doctor` checks each")
            print("  precondition; `pitstop reset` re-arms once the pane is usable.")
    for key, label in (("last_terminal_error", "terminal"), ("last_hook_error", "hook")):
        if run.get(key):
            print(f"\n{_colour(tty, YELLOW, label + ' error')}: {run[key]}")
    return 0


def _duration(seconds: float) -> str:
    if seconds < 90:
        return f"{seconds:.0f}s"
    if seconds < 5400:
        return f"{seconds / 60:.0f}m"
    return f"{seconds / 3600:.1f}h"


def _phase_label(tty: bool, phase: str) -> str:
    colour = {machine.COMPLETE: GREEN, machine.ERROR: RED, machine.RUNNING: BOLD}.get(phase, DIM)
    return _colour(tty, colour, phase)


def _bar(run: dict[str, Any], width: int = 24) -> str:
    tasks = run["tasks"]
    if not tasks:
        return "─" * width
    glyph = {queue.DONE: "█", queue.FAILED: "▓", queue.DEFERRED: "▒", queue.ACTIVE: "▚", queue.PENDING: "░"}
    scaled = [tasks[index * len(tasks) // width]["status"] for index in range(width)]
    return "".join(glyph.get(status, "░") for status in scaled)


def cmd_list(args: argparse.Namespace) -> int:
    run = state.read(_root(args))
    rows = ((i, task) for i, task in enumerate(run["tasks"]) if not args.status or task["status"] == args.status)
    if getattr(args, "json", False):
        print(json.dumps([task for _, task in rows], indent=2, sort_keys=True))
        return 0
    tty = sys.stdout.isatty()
    cursor = run.get("cursor", 0)
    for index, task in rows:
        marker = "▶" if index == cursor else " "
        tag = _colour(tty, STATUS_COLOUR.get(task["status"], ""), f"{task['status']:<8}")
        note = (
            f"  {DIM}{task['note']}{OFF}" if task["note"] and tty else (f"  {task['note']}" if task["note"] else "")
        )
        print(f"{marker} {task['id']}  {tag}  {task['title']}{note}")
    return 0


def cmd_reset(args: argparse.Namespace) -> int:
    root = _root(args)
    with state.transaction(root) as run:
        phase = machine.reset(run, phase=args.phase)
        with contextlib.suppress(TerminalError):
            # Binding is best effort here: a run can be queued up outside tmux
            # and bound later by the first hook that does have a pane.
            machine.bind(run)
    return _emit(args, {"phase": phase}, f"phase reset to {phase}")


def cmd_install(args: argparse.Namespace) -> int:
    path = installer.settings_path(_root(args), scope=args.scope)
    changed = installer.install(path)
    human = f"hook added to {', '.join(changed)} in {path}" if changed else f"hook already installed in {path}"
    return _emit(args, {"path": str(path), "changed": changed}, human)


def cmd_uninstall(args: argparse.Namespace) -> int:
    path = installer.settings_path(_root(args), scope=args.scope)
    changed = installer.uninstall(path)
    human = f"hook removed from {', '.join(changed)} in {path}" if changed else f"no pitstop hook in {path}"
    return _emit(args, {"path": str(path), "changed": changed}, human)


def cmd_doctor(args: argparse.Namespace) -> int:
    """Check every precondition separately, so a failure names its own cause."""
    root = _root(args)
    tty = sys.stdout.isatty()
    checks: list[tuple[str, bool, str]] = []

    try:
        owner = discover_owner()
        checks.append(("tmux pane owns this agent", True, f"pane {owner.pane}, cli pid {owner.cli_pid}"))
        checks.append(("agent process is live", is_live(owner), f"pid {owner.cli_pid}"))
        ready, reason = readiness(owner)
        checks.append(("prompt is ready for input", ready, "idle and empty" if ready else reason))
    except TerminalError as error:
        checks.append(("tmux pane owns this agent", False, str(error)))

    settings = installer.settings_path(root, scope=args.scope)
    missing = installer.plan(settings) if settings.is_file() else installer.HOOK_EVENTS
    checks.append(("hook installed", not missing, f"missing: {', '.join(missing)}" if missing else str(settings)))

    has_run = state.exists(root)
    checks.append(("run file present", has_run, str(state.run_path(root))))
    if has_run:
        try:
            run = state.read(root)
            checks.append(("run file readable", True, f"phase {run['phase']}, {len(run['tasks'])} tasks"))
            waiting = machine.stalled_for(run)
            checks.append(
                (
                    "run is making progress",
                    not machine.is_stalled(run),
                    f"waiting {_duration(waiting)}: {run.get('waiting_reason')}"
                    if waiting
                    else "not waiting on the pane",
                )
            )
        except state.StateError as error:
            checks.append(("run file readable", False, str(error)))

    if getattr(args, "json", False):
        print(json.dumps([{"check": n, "ok": ok, "detail": d} for n, ok, d in checks], indent=2))
        return 0 if all(ok for _, ok, _ in checks) else 1
    for name, ok, detail in checks:
        mark = _colour(tty, GREEN, "ok  ") if ok else _colour(tty, RED, "fail")
        print(f"{mark}  {name:<28}  {DIM if tty else ''}{detail}{OFF if tty else ''}")
    return 0 if all(ok for _, ok, _ in checks) else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pitstop",
        description="Start fresh in Claude Code with /pitstop or queue independent tasks.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Use /pitstop in chat  pitstop chat\nTry a sample queue     pitstop demo\nUse your own list      pitstop setup todo.txt\nPreview the tasks      pitstop setup todo.txt --dry-run",
    )
    parser.add_argument("--version", action="version", version=f"pitstop {__version__}")
    parser.add_argument("--root", help="project root holding .pitstop/ (default: cwd)")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str, handler: Any, help_text: str) -> argparse.ArgumentParser:
        child = sub.add_parser(name, help=help_text, description=help_text)
        child.add_argument("--json", action="store_true", help="machine-readable output")
        child.set_defaults(handler=handler)
        return child

    add("demo", cmd_demo, "Create a ready-to-run six-task example in a new pitstop-demo folder.")
    setup = add("setup", cmd_setup, "Prepare a new queue and local Claude Code hooks. No model calls.")
    source = setup.add_mutually_exclusive_group(required=True)
    source.add_argument("file", nargs="?", help="one task per line, Markdown checklist, JSON, JSONL or - for stdin")
    source.add_argument("-t", "--task", action="append", help="one task, repeat to queue more")
    setup.add_argument("--prompt-template", help="apply a prompt to each line using {item}")
    instructions = setup.add_mutually_exclusive_group()
    instructions.add_argument("--briefing", help="standing instructions for every task")
    instructions.add_argument("--briefing-file", help="read standing instructions from a file")
    setup.add_argument("--dry-run", action="store_true", help="preview the queue without writing any files")
    for name, handler, description in (
        ("run", cmd_run, "Open Claude Code in tmux and start the prepared queue. Uses your Claude account."),
        ("chat", cmd_chat, "Open Claude Code with /pitstop for one-off handoffs. No queue required."),
    ):
        child = sub.add_parser(name, help=description, description=description)
        child.add_argument(
            "--launcher", default="claude", help="Claude Code executable name or path (default: claude)"
        )
        if name == "chat":
            auto = child.add_mutually_exclusive_group()
            auto.add_argument(
                "--auto",
                dest="auto_at",
                action="store_const",
                const=160000,
                help="hand off before the next user turn when context reaches 160,000 tokens",
            )
            auto.add_argument("--auto-at", type=int, metavar="TOKENS", help="choose the automatic handoff threshold")
        child.set_defaults(handler=handler)
    focus = add("focus", cmd_focus, "Keep one long Claude Code task moving across context windows.")
    action = focus.add_mutually_exclusive_group(required=True)
    action.add_argument("goal", nargs="?", help="one goal with any constraints")
    action.add_argument("--resume", metavar="ID", help="continue a saved task from this project")
    action.add_argument("--status", metavar="ID", help="show recorded milestones and next action")
    action.add_argument("--list", action="store_true", help="find task IDs in this project")
    action.add_argument("--forget", metavar="ID", help="delete the inactive local checkpoint")
    focus.add_argument("--note", help="give a correction or missing detail when resuming")
    focus.add_argument("--launcher", default="claude", help="Claude Code executable (default: claude)")
    focus.add_argument(
        "--auto-at",
        type=int,
        metavar="TOKENS",
        help="refresh at a milestone with this many input tokens (default: 120000, lower for smaller configured windows)",
    )
    focus.add_argument(
        "--max-steps",
        type=int,
        default=12,
        metavar="N",
        help="pause after N milestones per launch (1 to 100, default: 12)",
    )
    hook = sub.add_parser("hook", help="Handle a Claude Code hook event from stdin.")
    hook.add_argument("--focus", type=Path, help=argparse.SUPPRESS)
    hook.add_argument("--chat", type=Path, help=argparse.SUPPRESS)
    hook.add_argument("--direct", action="store_true", help=argparse.SUPPRESS)
    hook.add_argument("--auto-at", type=int, help=argparse.SUPPRESS)
    hook.set_defaults(handler=cmd_hook)

    integrate = sub.add_parser("integrate", help="Install or remove the direct Claude Code integration.")
    integrate.add_argument("host", choices=["claude"])
    integrate.add_argument("--scope", choices=["user", "project"], default="user")
    integrate.add_argument("--remove", action="store_true", help="remove only Pitstop's hooks and skill")
    auto = integrate.add_mutually_exclusive_group()
    auto.add_argument(
        "--auto",
        dest="auto_at",
        action="store_const",
        const=160000,
        help="enable proactive handoffs at 160,000 tokens",
    )
    auto.add_argument("--auto-at", type=int, metavar="TOKENS", help="choose the automatic handoff threshold")
    integrate.set_defaults(handler=cmd_integrate)

    init = add("init", cmd_init, "Start a run in this project.")
    init.add_argument("--briefing", help="standing instructions shown with every task")
    init.add_argument("--briefing-file", help="read the briefing from a file")
    init.add_argument("--force", action="store_true", help="replace an existing run")

    add_task = add("add", cmd_add, "Append one task to the queue.")
    add_task.add_argument("title")
    add_task.add_argument("--prompt", help="what the agent should do (or pass on stdin)")
    add_task.add_argument("--prompt-file", help="read the prompt from a file")
    add_task.add_argument("--metadata", help="JSON object attached to the task")

    load = add("load", cmd_load, "Append tasks from a list, Markdown checklist, JSON or JSONL.")
    load.add_argument("file", help="path, or - for stdin")
    load.add_argument("--prompt-template", help="for plain lines: a template using {item}")

    mcp = sub.add_parser(
        "mcp", help="Serve read-only queue progress over MCP stdio. Requires --root and the mcp extra."
    )
    mcp.add_argument("--include-brief", action="store_true", help="Also expose the current task title and prompt.")
    mcp.set_defaults(handler=cmd_mcp)
    add("brief", cmd_brief, "Print the current task brief. This is what the agent reads.")
    add("start", cmd_start, "Begin the run in this context, without clearing first.")
    add("status", cmd_status, "Show run progress.")

    listing = add("list", cmd_list, "List tasks.")
    listing.add_argument("--status", choices=sorted(queue.ALL_STATUSES))

    done = add("done", cmd_done, "Mark a task finished and trigger the next lap.")
    done.add_argument("task_id", nargs="?")
    done.add_argument("--note", help="one line on what was done")

    fail = add("fail", cmd_fail, "Mark a task failed and move on.")
    fail.add_argument("task_id", nargs="?")
    fail.add_argument("--note")

    defer = add("defer", cmd_defer, "Park a task for later in the run.")
    defer.add_argument("task_id", nargs="?")
    defer.add_argument("--reason", required=True)

    reset = add("reset", cmd_reset, "Clear an error and choose a phase.")
    reset.add_argument(
        "--phase",
        default=machine.RUNNING,
        choices=[
            machine.IDLE,
            machine.RUNNING,
            machine.PREPARED,
            machine.RESUME_PENDING,
        ],
    )

    for name, handler, text in (
        ("install", cmd_install, "Add the pitstop hook to a settings file."),
        ("uninstall", cmd_uninstall, "Remove the pitstop hook from a settings file."),
        ("doctor", cmd_doctor, "Check every precondition and say which one is unmet."),
    ):
        child = add(name, handler, text)
        child.add_argument("--scope", default="project", choices=["project", "local", "user"])

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.handler(args))
    except (state.StateError, queue.QueueError, TerminalError, RuntimeError) as error:
        print(f"pitstop: {error}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 0
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as error:
        print(f"pitstop: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
