import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import main
from workspace import Workspace, load_model_preference, SessionError
from terminal_ui import choose_model

MODELS=[{"name":"gemma4:latest","size":4000000000},{"name":"qwen3:8b","size":5000000000}]

class ModelSelectionTests(unittest.TestCase):
    @patch("main.requests.get")
    def test_tags_discovery(self,get):
        response=get.return_value.__enter__.return_value
        response.json.return_value={"models":[
            {"name":"qwen3:8b","size":5000000000,"details":{"parameter_size":"8B","quantization_level":"Q4_K_M"}},
            {"model":"gemma4:latest"},{"name":"remote:cloud"},
            {"name":"remote","remote_host":"example.org"},
            {"name":"bad\nname"},None]}
        ai=main.Ollama("gemma4:latest","localhost:11434")
        models=ai.list_models()
        self.assertEqual([m["name"] for m in models],["gemma4:latest","qwen3:8b"])
        self.assertEqual(models[1]["parameters"],"8B")
        self.assertEqual(get.call_args.args[0],"http://localhost:11434/api/tags")

    def test_switch_and_persist(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            ai=Mock(model="gemma4:latest",url="http://localhost:11434/api/generate")
            ai.list_models.return_value=MODELS
            ws=Workspace(ai,Mock(),Mock(),main.atomic_write,root)
            self.assertTrue(ws.command("/model qwen3:8b"))
            self.assertEqual(ai.model,"qwen3:8b")
            self.assertEqual(load_model_preference(root,ai.url),"qwen3:8b")
            self.assertIsNone(load_model_preference(root,"http://different/api/generate"))
            with self.assertRaises(SessionError):
                ws.command("/model missing")
            self.assertEqual(ai.model,"qwen3:8b")
            ai.generate.assert_not_called()

    @patch("workspace.choose_model",return_value=None)
    def test_cancel_preserves_choice(self,choose):
        with tempfile.TemporaryDirectory() as tmp:
            ai=Mock(model="gemma4:latest",url="http://localhost:11434/api/generate")
            ai.list_models.return_value=MODELS
            ws=Workspace(ai,Mock(),Mock(),main.atomic_write,Path(tmp))
            ws.select_model()
            self.assertEqual(ai.model,"gemma4:latest")
            self.assertIsNone(load_model_preference(Path(tmp),ai.url))

    @patch("workspace.choose_model")
    def test_single_installed_model_auto_selected(self,choose):
        with tempfile.TemporaryDirectory() as tmp:
            ai=Mock(model="missing",url="http://localhost:11434/api/generate")
            ai.list_models.return_value=[MODELS[1]]
            ws=Workspace(ai,Mock(),Mock(),main.atomic_write,Path(tmp))
            ws.select_model(startup=True)
            self.assertEqual(ai.model,"qwen3:8b")
            choose.assert_not_called()
            ws.select_model(startup=True)
            choose.assert_not_called()

    @patch("main.generate_document",return_value=Path("notes.tex"))
    def test_explicit_model_flag(self,generate):
        self.assertEqual(main.main(["--model","qwen3:8b","Create notes"]),0)
        self.assertEqual(generate.call_args.args[0].model,"qwen3:8b")

    @patch("terminal_ui.interactive",return_value=False)
    @patch("builtins.input",return_value="2")
    def test_plain_selector(self,input_,interactive):
        self.assertEqual(choose_model(MODELS,"gemma4:latest"),"qwen3:8b")

if __name__=="__main__":
    unittest.main()
