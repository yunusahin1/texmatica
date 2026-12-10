from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from document_imports import KNOWLEDGE_DIR, is_imported, import_document
from knowledge import search


class KnowledgeTests(unittest.TestCase):
    def test_local_collection_copies_sources_and_preserves_provenance(self):
        with TemporaryDirectory() as directory, patch.dict("os.environ", TEXMATICA_EMBED_MODEL=""):
            root=Path(directory).resolve()
            source=root/"notes.txt"
            source.write_text("Compactness is preserved under continuous images.\n",encoding="utf-8")
            imported=import_document(source,root,collection=KNOWLEDGE_DIR)
            self.assertTrue(is_imported(imported,root))
            self.assertEqual(imported.read_bytes(),source.read_bytes())
            ai=Mock()
            context,records=search(ai,root,"What preserves compactness?",2000)
            self.assertIn("Cite",context)
            self.assertEqual(records[0]["file"],imported.relative_to(root).as_posix())
            self.assertEqual(records[0]["lines"],[1,1])
            ai.embed.assert_not_called()

    def test_embedding_ranking_and_malformed_vectors(self):
        with TemporaryDirectory() as directory, patch.dict("os.environ", TEXMATICA_EMBED_MODEL="test"):
            root=Path(directory).resolve()
            folder=root/KNOWLEDGE_DIR
            folder.mkdir()
            (folder/"algebra.txt").write_text("A basis spans a vector space.",encoding="utf-8")
            (folder/"calculus.txt").write_text("A derivative measures the local rate.",encoding="utf-8")
            ai=Mock()
            ai.embed.return_value=[[1,0],[0,1],[1,0]]
            _,records=search(ai,root,"tangent slope",2000)
            self.assertEqual(records[0]["file"],"knowledge/calculus.txt")
            ai.embed.return_value=[[1,0],[0,0],[1,0]]
            with self.assertRaisesRegex(ValueError,"Invalid local embedding vector"):
                search(ai,root,"tangent slope",2000)
