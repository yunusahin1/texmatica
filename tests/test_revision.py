import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import main
from revision import (RevisionError, split_document, split_blocks, parse_reference,
                      revise_document, clear_old_audit)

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

    def test_revision_discards_verbatim_copy_of_unselected_neighbor(self):
        _,body,_=split_document(SOURCE)
        _,target,neighbor=split_blocks(body)
        revised_target=target["text"].replace("is $x$", "is $2x$")
        ai=Mock()
        ai.generate.return_value='{"ids":[1]}'
        review=Mock(return_value=(neighbor["text"]+revised_target,["deriv"]))
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"math.tex"
            source.write_bytes(SOURCE.replace("\n","\r\n").encode("utf-8"))
            output=revise_document(ai,source,"Correct the derivative only",review,main.atomic_write)
            self.assertEqual(output.read_text(encoding="utf-8"),SOURCE.replace("is $x$", "is $2x$"))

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

    def test_resume_completed_revision_blocks(self):
        ai = Mock(model="gemma4", url="http://localhost:11434", context=16384, tokens=8192)
        ai.generate.return_value = '{"ids":[1,2]}'
        first = r"\section{Derivatives} Improved. \label{deriv}"
        second = r"\section{Integrals} Improved too. See \ref{deriv}."
        review = Mock(side_effect=[(first, ["deriv"]), main.GenerationError("offline")])
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "math.tex"
            source.write_text(SOURCE)
            with self.assertRaises(main.GenerationError):
                revise_document(ai, source, "Improve all", review, main.atomic_write)
            self.assertEqual(source.read_text(), SOURCE)
            self.assertEqual(len(list((source.parent / ".tutorial-cache").glob("*.json"))), 1)
            review.reset_mock(side_effect=True)
            review.side_effect = [(second, [])]
            result = revise_document(ai, source, "Improve all", review, main.atomic_write,
                                     validate=main.validate_revision_checkpoint)
            self.assertEqual(review.call_count, 1)
            self.assertEqual(ai.generate.call_count, 1)
            self.assertIn(first, result.read_text())
            self.assertIn(second, result.read_text())
            self.assertEqual(list((source.parent / ".tutorial-cache").glob("*.json")), [])

    def test_changed_source_invalidates_resume(self):
        ai = Mock(model="gemma4", url="local", context=16384, tokens=8192)
        ai.generate.return_value = '{"ids":[1,2]}'
        first = r"\section{Derivatives} Improved. \label{deriv}"
        second = r"\section{Integrals} Improved. See \ref{deriv}."
        review = Mock(side_effect=[(first, ["deriv"]), main.GenerationError("offline")])
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "math.tex"
            source.write_text(SOURCE)
            with self.assertRaises(main.GenerationError):
                revise_document(ai, source, "Improve all", review, main.atomic_write)
            source.write_text(SOURCE.replace("This section stays", "This changed section stays"))
            review.reset_mock(side_effect=True)
            review.side_effect = [(first, ["deriv"]), (second, [])]
            revise_document(ai, source, "Improve all", review, main.atomic_write)
            self.assertEqual(review.call_count, 2)
            self.assertEqual(ai.generate.call_count, 2)

    def test_audit_refreshes_only_generated_comments(self):
        ai = Mock()
        ai.generate.return_value = '{"ids":[1]}'
        old = "% Mathematical consistency review: potential issues; verify manually.\n% Units 1, 2: old problem\n"
        fresh = "% Mathematical consistency review: potential issues; verify manually.\n% Units 1, 2: new problem\n"
        review = Mock(return_value=(r"\section{Derivatives} Improved. \label{deriv}", ["deriv"]))
        audit = Mock(return_value=fresh)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "math.tex"
            source.write_text(old + "% My own comment\n" + SOURCE)
            result = revise_document(ai, source, "Improve", review, main.atomic_write, audit=audit)
            text = result.read_text()
            self.assertTrue(text.startswith(fresh + "% My own comment\n"))
            self.assertNotIn("old problem", text)
            self.assertIn("Improved.", audit.call_args.args[1][1]["text"])
            self.assertEqual(source.read_text(), old + "% My own comment\n" + SOURCE)
        self.assertEqual(clear_old_audit("% Ordinary comment\n"), "% Ordinary comment\n")

    def test_audit_revision_grounded_in_updated_blocks(self):
        ai = Mock()
        a = "A norm is nonnegative."
        b = "A norm can be negative."
        def record(text):
            return json.dumps({"entries":[{"kind":"definition","subject":"norm","evidence":text}]})
        ai.generate.side_effect = [record(a), record(b), json.dumps({"issues":[
            {"left":"u1e1","right":"u2e1","message":"Inconsistent norm."}]})]
        comments = main.audit_revision(ai, [{"id":0,"text":a},{"id":1,"text":b}])
        self.assertIn("Inconsistent norm.", comments)

if __name__ == "__main__":
    unittest.main()
