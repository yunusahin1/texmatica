import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from retrieval import retrieve, passages, ranked, context_budget, CONTEXT_MARKER
from workspace import Workspace, references, SessionError
from main import atomic_write, requested_pages

class RetrievalTests(unittest.TestCase):
    def test_late_section_and_exact_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/"book.tex"
            data="\\section{Introduction}\n"+("General background.\n"*1200)+"\\section{Compactness}\nA compact space has a finite subcover.\n"
            path.write_text(data,encoding="utf-8")
            context,records=retrieve([path],"Explain compactness finite subcover",1600,root)
            self.assertIn("finite subcover",context)
            self.assertGreater(records[0]["lines"][0],1200)
            self.assertEqual(records[0]["section"],"Compactness")
            self.assertIn(records[0]["text"],data)
    def test_multiple_sources_and_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            a,b=root/"a.tex",root/"b.tex"
            a.write_text("\\section{Groups}\nA group has identity.",encoding="utf-8")
            b.write_text("\\section{Groups}\nA group has inverses.",encoding="utf-8")
            context,records=retrieve([a,b],"Compare groups",700,root)
            self.assertEqual({r["file"] for r in records},{"a.tex","b.tex"})
            self.assertIn("identity",context)
            self.assertIn("inverses",context)
            with self.assertRaises(ValueError):
                retrieve([a,b],"Compare",200,root)
    def test_page_target_not_read_from_reference(self):
        self.assertEqual(requested_pages("Write a one-page note"+CONTEXT_MARKER+"A 50 page document"),1)
        self.assertIsNone(requested_pages("Write a note"+CONTEXT_MARKER+"50 pages"))
    def test_reference_parser(self):
        paths,request=references('Compare @"a b.tex" @c.tex for consistency')
        self.assertEqual(paths,[Path("a b.tex"),Path("c.tex")])
        self.assertEqual(request.split(),["Compare","for","consistency"])
        with self.assertRaises(SessionError):
            references("@a.tex @b.tex @c.tex @d.tex @e.tex compare")
    def test_revision_target_and_read_only_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            target,ref,out=root/"target.tex",root/"ref.tex",root/"edited.tex"
            target.write_text("Old notation.",encoding="utf-8")
            ref.write_text("Use $G$ for the group.",encoding="utf-8")
            out.write_text("New notation.",encoding="utf-8")
            ai=Mock(model="test",context=16384)
            ai.generate.return_value='{"action":"revise"}'
            revise=Mock(return_value=out)
            ws=Workspace(ai,Mock(),revise,atomic_write,root)
            ws.turn("@target.tex @ref.tex Revise notation")
            self.assertEqual(revise.call_args.args[1],target.resolve())
            self.assertIn("Use $G$",revise.call_args.args[2])
            self.assertEqual(ref.read_text(encoding="utf-8"),"Use $G$ for the group.")
            self.assertEqual(ws.active,out.resolve())
    def test_create_from_multiple_references(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            a,b=root/"a.tex",root/"b.tex"
            a.write_text("First source.",encoding="utf-8")
            b.write_text("Second source.",encoding="utf-8")
            ai=Mock(model="test",context=16384)
            ai.generate.return_value='{"action":"create"}'
            create=Mock(return_value=root/"new.tex")
            ws=Workspace(ai,create,Mock(),atomic_write,root)
            ws.turn("Create a summary from @a.tex @b.tex")
            self.assertIn("First source.",create.call_args.args[1])
            self.assertIn("Second source.",create.call_args.args[1])

if __name__=="__main__":
    unittest.main()
