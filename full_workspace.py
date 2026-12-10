"""Full-screen terminal workspace. User input alone selects files and actions.

All model/compile operations run serially on a worker; the UI remains responsive.
No model output is used as executable markup, paths, or commands.
"""
import asyncio
import threading
import time
from pathlib import Path

from prompt_toolkit.application import Application, get_app
from prompt_toolkit.completion import ThreadedCompleter
from prompt_toolkit.document import Document
from prompt_toolkit.filters import Condition, has_focus
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.keys import Keys
from prompt_toolkit.layout import Layout, HSplit, VSplit, Window, Float, FloatContainer
from prompt_toolkit.layout.containers import ConditionalContainer
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.layout.menus import CompletionsMenu
from prompt_toolkit.layout.margins import ScrollbarMargin
from prompt_toolkit.mouse_events import MouseEventType
from prompt_toolkit.data_structures import Point
from prompt_toolkit.styles import Style
from prompt_toolkit.widgets import TextArea, Frame

from conversation import Conversation
from system_clipboard import copy_text
from model_management import metric_line
from document_imports import SUFFIXES, is_imported
from terminal_ui import (UI_SINK, CANCEL_EVENT, WorkspaceCompleter, safe, short_path,
                         duration, pdf_state, version_label, check_cancelled)

MAX_TRANSCRIPT = 160_000

def explorer_rows(root, files):
    """Stable folder/TeX/PDF rows, with paths only on actual existing files."""
    root=Path(root).resolve()
    rows=[]
    previous=()
    for file in sorted({(root/Path(f)).resolve() for f in files},key=lambda p:p.as_posix().casefold()):
        source=(root/file).resolve()
        if not source.is_file() or source.suffix.lower() not in SUFFIXES:
            continue
        try:
            relative=source.relative_to(root)
        except ValueError:
            rows.append(("reference","External · "+source.name,source))
            continue
        parts=relative.parts[:-1]
        shared=0
        while shared<min(len(previous),len(parts)) and previous[shared]==parts[shared]:
            shared+=1
        for index,folder in enumerate(parts[shared:],shared):
            rows.append(("folder","  "*index+folder+"/",None))
        previous=parts
        prefix="  "*len(parts)
        if source.suffix.lower()!=".tex" or is_imported(source,root):
            rows.append(("reference",prefix+source.name,source))
            continue
        rows.append(("tex",prefix+source.name,source))
        pdf=source.with_suffix(".pdf")
        if pdf.is_file():
            rows.append(("pdf",prefix+pdf.name+("  [stale]" if pdf_state(source,pdf)=="stale" else ""),pdf))
        else:
            rows.append(("missing",prefix+"↳ PDF not compiled",None))
    return rows

class FullWorkspace:
    def __init__(self,workspace,*,input=None,output=None):
        from workspace import recent_files
        self.ws=workspace
        self.files=lambda: list(dict.fromkeys(recent_files(self.ws.root)+self.import_files()+list(self.ws.attachments)))
        self.rows=[]
        self.selected=0
        self.sidebar_mode="files"
        self.busy=False
        self.cancel=threading.Event()
        self.snapshot=None
        self.notice="Ready"
        self.transcript=""
        self.sidebar_visible=True
        self.pending_models=[]
        self.editor=TextArea(multiline=True,height=Dimension(min=3,max=7,preferred=4),
            prompt=[("class:prompt","❯ ")],history=InMemoryHistory(),
            completer=ThreadedCompleter(WorkspaceCompleter(self.files)),complete_while_typing=False,
            wrap_lines=True,focus_on_click=True)
        self.conversation=Conversation()
        self.chat=Window(self.conversation,wrap_lines=False,always_hide_cursor=True)
        self.tree_control=FormattedTextControl(self.tree_text,focusable=True,
            get_cursor_position=lambda:Point(x=0,y=self.selected),show_cursor=False)
        self.tree=Window(self.tree_control,wrap_lines=False,cursorline=True,
                         right_margins=[ScrollbarMargin(display_arrows=True)],
                         width=Dimension(min=18,preferred=34,max=42))
        self.refresh_files()
        self.append("TeXMatica · Mathematics workspace\n"
                    "Create or revise a document in natural language. Select TeX in Explorer to use it as context;\n"
                    "click a PDF to open it in your desktop viewer. /help shows commands.")
        if self.ws.active:
            self.append("Active: "+short_path(self.ws.active,self.ws.root))
        elif self.ws.state_path.exists():
            self.append("Saved session available: /resume.")
        keys=self.bindings()
        sidebar=ConditionalContainer(
            HSplit([Frame(self.tree,title=lambda:"Models" if self.sidebar_mode=="models" else "Explorer"),
                    Window(FormattedTextControl(self.sidebar_hint),height=2)],
                   width=Dimension(min=18,preferred=36,max=44)),
            filter=Condition(lambda:self.sidebar_visible and get_app().output.get_size().columns>=72))
        main=HSplit([
            Frame(self.chat,title=lambda:"Conversation" if self.conversation.follow else "Conversation · reading history"),
            Window(FormattedTextControl(self.conversation_nav),height=1),
            Window(FormattedTextControl(self.status_text),height=Dimension(min=1,max=3,preferred=3),wrap_lines=True),
            Frame(self.editor,title=self.input_title)])
        layout=HSplit([
            Window(FormattedTextControl(self.header),height=1),
            Window(FormattedTextControl(self.actions),height=1),
            VSplit([sidebar,main],padding=1),
            Window(FormattedTextControl(self.footer),height=1)])
        floats=FloatContainer(layout,floats=[Float(xcursor=True,ycursor=True,
            content=CompletionsMenu(max_height=8,scroll_offset=1))])
        self.app=Application(layout=Layout(floats,focused_element=self.editor),
            key_bindings=keys,full_screen=True,mouse_support=True,refresh_interval=.2,
            before_render=self.ensure_visible_focus,min_redraw_interval=.025,
            style=Style.from_dict({"header":"bold ansicyan","dim":"ansibrightblack",
                "prompt":"bold ansicyan","frame.border":"ansicyan","frame.label":"bold ansicyan",
                "selected":"bg:ansicyan ansiblack","tex":"ansicyan","pdf":"ansigreen",
                "warning":"ansiyellow","action":"bold ansicyan",
                "chat.user":"bold", "chat.answer":"", "chat.system":"ansibrightblack",
                "chat.result":"ansigreen", "chat.warning":"ansiyellow", "chat.error":"ansired",
                "chat.thumb":"ansicyan", "chat.track":"ansibrightblack",
                "chat.selection":"bg:ansicyan ansiblack",
                "completion-menu.completion.current":"bg:ansicyan ansiblack"}),
            input=input,output=output)

    def input_title(self):
        if get_app().layout.has_focus(self.editor):
            return "Ask TeXMatica · typing enabled" if not self.busy else "Ask TeXMatica · draft next request"
        return "Ask TeXMatica · F3 or type to focus"

    def focus_input(self):
        self.conversation.dragging=False
        self.app.layout.focus(self.editor)
        self.app.invalidate()

    def ensure_visible_focus(self,app):
        # A resize can hide the currently focused Explorer. Do not leave
        # keyboard focus on a control that is no longer visible.
        if app.layout.has_focus(self.tree) and (
                not self.sidebar_visible or app.output.get_size().columns<72):
            app.layout.focus(self.editor)

    def redraw_input(self):
        # Recover terminal cursor/mouse state without exiting the alternate
        # screen, clearing the draft, or interrupting a running operation.
        self.focus_input()
        self.app.renderer.reset(leave_alternate_screen=False)
        self.app.invalidate()

    def append(self,text,role="system"):
        value=safe(text).strip()
        if not value:
            return
        self.transcript=(self.transcript+"\n\n"+value).lstrip()[-MAX_TRANSCRIPT:]
        self.conversation.append(value,role)

    def conversation_nav(self):
        chat=self.conversation
        def latest(event):
            if event.event_type==MouseEventType.MOUSE_UP:
                chat.latest()
        state="Following latest" if chat.follow else "Reading history"+(f" · {chat.unread} new" if chat.unread else "")
        def copy_all(event):
            if event.event_type==MouseEventType.MOUSE_UP:
                self.copy_conversation(all_text=True)
        return FormattedText([("class:dim"," "+state+"  "),("class:action","[Latest ↓]",latest),
            ("class:action"," [Copy all]",copy_all),("class:dim"," · Select + Ctrl+C")])

    def copy_conversation(self,all_text=False):
        text=self.conversation.all_text() if all_text else self.conversation.selected_text()
        if not text:
            return False
        self.app.clipboard.set_text(text)
        # The internal clipboard always works. Report OS clipboard success only
        # if an actual supported platform copier returned success.
        if copy_text(text):
            self.notice="Copied conversation to system clipboard"
        else:
            self.notice="Copied internally; no system clipboard utility available"
        self.conversation.clear_selection()
        self.app.invalidate()
        return True

    def import_files(self):
        folder=self.ws.root/"imports"
        if not folder.is_dir() or folder.is_symlink():
            return []
        return [p.relative_to(self.ws.root) for p in sorted(folder.iterdir())[:200]
                if p.is_file() and not p.is_symlink() and p.suffix.lower() in SUFFIXES]

    def scan_files(self):
        return explorer_rows(self.ws.root,self.files())

    def set_file_rows(self,rows):
        self.rows=rows
        self.selected=min(self.selected,max(0,len(self.rows)-1))

    def refresh_files(self):
        self.set_file_rows(self.scan_files())

    def current_rows(self):
        if self.sidebar_mode=="models":
            return [("model",m["name"]+("  [active]" if m["name"]==self.ws.ai.model else ""),m["name"])
                    for m in self.pending_models]
        return self.rows

    def header(self):
        return FormattedText([("class:header"," TeXMatica "+version_label()),
            ("class:dim","  ·  "+safe(self.ws.ai.model)+"  ·  "+safe(self.ws.mode)+"  ·  "+safe(self.ws.root.name))])

    def action(self,label,command):
        def clicked(event):
            if event.event_type==MouseEventType.MOUSE_UP:
                self.submit(command)
            return None
        return ("class:action"," ["+label+"] ",clicked)

    def actions(self):
        return FormattedText([self.action("Files","/files"),self.action("Import","/import"),self.action("Model","/model"),self.action("Mode","/mode"),self.action("Edit request","/edit"),
            self.action("Stats","/stats"),self.action("View PDF","/view"),self.action("Compile","/compile"),self.action("Project","/project"),
            self.action("Help","/help")])

    def sidebar_hint(self):
        return FormattedText([("class:dim","↑↓  Enter select/open\nF2 explorer · F3 input")])

    def footer(self):
        active=self.ws.active.name if self.ws.active else "New document"
        if self.ws.attachments:
            active=f"{len(self.ws.attachments)} attached · "+active
        return FormattedText([("class:dim"," "+safe(active)+" · F2 files · F3 input · F4 chat · PgUp/PgDn scroll · Ctrl+End latest · F7 copy all · F8 edit · Ctrl+L redraw")])

    def status_text(self):
        if self.busy:
            data=self.snapshot or {}
            elapsed=duration(time.monotonic()-data.get("started",time.monotonic()))
            phase="Cancellation requested — waiting for a safe stopping point" if self.cancel.is_set() else data.get("phase",self.notice)
            state=data.get("state","working")
            parts=[("class:header"," "+safe(phase)),("class:dim"," · "+safe(state)+" · "+elapsed)]
            section=data.get("section")
            count=data.get("section_count")
            line=(f"Section {count[0]}/{count[1]} · " if count else "")+str(section or "")
            if data.get("active_model"):
                line+=" · "+str(data["active_model"])
            stats=f"{data.get('model_calls',0)} model calls"
            if data.get("tokens") is not None:
                stats+=f" · {data['tokens']:,} tokens"
            measured=metric_line(data.get("last_metrics",{}))
            if measured:
                stats+=" · last: "+measured
            if data.get("warnings"):
                stats+=f" · {data['warnings']} notices"
            return FormattedText(parts+[("class:dim","\n "+safe(line)+"\n "+stats)])
        return FormattedText([("class:dim"," "+safe(self.notice)+"\n Enter sends · Tab completes · /last for diagnostics")])

    def tree_text(self):
        rows=self.current_rows()
        if not rows:
            return FormattedText([("class:dim"," No models" if self.sidebar_mode=="models" else " No documents yet")])
        result=[]
        for index,(kind,label,path) in enumerate(rows):
            def clicked(event,i=index):
                if event.event_type==MouseEventType.MOUSE_UP:
                    self.selected=i
                    self.app.layout.focus(self.tree)
                    self.activate()
                return None
            prefix="  "
            if (kind=="tex" and self.ws.active==path) or path in self.ws.attachments:
                prefix="• "
            color="selected" if index==self.selected else kind if kind in ("tex","pdf") else "dim" if path is None else ""
            result.append(("class:"+color if color else "",safe(prefix+label),clicked))
            result.append(("","\n"))
        return FormattedText(result[:-1])

    def move(self,delta):
        rows=self.current_rows()
        self.selected=max(0,min(self.selected+delta,len(rows)-1))
        self.app.invalidate()

    def activate(self,view_source=False):
        rows=self.current_rows()
        if not rows or self.selected>=len(rows) or self.busy:
            return
        kind,_,path=rows[self.selected]
        if kind=="model":
            self.focus_input()
            self.submit("/model "+path)
        elif kind=="reference":
            self.focus_input()
            self.submit(("/view " if view_source else "/attach ")+str(path))
        elif kind=="pdf" or (kind=="tex" and view_source):
            self.focus_input()
            self.submit("/view "+str(path))
        elif kind=="tex":
            self.focus_input()
            self.submit("/open "+str(path))

    def bindings(self):
        keys=KeyBindings()
        @keys.add("enter",filter=has_focus(self.editor),eager=True)
        def send(event):
            if self.editor.buffer.complete_state:
                buffer=self.editor.buffer
                selected=buffer.complete_state.current_completion
                if selected is not None:
                    buffer.apply_completion(selected)
                else:
                    buffer.cancel_completion()
                return
            text=self.editor.text.strip()
            if text and self.busy:
                self.notice="Request in progress · your draft is retained; send when ready"
                self.app.invalidate()
                return
            if text:
                self.editor.buffer.append_to_history()
                self.editor.text=""
                self.submit(text)
        @keys.add("escape","enter",filter=has_focus(self.editor),eager=True)
        def newline(event):
            self.editor.buffer.insert_text("\n")
        @keys.add("f2")
        def files(event):
            self.sidebar_visible=True
            self.sidebar_mode="files"
            self.selected=0
            if self.app.output.get_size().columns>=72:
                self.app.layout.focus(self.tree)
            else:
                self.submit("/files")
        @keys.add("f3",eager=True)
        def input_focus(event):
            self.focus_input()
        @keys.add("c-l",eager=True)
        def redraw(event):
            self.redraw_input()
        @keys.add(Keys.Any,filter=~has_focus(self.editor))
        def return_to_input(event):
            # Ordinary typing after clicking the transcript or Explorer
            # resumes editing. Explicit navigation bindings still win.
            text=event.data
            if text and text.isprintable():
                self.focus_input()
                self.editor.buffer.insert_text(text)
        @keys.add(Keys.BracketedPaste,filter=~has_focus(self.editor),eager=True)
        def paste_to_input(event):
            self.focus_input()
            self.editor.buffer.insert_text(event.data.replace("\r\n","\n").replace("\r","\n"))
        @keys.add("f8",eager=True)
        def edit_request(event):
            self.submit("/edit")
        @keys.add("f4")
        def transcript_focus(event):
            self.app.layout.focus(self.chat)
        @keys.add("pageup",filter=~has_focus(self.tree),eager=True)
        def chat_page_up(event):
            self.conversation.page(-1)
        @keys.add("pagedown",filter=~has_focus(self.tree),eager=True)
        def chat_page_down(event):
            self.conversation.page(1)
        @keys.add("up",filter=has_focus(self.chat),eager=True)
        def chat_up(event):
            self.conversation.scroll(-1)
        @keys.add("down",filter=has_focus(self.chat),eager=True)
        def chat_down(event):
            self.conversation.scroll(1)
        @keys.add("home",filter=has_focus(self.chat),eager=True)
        def chat_first(event):
            self.conversation.first()
        @keys.add("end",filter=has_focus(self.chat),eager=True)
        @keys.add("c-end",eager=True)
        def chat_latest(event):
            self.conversation.latest()
        @keys.add("f6")
        def open_file(event):
            self.activate(view_source=True)
        @keys.add("up",filter=has_focus(self.tree))
        def up(event):
            self.move(-1)
        @keys.add("down",filter=has_focus(self.tree))
        def down(event):
            self.move(1)
        @keys.add("enter",filter=has_focus(self.tree),eager=True)
        def open_selected(event):
            self.activate()
        @keys.add("c-a",filter=has_focus(self.chat),eager=True)
        def select_chat(event):
            self.conversation.select_all()
        @keys.add("f7",eager=True)
        def copy_all_chat(event):
            self.copy_conversation(all_text=True)
        @keys.add("c-c",eager=True)
        def cancel(event):
            if self.copy_conversation():
                return
            if not self.busy and self.app.layout.has_focus(self.chat):
                self.copy_conversation(all_text=True)
                return
            if self.busy:
                self.cancel.set()
                self.notice="Cancelling"
            elif self.editor.text:
                self.editor.text=""
            else:
                self.notice="Ready · Ctrl-D or /exit to quit"
        @keys.add("c-d")
        def quit_app(event):
            if self.busy:
                self.cancel.set()
            elif not self.editor.text:
                self.app.exit(result=0)
            else:
                self.editor.buffer.delete()
        return keys

    def receive(self,kind,value):
        if kind=="text":
            role="error" if value.startswith(("Error:","Unexpected error:")) else "warning" if value.startswith("Warning:") else "system"
            self.append(value,role)
        elif kind=="answer":
            self.append(value,"answer")
        elif kind=="summary":
            title=value["title"]+" · "+value["elapsed"]+"\n"+value["stats"]
            if value["artifacts"]:
                title+="\n\n"+"\n".join(value["artifacts"])
            role="error" if value["failed"] else "warning" if value["cancelled"] else "summary"
            self.append(title,role)
            if value["warnings"]:
                warnings=value["warnings"]
                self.append("\n".join(w[:400] for w in warnings[:3])+
                    (f"\n{len(warnings)-3} more notices · /last" if len(warnings)>3 else "\n/last for details"),"warning")
        elif kind=="draft":
            if self.editor.text.strip():
                self.append("Input already contains a draft. Clear it before recalling a request.","warning")
            else:
                self.editor.text=value
                self.editor.buffer.cursor_position=len(value)
                self.focus_input()
                self.notice="Edit recalled request, then Enter to send"
        elif kind=="task":
            self.snapshot=value
        elif kind=="models":
            self.pending_models=value
            self.sidebar_mode="models"
            self.selected=0
            if self.app.output.get_size().columns>=72:
                self.app.layout.focus(self.tree)
            else:
                self.append("Installed models:\n"+"\n".join(m["name"] for m in value)+"\nUse /model NAME.")
        self.app.invalidate()

    def submit(self,text):
        if self.busy:
            self.notice="An operation is running · Ctrl-C to cancel"
            self.app.invalidate()
            return
        if text=="/attach":
            self.focus_input()
            self.editor.text=text+" "
            self.editor.buffer.cursor_position=len(self.editor.text)
            self.notice="Type or paste a local path (Windows paths supported in WSL), then Enter. Tab completes paths."
            self.app.invalidate()
            return
        if text in ("/exit","/quit"):
            self.app.exit(result=0)
            return
        if text=="/clear":
            self.transcript=""
            self.conversation.clear()
            self.app.invalidate()
            return
        if text=="/files":
            self.sidebar_mode="files"
            self.sidebar_visible=True
            self.refresh_files()
            if self.app.output.get_size().columns>=72:
                self.app.layout.focus(self.tree)
            else:
                self.append("\n".join(short_path(path,self.ws.root) for _,_,path in self.rows if path is not None)
                            or "No documents yet.")
            self.app.invalidate()
            return
        self.append(text,"user")
        self.conversation.latest()
        self.busy=True
        self.cancel.clear()
        self.snapshot=None
        self.notice="Choose a file in the Windows dialog (or cancel)" if text=="/import" else "Working"
        self.app.create_background_task(self.execute(text))
        self.app.invalidate()

    async def execute(self,text):
        loop=asyncio.get_running_loop()
        def sink(kind,value):
            loop.call_soon_threadsafe(self.receive,kind,value)
        def work():
            a=UI_SINK.set(sink)
            b=CANCEL_EVENT.set(self.cancel)
            try:
                check_cancelled()
                if text=="/model":
                    models=self.ws.ai.list_models()
                    if models:
                        sink("models",models)
                    else:
                        sink("text","No installed local Ollama models found.")
                elif text.startswith("/"):
                    self.ws.command(text)
                else:
                    self.ws.perform(text)
            except KeyboardInterrupt:
                sink("text","Cancelled. Saved source and checkpoints are retained.")
            except self.ws.errors as exc:
                sink("text","Error: "+safe(exc))
            except Exception as exc:
                sink("text","Unexpected error: "+safe(exc))
            finally:
                CANCEL_EVENT.reset(b)
                UI_SINK.reset(a)
        try:
            await asyncio.to_thread(work)
            try:
                self.set_file_rows(await asyncio.to_thread(self.scan_files))
            except OSError as exc:
                self.append("Could not refresh Explorer: "+safe(exc),"warning")
        finally:
            self.busy=False
            self.snapshot=None
            self.notice="Edit recalled request, then Enter to send" if text.startswith("/edit") and self.editor.text else "Ready"
            if text.startswith("/model ") or text.startswith("/open "):
                self.sidebar_mode="files"
                self.selected=0
            # Respect deliberate conversation navigation during generation.
            # Otherwise return to input after file/command interactions.
            if text!="/model" and not self.app.layout.has_focus(self.chat):
                self.focus_input()
            self.app.invalidate()

    def run(self):
        return self.app.run()
