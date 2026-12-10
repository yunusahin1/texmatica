# Tutorial CLI — mathematical LaTeX documents with Gemma 4

Generate editable, structured mathematics documents locally with Ollama.
The default create command produces LaTeX rather than Markdown. The former
Markdown/code tutorial workflow is available as the legacy command.

## Installation

Install a recent Ollama release and Python 3.9+ with uv (or pip).
Use a local model; Ollama cloud does not support the structured-output planning
API used here. Gemma 4 model variants have different memory requirements.

    ollama pull gemma4:latest
    ollama serve
    uv sync

If Ollama is already running, skip ollama serve. Alternatively install with
pip install -e . and omit uv run from the commands below.

## Examples

    uv run tutorial create -t "Prove the spectral theorem for real symmetric matrices" --type article -o spectral
    uv run tutorial create -t "A comprehensive textbook on real analysis with proofs, exercises and solutions" --type book --level graduate --max-sections 18 -o analysis
    uv run tutorial create -i homework.txt -t "Solve each problem step by step" --type homework -o solutions
    uv run tutorial create -t "Linear algebra exam with answer key" --type worksheet -o exam
    uv run tutorial create -t "Probability theory lecture notes" --type notes --language Turkish -o probability
    uv run tutorial create -t "Derive the ELBO for variational inference" --model gemma4:26b --review -o elbo

Use --type auto (default) to let the model choose a type; supported types are
article, book, homework, notes, worksheet, report and custom. The request can
describe any subject or document structure. Input files are UTF-8 text or LaTeX,
not PDF or images. Use --level, --language and --max-sections for scope.
--context and --tokens control Ollama context and generation budgets; increase
them for longer requests or sections only if your hardware supports them.
--model and --host can also be configured via TUTORIAL_MODEL and OLLAMA_HOST.

Each output directory contains:

    plan.json           # request, generation options and validated outline
    sections/001.tex    # generated section bodies (one file per section)
    sections/002.tex
    main.tex            # assembled standalone LaTeX source

If generation is interrupted, rerun the identical command with --resume.
Completed sections are reused. Choose a different --output to start over.
The optional --review performs a second model pass per section; it is not a
formal proof checker, citation validator or guarantee of correct mathematics.
Long requests must fit within your configured context window.

## PDF

Install pdfLaTeX and standard TeX packages (including lmodern, amsmath,
amsthm, mathtools, bm, geometry, booktabs, graphicx, hyperref and enumitem).
For example, on Debian/Ubuntu install texlive-latex-extra,
texlive-fonts-recommended and lmodern.

Review main.tex first, then run:

    uv run tutorial compile analysis/main.tex

The compile command runs pdfLaTeX twice, writes main.pdf next to the source,
and saves a log on a compiler failure. It uses a temporary directory and
disables shell escape, but is NOT a security sandbox. Never compile untrusted
generated TeX outside an isolated environment. The source is self-contained;
external images and bibliography databases are not supported in this version.
Non-Latin scripts may require adapting the preamble and using XeLaTeX or LuaLaTeX.

## Existing tutorial modes

    uv run tutorial legacy --topic "Learn Python functions"

The legacy command retains the original automatic Markdown/code classification
and now defaults to Gemma 4 as well.

## Tests

    uv sync --extra dev
    uv run pytest

Tests mock model requests and do not require Ollama.
