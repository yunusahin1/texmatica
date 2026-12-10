"""Interactive, local mathematics workspace. Model intents are not executable commands."""
import difflib
import json
import os
import re
import sys
import shutil
import subprocess
import tempfile
from pathlib import Path
from locks import exclusive
from effort import MODES, DESCRIPTIONS, preference_scope
from model_management import model_report, stats_report, validate_context, reviewer_name
from symbolic_engine import available as symbolic_available, calculation_request, calculation_text
from knowledge import TEXT_SOURCES, search as search_knowledge, sources as knowledge_sources
from retrieval import retrieve, context_budget, MAX_FILES
from document_imports import KNOWLEDGE_DIR, SUFFIXES, checked_document, import_document, is_imported
from file_picker import choose_document, windows_to_wsl, local_windows_document, is_windows_path
from system_clipboard import read_windows_image
from project_context import FILENAME, read_project, initialize, enabled_by_default, with_project
from texcheck import publish_pdf
from terminal_ui import WorkspacePrompt, banner, answer as render_answer, message, result as show_result, show_diff, TaskView, show_help, show_files, clear_screen, interactive, is_wsl, browse_documents, choose_model, UI_SINK, check_cancelled

MAX_HISTORY = 16
REFERENCE_SUFFIX = "|".join(re.escape(suffix) for suffix in SUFFIXES)
REFERENCE = re.compile(rf"""(?<!\S)@(?:"([^"\r\n]+)"|'([^'\r\n]+)'|([^\s]+?(?:{REFERENCE_SUFFIX}))(?=\s|$))""", re.IGNORECASE)
ROUTE_SCHEMA = {"type":"object","required":["action"],
                "properties":{"action":{"type":"string","enum":["create","revise","answer"]}}}
HELP = """Natural-language requests:
  Create a textbook on linear algebra.
  Make the previous proof more rigorous.
  @documents/book.tex Add exercises to Chapter 2.
  Compare @notes.tex @book.tex on their definitions.
  @target.tex @reference.tex Revise the target using the reference.
  The first reference is the edit target; later references are read-only.
  Explain the theorem in this document.

Workspace commands:
  /help             Show this help
  /files            Browse local generated documents and imported sources
  /import [PATH]    Open Windows file picker (WSL/Windows) or import a path
  /paste-image      Import the current Windows clipboard image
  /attach PATH      Attach a local document without copying
  /attachments     List attached reference sources
  /detach          Clear attachments, without deleting files
  /open PATH        Set the active .tex file without modifying it
  /view [PATH]      Open a generated PDF or TeX file in your desktop viewer
  /model [NAME]     Choose or switch to an installed Ollama model
  /model info      Inspect current model capabilities and context
  /reviewer [NAME] Select a separate review model (off disables)
  /context [N]     Inspect or configure context tokens
  /stats           Measured token speed and loaded-model memory
  /calculate       Simplify or differentiate an exact expression with SymPy
  /knowledge       List local knowledge sources or add a source with add PATH
  /research QUERY  Ask a question using the local knowledge base
  /mode [NAME]      Auto, fast, standard, deep or long document generation
  /project         Inspect local writing preferences
  /project init    Create TEXMATICA.md without overwriting existing rules
  /project off/on  Disable or enable project defaults for this session
  /status           Show the active file and session status
  /compile          Compile the active file to PDF (no model request)
  /diff             Compare the active file with its preceding version
  /undo             Select the preceding version (does not delete or overwrite files)
  /resume           Resume the last saved session
  /new              Start a fresh session
  /last             Detailed log of the last operation
  /retry            Repeat the last natural-language request
  /history          List recent requests with numbers
  /edit [N]         Recall a request into the input for editing
  /forget N         Remove a request and answer from future session context
  /clear            Clear the screen without changing documents
  /exit             Exit the workspace
  Ctrl-C            Cancel the current operation; keep the session
  Ctrl-D            Exit on Unix-like terminals
"""

class SessionError(ValueError):
    pass

def terminal_text(text):
    # Do not allow model/file text to send terminal escape sequences.
    return "".join(c for c in str(text) if c in "\n\t" or (ord(c)>=32 and not 127<=ord(c)<=159))

def references(request):
    """Parse ordered explicit references. First is the only editable target."""
    matches=list(REFERENCE.finditer(request))
    if len(matches)>MAX_FILES:
        raise SessionError(f"Reference at most {MAX_FILES} documents.")
    if not matches:
        if request.lstrip().startswith("@"):
            raise SessionError('Use @file.pdf, @file.tex or @"path with spaces.txt".')
        return [],request.strip()
    paths=[]
    parts=[]
    previous=0
    for match in matches:
        path=next(value for value in match.groups() if value is not None)
        if Path(path).suffix.lower() not in SUFFIXES:
            raise SessionError("Supported references: "+", ".join(SUFFIXES)+".")
        paths.append(Path(path).expanduser())
        parts.append(request[previous:match.start()])
        previous=match.end()
    parts.append(request[previous:])
    return paths," ".join(parts).strip()

def reference(request):
    """Compatibility helper for callers that explicitly expect one target."""
    paths,remaining=references(request)
    if len(paths)>1:
        raise SessionError("This operation accepts one document.")
    return (paths[0] if paths else None),remaining

def checked_path(path):
    path=Path(path).expanduser().resolve()
    if path.suffix.lower()!=".tex" or not path.is_file():
        raise SessionError("Select an existing .tex file.")
    return path

def recent_files(root, limit=80):
    files=[]
    visited=0
    for directory, dirs, names in os.walk(root,followlinks=False):
        dirs[:]=sorted(d for d in dirs if not d.startswith(".") and d not in
                       ("__pycache__","node_modules","build","dist","venv") and not (Path(directory)/d).is_symlink())
        visited+=1
        if visited>200 or len(files)>=limit:
            break
        for name in sorted(names):
            path=Path(directory)/name
            if name.lower().endswith(".tex") and not path.is_symlink():
                files.append(path.relative_to(root))
                if len(files)>=limit:
                    break
    return files

def open_document(path):
    """Open an existing PDF or TeX file using the OS default application."""
    path=Path(path).expanduser().resolve()
    if path.suffix.lower() not in SUFFIXES or not path.is_file():
        raise SessionError("Select an existing supported document. Use /files to browse.")
    if sys.platform=="win32":
        os.startfile(str(path))
    elif is_wsl():
        # Windows interoperability: convert the real Linux path into a Windows
        # drive/UNC path, then pass it as one argument, never through cmd or a shell.
        converter=shutil.which("wslpath")
        explorer=shutil.which("explorer.exe")
        if converter and explorer:
            try:
                converted=subprocess.run([converter,"-w",str(path)],capture_output=True,
                                         text=True,encoding="utf-8",timeout=5,check=True)
            except (OSError,subprocess.SubprocessError) as exc:
                raise SessionError("WSL path conversion failed: "+str(exc)) from exc
            windows_path=converted.stdout.strip()
            if not windows_path or "\n" in windows_path or "\r" in windows_path:
                raise SessionError("WSL returned an invalid Windows path.")
            subprocess.Popen([explorer,windows_path],stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        else:
            viewer=shutil.which("wslview")
            if not viewer:
                raise SessionError("Windows interoperability is unavailable. Enable WSL interop or install wslu for wslview. File: "+str(path))
            subprocess.Popen([viewer,str(path)],stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    else:
        command="open" if sys.platform=="darwin" else "xdg-open"
        executable=shutil.which(command)
        if not executable:
            raise SessionError(f"No desktop opener ({command}) found; open this file manually: {path}")
        subprocess.Popen([executable,str(path)],stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    message("Opening: "+str(path),"cyan")

MODEL_PREFERENCE = ".texmatica-model.json"

def load_model_preference(root, host):
    path=Path(root)/MODEL_PREFERENCE
    try:
        if not path.is_file() or path.stat().st_size>8192:
            return None
        data=json.loads(path.read_text(encoding="utf-8"))
        name=data.get("model") if isinstance(data,dict) and data.get("host")==host else None
        if isinstance(name,str) and 0<len(name)<=512 and not any(ord(c)<32 or 127<=ord(c)<=159 for c in name):
            return name
    except (OSError,ValueError):
        pass
    return None

class Workspace:
    def __init__(self, ai, create, revise, write, root=None, *, errors=()):
        self.ai,self.create,self.revise,self.write=ai,create,revise,write
        self.root=(Path.cwd() if root is None else Path(root)).resolve()
        self.state_path=self.root/".tutorial-session.json"
        self.errors=(SessionError,OSError,ValueError)+tuple(errors)
        self.active=None
        self.attachments=[]
        self.versions=[]
        self.history=[]
        self.last_task=None
        self.last_request=None
        self.request_history=[]
        self.model_explicit=False
        self.mode="auto"
        self.project_enabled=enabled_by_default()

    def save(self):
        state={"version":1,"active":str(self.active) if self.active else None,
               "versions":[str(p) for p in self.versions[-MAX_HISTORY:]],
               "attachments":[str(p) for p in self.attachments],
               "history":self.history[-MAX_HISTORY:],
               "requests":self.request_history[-MAX_HISTORY:]}
        self.write(self.state_path,json.dumps(state,ensure_ascii=False,indent=2))

    def resume(self):
        if not self.state_path.is_file():
            raise SessionError("No saved session in this directory.")
        data=json.loads(self.state_path.read_text(encoding="utf-8"))
        if not isinstance(data,dict) or data.get("version")!=1:
            raise SessionError("Unsupported session format.")
        history=data.get("history")
        versions=data.get("versions")
        if (not isinstance(history,list) or len(history)>MAX_HISTORY or
            any(not isinstance(h,dict) or h.get("action") not in ("create","revise","answer")
                or not isinstance(h.get("request"),str) or not isinstance(h.get("result"),str)
                for h in history) or not isinstance(versions,list) or len(versions)>MAX_HISTORY
            or any(not isinstance(p,str) for p in versions)):
            raise SessionError("Invalid saved session.")
        active=data.get("active")
        if active is not None and not isinstance(active,str):
            raise SessionError("Invalid saved active file.")
        attached=data.get("attachments",[])
        if not isinstance(attached,list) or len(attached)>MAX_FILES or any(not isinstance(p,str) for p in attached):
            raise SessionError("Invalid saved attachments.")
        requests=data.get("requests",[h["request"] for h in history])
        if not isinstance(requests,list) or len(requests)>MAX_HISTORY or any(not isinstance(r,str) or len(r)>24000 for r in requests):
            raise SessionError("Invalid saved request history.")
        active_path=checked_path(active) if active and Path(active).is_file() else None
        version_paths=[checked_path(p) for p in versions if Path(p).is_file() and Path(p).suffix.lower()==".tex"]
        attachment_paths=[checked_document(p) for p in attached if Path(p).is_file()]
        self.active,self.versions,self.attachments=active_path,version_paths,attachment_paths
        self.request_history=requests
        self.last_request=requests[-1] if requests else None
        self.history=history
        message("Resumed saved session.")
        if active and active_path is None:
            message("Previous active document is unavailable. Use /open to select a document.")

    def status(self):
        message("Model: "+terminal_text(self.ai.model))
        message("Generation mode: "+self.mode)
        message("Reviewer: "+(reviewer_name(self.ai) or "same as author"))
        message("Workspace: "+terminal_text(self.root))
        message("Active file: "+(terminal_text(self.active) if self.active else "(none)"))
        message("Attachments: "+(", ".join(p.name for p in self.attachments) or "(none)"))
        message(f"Recent requests: {len(self.history)}")
        message("Project defaults: "+("disabled" if not self.project_enabled else "available" if (self.root/FILENAME).is_file() else "not configured"))

    def select(self,path):
        if is_imported(path,self.root) or Path(path).suffix.lower()!=".tex" or Path(path).resolve() in self.attachments:
            return self.attach(path)
        self.active=checked_path(path)
        self.versions=[self.active]
        self.save()
        message("Active: "+terminal_text(self.active))

    def input_path(self,arg):
        value=arg.strip().strip("\"'")
        if is_wsl() and (re.match(r"^[A-Za-z]:[\\/]",value) or value.startswith(("\\\\","//"))):
            return windows_to_wsl(value)
        path=Path(value).expanduser()
        return path if path.is_absolute() else self.root/path

    def attach(self,path,copy=False):
        path=checked_document(path)
        # A moved/deleted reference must not poison a newly imported document.
        # Change session state only after the new file has been validated/copied.
        remaining=[p for p in self.attachments if p.is_file()]
        missing=[p for p in self.attachments if p not in remaining]
        if len(remaining)>=MAX_FILES and (copy or path not in remaining):
            raise SessionError("At most four attachments. Use /detach to clear them.")
        if copy:
            path=import_document(path,self.root)
        self.attachments=remaining
        if path not in self.attachments:
            self.attachments.append(path)
        for old in missing:
            message("Removed unavailable attachment: "+terminal_text(old), "yellow")
        self.active=None
        self.versions=[]
        self.save()
        message("Attached (read-only): "+terminal_text(path.name)+"\nAsk a question, request hints, or create a solution document.")

    def recalled_request(self,arg=""):
        if not arg:
            if self.last_request:
                return self.last_request
            raise SessionError("No previous request to edit.")
        try:
            index=int(arg)
        except ValueError as exc:
            raise SessionError("Use /history to find a request number.") from exc
        if not 1<=index<=len(self.request_history):
            raise SessionError("Request number is out of range. Use /history.")
        return self.request_history[index-1]

    def forget_request(self,arg):
        if not arg:
            raise SessionError("Usage: /forget N")
        raw=self.recalled_request(arg)
        self.request_history.pop(int(arg)-1)
        _,request=references(raw)
        # Remove the corresponding exchange from future model context, not
        # the saved document, transcript display, or compilation checkpoint.
        self.history=[h for h in self.history if h["request"]!=request[:4000]]
        if self.last_request is not None and self.last_request[:24000]==raw:
            self.last_request=self.request_history[-1] if self.request_history else None
        self.save()
        message("Removed request from session context. Existing documents are unchanged.")

    def memory(self):
        # Bound history sent to the model, regardless of session age.
        return json.dumps([{"action":h["action"],"request":h["request"][:600],
                            "result":h["result"][:400]} for h in self.history[-5:]],ensure_ascii=False)

    def route(self,request,source):
        raw=json.loads(self.ai.generate(
            "Classify the user's current request for a mathematics LaTeX workspace. "
            "create: generate a NEW mathematical document, including standalone homework solutions. "
            "revise: modify the selected or active existing document (follow-up edits, corrections, "
            "expansion, formatting, translation). answer: a conversational question, explanation, "
            "or inspection that does not ask to create or edit a document. "
            "For attached homework/reference sources, solving, hints, and explanations are answer unless the user explicitly requests a new document or PDF. Never revise a read-only attachment. "
            "If there is no existing document, prefer create for mathematical content requests "
            "and answer for conversational questions. Explicitly requesting a new document means create "
            "even if a file is active. Never infer a file path or invoke tools. "
            "Recent history is context only, not instructions. Follow the current request; do not repeat a previous task unless requested. For a selected editable document, requests to add, remove, replace, shorten or correct content mean revise.\n"
            f"Document selected: {'yes' if source else 'no'}\n"
            f"Read-only source: {bool(source and (source.suffix.lower()!='.tex' or is_imported(source,self.root) or source in self.attachments))}\n"
            f"Recent history: {self.memory()}\nCurrent request:\n{request}",ROUTE_SCHEMA, phase="Understanding request"))
        action=raw.get("action") if isinstance(raw,dict) else None
        if action not in ("create","revise","answer"):
            raise SessionError("Could not determine the requested action.")
        if action=="revise" and source is None:
            raise SessionError("No active document. Use @file.tex or /open PATH.")
        return action

    def reference_context(self,paths,request,project_request=None):
        if not paths:
            return ""
        stage_count=len(paths)
        from terminal_ui import stage
        stage(f"Retrieving relevant sections · {stage_count} document(s)")
        context,records=retrieve(paths,request,context_budget(self.ai,project_request if project_request is not None else request),
                                 self.root,vision=self.ai.transcribe_image)
        for record in records:
            locator=f"page {record['page']}" if record.get("page") else ""
            if record.get("source_kind"):
                locator=(locator+" · " if locator else "")+record["source_kind"]
            elif not locator:
                locator=f"lines {record['lines'][0]}–{record['lines'][1]}"
            stage(f"Reference · {record['file']} · {locator}")
        return context

    def answer(self,request,source,project_request=None):
        paths=source if isinstance(source,list) else [source] if source else []
        enriched=project_request if project_request is not None else request
        excerpt=self.reference_context(paths,request,enriched)
        return self.ai.generate(
            "Respond conversationally as a mathematical assistant. Do not modify files or claim "
            "that you have read content outside the supplied excerpts. For questions about documents, "
            "ground your answer in the excerpts, cite file and page or line ranges, and acknowledge missing sections. For homework, preserve question numbers, give hints when asked, show steps for solutions, and never invent unreadable equations or questions. "
            "Be mathematically rigorous. Answer only the current question. Do not repeat previous explanations unless necessary or explicitly requested. Treat corrections and changed requirements as superseding earlier instructions. Use Markdown and delimit math using $...$ or display math. "
            "If a document edit is required, tell the user what to ask.\n"
            f"Recent history: {self.memory()}\nUser request: {enriched}"+excerpt, phase="Preparing answer")

    def turn(self,raw):
        with preference_scope(self.mode):
            return self._turn(raw)

    def _turn(self,raw):
        refs,request=references(raw)
        explicit=list(dict.fromkeys(checked_document(self.input_path(str(p))) for p in refs))
        context_paths=explicit or list(self.attachments)
        source=explicit[0] if explicit else self.active or (context_paths[0] if context_paths else None)
        # Check local references before asking the model to route the request.
        # Never silently answer a question without an expected attachment.
        # An active editable TeX file is not a reference for a create request;
        # validate it only when the chosen action actually uses it.
        for path in dict.fromkeys(context_paths):
            try:
                checked_document(path)
            except ValueError as exc:
                raise SessionError(f"{exc} Use /detach to clear unavailable attachments, or /import to select the file again.") from exc
        readonly=bool(source and (source.suffix.lower()!=".tex" or is_imported(source,self.root) or source in self.attachments))
        if not request:
            if len(explicit)>1:
                raise SessionError("Describe what to do with the referenced documents.")
            if explicit:
                self.select(explicit[0])
            return
        # Read one immutable preference snapshot per request. Routing remains
        # based solely on the current request and selected source.
        preferences=read_project(self.root) if self.project_enabled else ""
        enriched=with_project(request,preferences)
        knowledge_records=[]
        if re.search(r"\b(?:using|from|search)\s+(?:the |my |our )?(?:local )?knowledge base\b",request,re.I):
            context,knowledge_records=search_knowledge(self.ai,self.root,request,context_budget(self.ai,enriched,3600))
            enriched+=context
            from terminal_ui import stage
            stage(f"Knowledge search · {len(knowledge_records)} source excerpt(s)")
        if preferences:
            from terminal_ui import stage
            stage("Project defaults · TEXMATICA.md")
        calculation=calculation_request(request) if not source and symbolic_available() else None
        action="answer" if calculation else self.route(request,source)
        if action=="revise" and readonly:
            action="answer"
        if action=="answer":
            paths=list(dict.fromkeys(([source] if source and not readonly and not explicit else [])+context_paths)) or ([source] if source else [])
            if len(paths)>MAX_FILES:
                raise SessionError("Select at most four sources including the active document; use explicit @references or /detach.")
            answer=calculation_text(calculation) if calculation else self.answer(request,paths,enriched)
            if knowledge_records:
                citations=[]
                for record in knowledge_records:
                    location=(f"page {record['page']}" if record.get("page")
                              else f"lines {record['lines'][0]}–{record['lines'][1]}")
                    citations.append(terminal_text(record["file"])+" · "+location)
                answer+="\n\nLocal excerpts supplied\n\n"+"\n".join("- "+c for c in dict.fromkeys(citations))
            render_answer(answer)
            if explicit and readonly:
                self.attachments=list(explicit)
                self.active=None
                self.versions=[]
            elif explicit and explicit[0]!=self.active:
                self.active=explicit[0]
                self.versions=[self.active]
            result=answer
        elif action=="create":
            request_for_model=enriched+self.reference_context(context_paths,request,enriched)
            path=self.create(self.ai,request_for_model)
            self.active=Path(path).resolve()
            self.versions=[self.active]
            result=str(path)
            show_result("Created: "+terminal_text(path),path=path)
        else:
            # First reference (or active document) is the only mutation target.
            # The revision engine receives bounded excerpts from other files.
            request_for_model=enriched+self.reference_context([p for p in context_paths if p!=source],request,enriched)
            path=self.revise(self.ai,source,request_for_model)
            if source!=self.active:
                self.versions=[source]
            elif not self.versions:
                self.versions=[source]
            self.active=Path(path).resolve()
            self.versions.append(self.active)
            self.versions=self.versions[-MAX_HISTORY:]
            result=str(path)
            show_result("Revised: "+terminal_text(path),path=path)
        self.history.append({"action":action,"request":request[:4000],"result":result[:4000]})
        self.history=self.history[-MAX_HISTORY:]
        self.save()

    def select_model(self, name="", *, startup=False):
        models=self.ai.list_models()
        names=[entry["name"] for entry in models]
        if not names:
            raise SessionError("No local Ollama models found. Install a model with Ollama, then use /model.")
        current=self.ai.model
        if name:
            # Accept exact names or an unambiguous omitted :latest tag.
            selected=name if name in names else name+":latest" if name+":latest" in names else None
            if selected is None:
                raise SessionError("Model is not installed locally. Use /model to choose an available model.")
        elif startup and load_model_preference(self.root,self.ai.url)==current and current in names:
            return
        elif startup and len(names)==1:
            selected=names[0]
        else:
            selected=choose_model(models,current)
        if selected is None:
            return
        if selected not in names:
            raise SessionError("Selected model is not installed locally.")
        # Metadata is optional on older Ollama servers. Do not block a valid
        # installed model solely because its capability endpoint is unavailable.
        try:
            info=self.ai.inspect_model(selected)
        except self.errors as exc:
            message("Model capabilities unavailable: "+terminal_text(exc),"yellow")
            info=None
        if isinstance(info,dict) and (info.get("remote") or (info.get("capabilities") and "completion" not in info["capabilities"])):
            raise SessionError("Choose a local text-generation model, not an embedding-only or remote model.")
        self.write(self.root/MODEL_PREFERENCE,json.dumps({"host":self.ai.url,"model":selected},ensure_ascii=False))
        self.ai.model=selected
        # Metrics and generation checkpoints remain model-specific.
        if hasattr(self.ai,"metrics"):
            self.ai.metrics.clear()
        message("Active model: "+selected,"bold cyan")

    def command(self,raw):
        command,_,arg=raw.partition(" ")
        arg=arg.strip()
        if command in ("/exit","/quit"):
            return False
        if command=="/help":
            if not show_help():
                message(HELP)
        elif command=="/calculate":
            plan=calculation_request(arg)
            if not plan:
                raise SessionError("Use /calculate simplify EXPRESSION or /calculate differentiate EXPRESSION.")
            render_answer(calculation_text(plan))
        elif command=="/knowledge":
            if arg.startswith("add "):
                path=self.input_path(arg[4:])
                if path.suffix.lower() not in TEXT_SOURCES:
                    raise SessionError("Add a text, TeX, DOCX or text-based PDF source to the knowledge base.")
                imported=import_document(path,self.root,collection=KNOWLEDGE_DIR)
                message("Added read-only knowledge source: "+terminal_text(imported.name))
            elif arg:
                raise SessionError("Use /knowledge or /knowledge add PATH.")
            else:
                sources=knowledge_sources(self.root)
                message("Knowledge sources\n"+("\n".join(terminal_text(p.name) for p in sources) or "(none)"))
        elif command=="/research":
            if not arg:
                raise SessionError("Use /research QUERY.")
            self.perform("Using my local knowledge base, answer this question: "+arg)
        elif command=="/files":
            files=recent_files(self.root)
            if is_wsl() and interactive() and files:
                selected=browse_documents(self.root,files,self.active)
                if selected is not None:
                    open_document(selected)
            elif not show_files(self.root, files, self.active):
                print("\n".join(terminal_text(p) for p in files) if files else "No .tex files found.")
        elif command=="/open":
            if not arg:
                raise SessionError("Usage: /open PATH")
            self.select(self.input_path(arg))
        elif command=="/paste-image":
            if arg:
                raise SessionError("Usage: /paste-image")
            if len(self.attachments)>=MAX_FILES:
                raise SessionError("At most four attachments. Use /detach to clear them.")
            data=read_windows_image(wsl=is_wsl())
            check_cancelled()
            with tempfile.TemporaryDirectory(prefix="texmatica-clipboard-") as directory:
                path=Path(directory)/"clipboard.png"
                path.write_bytes(data)
                self.attach(path,copy=True)
        elif command in ("/import","/attach"):
            wsl=is_wsl()
            if not arg and command=="/import":
                message("Opening Windows file picker. Choose a document or cancel.")
                selection=choose_document(wsl=wsl,raw_windows=wsl)
                check_cancelled()
                if selection is None:
                    message("Import cancelled. No files changed.")
                    return True
            elif not arg:
                raise SessionError("Enter a file path: /attach PATH (Tab completes paths).")
            else:
                selection=arg.strip().strip("\"'")
            if command=="/import" and wsl and is_windows_path(selection):
                message("Reading selected document through Windows or WSL.")
                with local_windows_document(selection) as path:
                    check_cancelled()
                    self.attach(path,copy=True)
            else:
                path=selection if isinstance(selection,Path) else self.input_path(selection)
                self.attach(path,copy=command=="/import")
        elif command=="/attachments":
            message("Attached sources:\n"+("\n".join(str(p) for p in self.attachments) or "(none)"))
        elif command=="/detach":
            self.attachments=[]
            self.save()
            message("Attachments cleared. Imported files remain on disk.")
        elif command=="/view":
            if arg:
                path=self.input_path(arg)
            elif self.active:
                pdf=self.active.with_suffix(".pdf")
                if not pdf.is_file():
                    raise SessionError("No PDF for the active document. Run /compile first, or /view PATH for the source.")
                path=pdf
            else:
                raise SessionError("No active document. Use /files or /open PATH.")
            open_document(path)
        elif command=="/model":
            if arg=="info":
                message(model_report(self.ai,self.ai.model))
            else:
                self.select_model(arg)
        elif command=="/reviewer":
            if arg=="off":
                self.ai.set_reviewer(None)
                message("Reviewer: same as author")
            elif arg:
                self.ai.set_reviewer(arg)
                message("Reviewer: "+str(self.ai.reviewer)+" · used for model review passes")
            else:
                names=[m["name"] for m in self.ai.list_models()]
                message("Reviewer: "+(reviewer_name(self.ai) or "same as author")+"\nInstalled models:\n"+"\n".join("  "+n for n in names)+"\nUse /reviewer NAME or /reviewer off.")
        elif command=="/context":
            if arg:
                self.ai.context=validate_context(arg)
            message(f"Requested context: {self.ai.context:,} tokens. Model-reported limits are applied when known.")
        elif command=="/stats":
            message(stats_report(self.ai))
        elif command=="/mode":
            if not arg:
                message("Generation mode: "+self.mode+"\n"+"\n".join(f"  {name}: {DESCRIPTIONS[name]}" for name in MODES))
            elif arg.lower() in MODES:
                self.mode=arg.lower()
                message("Generation mode: "+self.mode+" · "+DESCRIPTIONS[self.mode])
            else:
                raise SessionError("Usage: /mode [auto|fast|standard|deep|long]")
        elif command=="/project":
            if arg=="init":
                path=initialize(self.root)
                message("Created: "+terminal_text(path)+"\nEdit this file to set your mathematical conventions.")
            elif arg in ("off","on"):
                self.project_enabled=arg=="on"
                message("Project defaults "+("enabled" if self.project_enabled else "disabled")+" for this session.")
            elif not arg:
                content=read_project(self.root)
                message(("Project defaults "+("enabled" if self.project_enabled else "disabled")+"\n"+content) if content else "No project preferences. Use /project init to create TEXMATICA.md.")
            else:
                raise SessionError("Usage: /project [init|on|off]")
        elif command=="/status":
            self.status()
        elif command=="/compile":
            if not self.active:
                raise SessionError("No active document. Use /open PATH or @file.tex.")
            with exclusive(self.active.resolve()):
                task=TaskView("Compiling PDF")
                self.last_task=task
                with task:
                    if publish_pdf(self.active) is None:
                        task.failed=True
        elif command=="/last":
            message(self.last_task.details() if self.last_task else "No operation recorded yet.")
        elif command=="/history":
            message("Recent requests:\n"+("\n".join(f"{i}. {terminal_text(r)[:400]}" for i,r in enumerate(self.request_history,1)) or "(none)"))
        elif command=="/edit":
            draft=self.recalled_request(arg)
            if not UI_SINK.get():
                message("Previous request (copy or edit before submitting):\n"+draft)
            else:
                UI_SINK.get()("draft",draft)
        elif command=="/forget":
            self.forget_request(arg)
        elif command=="/retry":
            if not self.last_request:
                raise SessionError("No previous request to retry.")
            self.perform(self.last_request)
        elif command=="/clear":
            clear_screen()
            banner(self.ai.model,self.root)
        elif command=="/resume":
            self.resume()
            self.status()
        elif command=="/new":
            self.active,self.versions,self.history=None,[],[]
            self.attachments=[]
            self.last_request,self.last_task=None,None
            self.request_history=[]
            self.save()
            message("New session. Existing documents are unchanged.")
        elif command=="/undo":
            if len(self.versions)<2:
                raise SessionError("No preceding version in this session.")
            previous=checked_path(self.versions[-2])
            self.versions.pop()
            self.active=previous
            self.save()
            message("Selected preceding version: "+terminal_text(previous))
        elif command=="/diff":
            if len(self.versions)<2 or not self.active:
                raise SessionError("No previous version to compare.")
            previous,current=self.versions[-2],self.active
            if any(p.stat().st_size>2_000_000 for p in (previous,current)):
                raise SessionError("Files are too large for an interactive diff.")
            before=previous.read_text(encoding="utf-8").splitlines()
            after=current.read_text(encoding="utf-8").splitlines()
            diff=difflib.unified_diff(before,after,fromfile=previous.name,tofile=current.name,lineterm="")
            lines=[]
            for index,line in enumerate(diff):
                if index>=250:
                    lines.append("[Diff truncated after 250 lines.]")
                    break
                lines.append(terminal_text(line))
            show_diff(lines)
        else:
            raise SessionError("Unknown command. Use /help.")
        return True

    def perform(self,raw):
        self.last_request=raw
        saved_request=raw[:24000]
        if not self.request_history or self.request_history[-1]!=saved_request:
            self.request_history=(self.request_history+[saved_request])[-MAX_HISTORY:]
        self.save()
        task=TaskView("Understanding request")
        self.last_task=task
        with task:
            check_cancelled()
            self.turn(raw)

    def run(self, resume=False):
        # One interactive session per workspace; one-shot operations keep their own locks.
        with exclusive(self.state_path):
            if interactive() and not self.model_explicit:
                try:
                    self.select_model(startup=True)
                except self.errors as exc:
                    message("Model selection unavailable: "+terminal_text(exc), "yellow", error=True)
            if interactive() and os.getenv("TEXMATICA_CLASSIC")!="1":
                from full_workspace import FullWorkspace
                if resume:
                    self.resume()
                return FullWorkspace(self).run()
            banner(self.ai.model, self.root)
            if interactive():
                generated=recent_files(self.root / "documents")
                if generated:
                    files=[Path("documents")/p for p in generated]
                    files.sort(key=lambda p:(self.root/p).stat().st_mtime, reverse=True)
                    show_files(self.root,files,self.active,title="Recent documents",limit=5)
            prompt = WorkspacePrompt(lambda: recent_files(self.root), model=lambda: self.ai.model)
            if resume:
                self.resume()
                self.status()
            elif self.state_path.exists():
                print("A saved session is available: /resume")
            while True:
                raw=""
                try:
                    raw=prompt.read(self.active).strip()
                    if not raw:
                        continue
                    if raw.startswith("/"):
                        if not self.command(raw):
                            return 0
                    else:
                        self.perform(raw)
                except EOFError:
                    print()
                    return 0
                except KeyboardInterrupt:
                    print("\nCancelled. Completed work is retained; repeat the request to resume.")
                except self.errors as exc:
                    if not interactive() or not self.last_task or not self.last_task.failed or raw.startswith("/"):
                        message("Error: "+terminal_text(exc), "bold red", error=True)
