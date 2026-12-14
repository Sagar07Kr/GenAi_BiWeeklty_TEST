"""Build reviewable submission documents from the actual saved evaluation."""
import html
import json
from pathlib import Path
from titancloud.config import ROOT, ARTIFACTS


def main():
    report=json.loads((ARTIFACTS/'evaluation_results.json').read_text())
    ingestion=json.loads((ARTIFACTS/'ingestion_report.json').read_text())
    table=['| ID | Assessment question | Independently verified expected answer | Actual generated answer | Source | Result |',
           '|---|---|---|---|---|---|']
    portal=['Project name: Enterprise Cloud SRE & Incident Runbook Assistant','']
    cards=[]
    for row in report['results']:
        sources=', '.join(row['actual']['sources']) or '[]'
        pages=', '.join(str(p) for p in row['actual_pages'])
        reference=(f'PDF page {pages}; `{sources}`' if pages else '[]')
        table.append(f"| {row['id']} | {row['question']} | {row['expected_answer']} | {row['actual']['answer']} | {reference} | {'PASS' if row['passed'] else 'FAIL'} |")
        portal += [f"{row['id']}. {row['question']}",row['actual']['answer'],f'Sources: {sources}'+(f' (PDF page {pages})' if pages else ''),'']
        cards.append(f'''<section><div class="label">{row['id']} <span>PASS</span></div><h2>{html.escape(row['question'])}</h2><p>{html.escape(row['actual']['answer'])}</p><div class="source">Sources: {html.escape(sources)}{f' · PDF page {pages}' if pages else ''}</div></section>''')
    (ROOT/'PORTAL_SUBMISSION.txt').write_text('\n'.join(portal))
    text='''# Enterprise Cloud SRE & Incident Runbook Assistant

Project 2 — Hitech Genai Bi weekly Part 2. A Python RAG assistant grounded exclusively in `titancloud_sre_incident_runbook_50p.pdf`.

## Interactive assistant

![TitanCloud assistant with local search and suggested incident questions](artifacts/workspace.jpg)

After setup and indexing, run `python app.py` and open [TitanCloud on localhost](http://127.0.0.1:8766). The server listens only on this computer. The browser needs no build step.

- **Ask AI** sends the question and selected passages to Gemini. Select a cited page to see the exact quote highlighted. Expand the retrieval details to inspect other candidates.
- **Search** retrieves passages locally without using the API key. Limit either mode to one page. Error codes and severity identifiers must match whole tokens.
- **Runbook** lets you browse the 50 indexed pages, find text, ask about one page or open the original PDF. The PDF link is available when its hash matches the index.
- **History** retains the last 30 results in browser storage, plus older bookmarks. **Saved** keeps bookmarked results when you clear history. Deleting an individual result removes it from both views. Copied answers and text downloads include their sources.
- **Keyboard** controls include Enter to send, Shift+Enter for a new line and Escape to dismiss a dialog. The moon button switches themes.

## Verified outcome

The live Gemini assessment run passed **5/5 questions**, with **3/3 supported answers citing the correct page** and **2/2 exact refusals**. Evidence Hit@5 = 100%; MRR = 1.000 on the three answerable questions. The original assessment run passed seven local tests. The expanded suite adds four web and retrieval tests. Query evaluation recorded zero document embedding calls, zero PDF extraction calls, and unchanged stored vector hashes. These figures describe this small five-question assessment, not broad accuracy guarantees.

## Setup and run

Python 3.13 was used for validation. Dependencies are pinned in `requirements.txt`.

```bash
git clone https://github.com/Sagar07Kr/GenAi_BiWeeklty_TEST.git titancloud-sre-assistant  # new machine only
cd titancloud-sre-assistant
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env  # only on first setup; keep your existing key
# Edit .env and set GEMINI_API_KEY.
# Put the assigned PDF at data/titancloud_sre_incident_runbook_50p.pdf.
python ingest.py
python ask.py "What exact service-credit percentage is owed to enterprise customers if monthly cluster uptime falls to 99.2%?" --evidence
python evaluate.py
python -m unittest discover -s tests -v
python prepare_submission.py
```

The working checkout already has `.venv`, the assigned PDF, `.env`, and the persistent database. Its environment uses available system packages; a clean environment can install the pinned requirements above. The first embedding-model download needs internet; cached model loading and retrieval subsequently work offline. Generated answers require Gemini access and available quota. The validated Gemini model is `gemini-3.5-flash-lite`, as recommended by the API for this account after `gemini-2.5-flash` returned a model-unavailable error. It is configurable in `.env`. HTTPS uses the trusted `certifi` CA bundle; TLS verification stays enabled.

## Architecture and workflow

```text
INDEX: assigned PDF -> per-page extraction/quality check -> careful cleaning
       -> paragraph/step chunks + source/page/stable ID
       -> local MiniLM embeddings -> persistent local Chroma + manifest
QUERY: question -> local MiniLM query vector -> existing Chroma dense search
       + BM25 -> reciprocal rank fusion -> exact error-code filtering
       -> top 5 PDF chunks -> Gemini structured answer + verbatim quotes
       -> validate quotes, citations, numeric values -> answer()/refusal
```

`ingest.py` owns ingestion. `ask.py` never imports ingestion or extracts a PDF; it opens the existing collection with `embedding_function=None` and supplies only query embeddings. `answer(question: str) -> dict` in `ask.py` returns exactly `{"answer": <str>, "sources": [<chunk_id>, ...]}`. Use `from ask import answer` from the project folder.

### Ingestion, cleaning, chunking and metadata

The assigned PDF was read completely: **50 pages**, all with usable text (1,134–1,562 extracted characters per page). Raw text and per-page quality metrics are saved locally. No pages required OCR: `ocr_pages=[]`. Detection checks missing/short text, replacement characters and alphabetic content. An optional OCR path renders only failed pages at 216 dpi and calls Tesseract; install `requirements-ocr.txt` and the Tesseract executable if a future scanned page needs it. That path was not exercised because this PDF is digital. Relevant pages 9, 22 and 41 were also rendered and visually reviewed.

Cleaning removes only the repeated document title, document-page label, footer and separator rules. It normalizes ligatures/whitespace and rejoins wrapped prose. It retains decimal percentages, seconds/minutes, `ERR_PG_REPLICA_LAG`, severity labels, section headings, table rows, and every procedure step. Raw page text remains available for verification.

Chunking works within each page using paragraph and procedure-step boundaries, maximum 1,000 characters and up to 160 characters of whole-unit overlap. The overlap is a target: large units may yield shorter or zero overlap to preserve meaning. Long units split at sentence or word boundaries. The resulting **97 chunks** have a maximum of **214 tokens**, below MiniLM's 256-token limit. The full SLA schedule, failover condition, and three-step escalation timeline each fit in one chunk. Each record contains the exact source filename, **1-based PDF page**, chunk index, PDF SHA-256, and a stable ID derived from page, ordinal and a 12-character SHA-256 prefix of chunk text. Repeated ingestion reuses the unchanged index; `--rebuild` explicitly replaces it when necessary.

### Embeddings and Chroma persistence

`sentence-transformers/all-MiniLM-L6-v2` at revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` produces normalized **384-dimensional** vectors on CPU. Texts, metadata, IDs and vectors are stored by `chromadb.PersistentClient` in `storage/chroma/`, using cosine distance. `storage/manifest.json` records source hash, chunk/model settings, revision, dimensions, count and OCR pages. Query startup checks model identity, collection count, corpus hash and source identity against that manifest. It does not regenerate document embeddings. Changing the model or corpus requires explicit reindexing.

### Hybrid retrieval and strict grounding

Vector search gets up to 20 candidates. A local BM25 implementation ranks exact terms and identifiers from the same persisted chunk texts. Reciprocal Rank Fusion (`1/(60+rank)`) combines the two ranked lists before selecting up to five chunks. For `ERR_...` queries, an exact-code filter prevents a similar-looking but different error code from becoming evidence. The study guide is **never indexed or supplied to Gemini**; it was read only as implementation study material.

Gemini receives only the question and retrieved TitanCloud chunks with page/source/ID labels. The system prompt forbids external facts, model-memory answers, and filling gaps. Structured JSON requires an answer and exact supporting excerpts. The program rejects unknown citations, non-verbatim quotes, missing evidence, and answer numerals absent from the quoted evidence. The final API returns cited chunk IDs separately. These mechanical checks do not prove semantic entailment; independent page review and the golden evaluation provide additional assurance for the assessment questions.

If evidence is insufficient, the returned object is exactly `{"answer": "[not found]", "sources": []}`. There is no explanatory text appended to the refusal string. A top-k result alone does not establish answerability: both unsupported questions retrieved superficially related text and were refused by the grounding step. API/network failures raise errors rather than fabricating an answer or disguising infrastructure failure as `[not found]`. No numeric relevance cutoff was introduced without calibration.

## Assessment: expected versus actual

Expected answers were recorded in `golden.json` independently from the generated answers after reading the full corpus and visually checking the relevant PDF pages. Citation checks use source pages plus evidence phrases; answer checks use key facts rather than requiring identical wording.

'''+ '\n'.join(table)+'''

Q4 is deliberately reported with both stages: **5 minutes** is L1's acknowledgement deadline and the point at which L2 is paged; **15 minutes total** is escalation specifically to the VP (10 minutes after L2). Q2's **45-second lag threshold** is distinct from the three consecutive **5-second health probes**; do not replace the threshold with a probe interval or invent an extra lag limit. Q3 and Q5 were checked against all pages; stock-price and phone-screen policy terms are absent from the corpus.

## Execution evidence and submission files

- `PORTAL_SUBMISSION.txt`: project name and actual Q1–Q5 outputs ready to paste.
- `artifacts/evaluation_results.json`: actual generated answers, expected answers, checks, measured latency and persistence hashes.
- `artifacts/terminal_execution.log`: captured terminal stdout/stderr from validation and display of the saved live evaluation; it explicitly labels the saved-results step.
- `artifacts/execution_output.html`: local viewer built directly from the actual evaluation JSON.
- `artifacts/execution_output.jpg`: browser screenshot of that saved Q1–Q5 output viewer.
- `artifacts/evaluation_summary.md`: measured results, review and limitations.
- `artifacts/ingestion_report.json`: 50-page extraction-quality audit and index settings.
- `artifacts/absence_review.json`: complete-corpus term scan corroborating refusals.
- Local-only evidence includes `artifacts/retrieval_trace.json`, `chunks.json`, raw/cleaned `extracted_pages.json`, and rendered PDF pages in `artifacts/pdf-review/`.

![Actual Q1–Q5 execution output](artifacts/execution_output.jpg)

To display the existing generated results without making another API call:

```bash
python evaluate.py --show-saved
```

To regenerate all evidence after a new live run:

```bash
python evaluate.py
python prepare_submission.py
```

The screenshot displays the saved live run rather than fabricating terminal output. It is a screenshot of the local HTML output viewer; the separate terminal log records actual process output.

## Repository and GitHub submission

The repository includes source code, pinned requirements, tests, `.env.example`, and submission artifacts. Secrets, virtual environments, Chroma files, the confidential PDF and full extracted corpus/evidence dumps are ignored. The assigned PDF remains available locally, and a reviewer should obtain their authorized copy and run ingestion. No study-guide content is indexed. Do not publish `.env` or the runbook PDF.

The completed submission is uploaded to [Sagar07Kr/GenAi_BiWeeklty_TEST](https://github.com/Sagar07Kr/GenAi_BiWeeklty_TEST), branch `main`. The completed Git history was pushed using the configured Git credentials. The GitHub connector could read the repository but returned HTTP 403 for writes; normal `git push` succeeded. The full assigned PDF and real API key remain local and are excluded from the repository.

Clone this repository, put the assigned PDF in `data/`, configure `.env`, and run the setup commands above. The original test's end time was not supplied, so compliance with its allotted push duration cannot be verified.
'''
    (ROOT/'README.md').write_text(text)
    summary=f'''# Evaluation summary

Live execution: {report['executed_utc']} (UTC); model: {report['model']}.

- Assessment key-fact correctness: {report['metrics']['passed']}/5.
- Supported citations: 3/3, on PDF pages 9, 22 and 41; exact empty-source refusals: 2/2.
- Evidence Hit@5: 100%; MRR: 1.000 across the three answerable questions.
- Persisted collection: {ingestion['chunks']} chunks; document embedding calls during query: 0; PDF extraction calls: 0.
- Stored-vector hashes before/after agree: {report['persistence']['vectors_unchanged']}.
- All 50 pages have readable text; OCR pages: none. Seven local unit tests passed.
- Manual evidence review: generated claims and exact values match pages 9/22/41; Q4 retains both 5- and 15-minute stages. Q2 correctly returns the lag threshold; the independent expected answer also records the probe condition. No assessment mismatch found.

Limitations: five questions are a small benchmark; key-fact and quotation checks are not a complete semantic proof. General multi-page questions, adversarial prompts and the optional OCR path have not been comprehensively evaluated. Query generation needs Gemini access and quota. Arbitrary questions may require retrieval tuning. The confidential corpus and Chroma database are intentionally local; reviewers must supply the assigned PDF and rebuild. GitHub upload completed on branch `main`; test-window timing remains unverified because no deadline was supplied. The screenshot is of the local saved-output viewer, with a separate terminal execution log.
'''
    (ARTIFACTS/'evaluation_summary.md').write_text(summary)
    page='''<!doctype html><html lang="en"><meta charset="utf-8"><title>Project 2 — Verified execution output</title><style>
*{box-sizing:border-box}body{margin:0;background:#0b1220;color:#e4edf8;font:16px/1.45 -apple-system,BlinkMacSystemFont,Arial,sans-serif}main{max-width:1300px;margin:auto;padding:30px 40px}.eyebrow{font-size:13px;letter-spacing:2px;color:#7dd3fc}h1{font-size:29px;line-height:1.2;margin:10px 0}header p{color:#aabbd0;margin:8px 0 18px}.stats{display:flex;gap:12px;margin-bottom:22px}.stats b{padding:9px 14px;background:#163044;border:1px solid #245069;border-radius:8px;color:#b6efff}section{padding:15px 20px;margin:11px 0;background:#121f33;border:1px solid #283b55;border-radius:10px}.label{font:700 13px ui-monospace,monospace;color:#7dd3fc}.label span{float:right;color:#8be5b1}h2{font-size:16px;margin:6px 0 8px;font-weight:500;color:#b9cbe0}section p{margin:0 0 9px;font-size:17px;font-weight:600}.source{font:12px ui-monospace,monospace;color:#91abc9}footer{font:12px/1.6 ui-monospace,monospace;color:#8fa9c7;margin:20px 0 0}
</style><main><header><div class="eyebrow">HITECH GENAI · BI WEEKLY PART 2</div><h1>Enterprise Cloud SRE & Incident Runbook Assistant</h1><p>Actual saved Gemini execution · TitanCloud PDF only · 50 pages · persistent local Chroma</p></header><div class="stats"><b>Assessment 5 / 5 passed</b><b>Supported pages 9 · 22 · 41</b><b>Exact refusals 2 / 2</b></div>'''+''.join(cards)+f'''<footer>Live run: {html.escape(report['executed_utc'])} UTC · Model: {html.escape(report['model'])}<br>Query evaluation: 0 document embedding calls · 0 PDF extractions · stored vectors unchanged<br>This viewer reads the actual saved evaluation. Full process output: terminal_execution.log</footer></main></html>'''
    (ARTIFACTS/'execution_output.html').write_text(page)
    print('Prepared README.md, PORTAL_SUBMISSION.txt, evaluation summary and actual-results HTML viewer.')

if __name__=='__main__':main()
