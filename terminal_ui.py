"""Terminal presentation. No model text is interpreted as a command or markup."""
import os
import re
import sys
import time

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.text import Text
from prompt_toolkit import PromptSession
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.styles import Style

COMMANDS = ("/help", "/files", "/open", "/status", "/compile", "/diff", "/undo", "/resume", "/new", "/exit")

def safe(text):
    return "".join(c for c in str(text) if c in "\n\t" or (ord(c) >= 32 and not 127 <= ord(c) <= 159))

def interactive():
    return (os.getenv("TEXMATICA_PLAIN", os.getenv("TUTORIAL_PLAIN")) != "1" and os.getenv("TERM") != "dumb"
            and sys.stdin.isatty() and sys.stdout.isatty() and sys.stderr.isatty())

def console(stderr=False):
    return Console(stderr=stderr, highlight=False, soft_wrap=False)

def message(text, style="", *, error=False):
    value = safe(text)
    if interactive():
        console(error).print(Text(value, style=style))
    else:
        print(value, file=sys.stderr if error else sys.stdout, flush=True)

def stage(text):
    message("  " + str(text), "dim cyan")

def result(text):
    message("  " + str(text), "bold green")

def answer(text):
    if interactive():
        console().print(Markdown(safe(text), hyperlinks=False))
    else:
        print(safe(text))

def banner(model, root):
    if not interactive():
        print("TeXMatica | " + safe(model) + " | Mathematics workspace")
        print("Create or revise LaTeX in natural language. /help for commands, /exit to quit.")
        return
    content = Text()
    content.append("TeXMatica", style="bold bright_magenta")
    content.append("  /  mathematics workspace\n", style="dim")
    content.append(safe(model), style="cyan")
    content.append("  ·  " + safe(root) + "\n", style="dim")
    content.append("Create, revise, and verify mathematical LaTeX.\n")
    content.append("Type @ to reference a file  ·  /help for commands  ·  Ctrl-C to cancel", style="dim")
    console().print(Panel(content, border_style="bright_magenta", expand=False, padding=(1, 2)))

def show_diff(lines):
    if not interactive():
        print("\n".join(lines) if lines else "No differences.")
        return
    out = console()
    if not lines:
        out.print(Text("No differences.", style="dim"))
    for line in lines:
        style = ("cyan" if line.startswith(("@@", "+++", "---")) else
                 "green" if line.startswith("+") else "red" if line.startswith("-") else "")
        out.print(Text(safe(line), style=style))

class Activity:
    """One request's live status, based on actual received Ollama stream fields."""
    def __init__(self, phase, enabled=None):
        self.phase = safe(phase)
        self.enabled = interactive() if enabled is None else enabled
        self.thinking_chars = 0
        self.output_chars = 0
        self.progress = None
        self.started = 0.0
        self.completed = False
        self.tokens = None

    def __enter__(self):
        self.started = time.monotonic()
        if self.enabled:
            self.progress = Progress(SpinnerColumn(style="bright_magenta"),
                TextColumn("{task.description}", markup=False),
                TimeElapsedColumn(), console=console(True), transient=True,
                refresh_per_second=10, redirect_stdout=False, redirect_stderr=False)
            self.progress.start()
            self.task = self.progress.add_task(self.phase + " · waiting for model", total=None)
        return self

    def receive(self, thinking="", output=""):
        if isinstance(thinking, str):
            self.thinking_chars += len(thinking)
        if isinstance(output, str):
            self.output_chars += len(output)
        if self.progress:
            if self.output_chars:
                label = f"generating · {self.output_chars:,} characters"
            elif self.thinking_chars:
                label = "thinking"
            else:
                label = "waiting for model"
            self.progress.update(self.task, description=self.phase + " · " + label)

    def complete(self, data):
        self.completed = True
        if type(data.get("eval_count")) is int and data["eval_count"] >= 0:
            self.tokens = data["eval_count"]

    def __exit__(self, exc_type, exc, tb):
        if self.progress:
            self.progress.stop()
            elapsed = time.monotonic() - self.started
            if exc_type is None and self.completed:
                details = f"{elapsed:.1f}s"
                if self.tokens is not None:
                    details += f" · {self.tokens:,} generated tokens"
                message("  " + self.phase + " · done (" + details + ")", "dim green", error=True)
            elif exc_type is KeyboardInterrupt:
                message("  " + self.phase + " · cancelled", "yellow", error=True)
            else:
                message("  " + self.phase + " · interrupted", "yellow", error=True)

class WorkspaceCompleter(Completer):
    def __init__(self, files):
        self.files = files

    def get_completions(self, document, complete_event):
        before = document.text_before_cursor
        if before.startswith("/") and " " not in before:
            for command in COMMANDS:
                if command.startswith(before):
                    yield Completion(command, start_position=-len(before))
            return
        match = re.search(r'(?<!\S)@(?:"([^"\n]*)|([^\s"]*))$', before)
        opening = before.startswith("/open ")
        if match:
            fragment = match.group(1) if match.group(1) is not None else match.group(2)
            replace = match.group()
            marker = "@"
        elif opening:
            fragment = before[len("/open "):].lstrip('"')
            replace = before[len("/open "):]
            marker = ""
        else:
            return
        for path in self.files():
            name = path.as_posix()
            if name.casefold().startswith(fragment.casefold()):
                value = '"' + name + '"' if " " in name else name
                yield Completion(marker + value, start_position=-len(replace), display=name)

class WorkspacePrompt:
    def __init__(self, files):
        self.session = None
        if interactive():
            self.session = PromptSession(
                history=InMemoryHistory(), completer=WorkspaceCompleter(files),
                complete_while_typing=False, enable_history_search=True,
                style=Style.from_dict({"prompt":"bold ansimagenta", "bottom-toolbar":"noreverse ansibrightblack"}))

    def read(self, active):
        if self.session is None:
            return input("math> ")
        label = safe(active.name) if active else "new document"
        return self.session.prompt([("class:prompt", "❯ ")],
            bottom_toolbar=label + "  |  @ files · Tab complete · ↑ history · /help")
