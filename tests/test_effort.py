import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
import main
from effort import ACTIVE,PREFERENCE,resolve_mode,preference_scope,active_scope
from workspace import Workspace,SessionError
from retrieval import CONTEXT_MARKER

PLAN={"title":"Notes","kind":"notes","notation":"",
      "sections":[{"title":"Definition","scope":"Test","subsections":[]}]}

class EffortTests(unittest.TestCase):
    def test_auto_policy(self):
        self.assertEqual(resolve_mode("Create a brief definition of a group",PLAN),"fast")
        self.assertEqual(resolve_mode("Create a one-page document on Diophantine tuples",PLAN),"standard")
        self.assertEqual(resolve_mode("Give a rigorous proof of the theorem",PLAN),"deep")
        self.assertEqual(resolve_mode("Write a textbook",PLAN),"long")
        self.assertEqual(resolve_mode("Create a simple explanation of this theorem",PLAN),"standard")
        self.assertEqual(resolve_mode("Create notes"+CONTEXT_MARKER+"write a textbook",PLAN),"standard")
        self.assertEqual(resolve_mode("Improve a brief definition",PLAN,revision=True),"standard")
        with preference_scope("fast"):
            self.assertEqual(resolve_mode("Write a textbook",PLAN),"fast")
        self.assertEqual(PREFERENCE.get(),"auto")

    def test_review_pass_counts_and_checks(self):
        body=r"An equality: $2+2=4$."
        for mode,calls in (("fast",2),("standard",3),("deep",4),("long",3)):
            with self.subTest(mode=mode),active_scope(mode):
                ai=Mock()
                ai.generate.side_effect=[body]*(calls-1)+['{"claims":[]}']
                text,labels=main.reviewed_unit(ai,"Write math","s1:",[])
                self.assertEqual(text,body)
                self.assertEqual(labels,[])
                self.assertEqual(ai.generate.call_count,calls)
                self.assertIn("Checking exact calculations",ai.generate.call_args.kwargs["phase"])
        self.assertEqual(ACTIVE.get(),"standard")

    def test_fast_still_repairs_bad_exact_arithmetic(self):
        with active_scope("fast"):
            ai=Mock()
            ai.generate.side_effect=[r"$2+2=5$",'{"claims":[]}',r"$2+2=4$",'{"claims":[]}']
            body,_=main.reviewed_unit(ai,"Calculate","s1:",[])
            self.assertEqual(body,r"$2+2=4$")
            self.assertIn("Exact mathematical checks failed",ai.generate.call_args_list[2].args[0])

    def test_plan_uses_validated_kind_and_override(self):
        ai=Mock()
        ai.generate.return_value=json.dumps(dict(PLAN,kind="book"))
        self.assertEqual(main.create_plan(ai,"Create notes")["effort"],"long")
        with preference_scope("deep"):
            self.assertEqual(main.create_plan(ai,"Create notes")["effort"],"deep")

    def test_checkpoints_and_context_scope(self):
        ai=main.Ollama("test","localhost:11434")
        first=main.checkpoint_path(ai,"Create notes",Path("documents"))
        with preference_scope("deep"):
            second=main.checkpoint_path(ai,"Create notes",Path("documents"))
        self.assertNotEqual(first,second)
        self.assertEqual(PREFERENCE.get(),"auto")

    def test_workspace_mode_switch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            ai=Mock(model="test")
            ai.generate.return_value='{"action":"create"}'
            seen=[]
            def create(client,request):
                seen.append(PREFERENCE.get())
                return root/"notes.tex"
            ws=Workspace(ai,create,Mock(),main.atomic_write,root)
            ws.command("/mode deep")
            ws.turn("Create notes")
            self.assertEqual(seen,["deep"])
            self.assertEqual(PREFERENCE.get(),"auto")
            with self.assertRaises(SessionError):
                ws.command("/mode invalid")

    @patch("main.compiler_available",return_value=False)
    @patch("main.publish_pdf")
    def test_auto_fast_document_pipeline(self,publish,available):
        ai=Mock(model="test",url="http://localhost:11434/api/generate",context=16384,tokens=8192)
        ai.generate.side_effect=[json.dumps(PLAN),"A group has an identity.",'{"claims":[]}']
        with tempfile.TemporaryDirectory() as tmp:
            path=main.generate_document(ai,"Create a brief definition of a group",Path(tmp)/"documents")
            self.assertTrue(path.is_file())
            self.assertEqual(ai.generate.call_count,3)
            publish.assert_called_once_with(path)
        self.assertEqual(ACTIVE.get(),"standard")

if __name__=="__main__":
    unittest.main()
