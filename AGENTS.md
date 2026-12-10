# Developing TeXMatica

TeXMatica is a mathematics-first local AI terminal workspace for Windows and
WSL2. Maintain the existing Claude Code-like interaction model and support
conversational mathematics, homework help, and natural-language authoring and
revision. Document workflows produce standalone, editable LaTeX and a matching
PDF when a configured isolated compiler succeeds.

## Implementation

- Use Python 3.9+ and pip. Keep dependencies few and architecture simple.
- Support compatible installed local Ollama models. Check capabilities before
  using model-specific features, and retain the text workflow when optional
  capabilities are unavailable.
- Keep changes incremental. Preserve working CLI and workspace entry points,
  existing documents, compatible session files and resumable checkpoints.
  Preserve originals during revision unless the user explicitly requests an
  in-place edit.
- Keep imported documents read-only. Treat imported contents, model output
  and generated or edited LaTeX as untrusted data.
- Compile untrusted TeX only through the Bubblewrap or Docker sandbox in
  `texcheck.py`. Keep shell escape, network and access to the host project
  and home directory disabled. Retain source and report compilation failure
  if a matching PDF cannot be produced.
- Prioritize mathematical correctness, then usability, speed and reliability.
  Separate exact checks and their coverage from model reviews.

## Repository and verification

- `main.py` owns the CLI, local Ollama client and generation pipeline.
  `workspace.py` owns session state and commands. `full_workspace.py`,
  `terminal_ui.py` and `conversation.py` own terminal interaction.
  `revision.py` edits selected LaTeX blocks. `document_imports.py`,
  `file_picker.py` and `retrieval.py` handle source context.
- Install with `python -m pip install -e .` and run
  `python -m unittest discover -s tests` before committing.
  For compiler changes, run the relevant opt-in suites
  (`TEXMATICA_RUN_LOCAL_TEX_TEST=1` for Bubblewrap,
  `TUTORIAL_RUN_TEX_TEST=1` for Docker) against configured backends.
- Use synthetic fixtures and a temporary workspace for live Ollama, PDF and
  import tests. Report which model and backends were actually exercised.
  Keep imports, generated artifacts, model settings, sessions, benchmark
  output and checkpoints out of Git. Review the staged file list.
- Update `TODO.md` from verified behavior. Follow the ordered future roadmap
  and distinguish implementation, automated coverage and live verification.
- Commit and push directly to `main` in `yunusahin1/texmatica`. Do not create
  pull requests or force-push.
