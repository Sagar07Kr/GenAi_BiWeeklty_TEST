"""Query an existing index: python ask.py 'Your question' [--evidence]."""
import argparse
import json
from functools import lru_cache
from titancloud.retrieval import Retriever
from titancloud.generation import call_gemini, validate

@lru_cache(maxsize=1)
def retriever():
    return Retriever()

def answer_with_trace(question: str, *, page=None):
    if not isinstance(question, str):
        raise TypeError('question must be a string')
    chunks = retriever().retrieve(question, page=page)
    if not chunks:
        return {'answer': '[not found]', 'sources': []}, {'retrieved': [], 'evidence': [], 'generation': {'skipped': 'no candidates'}}
    raw, generation = call_gemini(question, chunks)
    result, evidence = validate(raw, chunks)
    return result, {'retrieved': chunks, 'evidence': evidence, 'generation': generation}

def answer(question: str) -> dict:
    """Returns {"answer": <str>, "sources": [<page_or_chunk_id>, ...]}"""
    return answer_with_trace(question)[0]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('question')
    parser.add_argument('--evidence', action='store_true')
    args = parser.parse_args()
    result, trace = answer_with_trace(args.question)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if args.evidence:
        print(json.dumps(trace, indent=2, ensure_ascii=False))

if __name__ == '__main__':
    main()
