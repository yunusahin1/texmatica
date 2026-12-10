import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
import main
from effort import active_scope

GOOD=r"\begin{theorem} Every finite group has an identity element. \label{s7:th7} This identity is unique and belongs to the group. \end{theorem} See Theorem~\ref{s7:th7}."
BAD=GOOD.replace(r"\label{s7:th7}","")
CLAIMS='{"claims": []}'

class ReferenceRecoveryTests(unittest.TestCase):
    def test_restore_exact_anchor_without_extra_model_call(self):
        ai=Mock()
        ai.generate.side_effect=[GOOD,BAD,CLAIMS]
        body,labels=main.reviewed_unit(ai,"Write section seven","s7:",[])
        self.assertEqual(body,GOOD)
        self.assertEqual(labels,["s7:th7"])
        self.assertEqual(ai.generate.call_count,3)

    def test_targeted_repair_uses_real_keys(self):
        bad=r"Use Theorem~\ref{s7:th7} to establish the result."
        good=r"Use Theorem~\ref{s6:identity} to establish the result."
        ai=Mock()
        ai.generate.side_effect=[bad,bad,good,CLAIMS]
        body,labels=main.reviewed_unit(ai,"Write section seven","s7:",["s6:identity"])
        self.assertEqual(body,good)
        prompt=ai.generate.call_args_list[2].args[0]
        self.assertIn('Missing keys: ["s7:th7"]',prompt)
        self.assertIn('Available external labels: ["s6:identity"]',prompt)

    def test_regenerate_only_failed_unit(self):
        bad=r"See Theorem~\ref{s7:th7}."
        good=r"\begin{definition} A group has an identity. \end{definition}"
        ai=Mock()
        ai.generate.side_effect=[bad,bad,bad,bad,good,CLAIMS]
        body,labels=main.reviewed_unit(ai,"Write section seven","s7:",[])
        self.assertEqual(body,good)
        self.assertEqual(ai.generate.call_args_list[4].kwargs["phase"],"Recovering section references")
        self.assertEqual(ai.generate.call_count,6)

    def test_unresolved_references_still_fail(self):
        ai=Mock()
        ai.generate.return_value=r"See Theorem~\ref{s7:th7}."
        with self.assertRaisesRegex(main.GenerationError,"Undefined references: s7:th7"):
            main.reviewed_unit(ai,"Write section seven","s7:",[])
        self.assertEqual(ai.generate.call_count,5)

    def test_anchor_must_not_be_guessed(self):
        different=BAD.replace("Every finite group","Every infinite group")
        self.assertIsNone(main.restore_unchanged_label_anchors(GOOD,different,"s7:",[],["s7:th7"]))
        self.assertIsNone(main.restore_unchanged_label_anchors(GOOD,BAD,"s7:",[],["s7:unknown"]))
        with self.assertRaises(main.UndefinedReferences):
            main.lint_body(BAD,"s7:",[])

    def test_split_unit_uses_actual_prefix(self):
        ai=Mock()
        with active_scope("fast"):
            ai.generate.side_effect=[r"\begin{theorem} Test. \label{s7:a:t} \end{theorem}",CLAIMS]
            body,labels=main.reviewed_unit(ai,"Earlier prefix s7:","s7:a:",[])
        self.assertEqual(labels,["s7:a:t"])
        self.assertIn("Actual required new-label prefix for this response: s7:a:",ai.generate.call_args_list[0].args[0])

    @patch("main.compiler_available",return_value=False)
    @patch("main.publish_pdf")
    def test_resume_existing_six_units_after_failure(self,publish,available):
        plan={"title":"Homework","kind":"notes","notation":"",
              "sections":[{"title":"Problem "+str(i),"scope":"Solve","subsections":[]} for i in range(1,8)]}
        bodies=["Completed section "+str(i)+"." for i in range(1,7)]
        ai=Mock(model="test",url="http://localhost:11434/api/generate",context=16384,tokens=8192)
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)/"documents"
            request="Create homework solutions"
            checkpoint=main.checkpoint_path(ai,request,directory)
            checkpoint.parent.mkdir()
            checkpoint.write_text(json.dumps({"plan":plan,"bodies":bodies,"ledger":[[] for _ in bodies]}),encoding="utf-8")
            bad=r"See \ref{s7:th7}."
            ai.generate.side_effect=[bad,bad,bad,bad,"Problem seven solved.",CLAIMS,'{"entries": []}']
            path=main.generate_document(ai,request,directory)
            text=path.read_text(encoding="utf-8")
            for body in bodies:
                self.assertIn(body,text)
            self.assertIn("Problem seven solved.",text)
            self.assertFalse(checkpoint.exists())
            self.assertEqual(ai.generate.call_count,7)

if __name__=="__main__":
    unittest.main()
