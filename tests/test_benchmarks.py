import json
import unittest
from pathlib import Path
from symbolic import verify_claim

class BenchmarkReferenceTests(unittest.TestCase):
    def test_curated_references(self):
        cases=json.loads((Path(__file__).resolve().parents[1]/"benchmarks"/"cases.json").read_text(encoding="utf-8"))
        self.assertEqual(len({c["id"] for c in cases}),len(cases))
        self.assertTrue({"calculus","algebra","analysis","probability","geometry","optimization","mathematical ML","homework","long-form","multilingual"}.issubset({c["domain"] for c in cases}))
        count=0
        for case in cases:
            self.assertTrue(case["request"] and case["reference"] and case["rubric"])
            for claim in case["checks"]:
                with self.subTest(case=case["id"],claim=claim):
                    self.assertTrue(verify_claim(claim))
                    count+=1
        self.assertGreaterEqual(count,10)

if __name__=="__main__":
    unittest.main()
