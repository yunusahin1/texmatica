import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from prompt_toolkit.input import DummyInput, create_pipe_input
from prompt_toolkit.output import DummyOutput
from terminal_ui import UI_SINK, TaskView, Activity, stage, result, message, CANCEL_EVENT, check_cancelled
from full_workspace import FullWorkspace, explorer_rows
from workspace import Workspace
from main import atomic_write

class FullWorkspaceTests(unittest.TestCase):
    def test_explorer_file_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/"documents"
            folder.mkdir()
            source=folder/"notes.tex"
            source.write_text("Math",encoding="utf-8")
            pdf=source.with_suffix(".pdf")
            pdf.write_bytes(b"pdf")
            rows=explorer_rows(root,[Path("documents/notes.tex")])
            self.assertEqual([r[0] for r in rows],["folder","tex","pdf"])
            self.assertEqual(rows[-1][2],pdf.resolve())

    def test_construction_and_safe_transcript(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws=Workspace(Mock(model="gemma4"),Mock(),Mock(),atomic_write,Path(tmp))
            app=FullWorkspace(ws,input=DummyInput(),output=DummyOutput())
            app.append("A model cannot execute /exit here \x1b[31m")
            self.assertIn("/exit",app.transcript)
            self.assertNotIn("\x1b",app.transcript)
            self.assertTrue(app.app.full_screen)
            self.assertEqual(app.current_rows(),[])

    def test_interactive_input_and_exit(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                ws=Workspace(Mock(model="gemma4"),Mock(),Mock(),atomic_write,Path(tmp))
                with create_pipe_input() as pipe:
                    screen=FullWorkspace(ws,input=pipe,output=DummyOutput())
                    async def type_commands():
                        await asyncio.sleep(.15)
                        pipe.send_text("/status\r")
                        for _ in range(100):
                            if "Model: gemma4" in screen.transcript and not screen.busy:
                                break
                            await asyncio.sleep(.02)
                        self.assertIn("Model: gemma4",screen.transcript)
                        pipe.send_text("/exit\r")
                    run=asyncio.create_task(screen.app.run_async())
                    writer=asyncio.create_task(type_commands())
                    try:
                        await asyncio.wait_for(writer,5)
                        self.assertEqual(await asyncio.wait_for(run,5),0)
                    finally:
                        if not run.done():
                            run.cancel()
        asyncio.run(scenario())

    def test_typing_and_paste_recover_input_focus(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                ws=Workspace(Mock(model="gemma4"),Mock(),Mock(),atomic_write,Path(tmp))
                with create_pipe_input() as pipe:
                    screen=FullWorkspace(ws,input=pipe,output=DummyOutput())
                    async def type_commands():
                        await asyncio.sleep(.15)
                        # Explicitly focus the transcript, then type a request
                        # without switching terminal tabs or pressing F3.
                        screen.app.layout.focus(screen.chat)
                        pipe.send_text("hello")
                        for _ in range(100):
                            if screen.editor.text=="hello":
                                break
                            await asyncio.sleep(.02)
                        self.assertEqual(screen.editor.text,"hello")
                        self.assertTrue(screen.app.layout.has_focus(screen.editor))
                        screen.app.layout.focus(screen.chat)
                        pipe.send_text("\x1b[200~ world\x1b[201~")
                        for _ in range(100):
                            if screen.editor.text=="hello world":
                                break
                            await asyncio.sleep(.02)
                        self.assertEqual(screen.editor.text,"hello world")
                        pipe.send_text("\x0c")
                        await asyncio.sleep(.1)
                        self.assertEqual(screen.editor.text,"hello world")
                        self.assertTrue(screen.app.layout.has_focus(screen.editor))
                        screen.editor.text=""
                        pipe.send_text("/exit\r")
                    run=asyncio.create_task(screen.app.run_async())
                    writer=asyncio.create_task(type_commands())
                    try:
                        await asyncio.wait_for(writer,8)
                        self.assertEqual(await asyncio.wait_for(run,5),0)
                    finally:
                        if not run.done():
                            run.cancel()
        asyncio.run(scenario())

    def test_task_events_without_nested_live(self):
        events=[]
        token=UI_SINK.set(lambda kind,value:events.append((kind,value)))
        try:
            with TaskView(enabled=True) as task:
                stage("Section 1/2 · Example")
                with Activity("Writing mathematics",enabled=True) as activity:
                    activity.receive("private","")
                    activity.receive("","body")
                    activity.complete({"eval_count":5})
                result("Created: notes.tex",path=Path("notes.tex"))
                message("Warning: limited coverage","yellow",error=True)
            self.assertIsNone(task.live)
            self.assertTrue(any(k=="task" and v and v["section_count"]==(1,2) for k,v in events))
            self.assertTrue(any(k=="summary" and any("notes.tex" in item for item in v["artifacts"]) for k,v in events))
            self.assertNotIn("private",str(events))
        finally:
            UI_SINK.reset(token)

    def test_cancel_token(self):
        import threading
        event=threading.Event()
        token=CANCEL_EVENT.set(event)
        try:
            check_cancelled()
            event.set()
            with self.assertRaises(KeyboardInterrupt):
                check_cancelled()
        finally:
            CANCEL_EVENT.reset(token)

if __name__=="__main__":
    unittest.main()
