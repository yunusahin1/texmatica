import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import main

PLAN = {"title": "Linear algebra & proofs", "kind": "book", "notation": "V is a vector space.",
        "sections": [
            {"title": "Vector spaces", "scope": "Definitions", "subsections": [
                {"title": "Axioms", "scope": "Vector space axioms"},
                {"title": "Examples", "scope": "Examples of vector spaces"}]},
            {"title": "Bases", "scope": "Proofs", "subsections": []}
        ]}
BODIES = [r"Let $V$ be a vector space. \label{s1:space}",
          r"See \ref{s1:space}. Example: $\mathbb{R}^2$.",
          r"\begin{proof} A finite basis spans $V$. \end{proof}"]

def fake_ai(responses):
    ai = Mock(model="gemma4:latest", url="http://localhost:11434/api/generate",
              context=16384, tokens=8192)
    ai.generate.side_effect = responses
    return ai

class MathDocumentTests(unittest.TestCase):
    def test_compact_book_keeps_each_chapter_scope_together(self):
        ai=fake_ai([json.dumps(PLAN)])
        plan=main.create_plan(ai,"Write a compact book on linear algebra.")
        self.assertEqual(len(main.units(plan)),2)
        self.assertIn("Definitions",plan["sections"][0]["scope"])
        self.assertIn("Examples of vector spaces",plan["sections"][0]["scope"])

    def test_proof_transitions_do_not_use_sectioning_inside_the_list(self):
        text=(r"\paragraph{Setup}\begin{proof}\subsection*{Step}"+"\n"
              r"Body.\end{proof}\paragraph{After}")
        fixed=main.proof_headings_as_text(text)
        self.assertIn(r"\begin{proof}\par\noindent\textbf{Step}\par",fixed)
        self.assertIn(r"\end{proof}\paragraph{After}",fixed)

    def test_generated_displays_with_labels_are_numbered(self):
        source=(r"\begin{align*}x &= 2\label{s1:x}\end{align*}"
                r"\begin{equation*}y=3\end{equation*}"
                r"\begin{equation*}z=4\tag{A}\label{s1:z}\end{equation*}")
        fixed=main.number_labelled_displays(source)
        self.assertIn(r"\begin{align}x &= 2\label{s1:x}\end{align}",fixed)
        self.assertIn(r"\begin{equation*}y=3\end{equation*}",fixed)
        self.assertIn(r"\begin{equation*}z=4\tag{A}\label{s1:z}\end{equation*}",fixed)

    def test_assembly_keeps_one_matching_leading_heading_and_label(self):
        plan={"title":"Proof","kind":"notes","notation":"",
              "sections":[{"title":"Example","scope":"An example","subsections":[]}]}
        source=main.assemble(plan,[r"\section{Example}\label{s1:example} A fact."])
        self.assertEqual(source.count(r"\section{Example}"),1)
        self.assertIn(r"\section{Example}\label{s1:example}",source)

    @patch("main.compiler_available",return_value=False)
    @patch("main.publish_pdf")
    def test_hierarchical_document_and_context(self,publish,available):
        ai = fake_ai([json.dumps(PLAN)] + [v for body in BODIES for v in (body, body, '{"claims": []}', '{"entries": []}')])
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "documents"
            path = main.generate_document(ai, "Write a book", directory)
            self.assertEqual(list(directory.iterdir()), [path])
            self.assertEqual(list((Path(tmp) / ".tutorial-cache").iterdir()), [])
            source = path.read_text(encoding="utf-8")
            self.assertIn(r"\documentclass[11pt,a4paper]{book}", source)
            self.assertIn(r"\chapter{Vector spaces}", source)
            self.assertIn(r"\section{Axioms}", source)
            self.assertIn(r"\section{Examples}", source)
            self.assertIn(r"\title{Linear algebra \& proofs}", source)
            self.assertEqual(source.count(r"\end{document}"), 1)
            self.assertEqual(ai.generate.call_count, 13)
            self.assertIn("V is a vector space.", ai.generate.call_args_list[5].args[0])
            self.assertIn("s1:space", ai.generate.call_args_list[5].args[0])
            self.assertIn("Independently review", ai.generate.call_args_list[2].args[0])

    def test_automatic_resume(self):
        ai = fake_ai([json.dumps(PLAN), BODIES[0], BODIES[0], '{"claims": []}', '{"entries": []}', main.GenerationError("offline")])
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "documents"
            with self.assertRaises(main.GenerationError):
                main.generate_document(ai, "Write a book", directory)
            self.assertFalse(directory.exists())
            ai.generate.reset_mock(side_effect=True)
            ai.generate.side_effect = [v for body in BODIES[1:] for v in (body, body, '{"claims": []}', '{"entries": []}')]
            path = main.generate_document(ai, "Write a book", directory)
            self.assertEqual(ai.generate.call_count, 8)
            self.assertIn(BODIES[0], path.read_text(encoding="utf-8"))

    def test_review_repair(self):
        ai = fake_ai(["draft", r"\begin{proof} unclosed", r"\begin{proof} fixed \end{proof}", '{"claims": []}'])
        body, labels = main.reviewed_unit(ai, "prompt", "s1:", [])
        self.assertIn("fixed", body)
        self.assertEqual(labels, [])
        self.assertIn("Unclosed environment", ai.generate.call_args_list[-2].args[0])

    def test_bad_plan(self):
        with self.assertRaises(main.GenerationError):
            main.validate_plan({"title": "x", "kind": "book", "sections": ["bad"]})

    def test_raw_latex(self):
        fence = chr(96) * 3
        self.assertEqual(main.clean_body(fence + "latex\n$x$\n" + fence), "$x$")
        with self.assertRaises(main.GenerationError):
            main.clean_body(r"\input{secret}")

    def test_solution_environment_drops_bare_label_argument(self):
        body=r"\begin{solution}[s1:problem_statement]\label{s1:solution} $2+2=4$.\end{solution}"
        source=main.assemble(PLAN,[body])
        self.assertIn(r"\begin{solution}\label{s1:solution}",source)
        self.assertNotIn("[s1:problem_statement]",source)

    def test_lint(self):
        valid = r"\begin{align} x&=1 \end{align} \(x^2\) \{ \% \label{s1:x}"
        self.assertEqual(main.lint_body(valid, "s1:"), ["s1:x"])
        self.assertEqual(main.lint_body("% unmatched {\n$x$"), [])
        for bad in [r"\begin{proof}\end{lemma}", "{x", "$x", r"\ref{missing}",
                    r"\label{s1:x}\label{s1:x}", r"\begin{unknown}\end{unknown}",
                    r"\label{wrong}", r"\def\a{b}"]:
            with self.subTest(bad=bad), self.assertRaises(main.GenerationError):
                main.lint_body(bad, "s1:")

    @patch("main.requests.post")
    def test_gemma(self, post):
        response = post.return_value
        response.json.return_value = {"response": "answer", "thinking": "reasoning",
                                      "done": True, "done_reason": "stop"}
        ai = main.Ollama("gemma4:latest", "localhost:11434")
        self.assertEqual(ai.generate("prompt", {"type": "object"}), "answer")
        self.assertEqual(post.call_args.kwargs["json"]["model"], "gemma4:latest")
        self.assertEqual(post.call_args.kwargs["json"]["format"], {"type": "object"})
        response.json.return_value["done_reason"] = "length"
        with self.assertRaises(main.GenerationError):
            ai.generate("prompt")

    @patch("main.Workspace")
    @patch("sys.stdin.isatty", return_value=True)
    def test_interactive(self, isatty, workspace):
        workspace.return_value.run.return_value = 0
        self.assertEqual(main.main([]), 0)
        workspace.return_value.run.assert_called_once_with(resume=False)

    @patch("main.generate_document", return_value=Path("documents/test.tex"))
    def test_argument(self, generate):
        self.assertEqual(main.main(["Solve", "x=2"]), 0)
        self.assertEqual(generate.call_args.args[1], "Solve x=2")

    @patch("main.generate_document", return_value=Path("documents/test.tex"))
    @patch("sys.stdin", new_callable=io.StringIO)
    def test_stdin(self, stdin, generate):
        stdin.write("Solve these problems:\n1. x=2\n2. y=3")
        stdin.seek(0)
        self.assertEqual(main.main([]), 0)
        self.assertIn("\n2. y=3", generate.call_args.args[1])

if __name__ == "__main__":
    unittest.main()
