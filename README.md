# TeXMatica

**From mathematical ideas to rigorous documents.**

Ask for any mathematics document, get editable LaTeX and a compiled PDF. Uses local Gemma 4 through Ollama.

## Install

Install Python 3.9+ and Ollama, then run:

    git clone https://github.com/yunusahin1/tutorial-cli.git
    cd tutorial-cli
    python -m pip install .

Download the model:

    ollama pull gemma4

Start Ollama if it is not already running:

    ollama serve

## Upgrade from Tutorial CLI

From your existing checkout:

    git pull origin main
    python -m pip uninstall -y tutorial-cli
    python -m pip install -e .
    texmatica

Existing .tex/.pdf documents, saved sessions, generation checkpoints, and the
previously built PDF compiler image remain compatible. The old hidden cache
names and Docker image tag are retained intentionally. The new installed command
and package name are both texmatica.

## Use

    texmatica

Enter a request at the interactive prompt. The interactive workspace stays open after
each operation. Follow up naturally: ask for revisions to the active document,
create a new document, or ask a mathematical question without modifying files.
Use @file.tex anywhere in a prompt to select a document; quote paths with spaces.
Revisions create a new version by default. The last session is stored locally in
.tutorial-session.json in the current directory (recent requests and file paths).
Use /resume or texmatica --continue to restore it; /new starts a fresh session.
One-shot commands and piped input still work as before.

Or pass the request directly:

    texmatica "Write a rigorous textbook on real analysis with proofs and exercises."
    texmatica "Solve the integral of x sin(x) step by step."
    texmatica "Write an article about the spectral theorem."
    texmatica "Create graduate-level probability lecture notes in Turkish."

For multiline requests, use standard input:

    texmatica < homework.txt

You can also run python main.py instead of texmatica.

The program decides the document type, language, level and structure automatically.
It automatically plans chapters and subsections, drafts and reviews each unit,
checks basic LaTeX structure and saves a standalone .tex file in documents/.
It automatically compiles a matching .pdf when the isolated compiler is installed.
Gemma 4 extracts supported polynomial calculations for exact independent checks
of identities, derivatives, antiderivatives, definite integrals, values and
candidate roots. A failed check triggers correction and rechecking. Extraction
may miss or mistranscribe claims; a root check does not prove completeness.
Long documents also maintain a grounded ledger of definitions, notation,
assumptions and theorem statements. Relevant earlier excerpts inform later
sections. A bounded cross-section audit flags possible contradictions in the
terminal and as comments at the top of the final .tex file. It attempts bounded targeted repair and accepts repairs only if a fresh audit
reports fewer conflicts. It is not an exhaustive consistency proof, and
remaining flagged issues require review. Homework requests receive a grounded
coverage audit; missing answers and explicit unresolved proof obligations are
flagged. Bibliography keys are checked but source authenticity is not verified.
The review is not a formal proof checker or a LaTeX compiler.
Review the mathematics and TeX before use. Compile only trusted TeX in an
appropriate environment.

Interrupted runs keep hidden local checkpoints in .tutorial-cache/ (including
planned and reviewed content). Repeat the identical request with the same model
and settings to continue automatically. Successful runs remove their checkpoint.
Avoid running the same request concurrently; delete its checkpoint to start fresh.
See TODO.md for the quality and reliability roadmap.

The default model is gemma4:latest. To use another locally installed Gemma 4
variant, set the TEXMATICA_MODEL environment variable (the former TUTORIAL_MODEL is still supported). OLLAMA_HOST can override
the default local Ollama address.

## Interactive workspace

    texmatica
    math> Create a textbook on linear algebra.
    math> Expand the proof of the spectral theorem.
    math> Add exercises with complete solutions.
    math> /diff
    math> /undo
    math> @documents/analysis.tex Explain the main theorem.
    math> /exit

The terminal uses Rich and prompt-toolkit for a compact welcome panel, colored
results, readable Markdown answers, editable input, command history and Tab
completion of slash commands and local .tex references. The footer shows the
active file. During model requests an animated elapsed-time indicator shows
waiting, thinking (when Ollama actually sends thinking chunks), or generating
with a live output-character count. Completed stages include timing and actual
Ollama token counts when available. Raw model thinking is not displayed or saved.
Non-terminal output stays plain. Set TEXMATICA_PLAIN=1 to disable the enhanced UI (TUTORIAL_PLAIN is still supported).

Commands: /help, /files, /open PATH, /status, /compile, /diff, /undo, /resume,
/new and /exit. /undo selects a previous copy; it does not delete or overwrite
files. Ctrl-C cancels the current request and preserves completed checkpoints.
The model chooses create, revise or answer; it cannot execute shell commands or
choose arbitrary file paths. Answers about a selected file use a bounded excerpt
(first 10,000 characters), not whole-book retrieval. Sessions store local text
and paths; remove .tutorial-session.json to delete the saved session.

## Revise an existing document

Reference a .tex file and describe the changes:

    texmatica --file documents/analysis.tex "Add more worked examples to Chapter 2."
    texmatica @documents/analysis.tex "Correct the proofs and expand the exercises."
    texmatica --file "documents/my notes.tex" "Make the explanations more rigorous."

At the interactive prompt, enter e.g. @"documents/my notes.tex" Add examples.
The program selects relevant body blocks, reviews the changes and checks
mathematics and LaTeX structure. It retains the original preamble and unchanged
blocks, then saves a timestamped revised .tex file beside the original. Repeat
using the revised file for subsequent edits. To explicitly replace the original:

    texmatica --file documents/analysis.tex --in-place "Correct the theorem statement."

Interrupted revisions resume automatically when you repeat the same command
with the same source contents, model and settings. Completed blocks are stored
locally in a hidden .tutorial-cache directory beside the source; successful
revisions remove their checkpoint. Changing the source starts a new revision.
The revised document receives a fresh bounded consistency audit; incomplete
checks or suspected contradictions appear as source comments. Ordinary user
comments are preserved. Matching requests and file revisions use OS advisory locks to prevent concurrent edits.

Revision currently supports standalone UTF-8 .tex files with standard LaTeX
body syntax. Long sections are split at safe paragraph boundaries; individual
oversized environments or paragraphs are rejected. Title, layout and preamble
edits are supported. Literal local body inputs/includes can be flattened into a
separate standalone revised copy; external assets, preamble includes, dynamic
include paths and in-place multi-file editing are not supported.
Selection and review are model-based; verify edits and compile trusted source
yourself. Automatic compilation requires the isolated compiler setup below.

## Automatic PDF compilation (one-time compiler setup)

Install and start Docker, then build the PDF-capable compiler image once from the repository root (also required if you used the older validation-only image):

    docker build -f docker/Dockerfile -t tutorial-cli-tex:pdf-v1 .

Creation and revision automatically detect this image and compile generated TeX in an
unprivileged, network-disabled, resource-limited container with no host mounts.
It attempts to repair identifiable section-level compiler errors (selected blocks
only during revision); otherwise it
keeps the .tex and prints/comments a warning. The Docker image uses LuaLaTeX with Noto Serif when available. English and
seven additional languages have localized theorem labels. Other writing systems
may require additional fonts or typesetting packages. After creation or revision,
the exact saved .tex source is compiled automatically and the matching .pdf is
saved beside it, with the same filename stem. No extra generation command is
needed. The final PDF is written atomically after successful compilation; aux
files stay in the container. Use /compile on the active document to retry without
regenerating it. Without the image, or if compilation fails, the source remains
available and the terminal reports why no new PDF was saved. An existing PDF is
preserved on failure and explicitly reported as potentially stale.
Docker isolation is not a formal security guarantee. Never compile unknown TeX
on the host; use a dedicated VM for higher-risk sources.

Exact checks also cover rational identities/derivatives on their common domain,
small rational matrix products, determinants, candidate linear-system solutions
and inverses. They verify extracted representations, not general proofs.

## Development

    python -m pip install -e .
    python -m unittest discover -s tests

## Developer benchmarks

The normal user interface remains one prompt. The optional developer benchmark
suite has 13 curated cases and exact reference calculations, plus manual proof and
coverage rubrics. To run with an already installed local Gemma 4 model:

    python -m benchmarks.run --case calculus-polynomial --case homework-coverage
    python -m benchmarks.run

Results are saved under benchmark-results/ with the generated TeX and JSON report.
The report records measured generation time, token counts, model-call counts,
Python traced memory and Ollama's reported loaded-model/VRAM snapshot (not peak
server memory), and optional isolated compile results. Mathematical correctness,
coverage and consistency rubrics remain unscored until independently reviewed.
Reference checks test the curated answers, not the generated documents themselves.

For real isolated compiler integration tests, build the Docker image as above
and run the test suite with TUTORIAL_RUN_TEX_TEST=1, or use the dedicated GitHub
Actions workflow. Standard unit tests need neither Ollama nor Docker.

## Short documents and optional mathematical checks

Specify a page target naturally, for example `texmatica "Create a two-page note on Diophantine m-tuples"`.
Requests for one to four pages use a single compact generation unit, with a
length budget and no redundant title section or table of contents. Page counts
are approximate unless the optional isolated compiler is available; the compiler
reports the measured count and attempts one bounded length adjustment for short
documents. It retains a successfully compiled version if adjustment fails.

Invalid symbolic-extraction records are skipped individually and explicitly
flagged in the source and terminal. They are not evidence of a mathematical
mistake. Valid extracted calculations still undergo exact checking and trigger
correction if they fail. A malformed optional verification or ledger response
no longer causes an otherwise structurally valid unit to be discarded.
