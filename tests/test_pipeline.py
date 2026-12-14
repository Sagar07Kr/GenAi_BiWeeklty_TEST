"""Meaningful local checks: no API key or network required."""
import json
import unittest
from unittest.mock import patch
from titancloud.config import ARTIFACTS, CORPUS_NAME
from titancloud.ingestion import clean_page, split_page
from titancloud.generation import APIError, validate
from titancloud.retrieval import Retriever

class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = Retriever()
        cls.chunks = json.loads((ARTIFACTS/'chunks.json').read_text())

    def test_preserve_critical_text(self):
        raw = 'Document Page 22 of 50\nSECTION 5.4: ERR_PG_REPLICA_LAG\nstrictly 45 seconds.\n1. Severity-1 (P0), 99.2%, 5 minutes\nPage 22 of 50 | Confidential Assessment Corpus - Do Not Distribute'
        cleaned = clean_page(raw)
        for exact in ['ERR_PG_REPLICA_LAG','45 seconds','1. Severity-1 (P0), 99.2%, 5 minutes']:
            self.assertIn(exact,cleaned)
        self.assertNotIn('Document Page',cleaned)

    def test_all_fifty_pages_and_stable_ids(self):
        pages = json.loads((ARTIFACTS/'extracted_pages.json').read_text())
        rebuilt=[]
        import hashlib
        for page in pages:
            for n, text in enumerate(split_page(page['cleaned_text']), 1):
                rebuilt.append(f'titancloud-p{page["page"]:03d}-c{n:02d}-{hashlib.sha256(text.encode()).hexdigest()[:12]}')
        self.assertEqual(rebuilt,[c['id'] for c in self.chunks])
        self.assertEqual({c['metadata']['page'] for c in self.chunks},set(range(1,51)))
        self.assertTrue(all(c['metadata']['source']==CORPUS_NAME for c in self.chunks))
        self.assertEqual(len(rebuilt),len(set(rebuilt)))

    def test_critical_procedures_are_not_fragmented(self):
        for page,terms in [(9,['99.2%','25%']), (22,['45 seconds','three consecutive 5-second']), (41,['5 minutes','15 minutes total','VP of Infrastructure'])]:
            self.assertTrue(any(all(t in c['text'] for t in terms) for c in self.chunks if c['metadata']['page']==page))

    def test_retrieval_and_exact_error_code(self):
        for query,page in [('Enterprise monthly uptime 99.2% service credit',9),('ERR_PG_REPLICA_LAG maximum replication lag threshold',22),('Severity-1 P0 L1 acknowledge VP Infrastructure',41)]:
            result=self.engine.retrieve(query)
            self.assertEqual(result[0]['metadata']['page'],page)
        self.assertEqual(self.engine.retrieve('ERR_PG_REPLICA_LAG_UNKNOWN'),[])

    def test_reopen_does_not_embed_documents(self):
        with patch('titancloud.retrieval.embed',side_effect=AssertionError('No embedding permitted while reopening')):
            reopened=Retriever()
            self.assertEqual(reopened.collection.count(),len(self.chunks))

    def test_exact_refusal(self):
        result,evidence=validate({'answer':'[not found]','evidence':[]},[])
        self.assertEqual(result,{'answer':'[not found]','sources':[]})
        self.assertEqual(evidence,[])

    def test_reject_fabricated_quote_source_or_numeric_value(self):
        chunk=next(c for c in self.chunks if c['metadata']['page']==22)
        for raw in [
            {'answer':'45 seconds','evidence':[{'chunk_id':'invented','quote':'45 seconds'}]},
            {'answer':'45 seconds','evidence':[{'chunk_id':chunk['id'],'quote':'Unsupported invented procedure'}]},
            {'answer':'90 seconds','evidence':[{'chunk_id':chunk['id'],'quote':'strictly 45 seconds'}]},
            {'answer':'[not found]','evidence':[{'chunk_id':chunk['id'],'quote':'strictly 45 seconds'}]}]:
            with self.assertRaises(APIError):validate(raw,[chunk])

if __name__=='__main__':unittest.main(verbosity=2)
