import io
import unittest
from unittest.mock import Mock, patch
from pathlib import Path
from rich.console import Console
from terminal_ui import TaskView, Activity, stage, result, message, ACTIVE_TASK, duration

class TaskViewTests(unittest.TestCase):
    def test_compact_lifecycle_and_stream_stats(self):
        out=Console(file=io.StringIO(),width=76,force_terminal=False)
        with TaskView(enabled=True,out=out) as task:
            stage("Section 1/3 · Definitions")
            with Activity("Writing mathematics",enabled=True) as activity:
                activity.receive("hidden reasoning","")
                self.assertEqual(task.state,"thinking")
                activity.receive("","LaTeX")
                self.assertEqual(task.state,"generating")
                activity.complete({"eval_count":41})
            self.assertEqual(task.section_count,(1,3))
            message("Warning: optional check incomplete","yellow",error=True)
            result("Created: documents/notes.tex")
            result("PDF: documents/notes.pdf")
        self.assertIsNone(ACTIVE_TASK.get())
        display=out.file.getvalue()
        self.assertIn("Completed with notices",display)
        self.assertIn("41 generated tokens",display)
        self.assertIn("notes.tex",display)
        self.assertIn("notes.pdf",display)
        self.assertNotIn("hidden reasoning",display)
        self.assertIn("Writing mathematics",task.details())

    def test_failure_cleanup_and_log(self):
        out=Console(file=io.StringIO(),width=64,force_terminal=False)
        with self.assertRaises(ValueError):
            with TaskView(enabled=True,out=out) as task:
                raise ValueError("Ollama unavailable")
        self.assertIsNone(ACTIVE_TASK.get())
        self.assertTrue(task.failed)
        self.assertIn("Ollama unavailable",task.details())

    def test_explicit_failure_not_reported_as_success(self):
        out=Console(file=io.StringIO(),width=76,force_terminal=False)
        with TaskView(enabled=True,out=out) as task:
            task.failed=True
        self.assertTrue(task.failed)
        self.assertIn("Stopped",out.file.getvalue())

    def test_narrow_terminal(self):
        out=Console(file=io.StringIO(),width=36,force_terminal=False)
        with TaskView(enabled=True,out=out):
            stage("Section 12/30 · A long mathematical heading")
            result("Created: documents/a-long-file-name.tex")
        self.assertIn("Completed",out.file.getvalue())

    def test_duration(self):
        self.assertEqual(duration(61.2),"1m 01s")
        self.assertEqual(duration(2.3),"2.3s")

if __name__=="__main__":
    unittest.main()
