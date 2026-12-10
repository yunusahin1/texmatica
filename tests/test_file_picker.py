import base64
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from file_picker import choose_document
from workspace import Workspace
from main import atomic_write

class FilePickerTests(unittest.TestCase):
    @patch("file_picker.shutil.which",side_effect=lambda name:name)
    @patch("file_picker.subprocess.run")
    def test_wsl_dialog_and_unicode_path_conversion(self,run,which):
        name=r"C:\Users\Example\Ödev 1.pdf"
        run.side_effect=[Mock(returncode=0,stdout=base64.b64encode(name.encode("utf-8"))+b"\r\n"),
                         Mock(stdout="/mnt/c/Users/Example/Ödev 1.pdf\n".encode("utf-8"))]
        selected=choose_document(wsl=True)
        self.assertEqual(selected,Path("/mnt/c/Users/Example/Ödev 1.pdf"))
        first=run.call_args_list[0]
        self.assertIn("-STA",first.args[0])
        self.assertIn("-EncodedCommand",first.args[0])
        script=base64.b64decode(first.args[0][-1]).decode("utf-16-le")
        self.assertIn("OpenFileDialog",script)
        self.assertIn("ShowDialog",script)
        self.assertIn("*.pdf",script)
        self.assertNotIn(name,script)
        self.assertNotIn("shell",first.kwargs)
        self.assertEqual(run.call_args_list[1].args[0],["wslpath","-u",name])

    @patch("file_picker.shutil.which",return_value="powershell.exe")
    @patch("file_picker.subprocess.run",return_value=Mock(returncode=0,stdout=b""))
    def test_cancel_without_conversion(self,run,which):
        self.assertIsNone(choose_document(wsl=True))
        run.assert_called_once()

    @patch("file_picker.shutil.which",return_value="powershell.exe")
    @patch("file_picker.subprocess.run",return_value=Mock(returncode=1,stdout=b""))
    def test_failure_provides_manual_fallback(self,run,which):
        with self.assertRaisesRegex(ValueError,"/import PATH"):
            choose_document(wsl=True)

    @patch("workspace.choose_document")
    def test_picker_attaches_copy_without_model_call(self,choose):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            source=root/"Homework 1.txt"
            source.write_text("Question 1: solve x=2.",encoding="utf-8")
            choose.return_value=source
            ai=Mock(model="test")
            ws=Workspace(ai,Mock(),Mock(),atomic_write,root)
            self.assertTrue(ws.command("/import"))
            self.assertEqual(len(ws.attachments),1)
            self.assertEqual(ws.attachments[0].read_bytes(),source.read_bytes())
            self.assertEqual(ws.attachments[0].parent,root/"imports")
            before=list(ws.attachments)
            choose.return_value=None
            ws.command("/import")
            self.assertEqual(ws.attachments,before)
            ai.generate.assert_not_called()

if __name__=="__main__":
    unittest.main()
