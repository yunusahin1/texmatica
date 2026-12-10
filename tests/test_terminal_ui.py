import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from prompt_toolkit.document import Document
from prompt_toolkit.completion import CompleteEvent
from terminal_ui import Activity, WorkspaceCompleter, safe
from main import Ollama, OutputTruncated, GenerationError

class TerminalTests(unittest.TestCase):
    def test_stream_collects_answer_but_not_thoughts(self):
        progress=Mock()
        response=Mock()
        response.iter_lines.return_value=[
            json.dumps({"thinking":"private fragment","response":"","done":False}).encode(),
            json.dumps({"thinking":"","response":"First ","done":False}).encode(),
            json.dumps({"response":"part.","done":True,"eval_count":7}).encode()]
        data=Ollama.read_stream(response,progress)
        self.assertEqual(data["response"],"First part.")
        self.assertEqual(data["thinking"],"")
        self.assertEqual(data["eval_count"],7)
        progress.receive.assert_any_call("private fragment","")

    def test_stream_without_final_event(self):
        response=Mock()
        response.iter_lines.return_value=[b'{"response":"partial","done":false}']
        with self.assertRaises(OutputTruncated):
            Ollama.read_stream(response,Mock())

    def test_stream_error(self):
        response=Mock()
        response.iter_lines.return_value=[b'{"error":"model unavailable"}']
        with self.assertRaises(GenerationError):
            Ollama.read_stream(response,Mock())

    @patch("main.requests.post")
    @patch("main.Activity")
    def test_terminal_inference_requests_stream(self,activity,post):
        progress=activity.return_value.__enter__.return_value
        progress.enabled=True
        response=post.return_value.__enter__.return_value
        response.iter_lines.return_value=[b'{"thinking":"working","done":false}',
            b'{"response":"Final answer","done":true,"eval_count":4}']
        ai=Ollama("gemma4","localhost:11434")
        self.assertEqual(ai.generate("prompt",phase="Writing mathematics"),"Final answer")
        self.assertTrue(post.call_args.kwargs["stream"])
        self.assertTrue(post.call_args.kwargs["json"]["stream"])
        progress.complete.assert_called_once()

    def test_activity_counters_and_sanitization(self):
        with Activity("test",enabled=False) as progress:
            progress.receive("hidden","")
            progress.receive("","answer")
            progress.complete({"eval_count":4})
        self.assertEqual(progress.thinking_chars,6)
        self.assertEqual(progress.output_chars,6)
        self.assertEqual(progress.tokens,4)
        self.assertEqual(safe("\x1b[31mhi\x07"),"[31mhi")

    def test_file_completion_and_commands(self):
        completer=WorkspaceCompleter(lambda:[Path("documents/book.tex"),Path("my notes.tex")])
        event=CompleteEvent(completion_requested=True)
        self.assertEqual([c.text for c in completer.get_completions(Document("/di"),event)],["/diff"])
        self.assertEqual([c.text for c in completer.get_completions(Document("Edit @doc"),event)],["@documents/book.tex"])
        self.assertEqual([c.text for c in completer.get_completions(Document('Edit @"my'),event)],['@"my notes.tex"'])
        self.assertEqual([c.text for c in completer.get_completions(Document("/open my"),event)],['"my notes.tex"'])

if __name__=="__main__":
    unittest.main()
