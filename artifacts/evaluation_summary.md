# Evaluation summary

Live execution: 2026-12-14T06:57:33.165071+00:00 (UTC); model: gemini-3.5-flash-lite.

- Assessment key-fact correctness: 5/5.
- Supported citations: 3/3, on PDF pages 9, 22 and 41; exact empty-source refusals: 2/2.
- Evidence Hit@5: 100%; MRR: 1.000 across the three answerable questions.
- Persisted collection: 97 chunks; document embedding calls during query: 0; PDF extraction calls: 0.
- Stored-vector hashes before/after agree: True.
- All 50 pages have readable text; OCR pages: none. Seven local unit tests passed.
- Manual evidence review: generated claims and exact values match pages 9/22/41; Q4 retains both 5- and 15-minute stages. Q2 correctly returns the lag threshold; the independent expected answer also records the probe condition. No assessment mismatch found.

Limitations: five questions are a small benchmark; key-fact and quotation checks are not a complete semantic proof. General multi-page questions, adversarial prompts and the optional OCR path have not been comprehensively evaluated. Query generation needs Gemini access and quota. Arbitrary questions may require retrieval tuning. The confidential corpus and Chroma database are intentionally local; reviewers must supply the assigned PDF and rebuild. GitHub upload completed on branch `main`; test-window timing remains unverified because no deadline was supplied. The screenshot is of the local saved-output viewer, with a separate terminal execution log.
