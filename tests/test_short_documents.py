import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import main
from symbolic import inspect_claims

PLAN = {"title":"Diophantine m-tuples","kind":"notes","notation":"positive integers",
        "sections":[{"title":f"Topic {i}","scope":"Explain briefly","subsections":[]} for i in range(9)]}

def claim(evidence, result):
    return {"operation":"value","p":["3"],"q":["0"],"a":"0","b":"0",
            "result":result,"evidence":evidence}

class ShortDocumentTests(unittest.TestCase):
    def test_page_request(self):
        for text in ["create diophantine m-tuples document with 2 page.",
                     "Write a two-page article", "2 sayfa matematik"]:
            self.assertEqual(main.requested_pages(text),2)
        self.assertIsNone(main.requested_pages("Explain exercise on page 2"))

    def test_short_plan_even_if_model_overplans(self):
        ai=Mock()
        ai.generate.return_value=json.dumps(PLAN)
        plan=main.create_plan(ai,"create diophantine m-tuples document with 2 page.")
        self.assertEqual(len(main.units(plan)),1)
        self.assertEqual(plan["target_pages"],2)
        self.assertEqual(ai.generate.call_args.args[1]["properties"]["sections"]["maxItems"],1)
        self.assertIn("ENTIRE document should fit about 2",main.section_prompt("test",plan,0,""))
        source=main.assemble(plan,["Compact body."])
        self.assertNotIn(r"\tableofcontents",source)
        self.assertNotIn(r"\section{Diophantine m-tuples}",source)

    def test_bad_extraction_does_not_rewrite_document(self):
        ai=Mock()
        body=r"A Diophantine tuple has $ab+1$ a square."
        ai.generate.side_effect=[body,body,json.dumps({"claims":[claim("not in body","999")]})]
        revised,labels=main.reviewed_unit(ai,"short document","s1:",[])
        self.assertEqual(ai.generate.call_count,3)
        self.assertIn(body,revised)
        self.assertIn("skipped 1",revised)
        self.assertEqual(labels,[])

    def test_mixed_claims_preserve_real_failures(self):
        failures,skipped,checked=inspect_claims("The result is 3.",
            {"claims":[claim("fabricated","999"),claim("The result is 3.","2")]})
        self.assertEqual(len(failures),1)
        self.assertEqual(skipped,1)
        self.assertEqual(checked,1)

    @patch("main.compiler_available",return_value=False)
    def test_end_to_end_user_regression(self, compiler):
        body=r"For a Diophantine $m$-tuple, each $a_i a_j+1$ is a square."
        ai=Mock(model="gemma4",url="http://localhost:11434/api/generate",context=16384,tokens=8192)
        ai.generate.side_effect=[json.dumps(PLAN),body,body,
            json.dumps({"claims":[claim("invented excerpt","999")]})]
        with tempfile.TemporaryDirectory() as tmp:
            path=main.generate_document(ai,"create diophantine m-tuples document with 2 page.",Path(tmp)/"documents")
            source=path.read_text(encoding="utf-8")
            self.assertEqual(source.count("% tutorial-end-unit"),1)
            self.assertIn(body,source)
            self.assertIn("skipped 1",source)
            self.assertIn("page count is approximate",source)
            self.assertEqual(ai.generate.call_count,4)

    @patch("main.reviewed_unit",return_value=("Shorter.",[]))
    @patch("main.compile_source",return_value={"ok":True,"log":"Output written on document.pdf (2 pages, 123 bytes)."})
    def test_bounded_page_fit(self,compile_,review):
        plan=main.compact_plan(PLAN,2)
        bodies,warnings=main.fit_short_document(Mock(),"two pages",plan,["Longer."],
                 {"ok":True,"log":"Output written on document.pdf (5 pages, 123 bytes)."})
        self.assertEqual(bodies,["Shorter."])
        self.assertEqual(warnings,[])
        self.assertEqual(compile_.call_count,1)

    def test_page_specific_checkpoint_policy(self):
        ai=Mock(model="gemma4",url="http://localhost:11434/api/generate",context=16384,tokens=8192)
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)/"documents"
            request="Create 2 page notes"
            old=json.dumps({"version":5,"request":request,"model":ai.model,"host":ai.url,
                            "context":ai.context,"tokens":ai.tokens,"output":str(directory.resolve())},
                            ensure_ascii=False,sort_keys=True)
            self.assertNotEqual(main.checkpoint_path(ai,request,directory).stem,
                                hashlib.sha256(old.encode()).hexdigest())

if __name__=="__main__":
    unittest.main()
