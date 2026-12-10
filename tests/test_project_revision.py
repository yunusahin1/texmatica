import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
import main
from revision import revise_document, RevisionError, expand_local_inputs

class ProjectRevisionTests(unittest.TestCase):
    def test_flatten_preamble_input_without_modifying_project(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            source=root/"paper.tex"
            source.write_text(r"\documentclass{article}\input{packages}\begin{document}\section{Example} Old.\end{document}",encoding="utf-8")
            packages=root/"packages.tex"
            packages.write_text(r"\usepackage{amsmath}",encoding="utf-8")
            ai=Mock()
            ai.generate.return_value='{"ids":[0]}'
            review=Mock(return_value=(r"\section{Example} Updated.",[]))
            output=revise_document(ai,source,"Update the example",review,main.atomic_write)
            self.assertIn(r"\usepackage{amsmath}",output.read_text(encoding="utf-8"))
            self.assertNotIn(r"\input",output.read_text(encoding="utf-8"))
            self.assertIn(r"\input{packages}",source.read_text(encoding="utf-8"))

    def test_preamble_edit_preserves_body(self):
        original = "\\documentclass{article}\n\\title{Old}\n\\begin{document}\nBody.\n\\end{document}\n"
        ai = Mock()
        ai.generate.side_effect = ['{"ids":[-1]}', "\\documentclass{article}\n\\title{New}"]
        review = Mock()
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"paper.tex"
            path.write_text(original)
            out=revise_document(ai,path,"Change title to New",review,main.atomic_write)
            self.assertIn(r"\title{New}",out.read_text())
            self.assertIn("\nBody.\n",out.read_text())
            self.assertEqual(path.read_text(),original)
            review.assert_not_called()

    def test_flatten_nested_project_preserves_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"a.tex").write_text(r"\section{First} Original. \input{b}")
            (root/"b.tex").write_text("Nested text.")
            source=root/"book.tex"
            original=r"\documentclass{book}\begin{document}\input{a}\end{document}"
            source.write_text(original)
            ai=Mock()
            ai.generate.return_value='{"ids":[1]}'
            review=Mock(return_value=(r"\section{First} Revised. Nested text.",[]))
            out=revise_document(ai,source,"Revise First",review,main.atomic_write)
            self.assertIn("Revised. Nested text.",out.read_text())
            self.assertNotIn(r"\input",out.read_text())
            self.assertEqual(source.read_text(),original)
            self.assertIn("Original.",(root/"a.tex").read_text())
            with self.assertRaises(RevisionError):
                revise_document(ai,source,"Revise",review,main.atomic_write,True)

    def test_reject_path_escape_and_cycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"a.tex").write_text(r"\input{a}")
            for source in [r"\input{../secret}",r"\input{a}",r"\input{/etc/passwd}"]:
                with self.subTest(source=source),self.assertRaises(RevisionError):
                    expand_local_inputs(source,root)

if __name__=="__main__":
    unittest.main()
