import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from rich.console import Console
from terminal_ui import document_tree, file_link, WorkspacePrompt
from workspace import open_document, Workspace, SessionError
from main import atomic_write
from symbolic import literal_equalities, exact_number, grounded_excerpt, CheckError

class DocumentTreeTests(unittest.TestCase):
    @patch("terminal_ui.is_wsl",return_value=False)
    def test_file_tree_links_and_missing_pdf(self, wsl):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/"documents"
            folder.mkdir()
            tex=folder/"a note.tex"
            tex.write_text("x",encoding="utf-8")
            pdf=tex.with_suffix(".pdf")
            pdf.write_bytes(b"pdf")
            second=folder/"other.tex"
            second.write_text("y",encoding="utf-8")
            tree=document_tree(root,[tex,second],tex)
            output=io.StringIO()
            console=Console(file=output,force_terminal=True,width=100,color_system="truecolor",legacy_windows=False)
            console.print(tree)
            display=output.getvalue()
            self.assertIn("a%20note.pdf",display)
            self.assertIn("a%20note.tex",display)
            self.assertIn("not compiled",display)
            self.assertIn("active",display)
            self.assertEqual(file_link(tex).style.link,tex.absolute().as_uri())

    @patch("terminal_ui.interactive",return_value=True)
    @patch("terminal_ui.PromptSession")
    def test_real_input_frame_enabled(self,session,interactive):
        WorkspacePrompt(lambda:[])
        self.assertTrue(session.call_args.kwargs["show_frame"])
        self.assertTrue(session.call_args.kwargs["multiline"])

    @patch("workspace.is_wsl",return_value=False)
    @patch("workspace.sys.platform","linux")
    @patch("workspace.shutil.which",return_value="/usr/bin/xdg-open")
    @patch("workspace.subprocess.Popen")
    def test_open_existing_pdf_without_shell(self,popen,which,wsl):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"a note.pdf"
            path.write_bytes(b"pdf")
            open_document(path)
            self.assertEqual(popen.call_args.args[0],["/usr/bin/xdg-open",str(path.resolve())])
            self.assertNotIn("shell",popen.call_args.kwargs)
            with self.assertRaises(SessionError):
                open_document(Path(tmp)/"script.sh")

    @patch("workspace.open_document")
    def test_view_active_pdf(self,opener):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/"notes.tex"
            path.write_text("math",encoding="utf-8")
            pdf=path.with_suffix(".pdf")
            pdf.write_bytes(b"pdf")
            ws=Workspace(Mock(),Mock(),Mock(),atomic_write,root)
            ws.select(path)
            ws.command("/view")
            opener.assert_called_once_with(pdf.resolve())

    @patch("terminal_ui.is_wsl",return_value=True)
    def test_wsl_tree_does_not_emit_unsupported_links(self,wsl):
        self.assertIsNone(file_link(Path("notes.pdf")).style.link)

    @patch("workspace.is_wsl",return_value=True)
    @patch("workspace.sys.platform","linux")
    @patch("workspace.shutil.which",side_effect=lambda name:"/usr/bin/"+name)
    @patch("workspace.subprocess.run")
    @patch("workspace.subprocess.Popen")
    def test_wsl_opens_windows_unc_path(self,popen,run,which,wsl):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"a note.pdf"
            path.write_bytes(b"pdf")
            windows_path=r"\\wsl.localhost\Ubuntu\home\user\a note.pdf"
            run.return_value=Mock(stdout=windows_path+"\n")
            open_document(path)
            self.assertEqual(run.call_args.args[0],["/usr/bin/wslpath","-w",str(path.resolve())])
            self.assertEqual(popen.call_args.args[0],["/usr/bin/explorer.exe",windows_path])
            self.assertNotIn("shell",popen.call_args.kwargs)

    @patch("workspace.is_wsl",return_value=True)
    @patch("workspace.interactive",return_value=True)
    @patch("workspace.browse_documents")
    @patch("workspace.open_document")
    def test_wsl_files_picker_opens_selected_file(self,opener,browse,interactive,wsl):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            source=root/"notes.tex"
            source.write_text("math",encoding="utf-8")
            pdf=source.with_suffix(".pdf")
            pdf.write_bytes(b"pdf")
            browse.return_value=pdf
            ws=Workspace(Mock(),Mock(),Mock(),atomic_write,root)
            ws.command("/files")
            opener.assert_called_once_with(pdf)
            browse.return_value=None
            ws.command("/files")
            opener.assert_called_once()

class NumericChecksTests(unittest.TestCase):
    def test_diophantine_arithmetic(self):
        body=r"$1\cdot3+1=4=2^2$, $1\cdot8+1=3^{2}$, and $3\cdot8+1=5^2$."
        self.assertEqual(literal_equalities(body),([],3))
        failures,checked=literal_equalities(r"$3\cdot8+1=26=5^2$")
        self.assertEqual(checked,1)
        self.assertEqual(len(failures),1)

    def test_symbolic_or_unsupported_skipped(self):
        self.assertEqual(literal_equalities(r"$ab+1=r^2$ and $x=2$ and $\sqrt{2}=1.4$"),([],0))
        for bad in ("__import__('os')","2^999","1/0","1//2","2**3"):
            with self.subTest(bad=bad),self.assertRaises(CheckError):
                exact_number(bad)

    def test_whitespace_grounding_only(self):
        self.assertEqual(grounded_excerpt("A calculation:\n  $2+2=4$.","A calculation: $2+2=4$."),"A calculation:\n  $2+2=4$.")
        self.assertIsNone(grounded_excerpt("$2+2=5$","$2+2=4$"))

if __name__=="__main__":
    unittest.main()
