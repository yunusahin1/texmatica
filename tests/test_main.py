import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import main

PLAN = {"title": "Linear algebra & proofs", "kind": "book",
        "sections": [{"title": "Vector spaces", "scope": "Definitions"},
                     {"title": "Bases", "scope": "Proofs"}]}

class MathDocumentTests(unittest.TestCase):
    def test_one_document(self):
        ai = Mock()
        ai.generate.side_effect = [
            json.dumps(PLAN), r"Let $V$ be a vector space.",
            r"\begin{proof} Trivial. \end{proof}"
        ]
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "documents"
            path = main.generate_document(ai, "Write a book", directory)
            self.assertEqual(list(directory.iterdir()), [path])
            source = path.read_text(encoding="utf-8")
            self.assertIn(r"\documentclass[11pt,a4paper]{book}", source)
            self.assertIn(r"\chapter{Vector spaces}", source)
            self.assertIn(r"\title{Linear algebra \& proofs}", source)
            self.assertEqual(source.count(r"\end{document}"), 1)

    def test_bad_plan(self):
        with self.assertRaises(main.GenerationError):
            main.validate_plan({"title": "x", "kind": "book", "sections": ["bad"]}, 4)

    def test_raw_latex(self):
        fence = chr(96) * 3
        self.assertEqual(main.clean_body(fence + "latex\n$x$\n" + fence), "$x$")
        with self.assertRaises(main.GenerationError):
            main.clean_body(r"\input{secret}")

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

    @patch("main.generate_document", return_value=Path("documents/test.tex"))
    @patch("builtins.input", return_value="Explain Taylor series")
    @patch("sys.stdin.isatty", return_value=True)
    def test_interactive(self, isatty, prompt, generate):
        self.assertEqual(main.main([]), 0)
        self.assertEqual(generate.call_args.args[1], "Explain Taylor series")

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
