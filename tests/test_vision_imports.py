import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from pypdf import PdfWriter

from document_imports import MAX_IMAGE_PIXELS, import_document
from main import GenerationError, Ollama, atomic_write
from retrieval import retrieve
from system_clipboard import read_windows_image
from workspace import Workspace, references


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jKf0AAAAASUVORK5CYII=")


class VisionImportTests(unittest.TestCase):
    def test_transcription_is_labelled_and_import_preserves_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source = root / "homework.png"
            source.write_bytes(PNG)
            imported = import_document(source, root)
            vision = Mock(return_value=r"Question 1. Solve $x+2=5$.")
            context, records = retrieve([imported], "Solve question 1", root=root, vision=vision)
            vision.assert_called_once_with(PNG)
            self.assertEqual(imported.read_bytes(), PNG)
            self.assertEqual(records[0]["source_kind"], "vision transcription")
            self.assertIn("vision transcriptions", context)
            self.assertEqual(references("@homework.png Solve question 1")[0], [Path("homework.png")])

    def test_image_dimensions_are_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "large.png"
            source.write_bytes(PNG[:16] + (MAX_IMAGE_PIXELS + 1).to_bytes(4, "big") + PNG[20:])
            with self.assertRaisesRegex(ValueError, "pixel limit"):
                import_document(source, source.parent)

    @patch("retrieval.render_pdf_page", return_value=PNG)
    def test_scan_page_selection_limits_visual_work(self, render):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source = root / "scan.pdf"
            writer = PdfWriter()
            for _ in range(4):
                writer.add_blank_page(200, 200)
            with source.open("wb") as out:
                writer.write(out)
            imported = import_document(source, root)
            vision = Mock(return_value="Solve 3x + 1 = 10.")
            with self.assertRaisesRegex(ValueError, "At most 3"):
                retrieve([imported], "Solve the whole worksheet", vision=vision)
            render.assert_not_called()
            _, records = retrieve([imported], "Explain page 3", vision=vision)
            render.assert_called_once_with(imported, 3)
            self.assertEqual(records[0]["page"], 3)
            self.assertEqual(records[0]["source_kind"], "vision transcription")

    @patch("workspace.read_windows_image", return_value=PNG)
    def test_clipboard_import_is_read_only_and_does_not_call_model(self, read):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            ai = Mock()
            workspace = Workspace(ai, Mock(), Mock(), atomic_write, root)
            workspace.command("/paste-image")
            read.assert_called_once()
            self.assertEqual(workspace.attachments[0].read_bytes(), PNG)
            self.assertIsNone(workspace.active)
            ai.generate.assert_not_called()

    @patch("system_clipboard.powershell_executable", return_value="powershell.exe")
    @patch("system_clipboard.subprocess.run")
    def test_clipboard_reader_uses_sta_and_reports_empty_clipboard(self, run, executable):
        run.return_value = Mock(returncode=0, stdout=PNG)
        self.assertEqual(read_windows_image(wsl=True), PNG)
        self.assertIn("-STA", run.call_args.args[0])
        run.return_value.stdout = b""
        with self.assertRaisesRegex(ValueError, "clipboard has no image"):
            read_windows_image(wsl=True)

    @patch("main.requests.post")
    def test_local_vision_generation_sends_image_bytes(self, post):
        ai = Ollama("vision", "localhost:11434")
        ai.capabilities["vision"] = {"remote": False, "capabilities": ["vision", "completion"]}
        post.return_value.json.return_value = {"done": True, "response": "x = 2"}
        self.assertEqual(ai.transcribe_image(PNG), "x = 2")
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["images"], [base64.b64encode(PNG).decode("ascii")])
        self.assertEqual(payload["model"], "vision")

    @patch("main.requests.post")
    def test_remote_and_text_only_models_cannot_receive_images(self, post):
        ai = Ollama("model", "localhost:11434")
        for info in ({"remote": True, "capabilities": ["vision", "completion"]},
                     {"remote": False, "capabilities": ["completion"]}):
            ai.capabilities["model"] = info
            with self.assertRaisesRegex(GenerationError, "local Ollama model with vision"):
                ai.transcribe_image(PNG)
        post.assert_not_called()
