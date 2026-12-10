import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import texcheck

PDF = b"%PDF-1.5\nfake test output\n%%EOF\n"

class LocalCompilerTests(unittest.TestCase):
    @patch("texcheck.local_available",return_value=True)
    @patch("texcheck.local_tools",return_value=("/usr/bin/bwrap","/usr/bin/lualatex"))
    @patch("texcheck.compile_local",return_value={"ok":True,"pdf":PDF,"log":"","backend":"local"})
    @patch("texcheck.compile_docker")
    def test_prefers_local(self,docker,local,tools,available):
        self.assertEqual(texcheck.compile_source("source")["backend"],"local")
        local.assert_called_once_with("source",tools.return_value)
        docker.assert_not_called()

    @patch("texcheck.local_available",return_value=False)
    @patch("texcheck.compile_docker",return_value={"ok":True,"pdf":PDF,"log":""})
    def test_falls_back_to_docker(self,docker,available):
        self.assertTrue(texcheck.compile_source("source")["ok"])
        docker.assert_called_once_with("source")

    @patch("texcheck.local_available",return_value=True)
    @patch("texcheck.local_tools",return_value=("/usr/bin/bwrap","/usr/bin/lualatex"))
    @patch("texcheck.compile_local",side_effect=texcheck.CompileError("namespace error"))
    @patch("texcheck.docker_available",return_value=False)
    def test_no_unisolated_fallback(self,docker,local,tools,available):
        with self.assertRaises(texcheck.CompileError):
            texcheck.compile_source("source")

    @patch("texcheck.sys.platform","linux")
    @patch("texcheck.shutil.which",side_effect=lambda name: "/usr/bin/lualatex" if name=="lualatex" else None)
    def test_missing_bwrap_hint(self,which):
        self.assertIn("sudo apt install bubblewrap",texcheck.compiler_setup_hint())

    @patch("texcheck.subprocess.run")
    def test_sandbox_command_and_binary_transport(self,run):
        def fake_run(args,**kwargs):
            kwargs["stdout"].write(PDF)
            kwargs["stderr"].write(b"Output written on document.pdf (1 page, 20 bytes).")
            return Mock(returncode=0)
        run.side_effect=fake_run
        result=texcheck.compile_local("math",("/usr/bin/bwrap","/usr/bin/lualatex"))
        self.assertEqual(result["pdf"],PDF)
        self.assertEqual(result["engine"],"lualatex")
        args=run.call_args.args[0]
        self.assertIn("--unshare-all",args)
        self.assertIn("--clearenv",args)
        self.assertNotIn("--share-net",args)
        self.assertNotIn("--bind",args)
        self.assertNotIn("/home",args)
        self.assertIn("--tmpfs",args)
        self.assertIn("--fsize=67108864",args)
        self.assertIn("-no-shell-escape",texcheck.LOCAL_SCRIPT)
        self.assertEqual(run.call_args.kwargs["input"],b"math")

    def test_engine_selection_and_fallback(self):
        lua = ("/usr/bin/bwrap","/usr/bin/lualatex")
        pdf = ("/usr/bin/bwrap","/usr/bin/pdflatex")
        failure = {"ok":False,"log":"luaotfload: no writable cache path\nstack traceback\nFatal error"}
        success = {"ok":True,"log":"","pdf":PDF,"backend":"local","engine":"pdflatex"}
        with patch("texcheck.local_available",return_value=True), \
             patch("texcheck.local_tools",side_effect=lambda name=None: pdf if name=="pdflatex" else lua), \
             patch("texcheck.compile_local",side_effect=[failure,success]) as compile_, \
             patch("texcheck.compile_docker") as docker:
            self.assertEqual(texcheck.compile_source("Unicode: λ")["engine"],"pdflatex")
            self.assertEqual([c.args[1] for c in compile_.call_args_list],[lua,pdf])
            docker.assert_not_called()
        with patch("texcheck.local_available",return_value=True), \
             patch("texcheck.local_tools",side_effect=lambda name=None: pdf if name=="pdflatex" else lua), \
             patch("texcheck.compile_local",return_value=success) as compile_:
            texcheck.compile_source(r"\documentclass{article}\begin{document}$ab+1$\end{document}")
            compile_.assert_called_once()
            self.assertEqual(compile_.call_args.args[1],pdf)

    def test_real_document_errors_do_not_switch_engines(self):
        failure = {"ok":False,"log":"./document.tex:7: Undefined control sequence."}
        with patch("texcheck.local_available",return_value=True), \
             patch("texcheck.local_tools",side_effect=lambda name=None: ("/usr/bin/bwrap","/usr/bin/"+(name or "lualatex"))), \
             patch("texcheck.compile_local",return_value=failure) as compile_:
            self.assertEqual(texcheck.compile_source("text"),failure)
            compile_.assert_called_once()

    def test_first_diagnostic_and_cache(self):
        log="luaotfload | error: no writable cache path\n" + ("traceback\n"*200)
        self.assertIn("no writable cache path",texcheck.compiler_diagnostic(log))
        self.assertIn('mkdir -p "$TEXMFVAR" "$TEXMFCONFIG" "$TEXMFCACHE"',texcheck.LOCAL_SCRIPT)
        self.assertTrue(texcheck.prefers_pdftex(r"\ifPDFTeX \else \usepackage{fontspec}\fi"))
        self.assertFalse(texcheck.prefers_pdftex(r"\usepackage{fontspec}"))
        self.assertFalse(texcheck.prefers_pdftex("Линейная алгебра"))

    def test_font_cache_notice_does_not_hide_a_document_error(self):
        log=("luaotfload | db : Font names database not found, generating new one.\n"
             "./document.tex:78: Improper \\prevdepth.\n"
             "./document.tex:78:  ==> Fatal error occurred, no output PDF file produced!")
        self.assertFalse(texcheck.startup_failure(log))
        self.assertTrue(texcheck.compiler_diagnostic(log).startswith("./document.tex:78"))

@unittest.skipUnless(os.getenv("TEXMATICA_RUN_LOCAL_TEX_TEST")=="1","optional real local TeX integration")
class LocalIntegrationTests(unittest.TestCase):
    def test_real_local_pdf(self):
        self.assertTrue(texcheck.local_available(),"Local TeX Live/Bubblewrap unavailable")
        source=r"\documentclass{article}\begin{document}$ab+1=4$\end{document}"
        result=texcheck.compile_source(source)
        self.assertTrue(result["ok"],result["log"])
        self.assertEqual(result["backend"],"local")
        self.assertTrue(texcheck.valid_pdf(result["pdf"]))

    def test_real_lualatex_unicode(self):
        import main
        plan={"title":"Линейная алгебра","kind":"notes","language":"ru","notation":"",
              "sections":[{"title":"Матрицы","scope":"test","subsections":[]}]}
        source=main.assemble(plan,["Матрица $A$."])
        local=texcheck.compile_local(source,texcheck.local_tools("lualatex"))
        self.assertTrue(local["ok"],local["log"])
        self.assertEqual(local["engine"],"lualatex")

    def test_local_publication_plot(self):
        import main
        plan={"title":"Functions","kind":"notes","notation":"",
              "publication_style":"lecture","sections":[{"title":"Graph","scope":"test","subsections":[]}]}
        body=r"\begin{tikzpicture}\begin{axis}[domain=-1:1]\addplot {x^2};\end{axis}\end{tikzpicture}"
        result=texcheck.compile_local(main.assemble(plan,[body]),texcheck.local_tools("pdflatex"))
        self.assertTrue(result["ok"],result["log"])
        self.assertEqual(result["engine"],"pdflatex")

    def test_host_file_not_mounted(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"host-only.tex"
            path.write_text("PRIVATE",encoding="utf-8")
            source=(r"\documentclass{article}\begin{document}\IfFileExists{"
                    +path.as_posix()+r"}{\errmessage{Host path leaked}}{Isolated.}\end{document}")
            result=texcheck.compile_source(source)
            self.assertTrue(result["ok"],result["log"])
            self.assertEqual(result["backend"],"local")

if __name__=="__main__":
    unittest.main()
