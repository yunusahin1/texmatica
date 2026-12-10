"""Plan, generate and assemble mathematical LaTeX documents using Ollama."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from enum import Enum
from pathlib import Path
from typing import Optional

import requests
import typer
from rich.console import Console

console = Console()

class DocumentKind(str, Enum):
    auto = "auto"
    article = "article"
    homework = "homework"
    book = "book"
    notes = "notes"
    worksheet = "worksheet"
    report = "report"
    custom = "custom"

KINDS = [kind.value for kind in DocumentKind if kind != DocumentKind.auto]
GUIDANCE = {
    "article": "Use an abstract or introduction where appropriate, precise statements, proofs and a conclusion. Never invent citations.",
    "homework": "Preserve problem numbering and assumptions. Restate each problem accurately, show intermediate steps, justify results and check answers. Flag missing information.",
    "book": "Organize chapters from prerequisites to advanced topics. Include definitions, theorems, proofs, worked examples, exercises and solutions where requested.",
    "notes": "Explain intuition, formal definitions, derivations and worked examples at the requested level.",
    "worksheet": "Provide well-posed, progressively harder problems. Include an answer key if requested.",
    "report": "Explain the objective, assumptions, mathematical methods, results and limitations. Do not invent data.",
    "custom": "Follow the requested document structure, audience and purpose.",
}
SYSTEM = (
    "You are a rigorous mathematics educator and LaTeX author. "
    "State assumptions and domains, distinguish definitions from theorems, "
    "justify nontrivial steps, check calculations, and acknowledge uncertainty. "
    "Do not fabricate references, results, or supplied problem statements. "
    "Follow the requested language, level and notation."
)

class GenerationError(RuntimeError):
    pass

class Ollama:
    def __init__(self, model, host, context=16384, tokens=8192, timeout=900):
        if not host.startswith(("http://", "https://")):
            host = "http://" + host
        self.url = host.rstrip("/") + "/api/generate"
        self.model = model
        self.context = context
        self.tokens = tokens
        self.timeout = timeout

    def generate(self, prompt, schema=None):
        payload = {
            "model": self.model, "system": SYSTEM, "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.2, "num_ctx": self.context,
                        "num_predict": self.tokens},
        }
        if schema is not None:
            payload["format"] = schema
            payload["prompt"] += "\nJSON schema:\n" + json.dumps(schema)
            payload["options"]["temperature"] = 0
        try:
            response = requests.post(self.url, json=payload, timeout=(10, self.timeout))
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise GenerationError(
                f"Ollama request failed: {exc}. Check the server and run "
                f"'ollama pull {self.model}' if the model is missing."
            ) from exc
        if not isinstance(data, dict) or data.get("error"):
            raise GenerationError(f"Invalid Ollama response: {data}")
        if data.get("done") is not True or data.get("done_reason") == "length":
            raise GenerationError("Incomplete model output. Increase --tokens or use shorter sections.")
        answer = data.get("response")
        if not isinstance(answer, str) or not answer.strip():
            raise GenerationError("Ollama returned no usable answer.")
        # Thinking-capable models return their reasoning separately; do not save it.
        return answer.strip()

def plan_schema(limit):
    return {
        "type": "object", "required": ["title", "kind", "sections"],
        "properties": {
            "title": {"type": "string"},
            "kind": {"type": "string", "enum": KINDS},
            "sections": {"type": "array", "minItems": 1, "maxItems": limit,
                         "items": {"type": "object", "required": ["title", "scope"],
                                   "properties": {"title": {"type": "string"},
                                                  "scope": {"type": "string"}}}},
        },
    }

def validate_plan(plan, requested, limit):
    def valid_text(value):
        return isinstance(value, str) and bool(value.strip())
    if not isinstance(plan, dict) or not valid_text(plan.get("title")):
        raise GenerationError("The plan has no valid title.")
    if plan.get("kind") not in KINDS:
        raise GenerationError("The plan has an unsupported document type.")
    sections = plan.get("sections")
    if not isinstance(sections, list) or not 1 <= len(sections) <= limit:
        raise GenerationError("The plan has an invalid number of sections.")
    if any(not isinstance(s, dict) or not valid_text(s.get("title"))
           or not valid_text(s.get("scope")) for s in sections):
        raise GenerationError("A planned section is missing its title or scope.")
    if requested != "auto":
        plan["kind"] = requested
    return plan

def create_plan(ai, request, kind, limit, level, language):
    prompt = (
        f"Plan a mathematical document for this request:\n{request}\n"
        f"Requested type: {kind}; audience: {level}; language: {language}.\n"
        f"Choose at most {limit} sections (chapters for books). "
        "Use fewer sections for short tasks. Cover every requested problem or topic. "
        "Give each section a plain-text title (no LaTeX or Markdown) and a detailed scope. "
        "Use auto classification only when the requested type is auto. "
        "The document must not repeat content across sections.\n"
        + json.dumps(GUIDANCE, ensure_ascii=False)
    )
    try:
        plan = json.loads(ai.generate(prompt, plan_schema(limit)))
    except ValueError as exc:
        raise GenerationError("The model did not return a valid JSON plan.") from exc
    return validate_plan(plan, kind, limit)

ESCAPES = {
    "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$",
    "&": r"\&", "#": r"\#", "%": r"\%", "_": r"\_",
    "^": r"\textasciicircum{}", "~": r"\textasciitilde{}",
}

def escape_text(text):
    return "".join(ESCAPES.get(char, char) for char in text.replace("\n", " "))

def clean_body(text):
    text = text.strip()
    # A single enclosing Markdown fence is a common model formatting mistake.
    text = re.sub(r"^\x60{3}(?:latex|tex)?[ \t]*\r?\n(.*?)\r?\n\x60{3}$",
                  r"\1", text, flags=re.IGNORECASE | re.DOTALL).strip()
    if not text or "\x60\x60\x60" in text:
        raise GenerationError("Expected raw LaTeX body without Markdown fences.")
    if re.search(r"\\(?:documentclass|usepackage|RequirePackage|begin\s*\{document\}|end\s*\{document\}|input\b|include\b|includegraphics\b|bibliography\b|addbibresource\b|write\b|openout\b|openin\b|read\b)", text):
        raise GenerationError("Section contains preamble or external-file commands.")
    return text

BODY_RULES = r"""
Return ONLY the LaTeX body for this section, without a documentclass, preamble,
document environment, Markdown fences, external files or top-level section title.
Use \subsection, \subsubsection, \paragraph as needed.
Available math packages: amsmath, amssymb, amsthm, mathtools, bm.
Available environments: theorem, lemma, proposition, corollary, definition,
example, remark, exercise, solution, proof, align, equation, cases and matrix
(in their appropriate math contexts). Other packages: geometry, booktabs, graphicx,
hyperref, enumitem. Use TeX commands rather than Unicode math symbols.
Use valid LaTeX labels unique to the current section, or omit labels.
No external assets, bibliography database, package imports, file access or shell commands.
Do not repeat the section title. Stay within scope. Verify mathematical steps.
"""

def section_prompt(request, plan, index, level, language):
    section = plan["sections"][index]
    return (
        f"Original request:\n{request}\nDocument: {plan['title']}\n"
        f"Type: {plan['kind']}; level: {level}; language: {language}.\n"
        f"Outline: {json.dumps(plan['sections'], ensure_ascii=False)}\n"
        f"Write section {index + 1}: {section['title']}\n"
        f"Scope: {section['scope']}\n"
        f"Use unique label prefix s{index + 1}: if labels are needed.\n"
        + GUIDANCE[plan["kind"]] + "\n" + BODY_RULES
    )

PREAMBLE = r"""
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage{lmodern}
\usepackage[margin=1in]{geometry}
\usepackage{amsmath,amssymb,amsthm,mathtools,bm}
\usepackage{booktabs,graphicx,enumitem}
\usepackage[hidelinks]{hyperref}
\newtheorem{theorem}{Theorem}[section]
\newtheorem{lemma}[theorem]{Lemma}
\newtheorem{proposition}[theorem]{Proposition}
\newtheorem{corollary}[theorem]{Corollary}
\theoremstyle{definition}
\newtheorem{definition}[theorem]{Definition}
\newtheorem{example}[theorem]{Example}
\newtheorem{exercise}[theorem]{Exercise}
\theoremstyle{remark}
\newtheorem{remark}[theorem]{Remark}
\newenvironment{solution}{\par\noindent\textbf{Solution.}\ }{\par}
\setlength{\parskip}{0.4em}
"""

def assemble(plan, bodies):
    book = plan["kind"] == "book"
    docclass = "book" if book else "article"
    heading = r"\chapter" if book else r"\section"
    preamble = (
        r"\documentclass[11pt,a4paper]{" + docclass + "}\n" + PREAMBLE
        + r"\title{" + escape_text(plan["title"]) + "}\n"
        + r"\author{}" + "\n" + r"\date{}" + "\n"
        + r"\begin{document}" + "\n" + r"\maketitle" + "\n"
    )
    if book or len(bodies) >= 5:
        preamble += r"\tableofcontents" + "\n"
    parts = [
        heading + "{" + escape_text(section["title"]) + "}\n\n" + body
        for section, body in zip(plan["sections"], bodies)
    ]
    return preamble + "\n\n".join(parts) + "\n" + r"\end{document}" + "\n"

def atomic_write(path, text):
    # A partial model response or interrupted write must not look completed.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                     dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(text)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)

def generate_document(ai, request, output, kind, limit, level, language, review=False,
                      resume=False):
    manifest = output / "plan.json"
    settings = {
        "version": 1, "request": request, "kind": kind, "limit": limit,
        "level": level, "language": language, "model": ai.model,
        "context": ai.context, "tokens": ai.tokens, "review": review,
    }
    if resume:
        if not manifest.is_file():
            raise GenerationError("No saved plan found to resume.")
        saved = json.loads(manifest.read_text(encoding="utf-8"))
        if saved.get("settings") != settings:
            raise GenerationError("Resume requires the original request, model and generation options.")
        plan = validate_plan(saved.get("plan"), kind, limit)
    else:
        if output.exists() and (not output.is_dir() or any(output.iterdir())):
            raise GenerationError("Output is not an empty directory. Use --resume or a new --output.")
        output.mkdir(parents=True, exist_ok=True)
        plan = create_plan(ai, request, kind, limit, level, language)
        atomic_write(manifest, json.dumps({"settings": settings, "plan": plan},
                                         ensure_ascii=False, indent=2))
    parts = output / "sections"
    parts.mkdir(exist_ok=True)
    bodies = []
    for index, section in enumerate(plan["sections"]):
        path = parts / f"{index + 1:03d}.tex"
        if resume and path.is_file():
            console.print(f"Reusing section {index + 1}", markup=False)
            body = clean_body(path.read_text(encoding="utf-8"))
        else:
            console.print(f"Writing {index + 1}/{len(plan['sections'])}: {section['title']}",
                          markup=False)
            prompt = section_prompt(request, plan, index, level, language)
            body = clean_body(ai.generate(prompt))
            if review:
                body = clean_body(ai.generate(
                    prompt + "\nReview this draft for mathematical and LaTeX errors. "
                    "Return the complete corrected body, not a review report.\nDRAFT:\n" + body
                ))
            atomic_write(path, body + "\n")
        bodies.append(body)
    result = output / "main.tex"
    atomic_write(result, assemble(plan, bodies))
    return result

def create(
    topic: Optional[str] = typer.Option(None, "--topic", "-t", help="Topic or detailed request."),
    input_file: Optional[Path] = typer.Option(None, "--input", "-i", help="UTF-8 text/LaTeX problem sheet or instructions."),
    kind: DocumentKind = typer.Option(DocumentKind.auto, "--type", help="Document type."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Output directory."),
    model: str = typer.Option("gemma4:latest", "--model", envvar="TUTORIAL_MODEL"),
    host: str = typer.Option("http://localhost:11434", "--host", envvar="OLLAMA_HOST"),
    level: str = typer.Option("undergraduate", "--level", help="Reader level."),
    language: str = typer.Option("English", "--language", help="Document language."),
    sections: int = typer.Option(12, "--max-sections", min=1, max=80),
    context: int = typer.Option(16384, "--context", min=2048),
    tokens: int = typer.Option(8192, "--tokens", min=512),
    timeout: int = typer.Option(900, "--timeout", min=10),
    review: bool = typer.Option(False, "--review", help="Ask the model to revise each section."),
    resume: bool = typer.Option(False, "--resume", help="Reuse the saved plan and completed sections."),
):
    """Generate a mathematical LaTeX article, textbook, solution sheet or other document."""
    try:
        request = (topic or "").strip()
        if input_file is not None:
            request += "\n\nSupplied material:\n" + input_file.read_text(encoding="utf-8")
        if not request.strip():
            raise GenerationError("Provide --topic or --input.")
        if tokens >= context:
            raise GenerationError("--tokens must be smaller than --context.")
        if output is None:
            slug = re.sub(r"[^a-z0-9]+", "-", (topic or "math-document").lower()).strip("-")[:45]
            digest = hashlib.sha256(request.encode("utf-8")).hexdigest()[:8]
            output = Path((slug or "math-document") + "-" + digest)
        ai = Ollama(model, host, context, tokens, timeout)
        path = generate_document(ai, request, output, kind.value, sections,
                                 level, language, review, resume)
        console.print(f"LaTeX document: {path}", markup=False)
        console.print("Review mathematical correctness and TeX source before compiling.", markup=False)
    except (GenerationError, OSError, ValueError) as exc:
        console.print(f"Error: {exc}", markup=False)
        raise typer.Exit(1) from exc

def compile_document(source: Path = typer.Argument(..., help="Reviewed main.tex file.")):
    """Compile reviewed, trusted LaTeX to PDF using pdfLaTeX."""
    try:
        if not source.is_file() or source.suffix.lower() != ".tex":
            raise GenerationError("Supply an existing .tex file.")
        engine = shutil.which("pdflatex")
        if engine is None:
            raise GenerationError("Install pdfLaTeX (TeX Live or MiKTeX) first.")
        console.print("Compile only trusted LaTeX. Shell escape is disabled, but this is not a sandbox.")
        with tempfile.TemporaryDirectory(prefix="tutorial-tex-") as directory:
            work = Path(directory)
            shutil.copyfile(source, work / "main.tex")
            env = dict(os.environ, openin_any="p", openout_any="p")
            for _ in range(2):
                proc = subprocess.run(
                    [engine, "-no-shell-escape", "-interaction=nonstopmode",
                     "-halt-on-error", "-file-line-error", "main.tex"],
                    cwd=work, env=env, capture_output=True, text=True,
                    errors="replace", timeout=120,
                )
                if proc.returncode:
                    log = source.with_suffix(".log")
                    atomic_write(log, proc.stdout + "\n" + proc.stderr)
                    raise GenerationError(f"LaTeX compilation failed. See {log}.")
            destination = source.with_suffix(".pdf")
            shutil.copyfile(work / "main.pdf", destination)
        console.print(f"PDF: {destination}", markup=False)
    except (GenerationError, OSError, subprocess.SubprocessError) as exc:
        console.print(f"Error: {exc}", markup=False)
        raise typer.Exit(1) from exc
