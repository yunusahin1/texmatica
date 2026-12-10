import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from workspace import Workspace, reference, recent_files, SessionError, terminal_text
from main import atomic_write, GenerationError

class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name).resolve()
        self.ai=Mock(model="gemma4")
        self.source=self.root/"first.tex"
        self.source.write_text("Original.",encoding="utf-8")
        self.revised=self.root/"second.tex"
        self.revised.write_text("Revised.",encoding="utf-8")
        self.create=Mock(return_value=self.source)
        self.revise=Mock(return_value=self.revised)
        self.ws=Workspace(self.ai,self.create,self.revise,atomic_write,self.root,
                          errors=(GenerationError,))

    def tearDown(self):
        self.tmp.cleanup()

    def test_conversation_creates_then_revises_active_file(self):
        self.ai.generate.side_effect=['{"action":"create"}','{"action":"revise"}']
        self.ws.turn("Write a book")
        self.ws.turn("Improve its proofs")
        self.revise.assert_called_once_with(self.ai,self.source,"Improve its proofs")
        self.assertEqual(self.ws.active,self.revised)
        self.assertEqual(self.source.read_text(encoding="utf-8"),"Original.")

    def test_reference_in_middle_and_quoted(self):
        path,request=reference('Improve @"my notes.tex" with examples')
        self.assertEqual(path,Path("my notes.tex"))
        self.assertEqual(request.split(),["Improve","with","examples"])
        with self.assertRaises(SessionError):
            reference("@a.tex @b.tex improve")

    def test_explicit_source_and_no_model_path_execution(self):
        self.ai.generate.return_value='{"action":"revise","path":"/not/authorized.tex"}'
        self.ws.turn('@\"'+str(self.source)+'\" Expand examples')
        self.revise.assert_called_once_with(self.ai,self.source,"Expand examples")

    def test_answer_does_not_edit(self):
        self.ws.select(self.source)
        self.ai.generate.side_effect=['{"action":"answer"}','Explanation.']
        self.ws.turn("What is this about?")
        self.create.assert_not_called()
        self.revise.assert_not_called()
        self.assertIn("Original.",self.ai.generate.call_args.args[0])

    def test_resume_and_undo(self):
        self.ai.generate.side_effect=['{"action":"create"}','{"action":"revise"}']
        self.ws.turn("Write a book")
        self.ws.turn("Improve")
        other=Workspace(self.ai,self.create,self.revise,atomic_write,self.root)
        other.resume()
        self.assertEqual(other.active,self.revised)
        other.command("/undo")
        self.assertEqual(other.active,self.source)
        self.assertTrue(self.revised.is_file())

    def test_diff_and_new(self):
        self.ai.generate.side_effect=['{"action":"create"}','{"action":"revise"}']
        self.ws.turn("Create")
        self.ws.turn("Revise")
        with patch("builtins.print") as output:
            self.ws.command("/diff")
            self.assertIn("-Original.",output.call_args.args[0])
            self.assertIn("+Revised.",output.call_args.args[0])
        self.ws.command("/new")
        self.assertIsNone(self.ws.active)
        self.assertTrue(self.source.is_file())

    def test_loop_recovers_after_failed_request(self):
        self.ai.generate.side_effect=[GenerationError("offline"),'{"action":"create"}']
        with patch("builtins.input",side_effect=["Create something","Create again","/exit"]):
            self.assertEqual(self.ws.run(),0)
        self.create.assert_called_once()

    def test_retry_and_new_preserve_documents(self):
        self.ai.generate.side_effect=['{"action":"create"}','{"action":"create"}']
        self.ws.perform("Create notes")
        self.assertTrue(self.ws.command("/retry"))
        self.assertEqual(self.create.call_count,2)
        self.ws.command("/new")
        with self.assertRaises(SessionError):
            self.ws.command("/retry")
        self.assertTrue(self.source.exists())

    def test_files_and_terminal_text(self):
        hidden=self.root/".hidden"
        hidden.mkdir()
        (hidden/"private.tex").write_text("private",encoding="utf-8")
        self.assertEqual(set(recent_files(self.root)),{Path("first.tex"),Path("second.tex")})
        self.assertEqual(terminal_text("\x1b[31mhi\x07"),"[31mhi")

if __name__=="__main__":
    unittest.main()
