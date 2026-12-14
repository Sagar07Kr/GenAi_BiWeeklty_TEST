"""Read persisted Chroma, combine vector retrieval with BM25 via rank fusion."""
import json
import math
import re
from collections import Counter
import numpy as np
from .config import CHROMA_PATH, COLLECTION, CORPUS_NAME, MODEL, REVISION
from .embeddings import embed

STOP = set('a an the to of and or is are in on for with what when how many does do have has it if before be by from its this that which maximum exact current'.split())

def tokens(text):
    # Retain whole error codes, severity labels, decimal values and percent signs.
    return [t for t in re.findall(r'[a-z0-9_]+(?:[.-][a-z0-9_]+)*%?', text.lower()) if t not in STOP]

class Retriever:
    def __init__(self):
        import chromadb
        from chromadb.config import Settings
        manifest_path = CHROMA_PATH.parent / 'manifest.json'
        if not manifest_path.is_file():
            raise RuntimeError('No persisted index. Run python ingest.py first.')
        self.manifest = json.loads(manifest_path.read_text())
        if (self.manifest['embedding_model'], self.manifest['embedding_revision']) != (MODEL, REVISION):
            raise RuntimeError('Embedding model mismatch. Rebuild the index.')
        self.client = chromadb.PersistentClient(path=str(CHROMA_PATH), settings=Settings(anonymized_telemetry=False))
        # embedding_function=None forbids implicit default model downloads/reindexing.
        self.collection = self.client.get_collection(COLLECTION, embedding_function=None)
        if self.collection.count() != self.manifest['chunks']:
            raise RuntimeError('Persisted collection is incomplete. Run ingest.py --rebuild.')
        if self.collection.metadata.get('pdf_sha256') != self.manifest['pdf_sha256']:
            raise RuntimeError('Collection and manifest corpus hashes differ.')
        saved = self.collection.get(include=['documents', 'metadatas'])
        order = sorted(range(len(saved['ids'])), key=lambda i: saved['ids'][i])
        self.records = [{'id': saved['ids'][i], 'text': saved['documents'][i], 'metadata': saved['metadatas'][i]} for i in order]
        if any(r['metadata']['source'] != CORPUS_NAME for r in self.records):
            raise RuntimeError('Unexpected source in index.')
        self.by_id = {r['id']: i for i, r in enumerate(self.records)}
        self.counts = [Counter(tokens(r['text'])) for r in self.records]
        self.lengths = np.array([sum(c.values()) for c in self.counts])
        self.average = float(np.mean(self.lengths))
        self.df = Counter(t for c in self.counts for t in c)

    def retrieve(self, question, k=5, *, page=None):
        if not isinstance(question, str) or not question.strip():
            return []
        size = len(self.records)
        # Filter both rankings before taking top-k. Substrings of an identifier
        # must not silently select another incident or severity.
        identifiers = set(re.findall(r'\b(?:err_\w+|p\d+|severity-\d+)\b', question.lower()))
        eligible = [i for i, record in enumerate(self.records)
                    if (page is None or record['metadata']['page'] == page)
                    and identifiers.issubset(self.counts[i])]
        if not eligible:
            return []
        where = {'source': CORPUS_NAME}
        if page is not None:
            where = {'$and': [where, {'page': page}]}
        vector = self.collection.query(query_embeddings=embed([question]), n_results=min(20, len(eligible)),
                                       ids=[self.records[i]['id'] for i in eligible] if identifiers else None,
                                       include=['distances'], where=where)
        dense_ids = vector['ids'][0]
        distances = dict(zip(dense_ids, vector['distances'][0]))
        query = tokens(question)
        scores = np.zeros(size)
        for term in set(query):
            df = self.df.get(term, 0)
            if not df:
                continue
            idf = math.log(1 + (size-df+.5)/(df+.5))
            frequency = np.array([c.get(term, 0) for c in self.counts])
            scores += idf * frequency * 2.5 / (frequency + 1.5 * (.25 + .75*self.lengths/self.average))
        lexical = sorted((i for i in eligible if scores[i] > 0), key=lambda i: -scores[i])[:20]
        fused = Counter()
        for rank, chunk_id in enumerate(dense_ids, 1):
            fused[self.by_id[chunk_id]] += 1/(60+rank)
        for rank, idx in enumerate(lexical, 1):
            fused[idx] += 1/(60+rank)
        candidates = sorted(fused, key=lambda i: (-fused[i], self.records[i]['id']))
        found = []
        for idx in candidates[:k]:
            r = self.records[idx]
            found.append({**r, 'rrf_score': round(fused[idx], 6), 'bm25': round(float(scores[idx]), 6),
                          'cosine_distance': distances.get(r['id']), 'rank': len(found)+1})
        return found
