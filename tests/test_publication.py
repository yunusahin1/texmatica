import json
import unittest
from unittest.mock import Mock
import main
from publication import choose_style, diagram_preamble, layout_notices
from quality import bibliography_issues
from retrieval import CONTEXT_MARKER

PLAN={"title":"Mathematical notes","kind":"notes","notation":"",
      "sections":[{"title":"Definitions","scope":"Test","subsections":[]}]}

class PublicationTests(unittest.TestCase):
    def test_style_selection_and_short_counter(self):
        self.assertEqual(choose_style("",PLAN),"lecture")
        self.assertEqual(choose_style("style: classic",PLAN),"classic")
        self.assertEqual(choose_style("Create notes"+CONTEXT_MARKER+"style: compact",PLAN),"lecture")
        plan=dict(PLAN,target_pages=1,publication_style="compact")
        result=main.assemble(plan,[r"\begin{theorem} $x=x$. \end{theorem}"])
        self.assertIn(r"\newtheorem{theorem}{Theorem}",result)
        self.assertNotIn(r"{Theorem}[section]",result)
        self.assertIn(r"\renewcommand{\maketitle}",result)
        self.assertIn(r"\usepackage{microtype}",result)
    def test_classic_and_lecture_styles(self):
        lecture=main.assemble(PLAN,["Math."])
        classic=main.assemble(dict(PLAN,publication_style="classic"),["Math."])
        self.assertIn(r"\theoremstyle{tmplain}",lecture)
        self.assertNotIn(r"\theoremstyle{tmplain}",classic)
        self.assertNotIn(r"\usepackage{tikz}",classic)
    def test_inline_plot_and_no_external_files(self):
        body=r"\begin{tikzpicture}\begin{axis}\addplot {x^2};\end{axis}\end{tikzpicture}"
        self.assertEqual(main.lint_body(main.clean_body(body)),[])
        source=main.assemble(PLAN,[body])
        self.assertIn(r"\usepackage{pgfplots}",source)
        self.assertLess(source.index(r"\usepackage{pgfplots}"),source.index(r"\usepackage[hidelinks]{hyperref}"))
        for unsafe in (r"\tikzexternalize",r"\addplot table {data.dat};",r"\addplot shell {echo hi};"):
            with self.assertRaises(main.GenerationError):
                main.clean_body(unsafe)
    def test_bibliography_and_layout(self):
        body=r"\citet{book}\begin{thebibliography}{9}\bibitem{book} Supplied reference.\end{thebibliography}"
        self.assertIn(r"\usepackage[numbers,sort&compress]{natbib}",main.assemble(PLAN,[body]))
        self.assertTrue(any("Multiple bibliography" in i["message"] for i in bibliography_issues(body+body)))
        self.assertEqual(layout_notices(r"Overfull \hbox (1.5pt too wide)"),[])
        self.assertIn("20.5 pt",layout_notices(r"Overfull \hbox (20.5pt too wide)")[0])
    def test_planner_stores_style(self):
        ai=Mock()
        ai.generate.return_value=json.dumps(PLAN)
        plan=main.create_plan(ai,"Create notes, style: classic")
        self.assertEqual(plan["publication_style"],"classic")

if __name__=="__main__":
    unittest.main()
