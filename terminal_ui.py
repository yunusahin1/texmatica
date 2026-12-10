"""Terminal presentation. No model text is interpreted as a command or markup."""
import os
import re
import sys
import platform
import time
from contextvars import ContextVar
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path
from model_management import metric_line

from rich.console import Console, Group
from rich.markdown import Markdown
from rich.panel import Panel
from rich.live import Live
from rich.table import Table
from rich.tree import Tree
from rich.style import Style as RichStyle
from rich.spinner import Spinner
from rich import box
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.text import Text
from prompt_toolkit import PromptSession
from prompt_toolkit.shortcuts import radiolist_dialog
from prompt_toolkit.filters import to_filter
from prompt_toolkit.completion import Completer, Completion, PathCompleter
from prompt_toolkit.document import Document
from document_imports import SUFFIXES
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.styles import Style
from prompt_toolkit.key_binding import KeyBindings

COMMANDS = ("/help", "/files", "/open", "/status", "/compile", "/calculate", "/knowledge", "/research", "/diff", "/undo",
            "/resume", "/new", "/last", "/retry", "/clear", "/view", "/model", "/mode", "/project", "/reviewer", "/context", "/stats", "/import", "/paste-image", "/attach", "/attachments", "/detach", "/history", "/edit", "/forget", "/exit")
COMMAND_HELP = {
    "/help":"Commands and keyboard shortcuts", "/files":"Browse LaTeX documents",
    "/open":"Select a document", "/status":"Current workspace",
    "/compile":"Build active PDF", "/calculate":"Simplify or differentiate an exact expression", "/knowledge":"List or add local knowledge sources", "/research":"Ask using local knowledge sources", "/diff":"Compare revisions", "/undo":"Select prior version",
    "/resume":"Restore saved session", "/new":"Start a new session",
    "/last":"Detailed log of the last operation", "/retry":"Repeat the last request",
    "/clear":"Clear screen, keep session", "/view":"Open a PDF or TeX file in the desktop viewer",
    "/model":"Choose an installed Ollama model", "/mode":"Select document generation effort", "/project":"Inspect or initialize project writing defaults", "/reviewer":"Select separate reviewer model", "/context":"Configure context tokens", "/stats":"Inspect model speed and loaded memory", "/import":"Import and attach a local document", "/attach":"Attach a local reference",
    "/attachments":"List attached sources", "/detach":"Clear attachments", "/paste-image":"Import a Windows clipboard image",
    "/history":"List previous requests", "/edit":"Recall request for editing", "/forget":"Remove request from future context", "/exit":"Exit TeXMatica",
}
ACTIVE_TASK = ContextVar("texmatica_active_task", default=None)
UI_SINK = ContextVar("texmatica_ui_sink", default=None)
CANCEL_EVENT = ContextVar("texmatica_cancel_event", default=None)

def check_cancelled():
    event=CANCEL_EVENT.get()
    if event is not None and event.is_set():
        raise KeyboardInterrupt

def emit_ui(kind, value):
    sink=UI_SINK.get()
    if sink is not None:
        sink(kind,value)
        return True
    return False

def version_label():
    try:
        return version("texmatica")
    except PackageNotFoundError:
        return "dev"

def duration(seconds):
    whole = int(max(0, seconds))
    return f"{whole//60}m {whole%60:02d}s" if whole >= 60 else f"{seconds:.1f}s"

def short_path(path, root=None):
    path = Path(path)
    try:
        return path.resolve().relative_to((root or Path.cwd()).resolve()).as_posix()
    except (ValueError, OSError):
        return str(path)


def safe(text):
    return "".join(c for c in str(text) if c in "\n\t" or (ord(c) >= 32 and not 127 <= ord(c) <= 159))

def interactive():
    return (os.getenv("TEXMATICA_PLAIN", os.getenv("TUTORIAL_PLAIN")) != "1" and os.getenv("TERM") != "dumb"
            and sys.stdin.isatty() and sys.stdout.isatty() and sys.stderr.isatty())

def console(stderr=False):
    return Console(stderr=stderr, highlight=False, soft_wrap=False)

def message(text, style="", *, error=False):
    value = safe(text)
    task = ACTIVE_TASK.get()
    if task is not None and (error or value.lstrip().startswith("Warning:")):
        task.note(value, warning=True)
        if task.enabled:
            return
    if emit_ui("text",value):
        return
    if interactive():
        console(error).print(Text(value, style=style))
    else:
        print(value, file=sys.stderr if error else sys.stdout, flush=True)

def stage(text):
    task = ACTIVE_TASK.get()
    if task is not None:
        task.stage(text)
    if task is None or not task.enabled:
        message("  " + str(text), "dim cyan")

def result(text, *, path=None):
    task = ACTIVE_TASK.get()
    if task is not None:
        task.artifact(text, path)
    if task is None or not task.enabled:
        if path is not None and interactive() and UI_SINK.get() is None:
            console().print(file_link(path, label=str(text), color="green"))
        else:
            message("  " + str(text), "bold green")

def answer(text):
    task = ACTIVE_TASK.get()
    if task is not None and task.enabled:
        task.response = safe(text)
    elif emit_ui("answer",safe(text)):
        return
    elif interactive():
        console().print(Markdown(safe(text), hyperlinks=False))
    else:
        print(safe(text))

def banner(model, root):
    if not interactive():
        print("TeXMatica | " + safe(model) + " | Mathematics workspace")
        print("Create or revise LaTeX in natural language. /help for commands, /exit to quit.")
        return
    out = console()
    heading = Text.assemble(("TeXMatica", "bold bright_cyan"), ("  v" + version_label(), "dim"))
    meta = Text.assemble(("  Local AI  ", "dim"), (safe(model), "cyan"),
                         ("  ·  Mathematics workspace", "dim"))
    location = Text("  " + safe(root), style="dim", overflow="fold")
    hint = Text.assemble(("  Create a document", "bold"), ("  or  ", "dim"),
                         ("@file.tex", "cyan"), ("  to revise one.", "dim"))
    shortcuts = Text("  /model   /files   /compile   /help", style="dim")
    out.print(Panel(Group(heading, meta, location, Text(""), hint, shortcuts),
                    box=box.ROUNDED, border_style="bright_cyan", padding=(0,1),
                    expand=False))

def show_help():
    if UI_SINK.get() is not None or not interactive():
        return False
    table = Table(box=None, show_header=False, padding=(0,2), expand=False)
    table.add_column(style="cyan", no_wrap=True)
    table.add_column()
    for command in COMMANDS:
        table.add_row(command, COMMAND_HELP[command])
    console().print(Panel(Group(Text("Write naturally. Reference a document with @file.tex."),
        table, Text("Enter send · Alt+Enter newline · Tab complete · Ctrl-C cancel", style="dim")),
        title="Workspace help", border_style="cyan", box=box.ROUNDED, expand=False))
    return True

def is_wsl():
    """Recognize WSL1/2 without assuming every Linux terminal runs on Windows."""
    return sys.platform.startswith("linux") and (
        bool(os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"))
        or "microsoft" in platform.release().lower()
    )

def choose_model(models, current):
    """Return an explicit choice or None on cancellation."""
    if not models:
        return None
    values=[]
    for model in models:
        name=model["name"]
        meta=[]
        for key in ("parameters","quantization"):
            if isinstance(model.get(key),str) and model[key]:
                meta.append(safe(model[key]))
        size=model.get("size")
        if type(size) is int and size>0:
            meta.append(f"{size/1_000_000_000:.1f} GB")
        if name==current:
            meta.append("active")
        values.append((name,safe(name)+("   ·   "+" / ".join(meta) if meta else "")))
    default=current if current in [name for name,_ in values] else values[0][0]
    if not interactive():
        for i,(_,label) in enumerate(values,1):
            print(f"  {i}. {label}")
        try:
            choice=input("Select model number (Enter to cancel): ").strip()
            if choice.isdigit() and 1<=int(choice)<=len(values):
                return values[int(choice)-1][0]
        except EOFError:
            pass
        return None
    app=radiolist_dialog(title="Choose your model",
        text="Installed Ollama models · Choose with mouse or arrow keys.",
        values=values,default=default,ok_text="Use model",cancel_text="Cancel",
        style=Style.from_dict({"dialog":"bg:default","dialog.body":"bg:default",
                               "dialog frame.label":"ansicyan","radio-selected":"ansicyan bold"}))
    app.mouse_support=to_filter(True)
    return app.run()

def browse_documents(root, files, active=None):
    """In-app mouse/keyboard file chooser, independent of terminal URI support."""
    values = []
    for relative in files:
        source = (Path(root)/relative).resolve()
        if not source.is_file() or source.suffix.lower()!=".tex":
            continue
        pdf = source.with_suffix(".pdf")
        if pdf.is_file():
            state = pdf_state(source,pdf)
            values.append((pdf,safe(short_path(pdf,Path(root)))+"  [PDF"+(" · stale" if state=="stale" else "")+"]"))
        values.append((source,safe(short_path(source,Path(root)))+"  [TeX]"))
    if not values:
        message("No documents available.","dim")
        return None
    preferred = Path(active).with_suffix(".pdf") if active else None
    default = preferred if preferred in [p for p,_ in values] else values[0][0]
    app = radiolist_dialog(title="Open a document",
        text="Click a file, then Open. Or use arrow keys and Tab.",
        ok_text="Open",cancel_text="Cancel",values=values,default=default,
        style=Style.from_dict({"dialog":"bg:default", "dialog.body":"bg:default",
                              "dialog frame.label":"ansicyan", "radio-selected":"ansicyan bold"}))
    app.mouse_support = to_filter(True)
    return app.run()

def file_link(path, label=None, color="cyan"):
    """OSC 8 file URI; never interpret untrusted path text as markup."""
    path = Path(path).absolute()
    # as_uri percent-encodes spaces and control characters in the path.
    # Windows-hosted terminals may reject Linux file:// links. Use the
    # in-app file chooser rather than emitting a known-broken URI in WSL.
    link = None if is_wsl() else path.as_uri()
    return Text(safe(path.name if label is None else label),
                style=RichStyle(color=color, underline=bool(link), link=link),
                overflow="fold")

def pdf_state(source, pdf):
    try:
        if not pdf.is_file():
            return "missing"
        return "ready" if pdf.stat().st_mtime_ns >= source.stat().st_mtime_ns else "stale"
    except OSError:
        return "unknown"

def document_tree(root, files, active=None, *, title="Documents", include_pdf=True):
    root = Path(root).resolve()
    tree = Tree(Text(title, style="bold cyan"), guide_style="dim")
    folders = {():tree}
    seen = set()
    for file in sorted({Path(f).absolute() if Path(f).is_absolute() else root/Path(f) for f in files},
                       key=lambda p:str(p).casefold()):
        if file in seen:
            continue
        try:
            rel = file.relative_to(root)
        except ValueError:
            rel = Path(file.name)
        parts = rel.parts
        parent = tree
        for index, part in enumerate(parts[:-1],1):
            key=parts[:index]
            if key not in folders:
                folders[key]=parent.add(Text(safe(part)+"/",style="bold dim"))
            parent=folders[key]
        label = file_link(file)
        if active is not None and file.resolve()==Path(active).resolve():
            label.append("  active", style="dim")
        if file.suffix.lower()==".tex":
            pdf=file.with_suffix(".pdf")
            state=pdf_state(file,pdf)
            parent.add(label)
            seen.add(file)
            if include_pdf and pdf.is_file():
                pdf_label=file_link(pdf,color="green" if state=="ready" else "yellow")
                if state!="ready":
                    pdf_label.append("  "+state,style="yellow")
                parent.add(pdf_label)
                seen.add(pdf)
            elif include_pdf:
                parent.add(Text(safe(pdf.name)+"  (not compiled)",style="dim"))
        elif file.suffix.lower()==".pdf":
            parent.add(file_link(file,color="green"))
            seen.add(file)
    return tree

def show_files(root, files, active, *, title="Documents", limit=None):
    if not interactive():
        return False
    if not files:
        console().print(Text("No LaTeX documents yet. Ask TeXMatica to create one.",style="dim"))
        return True
    selected = list(files)[:limit] if limit else files
    tree = document_tree(root, selected, active, title=title)
    hint = ("/files to select and open files · /view opens the active PDF in Windows"
            if is_wsl() else "Ctrl+click or click a file link · /view opens it without hyperlink support")
    if limit and len(files)>limit:
        hint += " · /files for all"
    console().print(Group(tree,Text(hint,style="dim")))
    return True

def clear_screen():
    if interactive():
        console().clear()
    else:
        print("Screen clearing is available in an interactive terminal.")

class TaskView:
    """A single live operation, with bounded details available after completion."""
    def __init__(self, label="Working", *, enabled=None, out=None):
        self.enabled = interactive() if enabled is None else enabled
        self.out = out
        self.phase = safe(label)
        self.state = "starting"
        self.section = ""
        self.section_count = None
        self.started = 0.0
        self.model_calls = 0
        self.active_model = None
        self.last_metrics = {}
        self.tokens = 0
        self.has_tokens = False
        self.warnings = []
        self.events = []
        self.artifacts = []
        self.artifact_paths = {}
        self.response = None
        self.live = None
        self.failed = False
        self.cancelled = False
        self.thinking = False
        self.output_chars = 0
        self.spinner = Spinner("dots", style="cyan")
        self.last_refresh = 0.0
        self.sink = None

    def __enter__(self):
        self.started = time.monotonic()
        self.token = ACTIVE_TASK.set(self)
        self.sink = UI_SINK.get()
        if self.sink is not None:
            self.enabled=True
            self.refresh()
        elif self.enabled:
            self.out = self.out or console()
            self.live = Live(get_renderable=self.render, console=self.out, transient=True,
                             refresh_per_second=8, redirect_stdout=False, redirect_stderr=False)
            self.live.start()
        return self

    def note(self, text, warning=False):
        value = safe(text).strip()
        if not value:
            return
        if len(self.events) < 500:
            self.events.append(value[:4000])
        if warning and value not in self.warnings:
            self.warnings.append(value[:4000])
        self.refresh()

    def stage(self, text):
        value = safe(text)
        match = re.match(r"Section (\d+)/(\d+) · (.*)", value)
        if match:
            self.section_count = (int(match[1]), int(match[2]))
            self.section = match[3]
            self.phase = "Writing section"
        elif value.startswith("Editing · "):
            self.section = value.partition(" · ")[2]
            self.phase = "Editing document"
        else:
            self.phase = value
        self.state = "working"
        self.note(value)

    def begin_model(self, phase, model=None):
        self.phase = safe(phase)
        self.active_model = model
        self.state = "waiting for model"
        self.thinking = False
        self.output_chars = 0
        self.model_calls += 1
        self.refresh()

    def update_model(self, thinking, output):
        self.thinking = self.thinking or bool(thinking)
        self.output_chars += len(output)
        self.state = ("generating" if self.output_chars else
                      "thinking" if self.thinking else "waiting for model")
        now = time.monotonic()
        if now - self.last_refresh >= 0.1:
            self.last_refresh = now
            self.refresh()

    def end_model(self, phase, elapsed, tokens, completed, metrics=None):
        if metrics:
            self.last_metrics = metrics
        if tokens is not None:
            self.tokens += tokens
            self.has_tokens = True
        self.state = "working"
        self.note(f"{phase} · {'done' if completed else 'interrupted'} ({duration(elapsed)}"
                  + (f" · {tokens:,} tokens" if tokens is not None else "") + ")"
                  + (" · "+metric_line(metrics) if metrics and metric_line(metrics) else ""))

    def artifact(self, text, path=None):
        value=safe(text).strip()
        self.artifacts.append(value)
        if path is not None:
            self.artifact_paths[value]=Path(path).absolute()
        self.note(text)

    def render(self):
        status = Text.assemble((self.phase, "bold cyan"), ("  ·  " + self.state, "dim"))
        if self.output_chars and self.state == "generating":
            status.append(f"  {self.output_chars:,} chars", style="dim")
        self.spinner.text = status
        rows = [self.spinner]
        if self.section_count:
            current, total = self.section_count
            # This is current section, not a fabricated overall percentage.
            rows.append(Text(f"  Section {current}/{total}  {self.section}", style="dim", overflow="fold"))
        elif self.section:
            rows.append(Text("  " + self.section, style="dim", overflow="fold"))
        rows.append(Text(f"  {duration(time.monotonic()-self.started)} elapsed  ·  "
                         f"{self.model_calls} model calls"
                         + (f"  ·  {len(self.warnings)} notices" if self.warnings else ""), style="dim"))
        return Group(*rows)

    def refresh(self):
        if self.sink is not None:
            self.sink("task",{"phase":self.phase,"state":self.state,"section":self.section,
                "section_count":self.section_count,"started":self.started,"model_calls":self.model_calls,
                "tokens":self.tokens if self.has_tokens else None,"output_chars":self.output_chars,
                "warnings":len(self.warnings),"active_model":self.active_model,
                "last_metrics":dict(self.last_metrics)})
        elif self.live:
            self.live.refresh()

    def summary(self):
        elapsed = duration(time.monotonic() - self.started)
        title = "Cancelled" if self.cancelled else "Stopped" if self.failed else "Completed"
        style = "red" if self.failed else "yellow" if self.cancelled or self.warnings else "green"
        if not self.failed and not self.cancelled and self.warnings:
            title = "Completed with notices"
        header = Text.assemble((title, "bold "+style), (f"  ·  {elapsed}", "dim"))
        stats = f"  {self.model_calls} model " + ("call" if self.model_calls == 1 else "calls")
        if self.has_tokens:
            stats += f"  ·  {self.tokens:,} generated tokens"
        rows = [header, Text(stats, style="dim")]
        measured=metric_line(self.last_metrics)
        if measured:
            rows.append(Text("  Last call · "+measured,style="dim"))
            stats+="\nLast call · "+measured
        if self.artifact_paths:
            # Only report paths explicitly supplied by the application; no parsing model text.
            rows.append(document_tree(Path.cwd(), list(self.artifact_paths.values()),
                                      title="Saved files", include_pdf=False))
        for value in self.artifacts:
            if value not in self.artifact_paths:
                kind, sep, name = value.partition(":")
                rows.append(Text.assemble(("  " + kind + (":" if sep else ""), "bold"), (name, "cyan")))
        if self.warnings:
            first = self.warnings[0].replace("\n"," ")
            rows.append(Text("  " + first[:220] + ("…" if len(first)>220 else ""), style="yellow", overflow="fold"))
            rows.append(Text(f"  {len(self.warnings)} notice(s) · /last for details", style="dim"))
        if self.artifacts:
            rows.append(Text("  /files to open a file · /view · /diff · /compile" if is_wsl() else
                             "  Click a file · /view · /diff · /compile", style="dim"))
        if self.sink is not None:
            self.sink("summary",{"title":title,"elapsed":elapsed,"stats":stats.strip(),
                "artifacts":list(self.artifacts),"warnings":list(self.warnings),
                "failed":self.failed,"cancelled":self.cancelled})
            if self.response is not None:
                self.sink("answer",self.response)
            self.sink("task",None)
            return
        self.out.print(Panel(Group(*rows), border_style=style, box=box.ROUNDED,
                             padding=(0,1), expand=False))
        if self.response is not None:
            self.out.print(Markdown(self.response, hyperlinks=False))

    def __exit__(self, exc_type, exc, tb):
        try:
            self.cancelled = exc_type is KeyboardInterrupt
            self.failed = self.failed or (exc_type is not None and not self.cancelled)
            if exc is not None:
                self.note("Cancelled by user" if self.cancelled else "Error: " + safe(exc), warning=True)
            if self.live:
                self.live.stop()
                self.live = None
                self.summary()
            elif self.sink is not None:
                self.summary()
        finally:
            ACTIVE_TASK.reset(self.token)
        return False

    def details(self):
        return "\n".join(self.events) or "No activity recorded."

def show_diff(lines):
    if emit_ui("text","\n".join(lines) if lines else "No differences."):
        return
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
    def __init__(self, phase, enabled=None, *, model=None):
        self.phase = safe(phase)
        self.model = model
        self.metrics = None
        self.enabled = interactive() if enabled is None else enabled
        self.thinking_chars = 0
        self.output_chars = 0
        self.progress = None
        self.started = 0.0
        self.completed = False
        self.tokens = None
        self.owner = None

    def __enter__(self):
        check_cancelled()
        self.started = time.monotonic()
        self.owner = ACTIVE_TASK.get()
        if self.owner is not None:
            self.owner.begin_model(self.phase,self.model)
        if self.enabled and (self.owner is None or not self.owner.enabled):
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
        if self.owner is not None and self.owner.enabled:
            self.owner.update_model(thinking if isinstance(thinking,str) else "", output if isinstance(output,str) else "")
        if self.progress:
            if self.output_chars:
                label = f"generating · {self.output_chars:,} characters"
            elif self.thinking_chars:
                label = "thinking"
            else:
                label = "waiting for model"
            self.progress.update(self.task, description=self.phase + " · " + label)

    def complete(self, data, metrics=None):
        self.completed = True
        self.metrics = metrics
        if type(data.get("eval_count")) is int and data["eval_count"] >= 0:
            self.tokens = data["eval_count"]

    def __exit__(self, exc_type, exc, tb):
        if self.owner is not None:
            self.owner.end_model(self.phase, time.monotonic()-self.started, self.tokens,
                                 exc_type is None and self.completed,self.metrics)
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
                    yield Completion(command, start_position=-len(before), display_meta=COMMAND_HELP[command])
            return
        if before.startswith(("/import ","/attach ")):
            prefix=before.split(" ",1)[1]
            fragment=prefix.lstrip('"\'')
            for c in PathCompleter(expanduser=True).get_completions(Document(fragment),complete_event):
                yield c
            return
        match = re.search(r'(?<!\S)@(?:"([^"\n]*)|([^\s"]*))$', before)
        opening = before.startswith(("/open ", "/view "))
        if match:
            fragment = match.group(1) if match.group(1) is not None else match.group(2)
            replace = match.group()
            marker = "@"
        elif opening:
            fragment = before[6:].lstrip('"')
            replace = before[6:]
            marker = ""
        else:
            return
        paths = list(self.files())
        if before.startswith("/view "):
            paths += [p.with_suffix(".pdf") for p in paths if p.suffix.lower()==".tex" and p.with_suffix(".pdf").is_file()]
        for path in paths:
            name = path.as_posix()
            if name.casefold().startswith(fragment.casefold()) or path.name.casefold().startswith(fragment.casefold()):
                value = '"' + name + '"' if " " in name else name
                yield Completion(marker + value, start_position=-len(replace), display=name)

class WorkspacePrompt:
    def __init__(self, files, model=None):
        self.model = model
        self.session = None
        if interactive():
            keys = KeyBindings()
            @keys.add("enter")
            def submit(event):
                buffer = event.current_buffer
                if buffer.complete_state:
                    buffer.cancel_completion()
                else:
                    buffer.validate_and_handle()
            @keys.add("escape", "enter")
            def newline(event):
                event.current_buffer.insert_text("\n")
            self.session = PromptSession(
                history=InMemoryHistory(), completer=WorkspaceCompleter(files),
                multiline=True, show_frame=True, key_bindings=keys,
                placeholder=[("class:placeholder", "Describe a mathematical document or ask a question…")],
                reserve_space_for_menu=4,
                complete_while_typing=False, enable_history_search=True,
                style=Style.from_dict({"prompt":"bold ansicyan",
                                       "bottom-toolbar":"noreverse ansibrightblack",
                                       "frame.border":"ansicyan", "placeholder":"ansibrightblack",
                                       "completion-menu.completion.current":"bg:ansicyan ansiblack"}))

    def read(self, active):
        if self.session is None:
            return input("math> ")
        label = safe(active.name) if active else "New document"
        if len(label)>50:
            label=label[:47]+"…"
        model = safe(self.model())[:36] if self.model else ""
        prefix = (model + "  ·  ") if model else ""
        return self.session.prompt([("class:prompt", "❯ ")],
            bottom_toolbar=prefix + label + "  ·  /model  ·  @ files  ·  /help")
