import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import main
import texcheck
from revision import revise_document
from workspace import Workspace

PDF = b"%PDF-1.5\nmock test transport\n%%EOF\n"
PLAN = {"title":"Example","kind":"notes","notation":"",
        "sections":[{"title":"Example","scope":"Test","subsections":[]}]}
SOURCE = r"\documentclass{article}\begin{document}\section{Example}Original.\end{document}"

class PDFOutputTests(unittest.TestCase):
    @patch("texcheck.available",return_value=True)
    @patch("texcheck.compile_source",return_value={"ok":True,"log":"","pdf":PDF})
    def test_publish_exact_source_with_matching_filename(self, compile_, available):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/"math notes.tex"
            source.write_text(SOURCE,encoding="utf-8")
            destination = texcheck.publish_pdf(source)
            self.assertEqual(destination,source.with_suffix(".pdf"))
            self.assertEqual(destination.read_bytes(),PDF)
            compile_.assert_called_once_with(SOURCE)
            self.assertEqual(source.read_text(encoding="utf-8"),SOURCE)

    @patch("texcheck.available",return_value=True)
    @patch("texcheck.compile_source",return_value={"ok":False,"log":"invalid TeX","pdf":None})
    @patch("texcheck.message")
    def test_failure_retains_source_and_warns_about_existing_pdf(self, message, compile_, available):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"old.tex"
            source.write_text(SOURCE,encoding="utf-8")
            old=source.with_suffix(".pdf")
            old.write_bytes(PDF)
            self.assertIsNone(texcheck.publish_pdf(source))
            self.assertEqual(old.read_bytes(),PDF)
            self.assertEqual(source.read_text(encoding="utf-8"),SOURCE)
            self.assertTrue(any("stale" in c.args[0] for c in message.call_args_list))

    @patch("texcheck.available",return_value=False)
    def test_missing_compiler_does_not_create_fake_pdf(self, available):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"new.tex"
            source.write_text(SOURCE,encoding="utf-8")
            self.assertIsNone(texcheck.publish_pdf(source))
            self.assertFalse(source.with_suffix(".pdf").exists())

    @patch("texcheck.available",return_value=True)
    @patch("texcheck.compile_source",return_value={"ok":True,"log":"","pdf":b"not pdf"})
    def test_invalid_pdf_is_not_published(self, compile_, available):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"new.tex"
            source.write_text(SOURCE,encoding="utf-8")
            self.assertIsNone(texcheck.publish_pdf(source))
            self.assertFalse(source.with_suffix(".pdf").exists())

    @patch("main.compiler_available",return_value=False)
    @patch("main.publish_pdf")
    def test_generation_automatically_publishes_saved_source(self, publish, available):
        ai=Mock(model="gemma4",url="http://localhost:11434/api/generate",context=16384,tokens=8192)
        ai.generate.side_effect=[json.dumps(PLAN),"Math.","Math.",'{"claims":[]}']
        with tempfile.TemporaryDirectory() as tmp:
            def check(path):
                self.assertTrue(path.is_file())
                self.assertIn("Math.",path.read_text(encoding="utf-8"))
            publish.side_effect=check
            path=main.generate_document(ai,"Create notes",Path(tmp)/"documents")
            publish.assert_called_once_with(path)

    def test_revision_publishes_saved_revision(self):
        ai=Mock()
        ai.generate.return_value='{"ids":[0]}'
        review=Mock(return_value=(r"\section{Example} Revised.",[]))
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"old.tex"
            source.write_text(SOURCE,encoding="utf-8")
            publish=Mock(side_effect=lambda path:self.assertIn("Revised.",path.read_text(encoding="utf-8")))
            path=revise_document(ai,source,"Revise",review,main.atomic_write,publish=publish)
            publish.assert_called_once_with(path)
            self.assertEqual(source.read_text(encoding="utf-8"),SOURCE)

    @patch("workspace.publish_pdf")
    def test_compile_command_without_model_call(self, publish):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"notes.tex"
            source.write_text(SOURCE,encoding="utf-8")
            ai=Mock()
            ws=Workspace(ai,Mock(),Mock(),main.atomic_write,Path(tmp))
            ws.select(source)
            self.assertTrue(ws.command("/compile"))
            publish.assert_called_once_with(source.resolve())
            ai.generate.assert_not_called()

if __name__=="__main__":
    unittest.main()
