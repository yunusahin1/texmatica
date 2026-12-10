import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from project_context import (FILENAME, MAX_PROJECT_BYTES, read_project, initialize,
                             with_project, project_style)
from retrieval import user_request, CONTEXT_MARKER
from publication import choose_style
from workspace import Workspace
import main

class ProjectContextTests(unittest.TestCase):
    def test_init_no_overwrite_and_no_parent_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            child=root/"sub"
            child.mkdir()
            self.assertEqual(read_project(root),"")
            path=initialize(root)
            before=path.read_bytes()
            self.assertIn("Style: classic",read_project(root))
            self.assertEqual(read_project(child),"")
            with self.assertRaises(ValueError):
                initialize(root)
            self.assertEqual(path.read_bytes(),before)

    def test_reject_oversized_and_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/FILENAME
            path.write_bytes(b"x"*(MAX_PROJECT_BYTES+1))
            with self.assertRaises(ValueError):
                read_project(root)
            path.unlink()
            target=root/"private.txt"
            target.write_text("Private",encoding="utf-8")
            try:
                path.symlink_to(target)
            except (OSError,NotImplementedError):
                return
            with self.assertRaises(ValueError):
                read_project(root)

    def test_current_request_precedence(self):
        plan={"kind":"notes"}
        rules="Style: compact\nDefault notes: 20 pages."
        text=with_project("Create a one-page note, style: lecture.",rules)
        self.assertEqual(main.requested_pages(text),1)
        self.assertEqual(choose_style(text,plan),"lecture")
        self.assertEqual(choose_style(with_project("Create notes",rules),plan),"compact")
        self.assertIsNone(main.requested_pages(with_project("Create notes",rules)))
        self.assertEqual(user_request(text),"Create a one-page note, style: lecture.")
        self.assertIsNone(project_style("Create notes"+CONTEXT_MARKER+text))

    def test_workspace_snapshot_and_disable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/FILENAME).write_text("Use notation G.",encoding="utf-8")
            ai=Mock(model="test",context=16384)
            ai.generate.return_value='{"action":"create"}'
            create=Mock(return_value=root/"notes.tex")
            ws=Workspace(ai,create,Mock(),main.atomic_write,root)
            ws.project_enabled=True
            ws.turn("Create notes")
            self.assertIn("Use notation G.",create.call_args.args[1])
            self.assertNotIn("Use notation G.",ai.generate.call_args.args[0])
            (root/FILENAME).write_text("Use notation H.",encoding="utf-8")
            ws.turn("Create new notes")
            self.assertIn("Use notation H.",create.call_args.args[1])
            self.assertNotIn("Use notation G.",create.call_args.args[1])
            ws.command("/project off")
            ws.turn("Create notes again")
            self.assertEqual(create.call_args.args[1],"Create notes again")

    def test_context_in_revision_and_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/FILENAME).write_text("Use Turkish terminology.",encoding="utf-8")
            target=root/"notes.tex"
            target.write_text("Definition.",encoding="utf-8")
            ai=Mock(model="test",context=16384)
            revise=Mock(return_value=target)
            ws=Workspace(ai,Mock(),revise,main.atomic_write,root)
            ws.project_enabled=True
            ai.generate.return_value='{"action":"revise"}'
            ws.turn("@notes.tex Expand the definition")
            self.assertIn("Use Turkish terminology.",revise.call_args.args[2])
            ai.generate.side_effect=['{"action":"answer"}',"Explanation."]
            ws.turn("Explain the definition")
            self.assertIn("Use Turkish terminology.",ai.generate.call_args.args[0])
            self.assertIn("Definition.",ai.generate.call_args.args[0])

    @patch("main.generate_document",return_value=Path("notes.tex"))
    @patch("main.enabled_by_default",return_value=True)
    def test_cli_and_override(self,enabled,generate):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/FILENAME).write_text("Style: lecture",encoding="utf-8")
            with patch("main.Path.cwd",return_value=root):
                self.assertEqual(main.main(["Create notes"]),0)
                self.assertIn("Style: lecture",generate.call_args.args[1])
                self.assertEqual(main.main(["--no-project","Create notes"]),0)
                self.assertEqual(generate.call_args.args[1],"Create notes")

    def test_checkpoint_bound_to_preferences(self):
        ai=main.Ollama("test","localhost:11434")
        request="Create notes"
        first=main.checkpoint_path(ai,with_project(request,"Use G."),Path("documents"))
        second=main.checkpoint_path(ai,with_project(request,"Use H."),Path("documents"))
        self.assertNotEqual(first,second)

if __name__=="__main__":
    unittest.main()
