import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
import main
from effort import active_scope
from model_management import (model_metadata,effective_context,telemetry,generation_metrics,
                              metric_line,loaded_models,validate_context,review_generate)
from workspace import Workspace

class ManagementTests(unittest.TestCase):
    def test_capability_metadata(self):
        info=model_metadata({"capabilities":["completion","thinking"],"model_info":{
            "general.architecture":"qwen3","qwen3.context_length":4096,
            "vision.context_length":256},"details":{"parameter_size":"8B"}})
        self.assertEqual(info["context_length"],4096)
        self.assertEqual(effective_context(16384,info),4096)
        self.assertEqual(effective_context(2048,info),2048)
        self.assertEqual(effective_context(16384,model_metadata({})),16384)
        self.assertEqual(validate_context("8192"),8192)
        with self.assertRaises(ValueError):
            validate_context("999999")
    def test_measured_metrics_and_loaded_memory(self):
        m=generation_metrics({"eval_count":120,"eval_duration":3000000000,
                              "prompt_eval_count":512},"model",4096)
        t=telemetry(m)
        self.assertEqual(t["tokens_per_second"],40)
        self.assertIn("512/4,096",metric_line(t))
        self.assertIsNone(telemetry({})["tokens_per_second"])
        self.assertEqual(loaded_models({"models":[{"name":"model","size":10,"size_vram":5}]}),
                         [{"name":"model","size":10,"size_vram":5}])
    @patch("main.requests.post")
    def test_model_inspection_and_effective_context(self,post):
        ai=main.Ollama("test","localhost:11434")
        response=post.return_value.__enter__.return_value
        response.json.return_value={"capabilities":["completion"],"model_info":{
            "general.architecture":"test","test.context_length":4096}}
        ai.inspect_model()
        self.assertEqual(post.call_args.args[0],"http://localhost:11434/api/show")
        post.return_value.json.return_value={"response":"Math.","done":True,"eval_count":12,
            "eval_duration":1000000000,"prompt_eval_count":35}
        self.assertEqual(ai.generate("Explain"),"Math.")
        self.assertEqual(post.call_args.kwargs["json"]["options"]["num_ctx"],4096)
        self.assertEqual(ai.metrics[-1]["context_limit"],4096)
        ai.capabilities["embed"]={"capabilities":["embedding"]}
        with self.assertRaises(main.GenerationError):
            ai.generate("Math",model="embed")
    def test_reviewer_only_for_review_passes(self):
        ai=Mock(model="author",reviewer="reviewer")
        body=r"$2+2=4$"
        ai.generate.side_effect=[body,body,body,'{"claims":[]}']
        with active_scope("deep"):
            result,_=main.reviewed_unit(ai,"Explain","s1:",[])
        self.assertEqual(result,body)
        calls=ai.generate.call_args_list
        self.assertNotIn("model",calls[0].kwargs)
        self.assertEqual(calls[1].kwargs["model"],"reviewer")
        self.assertEqual(calls[2].kwargs["model"],"reviewer")
        self.assertNotIn("model",calls[3].kwargs)
    def test_reviewer_validation_and_checkpoint_identity(self):
        ai=main.Ollama("author","localhost:11434")
        old=main.checkpoint_path(ai,"Write notes",Path("documents"))
        with patch.object(ai,"list_models",return_value=[{"name":"reviewer:latest"}]), \
             patch.object(ai,"inspect_model",return_value={"capabilities":["completion"],"remote":False}):
            ai.set_reviewer("reviewer")
            self.assertEqual(ai.reviewer,"reviewer:latest")
            self.assertNotEqual(old,main.checkpoint_path(ai,"Write notes",Path("documents")))
            with self.assertRaises(main.GenerationError):
                ai.set_reviewer("missing")
            self.assertEqual(ai.reviewer,"reviewer:latest")
            ai.set_reviewer(None)
            self.assertIsNone(ai.reviewer)
    def test_workspace_context_and_stats(self):
        with tempfile.TemporaryDirectory() as tmp:
            ai=main.Ollama("author","localhost:11434")
            ws=Workspace(ai,Mock(),Mock(),main.atomic_write,Path(tmp))
            ws.command("/context 8192")
            self.assertEqual(ai.context,8192)
            with patch.object(ai,"running_models",return_value=[{"name":"author","size":4000000000,"size_vram":2000000000}]), \
                 patch("workspace.message") as message:
                ws.command("/stats")
                self.assertIn("VRAM 2.00 GB",message.call_args.args[0])
                self.assertIn("not free RAM/VRAM",message.call_args.args[0])

if __name__=="__main__":
    unittest.main()
