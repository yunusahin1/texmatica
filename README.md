# TeXMatica

**From mathematical ideas to rigorous documents.**

Ask for any mathematics document, get editable LaTeX and a compiled PDF. Uses locally installed models through Ollama.

## Install

Install Python 3.9+ and Ollama, then run:

    git clone https://github.com/yunusahin1/texmatica.git
    cd texmatica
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

## Choose your model

TeXMatica supports locally installed Ollama generation models, not just Gemma 4.
At first interactive launch, choose from the models reported by your Ollama
server (a single installed model is selected automatically). Use /model any
time to switch, or /model NAME for an exact installed model name. The picker
shows model name, parameter size, quantization and disk size when supplied by
Ollama. The selection is remembered per workspace and Ollama host in
.texmatica-model.json, and the active model appears in the input footer.
The selector never downloads a model. Known cloud-backed entries are excluded.

For a one-shot invocation, override the saved model with:
    
    texmatica --model MODEL_NAME "Create a one-page mathematical note."

The TEXMATICA_MODEL environment variable (legacy TUTORIAL_MODEL also supported)
overrides the saved preference, and --model takes precedence over both.
Without a saved choice or explicit override, one-shot use defaults to
gemma4:latest. OLLAMA_HOST overrides the Ollama address. Model quality,
structured JSON support and memory requirements vary; embedding-only models
cannot generate documents.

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

The interactive terminal groups model calls into a single live operation rather
than printing a line for every internal request. It reports actual thinking or
generation activity, current section, elapsed time, and notices. Completion
shows the saved TeX/PDF paths and measured token totals when supplied by Ollama.
Use /last to inspect the previous operation's detailed log and /retry to repeat
the last request. The input is surrounded by a real editable terminal frame. Alt+Enter inserts a newline; Enter submits. /clear clears the
screen without resetting the active document. /files shows PDF availability
and whether a PDF may be older than its source. Generated files are shown as a
folder tree at startup, after creation/revision, and via /files. Click or Ctrl+click
file links in terminals supporting OSC 8 file hyperlinks; otherwise /view opens
the active PDF in your default desktop viewer, or /view PATH opens a selected
PDF or TeX source. This does not require another model call.

On WSL2, Linux file:// hyperlinks may be blocked by the Windows terminal.
TeXMatica disables those hyperlinks in WSL and `/files` displays a mouse-enabled
file chooser (click a file, then Open; or navigate with the keyboard).
`/view` uses `wslpath -w` and Windows Explorer to open the PDF in the Windows
default viewer. Windows interoperability must be enabled. `wslview` is an
optional fallback if Explorer is not on PATH. No additional package is normally
needed for WSL file opening. Plain/non-TTY output is retained.

Commands: /help, /files, /open PATH, /status, /compile, /diff, /undo, /resume,
/new, /last, /retry, /clear and /exit. /undo selects a previous copy; it does not delete or overwrite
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

## Automatic PDF compilation

On Linux, TeXMatica automatically prefers installed pdfLaTeX for ordinary Latin-script mathematics
and LuaLaTeX for Unicode-heavy documents, inside a Bubblewrap sandbox. If you already have texlive-full, you do not need to
install another TeX distribution or build a Docker image. On Debian/Ubuntu,
install the small sandbox package if it is missing:

    sudo apt install bubblewrap

Check that pdflatex or lualatex, and bwrap, are on PATH. Writable font-cache
directories are created inside the sandbox. If engine initialization fails,
TeXMatica tries the other installed engine when appropriate. The system must permit Bubblewrap
user namespaces. Standard system TeX Live installations under /usr or /bin are
supported; installations entirely under a user's home directory are not mounted.
The sandbox has no network, project files or home directory, and uses private
temporary storage, read-only system TeX files, shell escape disabled, process
resource limits and a wall-clock timeout.

Docker remains a fallback on Linux and other supported platforms. If local
isolation is unavailable, install/start Docker and build the compiler once:

    docker build -f docker/Dockerfile -t tutorial-cli-tex:pdf-v1 .

Both backends compile automatically after creation and revision, attempt bounded
section-level compiler repair, and save a matching PDF beside the exact final
TeX source. The final PDF is written atomically and auxiliary files are not
retained. Use /open PATH followed by /compile to compile an already-created file
without calling Gemma. If neither isolated backend works, the .tex is preserved
and the terminal explains the missing setup. Existing PDFs are preserved on
failure and explicitly reported as potentially stale.

Isolation is defense in depth, not a formal security guarantee. Untrusted
generated TeX is never deliberately compiled outside these sandboxes. External
project files and custom user fonts are not exposed to either compiler.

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
    python -m benchmarks.run --resume benchmark-results/RUN-DIRECTORY

Results are saved under benchmark-results/ with the generated TeX and JSON report.
Use `--mode fast` for a shorter smoke run. Resume with the same settings
and case selection. Completed cases stay in the report, with measured exact-check
attempts and the existing independent rubric fields.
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

Fully numeric inline/displayed equalities are checked directly with bounded exact
rational arithmetic, including products plus one and square powers in Diophantine
examples. Whitespace-only evidence differences are accepted without allowing
invented or mathematically altered excerpts. Invalid symbolic-extraction records are skipped individually and explicitly
flagged in the source and terminal. They are not evidence of a mathematical
mistake. Valid extracted calculations still undergo exact checking and trigger
correction if they fail. A malformed optional verification or ledger response
no longer causes an otherwise structurally valid unit to be discarded.

Install the optional SymPy engine with `python -m pip install -e ".[symbolic]"`
from the repository. Exact checks can then compare supported trigonometric and
multivariate identities, derivatives, and antiderivatives using a bounded
worker. In the workspace, try `Differentiate exp(x)*sin(x)` or
`/calculate simplify (x^2-1)/(x-1)`. The accepted grammar uses integer literals,
`x`, `y`, `z`, `pi`, arithmetic, and `sin`, `cos`, or `exp`.
Simplification preserves the original expression's domain restrictions.
Some equalities remain undecided. [SymPy simplification documentation](https://docs.sympy.org/latest/tutorials/intro-tutorial/simplification.html)

## Full-screen workspace

Interactive TeXMatica now defaults to a full-screen terminal application with a persistent Explorer, conversation, live task status and a framed multiline prompt. Click TeX to select context; click PDF to open it using the platform viewer, including Windows from WSL. F2 focuses Explorer, F3 input, F4 transcript, F6 opens the selected file, Alt+Enter adds a newline, Ctrl-C requests cancellation at the next safe stopping point, and Ctrl-D or /exit exits when idle. /model shows installed models in the sidebar. Smaller terminals hide the sidebar; /files lists paths and /view PATH still opens them. Set TEXMATICA_CLASSIC=1 to use the earlier scrolling terminal interface. Model operations are serialized; cancellation may need to wait for a response or compilation to finish, and completed files are retained.

The conversation has an independent scroll viewport: mouse wheel scrolls wrapped visual lines, PgUp/PgDn scroll pages (also from the input box), F4 focuses the conversation, Home/End jump to the beginning/latest, and Ctrl+End or the Latest button resumes following new output. Incoming messages do not move your reading position. Responses render Markdown, while requests, completion summaries and notices are visually distinct. The transcript is bounded in memory.

Conversation math is rendered to readable Unicode (Greek letters, operators, fractions, roots and supported superscripts/subscripts). It is a display-only transformation, not PDF-quality TeX rendering; unsupported macros and code blocks are preserved. Drag-select text in the conversation and press Ctrl+C to copy the rendered selection. F4 then Ctrl+A selects conversation text; F7 or Copy all copies the original transcript, including original LaTeX. Ctrl+C cancels an active operation only when there is no conversation selection. WSL uses Windows clip.exe; macOS uses pbcopy; Linux uses wl-copy, xclip or xsel when available. If no system clipboard utility works, the text is copied to the application's internal clipboard only. No new dependencies.


## Document intelligence

Reference up to four existing TeX documents in a natural-language request:

    Compare @notes.tex @book.tex on their definitions of compactness.
    Create a concise summary using @notes.tex @book.tex.
    @target.tex @reference.tex Revise the target using the reference's notation.

Quoted paths with spaces are supported. For revisions, only the first
reference is edited; the other files are read-only context. The ordinary
non-destructive revision behavior remains unchanged. In one-shot CLI use,
a referenced target continues to mean revision (use the interactive workspace
to create a new document from multiple sources).

TeXMatica scans bounded local sources and ranks heading/paragraph-sized
passages using request terms and heading matches. It includes exact excerpts
with file names and line ranges, within a shared context budget. This is
lexical retrieval, not a claim of complete semantic reading. Unselected
files, external assets and recursive includes are not automatically read.
References are limited to four UTF-8 .tex files, each at most 2 MB.


### Local knowledge base

Add sources with `/knowledge add PATH` and ask with `/research QUERY` or
`Using my knowledge base, explain …`. Sources are copied into the ignored
`knowledge/` directory. Answers include the supplied excerpts' filenames
and page or line ranges. Search uses keyword ranking by default. Set
`TEXMATICA_EMBED_MODEL` to an installed local embedding model such as
`all-minilm:latest` to rerank the bounded candidates semantically.
[Ollama embedding API](https://docs.ollama.com/api/embed)


## Publication-quality documents

TeXMatica selects a restrained mathematical layout automatically. Use
"style: classic", "style: lecture", or "style: compact" in a request to
override it. Classic uses a conventional article layout, lecture emphasizes
theorem headings with a muted accent, and compact reduces title and list
spacing for short notes and worksheets. All use consistent paragraph spacing,
microtypography, booktabs tables, and stable theorem/label names. Short
documents without an outer numbered section use a document-wide theorem
counter. Books retain chapter-based numbering.

Self-contained TikZ and PGFPlots diagrams are supported and required packages
are loaded only when diagrams appear. Ask for a diagram or function plot in
natural language. External plot files, shell/gnuplot plots and externalization
are not supported. The isolated compiler remains mandatory. If using Docker,
rebuild the compiler image after updating; system TeX Live with the
texlive-pictures package can also compile these diagrams.

Citations use a standalone thebibliography environment. Only user-supplied
references may be included; bibliography checks flag duplicates, unresolved
keys and multiple bibliography sections. Entries are not independently
authenticated. TeXMatica reports significant horizontal overflows after PDF
creation. Compilation cannot establish that diagrams or mathematical
statements are correct.


## Project intelligence

Run /project init once inside your workspace to create an editable
TEXMATICA.md. TeXMatica reads that single UTF-8 file at the start of each
natural-language operation, applying its mathematical writing defaults to
generation, revision and conversational answers. It does not search parent
directories or follow symlinks, includes, URLs or commands in the file.

Example:

    # My number theory project
    Style: lecture
    - Write in English at graduate level.
    - Use \mathbb{N} for positive integers.
    - State all divisibility and coprimality assumptions.
    - Give complete proofs and label important equations.

The current request overrides project preferences; in particular an explicit
"style: compact" overrides a project Style: line. Defaults cannot determine
which files get edited or change the explicit page target. Revisions retain
unrelated blocks. The request and preference snapshot are included in the
checkpoint identity, so changing conventions starts a fresh checkpoint
rather than mixing outputs.

Use /project to inspect the file, /project off or /project on to toggle
defaults for the current session, or launch with --no-project. Setting
TEXMATICA_NO_PROJECT=1 disables defaults for new invocations. The file is
limited to 2400 UTF-8 bytes to protect the local model's context budget.
Keep credentials and private data out of writing preferences; the text is
sent to the configured Ollama server. No global configuration, extra
dependency or database is required.


## Generation modes

Auto (default) chooses effort from the current request and validated
document plan without another model call. Brief low-complexity definitions
or summaries can use Fast; a short page target alone does not imply Fast.
Difficult proof requests use Deep, and books/long documents use Long.
Other documents and most revisions use Standard.

- Fast: writing pass, structural validation, exact-check extraction and
  deterministic arithmetic, with bounded repair and isolated compilation.
- Standard: Fast's checks plus a separate model review.
- Deep: Standard plus a second proof-focused review of the latest candidate.
- Long: Standard's review per focused unit, smaller recent-context excerpts,
  relevant mathematical ledger, consistency auditing and checkpoints.

Use /mode to inspect the modes, /mode deep (or auto, fast, standard, long)
to set the session preference, or launch with --mode deep. The header shows
the configured preference and the operation log shows the actual selected mode.
Conversation-only answers still use a single answer call. Checkpoint identities
include the effort policy and preference; older checkpoints are not reused
across this policy upgrade. No mode formally verifies general proofs or
guarantees accuracy, and real speed depends on the local model and hardware.


## Model management

Use /model info to inspect the active model's reported capabilities,
parameter size, quantization and architecture context length. When selecting
a model, TeXMatica attempts metadata discovery; older Ollama versions may
not report capabilities. Known embedding-only or remote-backed models are
not accepted as local generation models. /context N (or --context N) sets
the requested context window, between 2048 and 131072 tokens; the request
is capped by the model's reported context length when known. This is not
automatic hardware-based sizing. Larger contexts may exceed available memory.

Use /stats for actual last-call token speed (eval_count / eval_duration),
prompt tokens versus requested context, and the loaded-model memory snapshot
from Ollama. These are not free system memory or peak resource measurements.
The full-screen task status also displays the current model and latest
reported speed/context metrics.

Optional independent review: /reviewer NAME (or --reviewer NAME) selects an
installed local text-generation model for Standard, Deep and Long review
passes. /reviewer lists choices; /reviewer off returns to the author model.
Fast has no separate review pass. Planning, writing, repairs and arithmetic
extraction still use the author. Reviewer selection is session-local and
included in checkpoint identities. A second model does not guarantee
mathematical correctness. It may load additional weights and consume memory.

Input focus recovery: typing or pasting while the transcript or Explorer has focus automatically returns to the input field. F3 explicitly focuses input; Ctrl+L restores focus and forces a terminal redraw without losing the draft. While a request runs, you can draft the next one, but it is not submitted until the current operation finishes. Conversation layouts are cached per message at the current terminal width.


## Import homework and reference documents

Click Import in the toolbar (or enter /import with no path) to open the native
Windows file-selection dialog on WSL or Windows. Select a supported document
and click Open; cancellation leaves the workspace unchanged. No model call
is needed to select a file. Windows PowerShell and WSL interoperability must
be available. On other platforms, or if the dialog fails, use /import PATH.
Type or paste a path into the input; Tab completes paths. On WSL, Windows
paths are converted with wslpath. Import copies the original bytes into imports/ with a content
hash suffix, then attaches the copy as read-only context. /attach PATH reads
a file in place instead. /attachments lists sources; /detach clears context
without deleting files. Up to four files are attached. The Explorer includes
imports; selecting an imported file attaches it, F6 opens the original viewer.

Formats include UTF-8 TeX, TXT, Markdown, CSV, DOCX, PDF, PNG and JPEG. PDF extraction
uses pypdf locally, without uploading to a cloud service. PDF limits: 20 MB,
100 pages, 2 MB extracted text. Text files: 2 MB. DOCX extracts text only.
Diagrams and complex equations may be lost or flattened during text extraction.
Check important equations against the original PDF. For long
documents, specify a page or question; complete-source requests that exceed
the context budget are rejected rather than silently claiming full coverage.

Examples:

    /import "/mnt/c/Users/you/Downloads/Homework 3.pdf"
    Give me hints for question 1.
    Solve question 2 step by step.
    Explain page 4.
    Create a LaTeX and PDF solution document for question 2.
    Compare @homework.pdf @notes.tex.

Imported TeX files and non-TeX documents are reference-only. Generated solution
documents are separate editable TeX/PDF files. Attachments persist in the
saved session; /new clears them, without deleting the imported files.
Text requests use relevant extracted text from explicit or attached sources.

Windows imports recognize both \\wsl.localhost and \\wsl$ paths in the current distribution, extended-length paths, alternate drive-path spelling, and accessible mounted drives. If conversion still fails, the error includes the selected path and conversion diagnostics. Other distributions and unmounted network shares may not be accessible from WSL.

On WSL, Import also supports Windows-accessible virtual drives (such as Google Drive for desktop G:) that are not mounted in Linux. If direct path mapping fails or the mapped file is unavailable, Windows PowerShell reads only the selected file and transfers its bounded bytes through standard output into a private temporary directory. The original is unchanged; TeXMatica validates and saves the imported copy using its normal import pipeline and removes the temporary file. No drive mount or administrator privileges are required. If Windows cannot read an online-only file, make it available offline and retry. This applies to the Import button and explicit /import Windows paths, not /attach, which needs an accessible local path.

### Images, scans and clipboard

Select an installed local vision model, such as `gemma4:latest`. Use
`/model info` to check for the `vision` capability. Import a PNG or JPEG
screenshot, photo or handwritten exercise with `/import`, or reference
it directly. On Windows and WSL, `/paste-image` imports the current
Windows clipboard image after you copy a screenshot or picture.

    /import "handwritten homework.jpg"
    Transcribe question 2 and give me a hint.
    @worksheet-scan.pdf Solve the equation on page 3.
    @screenshot.png Create a one-page LaTeX and PDF worked solution.

Scanned PDF pages need Poppler's `pdftoppm` (`sudo apt install poppler-utils`
on Debian or Ubuntu under WSL). For mixed PDFs, ordinary requests use the
text layer where available. Ask for a specific scanned page, or request
complete coverage within the visual and context limits. Requests can include
up to three images or scanned pages. Standalone images are limited to 8 MB
and 32 megapixels.

TeXMatica sends each selected image or rendered page to the configured local
Ollama server to produce a labelled transcription. The transcription can
misread handwriting, mathematical symbols and diagrams. Compare uncertain
notation with the original. [Ollama vision documentation](https://docs.ollama.com/capabilities/vision)

### Recovering interrupted long documents

Completed generation units are checkpointed. If a unit fails, repeat the
same request in the same directory with unchanged model, reviewer, mode,
context and reference sources (or /retry in the running session).
Reference-specific recovery preserves existing label keys, can restore a
removed label only at an exact unchanged unique source anchor, and otherwise
requests a targeted model repair. After two unsuccessful reference repairs,
it can regenerate the unit with self-contained dependencies. All accepted
units still pass structural, reference and exact-calculation checks.
Unresolved references are never silently accepted. Existing checkpoint
identities are unchanged in v0.31.4.


## Correcting requests and removing repeated content

Use F8 or Edit request to recall the most recent prompt into the full-screen
editor. /history lists recent request numbers; /edit N recalls a particular
request, including failed requests. Edit the text before sending. Existing
documents are not changed by recalling a prompt. /forget N removes matching
request/answer exchanges from future session context, without deleting
existing files, visible transcript, or checkpoints. The last 16 requests
are saved, with consecutive identical prompts stored only once.

Use ordinary revision requests to add, replace or remove content in the
active document, for example "Add an example to the proof" or "Remove section
Examples". An exact unambiguous section title enables deterministic whole-section
removal, including its contiguous subsections; reference validation rejects
removal that would create dangling references. Original files remain unchanged.

Generation prompts explicitly distinguish current scope from previously covered
units. Substantial exact repeated prose triggers one bounded consolidation pass,
accepted only if the duplicate count decreases, labels are retained, and
structural and mathematical checks pass. Otherwise a notice is shown.
Necessary mathematical repetition is not automatically removed. Semantic
repetition can still occur. Ask to remove repeated explanations for a targeted
revision.
