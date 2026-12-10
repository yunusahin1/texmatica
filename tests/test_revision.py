import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import main
from revision import (RevisionError, split_document, split_blocks, parse_reference,
                      revise_document)

SOURCE = r"""\documentclass{article}
\usepackage{amsmath}
\begin{document}
\section{Derivatives}
The derivative of $x^2$ is $x$. \label{deriv}
\section{Integrals}
See \ref{deriv}. This section stays exactly the same.
\end{document}
"""

class RevisionTests(unittest.TestCase):
    def test_partition_preserves_source(self):
        prefix, body, suffix = split_document(SOURCE)
        blocks = split_blocks(body)
        self.assertEqual(prefix + "".join(b["text"] for b in blocks) + suffix, SOURCE)
        self.assertEqual([b["title"] for b in blocks[1:]], ["Derivatives", "Integrals"])

    def test_heading_inside_environment_not_split(self):
        body = r"\section{First}\begin{proof}\section{Nested}\end{proof}\section{Next}"
        self.assertEqual(len(split_blocks(body)), 2)

    def test_reference_parser(self):
        path, prompt = parse_reference('@\"my notes/math.tex\" Add examples to $x^2$.')
        self.assertEqual(path, Path("my notes/math.tex"))
        self.assertEqual(prompt, "Add examples to $x^2$.")
        self.assertEqual(parse_reference("Create notes"), (None, "Create notes"))

    def test_targeted_revision_preserves_original_and_unrelated_section(self):
        ai = Mock()
        ai.generate.return_value = '{"ids":[1]}'
        replacement = r"\section{Derivatives}" + "\n" + r"The derivative of $x^2$ is $2x$. \label{deriv}"
        review = Mock(return_value=(replacement, ["deriv"]))
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "math.tex"
            source.write_text(SOURCE)
            output = revise_document(ai, source, "Correct the derivative", review, main.atomic_write)
            self.assertNotEqual(output, source)
            self.assertEqual(source.read_text(), SOURCE)
            revised = output.read_text()
            self.assertIn(r"The derivative of $x^2$ is $2x$.", revised)
            self.assertIn(r"\section{Integrals}" + "\n" + r"See \ref{deriv}. This section stays exactly the same.", revised)
            self.assertIn("Original block:", review.call_args.args[1])
            self.assertEqual(review.call_count, 1)

    def test_in_place_and_reference_failure(self):
        ai = Mock()
        ai.generate.return_value = '{"ids":[1]}'
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "math.tex"
            source.write_text(SOURCE)
            invalid = Mock(return_value=("No label.", []))
            with self.assertRaises(RevisionError):
                revise_document(ai, source, "Improve", invalid, main.atomic_write, True)
            self.assertEqual(source.read_text(), SOURCE)
            valid = Mock(return_value=(r"\section{Derivatives} Improved. \label{deriv}", ["deriv"]))
            self.assertEqual(revise_document(ai, source, "Improve", valid, main.atomic_write, True), source)
            self.assertIn("Improved.", source.read_text())

    def test_missing_file(self):
        with self.assertRaises(RevisionError):
            revise_document(Mock(), Path("absent.tex"), "Revise", Mock(), Mock())

    @patch("main.revise_document", return_value=Path("new.tex"))
    def test_cli_reference(self, revise):
        self.assertEqual(main.main(["--file", "my notes.tex", "Add examples"]), 0)
        self.assertEqual(revise.call_args.args[1:3], (Path("my notes.tex"), "Add examples"))
        self.assertEqual(main.main(["@my notes.tex", "Add proofs", "--in-place"]), 0)
        self.assertEqual(revise.call_args.args[1:3], (Path("my notes.tex"), "Add proofs"))
        self.assertTrue(revise.call_args.args[-1])

if __name__ == "__main__":
    unittest.main()
