import base64
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from file_picker import choose_document, windows_to_wsl, local_windows_document
from workspace import Workspace
from main import atomic_write

class FilePickerTests(unittest.TestCase):
    @patch("file_picker.shutil.which",side_effect=lambda name:name)
    @patch("file_picker.subprocess.run")
    def test_wsl_dialog_and_unicode_path_conversion(self,run,which):
        name=r"C:\Users\Example\Ödev 1.pdf"
        run.side_effect=[Mock(returncode=0,stdout=base64.b64encode(name.encode("utf-8"))+b"\r\n"),
                         Mock(returncode=0,stdout="/mnt/c/Users/Example/Ödev 1.pdf\n".encode("utf-8"))]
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

    @patch.dict("os.environ",{"WSL_DISTRO_NAME":"Ubuntu"},clear=False)
    @patch("file_picker.subprocess.run")
    def test_current_distro_unc(self,run):
        for path in (r"\\wsl.localhost\Ubuntu\home\user\Ödev 1.pdf",
                     r"\\wsl$\ubuntu\home\user\Ödev 1.pdf",
                     r"\\?\UNC\wsl.localhost\Ubuntu\home\user\Ödev 1.pdf"):
            self.assertEqual(windows_to_wsl(path),Path("/home/user/Ödev 1.pdf"))
        run.assert_not_called()

    @patch("file_picker.shutil.which",return_value="wslpath")
    @patch("file_picker.subprocess.run")
    def test_drive_path_retries_forward_slashes(self,run,which):
        run.side_effect=[Mock(returncode=1,stderr=b"Invalid argument"),
                         Mock(returncode=0,stdout=b"/mnt/d/My Files/homework.pdf\n")]
        self.assertEqual(windows_to_wsl(r"D:\My Files\homework.pdf"),Path("/mnt/d/My Files/homework.pdf"))
        self.assertEqual(run.call_args_list[1].args[0],["wslpath","-u","D:/My Files/homework.pdf"])

    @patch("file_picker.shutil.which",return_value=None)
    @patch("file_picker.Path.is_file",return_value=True)
    def test_drive_mount_fallback(self,is_file,which):
        with patch("builtins.open",side_effect=OSError):
            self.assertEqual(windows_to_wsl(r"C:\Users\Example\Homework.pdf"),
                             Path("/mnt/c/Users/Example/Homework.pdf"))

    @patch.dict("os.environ",{"WSL_DISTRO_NAME":"Ubuntu"},clear=False)
    @patch("file_picker.shutil.which",return_value="wslpath")
    @patch("file_picker.subprocess.run",return_value=Mock(returncode=1,stderr=b"Invalid argument"))
    def test_other_distro_not_mapped(self,run,which):
        with self.assertRaisesRegex(ValueError,"another WSL distribution"):
            windows_to_wsl(r"\\wsl.localhost\Debian\home\user\homework.pdf")

    @patch("file_picker.windows_to_wsl",side_effect=ValueError("G: not mounted"))
    @patch("file_picker.powershell_executable",return_value="powershell.exe")
    @patch("file_picker.subprocess.run",return_value=Mock(returncode=0,stdout=b"Question 8: prove the theorem.",stderr=b""))
    def test_unmounted_virtual_drive_transfers_exact_bytes(self,run,executable,mapping):
        name=r"G:\My Drive\Graduate\Gruplar Teorisi\Ödev 8.txt"
        with local_windows_document(name) as path:
            self.assertEqual(path.name,"Ödev 8.txt")
            self.assertEqual(path.read_bytes(),b"Question 8: prove the theorem.")
            script=base64.b64decode(run.call_args.args[0][-1]).decode("utf-16-le")
            self.assertIn("[System.IO.File]::OpenRead($path)",script)
            self.assertIn(base64.b64encode(name.encode("utf-8")).decode("ascii"),script)
            self.assertNotIn(name,script)
            self.assertNotIn("shell",run.call_args.kwargs)
        self.assertFalse(path.exists())

    @patch("file_picker.windows_to_wsl")
    @patch("file_picker.subprocess.run")
    def test_mapped_file_needs_no_transfer(self,run,mapping):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"homework.pdf"
            path.write_bytes(b"PDF")
            mapping.return_value=path
            with local_windows_document(r"C:\Homework.pdf") as selected:
                self.assertEqual(selected,path)
            run.assert_not_called()

    @patch("file_picker.windows_to_wsl")
    @patch("file_picker.powershell_executable",return_value="powershell.exe")
    @patch("file_picker.subprocess.run",return_value=Mock(returncode=0,stdout=b"%PDF-1.7",stderr=b""))
    def test_mapped_cache_file_preserves_selected_pdf_extension(self,run,executable,mapping):
        with tempfile.TemporaryDirectory() as directory:
            cached=Path(directory)/"cache-file"
            cached.write_bytes(b"%PDF-1.7")
            mapping.return_value=cached
            with local_windows_document(r"G:\My Drive\Homework.PDF") as selected:
                self.assertEqual(selected.name,"Homework.PDF")
                self.assertEqual(selected.read_bytes(),cached.read_bytes())
            run.assert_called_once()
            self.assertFalse(selected.exists())

    @patch("file_picker.windows_to_wsl",side_effect=ValueError("not mounted"))
    @patch("file_picker.powershell_executable",return_value="powershell.exe")
    @patch("file_picker.subprocess.run",return_value=Mock(returncode=1,stdout=b"partial",stderr=b"Access denied"))
    def test_failed_transfer_does_not_yield_file(self,run,executable,mapping):
        with self.assertRaisesRegex(ValueError,"Access denied"):
            with local_windows_document(r"G:\My Drive\Homework.pdf"):
                self.fail("Partial file must not be imported")

    @patch("workspace.is_wsl",return_value=True)
    @patch("workspace.choose_document",return_value=r"G:\My Drive\Homework 8.txt")
    @patch("file_picker.windows_to_wsl",side_effect=ValueError("not mounted"))
    @patch("file_picker.powershell_executable",return_value="powershell.exe")
    @patch("file_picker.subprocess.run",return_value=Mock(returncode=0,stdout=b"Question 8: solve x=2.",stderr=b""))
    def test_workspace_import_from_google_drive(self,run,executable,mapping,choose,wsl):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve()
            ai=Mock(model="test")
            ws=Workspace(ai,Mock(),Mock(),atomic_write,root)
            ws.command("/import")
            choose.assert_called_once_with(wsl=True,raw_windows=True)
            self.assertEqual(len(ws.attachments),1)
            self.assertEqual(ws.attachments[0].parent,root/"imports")
            self.assertEqual(ws.attachments[0].read_bytes(),b"Question 8: solve x=2.")
            ai.generate.assert_not_called()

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
