import os
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from texcheck import docker_available, compile_source, publish_pdf
import main

@unittest.skipUnless(os.getenv("TUTORIAL_RUN_TEX_TEST")=="1","optional Docker integration")
class CompilerIntegration(unittest.TestCase):
    def setUp(self):
        self.assertTrue(docker_available(),"Build the isolated compiler image first.")
        compiler = patch("texcheck.local_available", return_value=False)
        compiler.start()
        self.addCleanup(compiler.stop)

    def test_generated_structure(self):
        for language,title,body in [
            ("en","Analysis",r"\begin{theorem} If $x>0$, then $x^2>0$. \end{theorem}\begin{proof} Multiply by $x>0$. \end{proof}"),
            ("tr","Olasılık ve ölçü","Türkçe matematik: ölçü, örnek, çözüm, eşitsizlik."),
            ("ru","Линейная алгебра",r"Матрица $A$ имеет определитель $1$."),
        ]:
            with self.subTest(language=language):
                plan={"title":title,"kind":"book","language":language,"notation":"",
                      "sections":[{"title":title,"scope":"Test","subsections":[]}]}
                result=compile_source(main.assemble(plan,[body]))
                self.assertTrue(result["ok"],result["log"])
                self.assertTrue(result["pdf"].startswith(b"%PDF-"))
                self.assertTrue(result["pdf"].rstrip().endswith(b"%%EOF"))

    def test_publication_diagram_and_bibliography(self):
        plan={"title":"Quadratic functions","kind":"notes","language":"en","notation":"",
              "publication_style":"lecture","sections":[{"title":"Graphs","scope":"Test","subsections":[]}]}
        body=r"""
\begin{definition} A quadratic function has degree two. \end{definition}
\begin{theorem} $x^2\geq 0$ for all real $x$. \end{theorem}
\begin{proof} A square is nonnegative. \end{proof}
\begin{center}
\begin{tikzpicture}
\begin{axis}[width=0.65\linewidth,height=5cm,xlabel={$x$},ylabel={$y$},domain=-2:2,samples=41]
\addplot[blue,thick] {x^2};
\end{axis}
\end{tikzpicture}
\end{center}
A supplied reference is cited here \cite{fixture}.
\begin{thebibliography}{9}
\bibitem{fixture} Supplied integration-test reference.
\end{thebibliography}
"""
        result=compile_source(main.assemble(plan,[body]))
        self.assertTrue(result["ok"],result["log"])
        self.assertTrue(result["pdf"].startswith(b"%PDF-"))

    def test_publish_real_pdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "math notes.tex"
            source.write_text(r"\documentclass{article}\begin{document}$x^2=4$\end{document}", encoding="utf-8")
            pdf = publish_pdf(source)
            self.assertEqual(pdf, source.with_suffix(".pdf"))
            self.assertTrue(pdf.read_bytes().startswith(b"%PDF-"))

    def test_invalid_command_fails(self):
        result=compile_source(r"\documentclass{article}\begin{document}\thiscommanddoesnotexist\end{document}")
        self.assertFalse(result["ok"])

if __name__=="__main__":
    unittest.main()
