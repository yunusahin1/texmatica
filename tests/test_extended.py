import unittest
from unittest.mock import patch, Mock
from symbolic import verify_claim, CheckError
from texcheck import error_unit, compile_source
import main

def claim(op, **kwargs):
    return dict(operation=op, **kwargs)

class ExtendedTests(unittest.TestCase):
    def test_rational(self):
        self.assertTrue(verify_claim(claim("rational_identity", p=["-1","0","1"], den_p=["-1","1"], q=["1","1"], den_q=["1"])))
        self.assertTrue(verify_claim(claim("rational_derivative", p=["1"], den_p=["0","1"], q=["-1"], den_q=["0","0","1"])))
        self.assertFalse(verify_claim(claim("rational_derivative", p=["1"], den_p=["0","1"], q=["1"], den_q=["0","0","1"])))
        with self.assertRaises(CheckError):
            verify_claim(claim("rational_identity", p=["1"], den_p=["0"], q=["1"], den_q=["1"]))

    def test_matrices(self):
        a = [["1","2"],["3","4"]]
        self.assertTrue(verify_claim(claim("determinant", matrix_a=a, result="-2")))
        self.assertTrue(verify_claim(claim("matrix_inverse", matrix_a=a, matrix_b=[["-2","1"],["3/2","-1/2"]])))
        self.assertTrue(verify_claim(claim("linear_solution", matrix_a=a, matrix_b=[["1"],["2"]], matrix_c=[["5"],["11"]])))
        self.assertFalse(verify_claim(claim("matrix_product", matrix_a=a, matrix_b=a, matrix_c=a)))
        self.assertFalse(verify_claim(claim("determinant", matrix_a=a, result="2")))

    def test_map_error(self):
        source = "head\n% tutorial-unit 1\nbad\n% tutorial-end-unit\n% tutorial-unit 2\ntext"
        self.assertEqual(error_unit(source, "./document.tex:3: Undefined control sequence."), 0)
        self.assertIsNone(error_unit(source, "./document.tex:1: Undefined control sequence."))

    @patch("texcheck.local_available", return_value=False)
    @patch("texcheck.shutil.which", return_value="/usr/bin/docker")
    @patch("texcheck.subprocess.run")
    def test_no_host_mount_or_network(self, run, which, local):
        def fake_run(args, **kwargs):
            if "run" in args:
                kwargs["stdout"].write(b"%PDF-1.5\nmock\n%%EOF\n")
                kwargs["stderr"].write(b"Output written on document.pdf (1 page, 20 bytes).")
            return Mock(returncode=0)
        run.side_effect = fake_run
        outcome = compile_source("source")
        self.assertTrue(outcome["ok"])
        self.assertTrue(outcome["pdf"].startswith(b"%PDF-"))
        self.assertIn("Output written", outcome["log"])
        args = run.call_args_list[0].args[0]
        for option in ["--network=none","--read-only","--cap-drop=ALL","--pull=never"]:
            self.assertIn(option,args)
        self.assertNotIn("-v",args)
        self.assertNotIn("--privileged",args)

    @patch("main.compiler_available", return_value=True)
    @patch("main.compile_source")
    @patch("main.reviewed_unit")
    def test_compiler_repair(self, review, compile_, available):
        plan = {"title":"Test","kind":"article","notation":"",
                "sections":[{"title":"Test","scope":"Test","subsections":[]}]}
        bad = r"\notacommand"
        source = main.assemble(plan,[bad])
        line = source.splitlines().index(bad)+1
        compile_.side_effect = [{"ok":False,"log":f"./document.tex:{line}: error"},
                                {"ok":True,"log":""}]
        review.return_value = ("Corrected.",[])
        bodies,warnings = main.compiler_review(Mock(),"test",plan,[bad])
        self.assertEqual(bodies,["Corrected."])
        self.assertEqual(warnings,[])

if __name__ == "__main__":
    unittest.main()
