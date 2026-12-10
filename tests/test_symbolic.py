import json
import unittest
from unittest.mock import Mock
from symbolic import CheckError, verify_claim, check_claims
import main

def claim(operation, p, q=None, a="0", b="0", result="0", evidence="calculation"):
    return {"operation": operation, "p": p, "q": q or ["0"], "a": a,
            "b": b, "result": result, "evidence": evidence}

class ExactMathTests(unittest.TestCase):
    def test_supported_calculations(self):
        cases = [
            claim("identity", ["1","2","1"], ["1","2","1","0"]),
            claim("derivative", ["2","0","3"], ["0","6"]),
            claim("antiderivative", ["0","2"], ["7","0","1"]),
            claim("definite_integral", ["0","0","1"], a="0", b="2", result="8/3"),
            claim("value", ["1","2"], a="-1/2", result="0"),
            claim("root", ["-4","0","1"], a="-2"),
        ]
        for c in cases:
            with self.subTest(c=c):
                self.assertTrue(verify_claim(c))

    def test_false_calculations(self):
        self.assertFalse(verify_claim(claim("derivative", ["0","0","3"], ["0","3"])))
        self.assertFalse(verify_claim(claim("antiderivative", ["1"], ["0","2"])))
        self.assertFalse(verify_claim(claim("definite_integral", ["0","1"], a="0", b="2", result="1")))
        self.assertFalse(verify_claim(claim("root", ["-4","0","1"], a="1")))
        self.assertFalse(verify_claim(claim("identity", ["1"], ["2"])))
        self.assertFalse(verify_claim(claim("value", ["1"], a="0", result="2")))

    def test_reject_untrusted_input(self):
        for invalid in ["1/0", "1e99", "2+3", "float(2)", "__import__('os')", "9"*33]:
            with self.subTest(invalid=invalid), self.assertRaises(CheckError):
                verify_claim(claim("identity", [invalid], ["1"]))
        with self.assertRaises(CheckError):
            check_claims("real excerpt", {"claims": [claim("identity", ["1"], ["1"])]})
        with self.assertRaises(CheckError):
            verify_claim(claim("identity", ["0"] * 26, ["1"]))

    def test_wrong_answer_triggers_repair_and_recheck(self):
        bad = r"The derivative of $x^2$ is $x$."
        good = r"The derivative of $x^2$ is $2x$."
        incorrect = claim("derivative", ["0","0","1"], ["0","1"], evidence=bad)
        correct = claim("derivative", ["0","0","1"], ["0","2"], evidence=good)
        ai = Mock()
        ai.generate.side_effect = [
            bad, bad, json.dumps({"claims": [incorrect]}),
            good, json.dumps({"claims": [correct]})
        ]
        body, labels = main.reviewed_unit(ai, "prompt", "s1:", [])
        self.assertEqual(body, good)
        self.assertEqual(labels, [])
        self.assertIn("Exact mathematical checks failed", ai.generate.call_args_list[3].args[0])

    def test_empty_supported_claims(self):
        self.assertEqual(check_claims("An abstract theorem.", {"claims": []}), [])

if __name__ == "__main__":
    unittest.main()
