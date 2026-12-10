import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
import main
from ledger import (LedgerError, cross_batch_entries, extract_entries, relevant_memory,
                    audit_batches, validate_audit, audit_document)

def record(body, unit, subject="norm", kind="definition"):
    return extract_entries({"entries": [{"kind": kind, "subject": subject,
                                         "evidence": body}]}, body, unit)[0]

class LedgerTests(unittest.TestCase):
    def test_audit_reconnects_shared_subject_across_batches(self):
        a=record("A norm is nonnegative.",1,"Euclidean norm")
        b=record("A norm may be negative.",3,"vector norm")
        c=record("Multiplication is associative.",2,"group multiplication")
        self.assertEqual(cross_batch_entries([a,b,c],[[a,c],[b]]),[a,b])
        self.assertEqual(cross_batch_entries([a,b,c],[[a,b,c]]),[])

    def test_grounding(self):
        self.assertEqual(record("A norm is nonnegative.", 1)["id"], "u1e1")
        with self.assertRaises(LedgerError):
            extract_entries({"entries": [{"kind": "definition", "subject": "norm",
                                          "evidence": "fabricated"}]}, "real body", 1)

    def test_old_relevant_fact_is_retrieved(self):
        old = record("A norm is nonnegative.", 1, "norm")
        other = record("A field is commutative.", 50, "field")
        memory = relevant_memory([other, old], "norm properties", budget=130)
        self.assertIn(old["evidence"], memory)
        self.assertNotIn(other["evidence"], memory)

    def test_batches_cover_every_entry(self):
        entries = [record("Evidence " + str(i), i, "topic") for i in range(1, 12)]
        batches = list(audit_batches(entries, budget=350))
        self.assertGreater(len(batches), 1)
        self.assertEqual({e["id"] for b in batches for e in b}, {e["id"] for e in entries})
        self.assertTrue(all(len(b) < len(entries) for b in batches))

    def test_audit_requires_two_real_different_units(self):
        a = record("A norm is nonnegative.", 1)
        b = record("A norm can be negative.", 2)
        issue = {"left": a["id"], "right": b["id"], "message": "Inconsistent norm definition."}
        ai = Mock()
        ai.generate.return_value = json.dumps({"issues": [issue]})
        self.assertEqual(audit_document(ai, [a,b], "")[0]["units"], [1,2])
        with self.assertRaises(LedgerError):
            validate_audit({"issues": [dict(issue, right="invented")]}, [a,b])
        with self.assertRaises(LedgerError):
            validate_audit({"issues": [dict(issue, right=a["id"])]}, [a,b])

    def test_document_uses_ledger_and_flags_conflict(self):
        plan = {"title": "Norms", "kind": "notes", "notation": "Use one norm.",
                "sections": [{"title": "Definition", "scope": "norm", "subsections": []},
                             {"title": "Properties", "scope": "norm", "subsections": []}]}
        a = "A norm is nonnegative."
        b = "A norm can be negative."
        def entries(body):
            return json.dumps({"entries": [{"kind": "definition", "subject": "norm", "evidence": body}]})
        issue = json.dumps({"issues": [{"left": "u1e1", "right": "u2e1",
                                       "message": "Conflicting norm definitions."}]})
        ai = Mock(model="gemma4:latest", url="http://localhost:11434/api/generate",
                  context=16384, tokens=8192)
        ai.generate.side_effect = [json.dumps(plan), a, a, '{"claims":[]}', entries(a),
                                   b, b, '{"claims":[]}', entries(b), issue, main.GenerationError("repair unavailable")]
        with tempfile.TemporaryDirectory() as tmp:
            path = main.generate_document(ai, "Explain norms", Path(tmp) / "documents")
            self.assertIn(a, ai.generate.call_args_list[5].args[0])
            self.assertIn("% Units 1, 2: Conflicting norm definitions.", path.read_text())
            self.assertEqual(ai.generate.call_count, 11)

    def test_audit_failure_visible(self):
        ai = Mock()
        ai.generate.side_effect = main.GenerationError("offline")
        entries = [record("First", 1), record("Second", 2)]
        issues = main.final_audit(ai, entries, {"notation": ""})
        self.assertIn("audit incomplete", main.audit_comments(issues))

    def test_comments_do_not_emit_executable_lines(self):
        result = main.audit_comments([{"units":[1,2], "message":"bad\n\\input{x} ^^0a"}])
        self.assertTrue(all(line.startswith("%") for line in result.splitlines()))
        self.assertNotIn("^^", result)

if __name__ == "__main__":
    unittest.main()
