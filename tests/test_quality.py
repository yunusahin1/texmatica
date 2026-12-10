import json
import unittest
from unittest.mock import Mock, patch
import main
from quality import homework_coverage, bibliography_issues, QualityError, unresolved_obligations

class QualityTests(unittest.TestCase):
    def test_explicit_script_request_overrides_an_omitted_plan_language(self):
        plan={"title":"Calculus","kind":"notes","notation":"",
              "sections":[{"title":"Derivative","scope":"Example","subsections":[]}]}
        ai=Mock()
        ai.generate.return_value=json.dumps(plan)
        for request, language in (("请用中文写一页讲义","zh"),("اكتب نصا باللغة العربية","ar")):
            with self.subTest(language=language):
                selected=main.create_plan(ai,request)
                self.assertEqual(selected["language"],language)
                self.assertIn(r"\babelfont",main.assemble(selected,["Body."]))

    def test_reference_exercise_answered_across_units(self):
        ai=Mock()
        exercise="Exercise 1. Give the derivative and stationary point of x^2."
        first="The derivative is 2x."
        second="The derivative vanishes at x=0."
        ai.generate.side_effect=[
            json.dumps({"tasks":[exercise]}),
            '{"covered":[]}',
            '{"covered":[]}',
            json.dumps({"covered":[{"id":0,"evidence":[{"unit":1,"quote":first},
                                                          {"unit":2,"quote":second}]}]}),
        ]
        self.assertEqual(homework_coverage(ai,"Solve the homework.",[first,second],references=exercise),[])
        self.assertIn(exercise,ai.generate.call_args_list[0].args[0])

    def test_homework_coverage(self):
        ai=Mock()
        ai.generate.side_effect=[json.dumps({"tasks":["Find x","Find y"]}),
                                 json.dumps({"covered":[{"id":0,"evidence":"x=2"}]})]
        result=homework_coverage(ai,"Find x. Find y.",["The solution is x=2."])
        self.assertEqual(len(result),1)
        self.assertIn("Find y",result[0]["message"])

    def test_coverage_requires_grounding(self):
        ai=Mock()
        ai.generate.side_effect=['{"tasks":["Find x"]}','{"covered":[{"id":0,"evidence":"invented"}]}']
        with self.assertRaises(QualityError):
            homework_coverage(ai,"Find x",["x=2"])

    def test_bibliography_and_proof_warnings(self):
        self.assertIn("missing",bibliography_issues(r"\cite{missing}")[0]["message"])
        self.assertEqual(bibliography_issues("% "+r"\cite{missing}"),[])
        issues=bibliography_issues(r"\cite{one}\bibitem{one} Text")
        self.assertEqual(len(issues),1)
        self.assertIn("authenticated",issues[0]["message"])
        self.assertEqual(len(unresolved_obligations([{"kind":"obligation","unit":2,"evidence":"Proof incomplete"}])),1)

    def test_localized_turkish_book(self):
        plan={"title":"Analiz","kind":"book","language":"tr","notation":"",
              "sections":[{"title":"Limit","scope":"Limits","subsections":[]}]}
        result=main.assemble(plan,["Metin."])
        self.assertIn(r"\newtheorem{theorem}{Teorem}[chapter]",result)
        self.assertIn(r"\renewcommand{\proofname}{İspat}",result)
        self.assertIn(r"\usepackage{iftex}",result)

    @patch("main.reviewed_unit",return_value=("A norm is nonnegative.",[]))
    @patch("main.collect_ledger",return_value=[])
    @patch("main.final_audit",return_value=[])
    def test_bounded_consistency_repair(self,audit,ledger,review):
        plan={"title":"Norm","kind":"notes","notation":"",
              "sections":[{"title":"A","scope":"A","subsections":[]},
                          {"title":"B","scope":"B","subsections":[]}]}
        entries=[{"id":"u1e1","unit":1,"subject":"norm","evidence":"nonnegative"},
                 {"id":"u2e1","unit":2,"subject":"norm","evidence":"negative"}]
        issues=[{"left":"u1e1","right":"u2e1","units":[1,2],"message":"Conflict"}]
        bodies,_,remaining=main.repair_consistency(Mock(),"Explain norms",plan,["A norm is nonnegative.","A norm can be negative."],entries,issues)
        self.assertEqual(bodies,["A norm is nonnegative."]*2)
        self.assertEqual(remaining,[])

if __name__=="__main__":
    unittest.main()
