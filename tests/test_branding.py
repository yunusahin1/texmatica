import io
import os
import unittest
from pathlib import Path
from contextlib import redirect_stdout
from unittest.mock import patch
import main
from terminal_ui import banner

class BrandingTests(unittest.TestCase):
    @patch("terminal_ui.interactive", return_value=False)
    def test_banner(self, interactive):
        output=io.StringIO()
        with redirect_stdout(output):
            banner("gemma4:latest",Path("."))
        self.assertIn("TeXMatica",output.getvalue())

    @patch("main.generate_document",return_value=Path("notes.tex"))
    @patch.dict(os.environ,{"TEXMATICA_MODEL":"gemma4:new","TUTORIAL_MODEL":"gemma4:old"})
    def test_new_model_environment_precedes_legacy(self,generate):
        self.assertEqual(main.main(["Create notes"]),0)
        self.assertEqual(generate.call_args.args[0].model,"gemma4:new")

if __name__=="__main__":
    unittest.main()
