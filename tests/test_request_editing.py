import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
import main
from revision import explicit_section_removal, revise_document, RevisionError, split_blocks
from workspace import Workspace
from terminal_ui import UI_SINK

class RequestEditingTests(unittest.TestCase):
    def test_recall_and_forget(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            ai=Mock(model="test")
            ai.generate.side_effect=['{"action":"answer"}',"First answer",
                                     '{"action":"answer"}',"Second answer"]
            ws=Workspace(ai,Mock(),Mock(),main.atomic_write,root)
            ws.perform("Explain groups")
            ws.perform("Explain rings")
            events=[]
            token=UI_SINK.set(lambda kind,value:events.append((kind,value)))
            try:
                ws.command("/edit 1")
                self.assertIn(("draft","Explain groups"),events)
                ws.command("/forget 1")
                self.assertNotIn("Explain groups",ws.memory())
                self.assertNotIn("First answer",ws.memory())
                self.assertEqual(ws.request_history,["Explain rings"])
            finally:
                UI_SINK.reset(token)
            restored=Workspace(ai,Mock(),Mock(),main.atomic_write,root)
            restored.resume()
            self.assertEqual(restored.recalled_request(),"Explain rings")
            self.assertEqual(ai.generate.call_count,4)

    def test_failed_request_recalled(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws=Workspace(Mock(model="test"),Mock(),Mock(),main.atomic_write,Path(tmp))
            ws.ai.generate.side_effect=main.GenerationError("offline")
            with self.assertRaises(main.GenerationError):
                ws.perform("Create notes")
            self.assertEqual(ws.recalled_request(),"Create notes")

    def test_history_resumes_after_active_document_is_moved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            ws=Workspace(Mock(),Mock(),Mock(),main.atomic_write,root)
            ws.active=root/"moved.tex"
            ws.versions=[ws.active]
            ws.request_history=["Explain groups"]
            ws.save()
            ws.resume()
            self.assertIsNone(ws.active)
            self.assertEqual(ws.versions,[])
            self.assertEqual(ws.recalled_request(),"Explain groups")

    def test_remove_distinguishes_heading_levels_and_full_titles(self):
        title="A"*180
        body=rf"\section{{{title}B}} Section.\subsection{{{title}C}} Subsection.\section{{{title}C}} Other."
        blocks=split_blocks(body)
        self.assertEqual(explicit_section_removal("Remove section "+title+"C",blocks),{2})
        self.assertEqual(explicit_section_removal("Remove subsection "+title+"C",blocks),{1})
        self.assertEqual(explicit_section_removal("Remove section "+title,blocks),set())

    def test_remove_section_exact_title(self):
        source_text=r"\documentclass{article}\begin{document}\section{Definitions} Keep this.\section{Examples} Remove this.\subsection{More examples} Remove this too.\section{Proof} Keep this proof.\end{document}"
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"source.tex"
            source.write_text(source_text,encoding="utf-8")
            ai,review=Mock(),Mock()
            path=revise_document(ai,source,"Remove section Examples",review,main.atomic_write)
            output=path.read_text(encoding="utf-8")
            self.assertIn(r"\section{Definitions} Keep this.",output)
            self.assertIn(r"\section{Proof} Keep this proof.",output)
            self.assertNotIn("Remove this",output)
            self.assertEqual(source.read_text(encoding="utf-8"),source_text)
            ai.generate.assert_not_called()
            review.assert_not_called()

    def test_remove_section_rejects_dangling_reference(self):
        text=r"\documentclass{article}\begin{document}\section{A}\label{a} First.\section{B} See \ref{a}.\end{document}"
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"source.tex"
            source.write_text(text,encoding="utf-8")
            with self.assertRaises(RevisionError):
                revise_document(Mock(),source,"Remove section A",Mock(),main.atomic_write)
            self.assertEqual(source.read_text(encoding="utf-8"),text)

    def test_repetition_repair_is_bounded_and_validated(self):
        paragraph=" ".join("A group has a binary operation and satisfies the axioms of associativity identity and inverses which determine the structure and support all subsequent mathematical arguments.".split()*2)
        body=paragraph+"\n\n"+paragraph
        ai=Mock()
        ai.generate.side_effect=[paragraph,'{"claims":[]}']
        self.assertEqual(main.reduce_repetition(ai,"Explain",body,"s1:",[],[],"Write notes"),paragraph)
        self.assertEqual(ai.generate.call_count,2)
        ai.reset_mock(side_effect=True)
        ai.generate.return_value=r"See \ref{missing}."
        self.assertIn("Repeated prose detected",main.reduce_repetition(ai,"Explain",body,"s1:",[],[],"Write notes"))
        self.assertEqual(ai.generate.call_count,1)

    def test_substantial_repetition_not_short_math(self):
        paragraph=" ".join("This mathematical explanation discusses the underlying assumptions and provides a complete account of the relevant definitions and examples in the context of the topic at hand.".split()*2)
        self.assertEqual(len(main.repeated_passages(paragraph+"\n\n"+paragraph)),1)
        self.assertEqual(len(main.repeated_passages(paragraph,[paragraph])),1)
        self.assertEqual(len(main.repeated_passages(paragraph+"\n\n"+paragraph,[paragraph])),2)
        self.assertEqual(main.repeated_passages(paragraph.replace(".", "!"),[paragraph]),[])
        self.assertEqual(main.repeated_passages(r"$x=1$"+"\n\n"+r"$x=1$"),[])
        self.assertIn("Repeated prose detected",main.repetition_notice(paragraph,[paragraph]))

if __name__=="__main__":
    unittest.main()
