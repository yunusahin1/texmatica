import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock,patch
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject,DictionaryObject,NameObject
import main
from workspace import Workspace,references
from retrieval import retrieve
from document_imports import import_document,extract_document

def pdf_fixture(path):
    writer=PdfWriter()
    for sentence in ("Question 1: Add 2 and 3.","Question 2: Compute the derivative."):
        page=writer.add_blank_page(300,300)
        font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),
                               NameObject("/BaseFont"):NameObject("/Helvetica")})
        page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):writer._add_object(font)})})
        stream=DecodedStreamObject()
        stream.set_data(("BT /F1 12 Tf 20 250 Td ("+sentence+") Tj ET").encode())
        page[NameObject("/Contents")]=writer._add_object(stream)
    with path.open("wb") as out:
        writer.write(out)

class ImportsTests(unittest.TestCase):
    def test_pdf_pages_and_page_retrieval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            path=root/"homework.pdf"
            pdf_fixture(path)
            pages,notices=extract_document(path)
            self.assertEqual([n for n,_ in pages],[1,2])
            self.assertIn("Question 2",pages[1][1])
            text,records=retrieve([path],"Explain page 2",1500,root)
            self.assertTrue(all(r["page"]==2 for r in records))
            self.assertNotIn("Question 1",text)
            self.assertIn("Question 2",text)
    def test_pdf_import_and_followup_with_stale_attachment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            old=root/"old.pdf"
            pdf_fixture(old)
            source=root/"Ödev 1.PDF"
            pdf_fixture(source)
            ai=Mock(model="test",context=16384)
            ai.generate.side_effect=['{"action":"answer"}',"5"]
            ws=Workspace(ai,Mock(),Mock(),main.atomic_write,root)
            ws.command('/attach "old.pdf"')
            old.unlink()
            with self.assertRaisesRegex(ValueError,"old.pdf"):
                ws.turn("Explain page 1")
            ai.generate.assert_not_called()
            ws.command('/import "Ödev 1.PDF"')
            self.assertEqual(len(ws.attachments),1)
            copied=ws.attachments[0]
            self.assertEqual(copied.parent,root/"imports")
            self.assertEqual(copied.suffix,".pdf")
            self.assertEqual(copied.read_bytes(),source.read_bytes())
            ai.generate.assert_not_called()
            ws.turn("Explain page 1")
            self.assertIn("Question 1: Add 2 and 3.",ai.generate.call_args.args[0])
    def test_failed_import_preserves_existing_attachments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            old=root/"old.txt"
            old.write_text("Reference",encoding="utf-8")
            ws=Workspace(Mock(model="test"),Mock(),Mock(),main.atomic_write,root)
            ws.command("/attach old.txt")
            with self.assertRaisesRegex(ValueError,"missing.pdf"):
                ws.command("/import missing.pdf")
            self.assertEqual(ws.attachments,[old])
    def test_scan_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"scan.pdf"
            writer=PdfWriter()
            writer.add_blank_page(300,300)
            with path.open("wb") as out: writer.write(out)
            with self.assertRaisesRegex(ValueError,"OCR"):
                extract_document(path)
    def test_import_copy_and_attachment_followup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            source=root/"my homework.txt"
            source.write_text("Question 1: solve x+2=5.",encoding="utf-8")
            ai=Mock(model="test",context=16384)
            ai.generate.side_effect=['{"action":"answer"}',"x=3"]
            create,revise=Mock(),Mock()
            ws=Workspace(ai,create,revise,main.atomic_write,root)
            ws.command('/import "my homework.txt"')
            copied=ws.attachments[0]
            self.assertEqual(copied.parent,root/"imports")
            self.assertEqual(copied.read_bytes(),source.read_bytes())
            ws.turn("Help me solve the first question")
            self.assertIn("solve x+2=5",ai.generate.call_args.args[0])
            create.assert_not_called()
            revise.assert_not_called()
            other=Workspace(ai,create,revise,main.atomic_write,root)
            other.resume()
            self.assertEqual(other.attachments,[copied])
            ws.command("/detach")
            self.assertTrue(copied.is_file())
            self.assertEqual(ws.attachments,[])
    def test_imported_tex_is_not_edit_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            source=root/"hw.tex"
            source.write_text("Solve x=2.",encoding="utf-8")
            ai=Mock(model="test",context=16384)
            ai.generate.side_effect=['{"action":"revise"}',"The answer is 2."]
            ws=Workspace(ai,Mock(),Mock(),main.atomic_write,root)
            ws.command("/import hw.tex")
            ws.turn("Fix the answer")
            ws.revise.assert_not_called()
            self.assertIn("Solve x=2",ai.generate.call_args.args[0])
    def test_document_creation_from_attachment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            source=root/"hw.txt"
            source.write_text("Question 1: compute 2+3.",encoding="utf-8")
            ai=Mock(model="test",context=16384)
            ai.generate.return_value='{"action":"create"}'
            create=Mock(return_value=root/"solution.tex")
            ws=Workspace(ai,create,Mock(),main.atomic_write,root)
            ws.command("/attach hw.txt")
            ws.turn("Create a PDF solution document")
            self.assertIn("Question 1",create.call_args.args[1])
            self.assertEqual(ws.active,root/"solution.tex")
    def test_docx_and_reference_parser(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"homework.docx"
            xml='<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Prove the identity.</w:t></w:r></w:p></w:body></w:document>'
            with zipfile.ZipFile(path,"w") as out:
                out.writestr("word/document.xml",xml)
            pages,_=extract_document(path)
            self.assertIn("Prove the identity",pages[0][1])
        paths,request=references('Compare @"my homework.pdf" @notes.txt @file.docx')
        self.assertEqual([p.suffix for p in paths],[".pdf",".txt",".docx"])
    def test_complete_request_fails_when_source_exceeds_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"homework.txt"
            path.write_text("Question: compute the derivative.\n"*300,encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"complete requested source"):
                retrieve([path],"Solve all questions",1000)

if __name__=="__main__":
    unittest.main()
