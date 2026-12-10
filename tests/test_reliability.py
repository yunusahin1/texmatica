import json
import tempfile
import unittest
from unittest.mock import Mock, patch
from pathlib import Path
import main
from revision import bounded_blocks, split_blocks
from locks import exclusive, LockError

class ReliabilityTests(unittest.TestCase):
    @patch("main.compiler_available",return_value=False)
    @patch("main.publish_pdf")
    def test_resume_after_interruption_during_model_phases(self,publish,available):
        plan={"title":"Arithmetic","kind":"notes","notation":"",
              "sections":[{"title":"Example","scope":"Addition","subsections":[]},
                          {"title":"Next","scope":"More addition","subsections":[]}]}
        outcomes={"Planning document":json.dumps(plan),"Writing mathematics":"An example.",
                  "Reviewing proofs and calculations":"An example.",
                  "Checking exact calculations":'{"claims":[]}',
                  "Recording mathematical context":'{"entries":[]}'}
        for phase in outcomes:
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as directory:
                attempts=[]
                ai=Mock(model="test",url="http://test/api/generate",context=16384,tokens=8192)
                def response(*args,phase=None,**kwargs):
                    attempts.append(phase)
                    if phase==interrupted and attempts.count(phase)==1:
                        raise KeyboardInterrupt
                    return outcomes[phase]
                interrupted=phase
                ai.generate.side_effect=response
                root=Path(directory)/"documents"
                with self.assertRaises(KeyboardInterrupt):
                    main.generate_document(ai,"Write arithmetic notes",root)
                self.assertTrue(main.generate_document(ai,"Write arithmetic notes",root).is_file())
                if phase!="Planning document":
                    self.assertEqual(attempts.count("Planning document"),1)

    @patch("main.publish_pdf")
    def test_compiler_interruption_reuses_finished_units(self,publish):
        plan={"title":"Arithmetic","kind":"notes","notation":"",
              "sections":[{"title":"Example","scope":"Addition","subsections":[]}]}
        ai=Mock(model="test",url="http://test/api/generate",context=16384,tokens=8192)
        ai.generate.side_effect=[json.dumps(plan),"An example.","An example.",'{"claims":[]}']
        with tempfile.TemporaryDirectory() as directory, patch("main.compiler_review") as compile_review:
            root=Path(directory)/"documents"
            compile_review.side_effect=[KeyboardInterrupt(),(["An example."],[])]
            with self.assertRaises(KeyboardInterrupt):
                main.generate_document(ai,"Write arithmetic notes",root)
            self.assertTrue(main.generate_document(ai,"Write arithmetic notes",root).is_file())
            self.assertEqual(ai.generate.call_count,4)

    @patch("main.compiler_available",return_value=False)
    @patch("main.publish_pdf",side_effect=[KeyboardInterrupt(),None])
    def test_interrupted_pdf_publication_resumes_without_model(self,publish,available):
        plan={"title":"Arithmetic","kind":"notes","notation":"",
              "sections":[{"title":"Example","scope":"Addition","subsections":[]}]}
        ai=Mock(model="test",url="http://test/api/generate",context=16384,tokens=8192)
        ai.generate.side_effect=[json.dumps(plan),"An example.","An example.",'{"claims":[]}']
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            output=root/"documents"
            with self.assertRaises(KeyboardInterrupt):
                main.generate_document(ai,"Write arithmetic notes",output)
            path=next(output.glob("*.tex"))
            self.assertEqual(main.generate_document(ai,"Write arithmetic notes",output),path)
            self.assertEqual(ai.generate.call_count,4)
            self.assertEqual(len(list(output.glob("*.tex"))),1)

    @patch("main.compiler_available",return_value=False)
    @patch("main.publish_pdf")
    def test_corrupt_generation_checkpoint_is_preserved(self,publish,available):
        plan={"title":"Arithmetic","kind":"notes","notation":"",
              "sections":[{"title":"Example","scope":"Addition","subsections":[]}]}
        ai=Mock(model="test",url="http://test/api/generate",context=16384,tokens=8192)
        ai.generate.side_effect=[json.dumps(plan),"An example.","An example.",'{"claims":[]}']
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/"documents"
            key=main.checkpoint_path(ai,"Write arithmetic notes",output)
            key.parent.mkdir()
            key.write_text("{bad json",encoding="utf-8")
            self.assertTrue(main.generate_document(ai,"Write arithmetic notes",output).is_file())
            archived=next(key.parent.glob(key.name+".invalid-*"))
            self.assertEqual(archived.read_text(encoding="utf-8"),"{bad json")

    def test_safe_paragraph_split_preserves_all_text(self):
        body = r"\section{Test}" + "\n\n" + "A"*70 + "\n\n" + "B"*70 + "\n\n" + "C"*70
        blocks = bounded_blocks(split_blocks(body),limit=100)
        self.assertEqual("".join(b["text"] for b in blocks),body)
        self.assertTrue(all(len(b["text"])<=100 for b in blocks))
        self.assertEqual([b["id"] for b in blocks],list(range(len(blocks))))

    def test_no_split_inside_environment(self):
        body = r"\begin{proof}" + "\n\n" + "A"*80 + "\n\n" + "B"*80 + r"\end{proof}"
        blocks = bounded_blocks(split_blocks(body),limit=100)
        self.assertEqual(len(blocks),1)
        self.assertEqual(blocks[0]["text"],body)

    @patch("main.reviewed_unit")
    def test_truncation_splits_and_combines(self, review):
        ai=Mock()
        ai.generate.return_value=json.dumps({"first":"definitions","second":"proof"})
        review.side_effect=[main.OutputTruncated("length"), ("First.",[]), ("Second.",[])]
        self.assertEqual(main.adaptive_unit(ai,"whole scope","s1:",[]),("First.\n\nSecond.",[]))
        self.assertIn("definitions",review.call_args_list[1].args[1])
        self.assertEqual(review.call_args_list[2].args[2],"s1:b:")

    def test_lock_rejects_same_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            key=Path(tmp)/"request"
            with exclusive(key):
                with self.assertRaises(LockError):
                    with exclusive(key):
                        pass
            with exclusive(key):
                pass

if __name__=="__main__":
    unittest.main()
