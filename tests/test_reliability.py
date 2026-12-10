import json
import tempfile
import unittest
from unittest.mock import Mock, patch
from pathlib import Path
import main
from revision import bounded_blocks, split_blocks
from locks import exclusive, LockError

class ReliabilityTests(unittest.TestCase):
    def test_safe_paragraph_split_preserves_all_text(self):
        body = r"\section{Test}" + "\n\n" + "A"*70 + "\n\n" + "B"*70 + "\n\n" + "C"*70
        blocks = bounded_blocks(split_blocks(body),limit=100)
        self.assertEqual("".join(b["text"] for b in blocks),body)
        self.assertTrue(all(len(b["text"])<=100 for b in blocks))
        self.assertEqual([b["id"] for b in blocks],list(range(len(blocks))))

    def test_no_split_inside_environment(self):
        body = r"\begin{proof}" + "\n\n" + "A"*80 + "\n\n" + "B"*80 + r"\end{proof}"
        blocks = bounded_blocks(split_blocks(body),limit=100)
        self.assertEqual(len(blocks),1)
        self.assertEqual(blocks[0]["text"],body)

    @patch("main.reviewed_unit")
    def test_truncation_splits_and_combines(self, review):
        ai=Mock()
        ai.generate.return_value=json.dumps({"first":"definitions","second":"proof"})
        review.side_effect=[main.OutputTruncated("length"), ("First.",[]), ("Second.",[])]
        self.assertEqual(main.adaptive_unit(ai,"whole scope","s1:",[]),("First.\n\nSecond.",[]))
        self.assertIn("definitions",review.call_args_list[1].args[1])
        self.assertEqual(review.call_args_list[2].args[2],"s1:b:")

    def test_lock_rejects_same_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            key=Path(tmp)/"request"
            with exclusive(key):
                with self.assertRaises(LockError):
                    with exclusive(key):
                        pass
            with exclusive(key):
                pass

if __name__=="__main__":
    unittest.main()
