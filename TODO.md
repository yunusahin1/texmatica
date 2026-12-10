# TeXMatica roadmap: mathematics-first LaTeX author

## Non-negotiable requirements

- One natural-language request, no mandatory flags, questions, menus or manual planning.
- Locally installed generation models via Ollama, pip installation, one standalone editable .tex result and matching compiled PDF when the isolated compiler is configured.
- No unrelated tutorial modes, web UI, databases, or orchestration frameworks.
- Never imply AI-reviewed mathematics is formally verified; never execute untrusted TeX on the host.

## P0 — Reliability and quality

- [x] Framed editable input, linked document tree with PDF status, desktop file opening, and deterministic numeric equality checks with more tolerant but grounded evidence matching.

- [x] Unified live terminal operation view, section progress, condensed completion summary, detailed previous-operation log, multiline input, retry, clear, and PDF-aware file list.

- [x] Select compatible local TeX engine, initialize writable font caches, fall back on startup failures, and retain the first useful compiler diagnostic.

- [x] Prefer installed system LuaLaTeX on Linux with Bubblewrap isolation; Docker fallback; setup diagnostics and real local compiler integration workflow.

- [x] Automatically publish a matching PDF after creation and revision, transfer binary output from the isolated compiler, retain source on failure, and support /compile retry.

- [x] Respect explicit short page targets with a one-unit plan, prose budget, page count diagnostics and bounded optional compiler-assisted resizing; invalidate old page-target checkpoint plans.
- [x] Separate malformed optional symbolic extraction from actual arithmetic failures, retain grounded valid checks, and preserve otherwise valid source with visible warnings.

- [x] Persistent interactive math workspace with natural-language create/revise/answer routing, explicit @file references, active document context, version diffs, non-destructive undo and session resume.
- [x] Rich terminal interface, prompt history and local file/command completion, live Ollama streaming with genuine thinking/generating activity, elapsed time and model token statistics.
- [ ] Improve interactive document retrieval beyond the first source excerpt; evaluate terminal UX with live Gemma 4.

- [x] Revise an existing standalone .tex file from a natural-language instruction; preserve unrelated blocks and original file by default; optional explicit in-place edit.
- [x] Resume interrupted revisions automatically using source-content-bound checkpoints; re-audit the edited document and refresh generated consistency warnings.
- [x] Split oversized revision blocks at safe paragraph boundaries; reject indivisible oversized paragraphs.
- [x] Cross-platform advisory locks for matching generation checkpoints and referenced files.
- [x] Preamble/title/layout revision and bounded local literal body include flattening into a standalone revised copy.
- [ ] Support arbitrary multi-file projects, external assets and stale-checkpoint cleanup where needed.

- [x] Adaptive two-level planning: short solutions versus chapters and subsections.
- [x] Shared notation guide, bounded recent-context memory and unique reference labels.
- [x] Automatic draft, independent model critique/revision, bounded structural repair.
- [x] Automatic hidden checkpoints, resume by repeating the same prompt, atomic final output.
- [x] Structural checks for braces, math delimiters, environments and cross-references.
- [x] Unit tests for hierarchy, review/repair, interruption/resume and unchanged CLI.
- [ ] Run live Gemma 4 smoke tests on short problems, homework and long-form books; record exact model, runtime, memory and output.
- [x] Bounded recursive splitting after truncated unit responses, conservative prompt budget checks, and ordered label-safe assembly.
- [ ] Improve actual token estimation and split extremely large source prompts.
- [x] Optional isolated Docker compiler for creation, no network or host mounts, bounded source-local compiler repair and visible failure warnings.
- [x] Isolated compiler-assisted revision repair confined to selected blocks.
- [x] Add a real Docker compiler integration workflow with deterministic multilingual source fixtures.
- [x] Compile a live Gemma 4 calculus document under WSL2. Broader compilation
  coverage remains open for homework, long-form and multilingual model output.
- [ ] Evaluate mathematical correctness against a curated set of known solutions and proofs.

## P1 — Mathematical rigor

- [x] Add independent exact rational polynomial checks for identities, derivatives, antiderivatives, definite integrals, evaluations and candidate roots; structured extraction, no eval, repair and recheck on failure.
- [x] Extend exact checks to rational-function identities/derivatives, small matrix products, determinants, candidate linear solutions and inverses.
- [ ] Measure extraction coverage and fidelity against known answers; extend to other expression classes where justified.
- [x] Add grounded definitions/theorems/assumptions/notation ledger, relevant prior-unit retrieval, checkpoint persistence, and bounded cross-unit consistency audit with visible warnings.
- [x] Bounded targeted cross-unit repair with preserved labels and acceptance only after a better consistency audit.
- [ ] Improve audit coverage beyond overlapping subject-sorted batches.
- [x] Grounded model-assisted homework coverage audit and visible explicit proof-obligation warnings.
- [ ] Evaluate coverage recall, including solutions spread across several units.
- [x] Flag duplicate and unresolved citation keys; restrict generated bibliographies to user-provided sources and warn that entries are not independently authenticated.
- [x] Localized theorem/proof/front-matter labels for Turkish, German, French, Spanish, Portuguese, Russian and Greek; LuaLaTeX compiler with Unicode fonts.
- [ ] Evaluate multilingual typesetting with other scripts and live model output.

## P2 — Long document quality and efficiency

- [x] Curated benchmark suite spanning calculus, algebra, analysis, probability, geometry, optimization, mathematical ML, homework, long-form books and multilingual output; deterministic exact reference checks.
- [x] Developer-only benchmark runner records model calls, elapsed time, Ollama token/duration metrics, Python traced peak memory, loaded model memory snapshots, compilation results, and independent manual-review rubrics.
- [ ] Execute live benchmarks on actual Gemma 4 and complete independent rubric scoring.
- [ ] Introduce deeper planning where evaluation demonstrates two levels are insufficient.
- [ ] Compact long contexts, tune token allocation, and avoid unnecessary calls for trivial requests without sacrificing accuracy.
- [ ] Harden checkpoint validation, concurrent-run isolation and corruption recovery.
- [x] Cross-platform CI installation, CLI and unit tests on Linux, macOS and Windows (Python 3.9/3.12).
- [ ] Expand interruption tests to every generation phase and verify platform matrix results.

## Definition of done

Every supported scenario produces a usable, self-contained LaTeX document from one request.
Quality is measured with independently checked answers and compilation, not just model reviews
or mocked tests. Arbitrary theorem correctness cannot be guaranteed by this software.
Keep the CLI unchanged while improving internals.

## Ordered workspace roadmap

1. [x] Full terminal workspace: persistent Explorer, mouse/keyboard navigation, conversation, framed input, task status, model selection and platform file opening.
2. [x] Document intelligence: bounded section retrieval, exact source line ranges, multiple references, read-only comparison context and targeted revision previews. Live retrieval quality evaluation and arbitrary external assets remain open.
3. [x] Publication quality: classic/lecture/compact presets, short-document numbering, self-contained TikZ/PGFPlots, standalone bibliography diagnostics and overflow notices.
4. [x] Project intelligence: bounded workspace-local TEXMATICA.md conventions, explicit request precedence, style defaults, per-request snapshots, checkpoint identity and session/CLI opt-out.
5. [x] Intelligent generation modes: deterministic auto effort, fast/standard/deep/long review policies, session and CLI overrides, bounded long-form context and mode-bound checkpoints. Live performance benchmarking remains open.
6. [x] Model management: reported capabilities, configurable/capped context, measured throughput, loaded-model memory snapshot, optional separate reviewer and reviewer-bound checkpoints. Live hardware benchmarking and automatic hardware-based sizing remain open.

## Current workspace verification

- [x] Windows native picker and read-only import from the Google Drive Desktop
  `G:` drive exercised in WSL2. Automated tests cover the bounded Windows byte
  bridge, cancellation, UNC paths and conversion fallbacks.
- [x] Editable failed and successful request history, deterministic named
  section removal, and bounded exact duplicate-prose consolidation. Session
  history remains available if the previous active document has disappeared.
- [x] Live Gemma 4 revision smoke test changed an equation, added an example
  and removed a named section and its subsection. Each revision published a
  matching PDF and preserved prior versions. A separate document based on
  imported LaTeX applied the same changes, and detaching the imported TeX and
  PDF left both copies intact.
- [x] Full-screen path completion and post-operation Explorer refresh run off
  the UI thread. Live terminal latency measurements remain open.
- [x] WSL2 Bubblewrap compilation with TeX Live 2025, including LuaLaTeX Unicode,
  pdfLaTeX, PGFPlots and host-file isolation.
- [x] Real Docker compilation of multilingual documents, diagrams,
  bibliographies and PDF publication. Docker build context is limited to the
  compiler inputs.
- [x] Live `calculus-polynomial` benchmark on `gemma4:latest` produced an
  editable TeX file and a two-page pdfLaTeX PDF. The result was checked against
  the reference antiderivative and both bounds. After tightening the prompts
  and normalizing bare solution labels, this case used one unit and four model
  calls in 40 seconds. The first run used five units and 43 calls in 414 seconds
  and failed compilation.
- [ ] Improve detection of headings repeated by the model inside generated
  units and measure exact-check extraction coverage. The successful calculus
  run repeated its section title and skipped one unreliable extraction.
- [ ] Expand live revision and repetition evaluation to long documents,
  both installed models, and multilingual homework.

## Ordered future roadmap

1. [x] Local vision for PNG/JPEG screenshots and handwritten exercises,
   scanned PDF pages, and Windows clipboard images. The selected local Ollama
   model transcribes visual sources and retrieval identifies those excerpts.
   Live WSL2 tests covered PNG-to-LaTeX/PDF and solving a selected scanned page.
   A handwritten-style JPEG test preserved the arithmetic and read a
   lowercase variable as uppercase. Broader handwriting benchmarks,
   source-grounded homework coverage, and a native clipboard round trip remain open.
2. [ ] Safe SymPy integration and broader exact symbolic verification.
3. [ ] Mathematical planning, tool execution, verification and bounded correction.
4. [ ] Local mathematical knowledge base with semantic retrieval and source citations.
5. [ ] Homework assistance with exercise-level coverage tracking and evaluation.
6. [ ] Advanced terminal interaction and mathematical rendering.
7. [ ] Performance and context optimization.
8. [ ] Live mathematical benchmarks and production reliability.
