# Roadmap: mathematics-first LaTeX author

## Non-negotiable requirements

- One natural-language request, no mandatory flags, questions, menus or manual planning.
- Gemma 4 via local Ollama, pip installation, one standalone editable .tex result.
- No unrelated tutorial modes, web UI, databases, or orchestration frameworks.
- Never imply AI-reviewed mathematics is formally verified; never execute untrusted TeX on the host.

## P0 — Reliability and quality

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
- [ ] Validate actual compilation with representative generated documents.
- [ ] Evaluate mathematical correctness against a curated set of known solutions and proofs.

## P1 — Mathematical rigor

- [x] Add independent exact rational polynomial checks for identities, derivatives, antiderivatives, definite integrals, evaluations and candidate roots; structured extraction, no eval, repair and recheck on failure.
- [x] Extend exact checks to rational-function identities/derivatives, small matrix products, determinants, candidate linear solutions and inverses.
- [ ] Measure extraction coverage and fidelity against known answers; extend to other expression classes where justified.
- [x] Add grounded definitions/theorems/assumptions/notation ledger, relevant prior-unit retrieval, checkpoint persistence, and bounded cross-unit consistency audit with visible warnings.
- [ ] Improve audit coverage beyond overlapping subject-sorted batches; add targeted cross-unit repair and revalidation when contradictions are flagged.
- [ ] Detect missing homework questions and unresolved proof obligations; explicitly mark unverifiable results.
- [ ] Improve reference integrity; do not fabricate bibliographic entries.
- [ ] Support multilingual theorem titles and Unicode text with a documented engine strategy.

## P2 — Long document quality and efficiency

- [ ] Build a benchmark suite spanning calculus, algebra, analysis, probability, geometry, optimization and mathematical ML.
- [ ] Measure compile success, correctness, scope coverage, notation consistency, latency and context usage.
- [ ] Introduce deeper planning where evaluation demonstrates two levels are insufficient.
- [ ] Compact long contexts, tune token allocation, and avoid unnecessary calls for trivial requests without sacrificing accuracy.
- [ ] Harden checkpoint validation, concurrent-run isolation and corruption recovery.
- [ ] Test interruption during every generation phase and add cross-platform installation checks.

## Definition of done

Every supported scenario produces a usable, self-contained LaTeX document from one request.
Quality is measured with independently checked answers and compilation, not just model reviews
or mocked tests. Arbitrary theorem correctness cannot be guaranteed by this software.
Keep the CLI unchanged while improving internals.
