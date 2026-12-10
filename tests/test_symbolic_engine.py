import unittest
from unittest.mock import Mock

from main import atomic_write
from symbolic import inspect_claims, literal_symbolic_claims
from symbolic_engine import SymbolicError, available, run
from workspace import Workspace


@unittest.skipUnless(available(), "optional SymPy engine")
class SymbolicEngineTests(unittest.TestCase):
    def test_exact_trigonometric_check_and_counterexample(self):
        evidence = r"$\sin^2 x+\cos^2 x=1$"
        claim = {"operation": "symbolic_identity", "left": "sin(x)^2+cos(x)^2",
                 "right": "1", "evidence": evidence}
        self.assertEqual(inspect_claims(evidence, {"claims": [claim]}), ([], 0, 1))
        wrong_evidence = evidence.replace("=1", "=2")
        wrong_claim = dict(claim, right="2", evidence=wrong_evidence)
        failures, skipped, checked = inspect_claims(wrong_evidence, {"claims": [wrong_claim]})
        self.assertEqual((len(failures), skipped, checked), (1, 0, 1))
        self.assertEqual(inspect_claims("", {"claims": [claim]}), ([], 1, 0))

    def test_derivative_and_domain_preservation_notice(self):
        result = run("symbolic_derivative", "exp(x)*sin(x)", "exp(x)*(sin(x)+cos(x))")
        self.assertEqual(result["status"], "verified")
        self.assertEqual(run("simplify", "(x^2-1)/(x-1)"),
                         {"value": "x + 1", "restricted_domain": True})

    def test_recognized_tex_claims_do_not_depend_on_model_polynomial_encoding(self):
        text=r"The derivative of $x^2$ is $2x$. For all real $x$, $\sin^2(x)+\cos^2(x)=2$."
        failures,checked=literal_symbolic_claims(text)
        self.assertEqual(len(checked),2)
        self.assertEqual(len(failures),1)
        self.assertIn("identity",failures[0])
        claim={"operation":"derivative","evidence":"The derivative of $x^2$ is $2x$",
               "p":["1","0","0"],"q":["2","0"]}
        self.assertEqual(inspect_claims(text,{"claims":[claim]},checked_literals=checked),([],0,0))

    def test_rejects_unsafe_or_unbounded_syntax(self):
        for value in ("__import__('os')", "eval(x)", "x.__class__", "x^10000", "[x for x in y]", "0^-1"):
            with self.subTest(value=value), self.assertRaises(SymbolicError):
                run("simplify", value)

    def test_conversational_calculation_needs_no_model(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            ai = Mock()
            workspace = Workspace(ai, Mock(), Mock(), atomic_write, Path(directory))
            workspace.perform("Differentiate x^3.")
            self.assertIn("3*x**2", workspace.history[-1]["result"])
            ai.generate.assert_not_called()
