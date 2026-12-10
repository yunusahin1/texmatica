import os
import unittest
from texcheck import available, compile_source
import main

@unittest.skipUnless(os.getenv("TUTORIAL_RUN_TEX_TEST")=="1","optional Docker integration")
class CompilerIntegration(unittest.TestCase):
    def test_generated_structure(self):
        self.assertTrue(available(),"Build the isolated compiler image first.")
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

    def test_invalid_command_fails(self):
        result=compile_source(r"\documentclass{article}\begin{document}\thiscommanddoesnotexist\end{document}")
        self.assertFalse(result["ok"])

if __name__=="__main__":
    unittest.main()
