"""Run the five verbatim assessment questions against independently reviewed gold."""
import argparse
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from ask import answer_with_trace, retriever
from titancloud.config import ARTIFACTS, ROOT, CHROMA_PATH


def numeric_value(text, value, unit):
    return bool(re.search(rf'\b{value}\s*{unit}\b', text, re.I))


def grade(gold, result, trace):
    actual = result['answer']
    by_id = {c['id']: c for c in trace['retrieved']}
    pages = sorted({by_id[s]['metadata']['page'] for s in result['sources'] if s in by_id})
    if not gold['expected_pages']:
        return {'answer_correct': actual == '[not found]' and result['sources'] == [], 'citation_correct': result['sources'] == [], 'actual_pages': pages, 'evidence_rank': None}
    text = actual.lower()
    if gold['id'] == 'Q1':
        fact = bool(re.search(r'\b25\s*%', text)) and not re.search(r'\b(?:10|50)\s*%\s*service credit', text)
    elif gold['id'] == 'Q2':
        fact = numeric_value(text, 45, 'seconds') and 'failover' in text
    else:
        fact = (numeric_value(text, 5, 'minutes') and numeric_value(text, 15, 'minutes')
                and ('vp' in text or 'vice president' in text) and ('total' in text or 'after the initial' in text))
    # A correct page AND the independently checked evidence phrase must be retrieved.
    relevant = [c for c in trace['retrieved'] if c['metadata']['page'] in gold['expected_pages']
                and all(p.lower() in re.sub(r'\s+', ' ', c['text']).lower() for p in gold['evidence_phrases'])]
    rank = min((c['rank'] for c in relevant), default=None)
    return {'answer_correct': bool(fact), 'citation_correct': pages == gold['expected_pages'] and bool(trace['evidence']),
            'actual_pages': pages, 'evidence_rank': rank}


def display(report):
    print('PROJECT 2 | Enterprise Cloud SRE & Incident Runbook Assistant')
    print('Corpus: titancloud_sre_incident_runbook_50p.pdf | 50 pages')
    print('Local embeddings + persistent Chroma + BM25/RRF + Gemini')
    print()
    for row in report['results']:
        print(f"{row['id']}. {row['question']}")
        print('Answer:', row['actual']['answer'])
        refs = ', '.join(row['actual']['sources']) or '[]'
        print('Sources:', refs)
        print('Verified:', 'PASS' if row['passed'] else 'FAIL')
        print()
    m = report['metrics']
    print(f"Assessment: {m['passed']}/5 passed | Citations: {m['correct_citations']}/5")
    print(f"Evidence Hit@5: {m['hit_at_5']:.0%} | MRR: {m['mrr']:.3f}")
    print(f"Unsupported questions refused: {m['correct_refusals']}/2")
    print('Document embedding calls during evaluation:', report['persistence']['document_embedding_calls'])
    print('PDF extraction calls during evaluation:', report['persistence']['pdf_extraction_calls'])
    print('Query did not change stored document vectors:', report['persistence']['vectors_unchanged'])


def run():
    # Instrument embedding and PDF extraction during querying. Only questions may be embedded.
    import titancloud.retrieval as retrieval_module
    from pypdf import PdfReader
    calls = []
    original_embed = retrieval_module.embed
    original_extract = PdfReader.__init__
    extraction_calls = []
    def tracked_embed(texts):
        calls.append(list(texts))
        return original_embed(texts)
    def no_pdf_extract(*args, **kwargs):
        extraction_calls.append(True)
        raise AssertionError('Querying must not reopen/extract the PDF.')
    retrieval_module.embed = tracked_embed
    PdfReader.__init__ = no_pdf_extract
    golden = json.loads((ROOT / 'golden.json').read_text())
    engine = retriever()
    before = engine.collection.get(include=['embeddings'])
    vector_digest = lambda saved: hashlib.sha256(json.dumps(sorted(zip(saved['ids'], saved['embeddings'].tolist())), sort_keys=True).encode()).hexdigest()
    before_hash = vector_digest(before)
    results, traces = [], []
    try:
        for gold in golden:
            started = time.perf_counter()
            result, trace = answer_with_trace(gold['question'])
            checks = grade(gold, result, trace)
            row = {**gold, 'actual': result, **checks, 'passed': checks['answer_correct'] and checks['citation_correct'],
                   'latency_seconds': round(time.perf_counter()-started, 3)}
            results.append(row)
            traces.append({'id': gold['id'], 'question': gold['question'], **trace})
            print(f"Completed {gold['id']}: {'PASS' if row['passed'] else 'FAIL'}", flush=True)
    finally:
        retrieval_module.embed = original_embed
        PdfReader.__init__ = original_extract
    after_hash = vector_digest(engine.collection.get(include=['embeddings']))
    ranks = [r['evidence_rank'] for r in results if r['expected_pages']]
    document_calls = sum(any(t not in {g['question'] for g in golden} for t in batch) for batch in calls)
    report = {'executed_utc': datetime.now(timezone.utc).isoformat(), 'model': traces[0]['generation'].get('model'), 'results': results,
              'metrics': {'passed': sum(r['passed'] for r in results), 'total': len(results),
                          'correct_citations': sum(r['citation_correct'] for r in results),
                          'correct_refusals': sum(r['passed'] for r in results if not r['expected_pages']),
                          'hit_at_5': sum(r is not None for r in ranks)/len(ranks),
                          'mrr': sum(1/r if r else 0 for r in ranks)/len(ranks)},
              'persistence': {'collection_chunks': engine.collection.count(), 'query_embedding_calls': len(calls),
                              'document_embedding_calls': document_calls, 'pdf_extraction_calls': len(extraction_calls),
                              'stored_vector_sha256_before': before_hash, 'stored_vector_sha256_after': after_hash,
                              'vectors_unchanged': before_hash == after_hash}}
    ARTIFACTS.mkdir(exist_ok=True)
    (ARTIFACTS / 'evaluation_results.json').write_text(json.dumps(report, indent=2))
    (ARTIFACTS / 'retrieval_trace.json').write_text(json.dumps(traces, indent=2))
    display(report)
    if report['metrics']['passed'] != 5 or document_calls or before_hash != after_hash:
        raise SystemExit(1)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--show-saved', action='store_true', help='Print the actual saved run, without making API calls.')
    args = parser.parse_args()
    if args.show_saved:
        display(json.loads((ARTIFACTS / 'evaluation_results.json').read_text()))
    else:
        run()

if __name__ == '__main__':
    main()
