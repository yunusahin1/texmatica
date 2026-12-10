"""One-prompt mathematical LaTeX generator using local Gemma 4."""
import json
import os
import re
import tempfile
from pathlib import Path

import requests
import argparse
import sys
from datetime import datetime

KINDS = ["article", "homework", "book", "notes", "worksheet", "report", "custom"]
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
            raise GenerationError("Incomplete model output. Ask for a shorter document or increase the model token budget in main.py.")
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

def validate_plan(plan, limit):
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
    return plan

def create_plan(ai, request, limit=40):
    prompt = (
        f"Plan a mathematical document for this request:\n{request}\n"
        "Infer document type, language, reader level and depth from the request.\n"
        f"Choose at most {limit} sections (chapters for books). "
        "Use fewer sections for short tasks. Cover every requested problem or topic. "
        "Give each section a plain-text title (no LaTeX or Markdown) and a detailed scope. "
        "Use a single section for a short question; use enough chapters for a requested textbook. "
        "The document must not repeat content across sections.\n"
        + json.dumps(GUIDANCE, ensure_ascii=False)
    )
    try:
        plan = json.loads(ai.generate(prompt, plan_schema(limit)))
    except ValueError as exc:
        raise GenerationError("The model did not return a valid JSON plan.") from exc
    return validate_plan(plan, limit)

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

def section_prompt(request, plan, index):
    section = plan["sections"][index]
    return (
        f"Original request:\n{request}\nDocument: {plan['title']}\n"
        f"Type: {plan['kind']}. Match the language and level of the request.\n"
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


def generate_document(ai, request, directory=Path("documents")):
    """Plan and write one standalone .tex file. Never overwrite an existing document."""
    request = request.strip()
    if not request:
        raise GenerationError("Enter a mathematical topic or request.")
    print("Planning your document...", flush=True)
    plan = create_plan(ai, request)
    bodies = []
    for index, section in enumerate(plan["sections"]):
        print(f"Writing {index + 1}/{len(plan['sections'])}: {section['title']}", flush=True)
        prompt = section_prompt(request, plan, index)
        # Retry once for incomplete or improperly formatted section responses.
        try:
            body = clean_body(ai.generate(prompt))
        except GenerationError:
            body = clean_body(ai.generate(
                prompt + "\nReturn a complete, standalone section body using valid LaTeX only."
            ))
        bodies.append(body)
    directory.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", plan["title"].lower()).strip("-")[:64] or "mathematics"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = directory / f"{slug}-{stamp}.tex"
    atomic_write(path, assemble(plan, bodies))
    return path

def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Ask Gemma 4 for any mathematical LaTeX document."
    )
    parser.add_argument("request", nargs="*", help="Mathematical request (or enter it interactively).")
    args = parser.parse_args(argv)
    try:
        if args.request:
            request = " ".join(args.request)
        elif not sys.stdin.isatty():
            request = sys.stdin.read()
        else:
            request = input("What mathematical document would you like to create?\n> ")
        if not request.strip():
            raise GenerationError("Enter a mathematical topic or request.")
        model = os.getenv("TUTORIAL_MODEL", "gemma4:latest")
        host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
        path = generate_document(Ollama(model, host), request)
        print(f"Created: {path}")
        return 0
    except (GenerationError, OSError, ValueError, EOFError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130

if __name__ == "__main__":
    sys.exit(main())
