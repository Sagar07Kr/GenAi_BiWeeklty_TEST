"""PDF ingestion only. No query or answer code imports this module."""
import hashlib
import json
import re
import unicodedata
from pathlib import Path
from datetime import datetime, timezone
from pypdf import PdfReader
from .config import ARTIFACTS, CHROMA_PATH, COLLECTION, CORPUS_NAME, MODEL, REVISION

MAX_CHARS = 1000
OVERLAP_CHARS = 160

def normalize(text):
    # NFKC expands ligatures; preserve decimal points, %, hyphens, IDs and units.
    return unicodedata.normalize('NFKC', text).replace('\x00', '').replace('\u00ad', '')

def clean_page(text):
    lines = []
    for raw in normalize(text).splitlines():
        line = raw.strip()
        if not line or re.fullmatch(r'=+', line):
            continue
        if line == 'TitanCloud Enterprise SRE & Incident Response Runbook - Official Reference Corpus':
            continue
        if re.fullmatch(r'Document Page \d+ of \d+', line):
            continue
        if re.fullmatch(r'Page \d+ of \d+ \| Confidential Assessment Corpus - Do Not Distribute', line):
            continue
        # Keep section boundaries, table rows and ordered procedure steps intact.
        starts_block = bool(re.match(r'(?:CHAPTER |SECTION |\d+\. |[-*] |Operational Compliance Note)', line))
        if starts_block or not lines:
            lines.append(line)
        else:
            lines[-1] += ' ' + line
    return '\n\n'.join(re.sub(r'[ \t]+', ' ', line) for line in lines)

def inspect_quality(text):
    count = len(text.strip())
    bad = text.count('\ufffd') / max(len(text), 1)
    alpha = sum(c.isalpha() for c in text) / max(len(text), 1)
    return {'characters': count, 'replacement_ratio': bad, 'alphabetic_ratio': round(alpha, 4),
            'needs_ocr': count < 100 or bad > .01 or alpha < .25}

def extract_pages(path):
    reader = PdfReader(path)
    pages, quality, ocr_pages = [], [], []
    for num, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ''
        report = inspect_quality(text)
        report['page'] = num
        if report['needs_ocr']:
            # Optional OCR, used only for pages failing text-layer checks.
            try:
                import fitz
                import pytesseract
                from PIL import Image
                with fitz.open(path) as doc:
                    pix = doc[num-1].get_pixmap(matrix=fitz.Matrix(3, 3))
                    text = pytesseract.image_to_string(Image.frombytes('RGB', [pix.width, pix.height], pix.samples))
            except Exception as exc:
                raise RuntimeError(f'Page {num} requires OCR. Install requirements-ocr.txt and Tesseract.') from exc
            if inspect_quality(text)['needs_ocr']:
                raise RuntimeError(f'OCR quality still inadequate on page {num}; inspect it before indexing.')
            ocr_pages.append(num)
            report['ocr_characters'] = len(text)
        pages.append({'page': num, 'text': text, 'cleaned_text': clean_page(text)})
        quality.append(report)
    return pages, {'page_count': len(pages), 'pages': quality, 'ocr_pages': ocr_pages}

def split_page(text):
    # Paragraph/step units first; unusually long units break on sentences or spaces.
    units = []
    for block in text.split('\n\n'):
        while len(block) > MAX_CHARS:
            cuts = [m.end() for m in re.finditer(r'(?<=[.!?])\s+', block[:MAX_CHARS])]
            cut = cuts[-1] if cuts else block.rfind(' ', 0, MAX_CHARS)
            if cut <= 0:
                cut = MAX_CHARS
            units.append(block[:cut].strip())
            block = block[cut:].strip()
        if block:
            units.append(block)
    chunks, active = [], []
    for unit in units:
        if active and len('\n\n'.join(active + [unit])) > MAX_CHARS:
            chunks.append('\n\n'.join(active))
            carry = []
            for previous in reversed(active):
                if len('\n\n'.join([previous] + carry)) > OVERLAP_CHARS:
                    break
                carry.insert(0, previous)
            # Large paragraphs: carry the final complete sentence if it fits.
            if not carry:
                sentence = re.split(r'(?<=[.!?])\s+', active[-1])[-1]
                if len(sentence) <= OVERLAP_CHARS:
                    carry = [sentence]
            active = carry
            if len('\n\n'.join(active + [unit])) > MAX_CHARS:
                active = []
        active.append(unit)
    if active:
        chunks.append('\n\n'.join(active))
    return chunks

def build_index(path: Path, rebuild=False):
    from .embeddings import embed, model
    import chromadb
    from chromadb.config import Settings
    if path.name != CORPUS_NAME:
        raise ValueError(f'Only the assigned corpus {CORPUS_NAME} may be indexed.')
    if not path.is_file():
        raise FileNotFoundError(f'Missing assigned PDF: {path}')
    pages, quality = extract_pages(path)
    if quality['page_count'] != 50:
        raise ValueError(f"Expected 50 pages; got {quality['page_count']}. Check the assigned PDF.")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    CHROMA_PATH.mkdir(parents=True, exist_ok=True)
    manifest_path = CHROMA_PATH.parent / 'manifest.json'
    if manifest_path.exists() and not rebuild:
        old = json.loads(manifest_path.read_text())
        if old['pdf_sha256'] != digest:
            raise RuntimeError('Corpus changed. Run ingest.py --rebuild explicitly.')
        client = chromadb.PersistentClient(path=str(CHROMA_PATH), settings=Settings(anonymized_telemetry=False))
        collection = client.get_collection(COLLECTION, embedding_function=None)
        if collection.count() != old['chunks']:
            raise RuntimeError('Incomplete index. Run ingest.py --rebuild.')
        print(f"Existing index reused: {collection.count()} chunks; 0 document embeddings generated.")
        return old
    records = []
    for p in pages:
        for num, text in enumerate(split_page(p['cleaned_text']), 1):
            short = hashlib.sha256(text.encode()).hexdigest()[:12]
            records.append({'id': f'titancloud-p{p["page"]:03d}-c{num:02d}-{short}',
                            'text': text, 'metadata': {'source': path.name, 'page': p['page'], 'chunk_index': num, 'pdf_sha256': digest}})
    lengths = [len(model().tokenizer.encode(r['text'], add_special_tokens=True)) for r in records]
    if max(lengths) > model().max_seq_length:
        raise RuntimeError('Chunk exceeds embedding token limit; reduce MAX_CHARS.')
    vectors = embed([r['text'] for r in records])
    client = chromadb.PersistentClient(path=str(CHROMA_PATH), settings=Settings(anonymized_telemetry=False))
    if COLLECTION in [c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION)
    collection = client.create_collection(COLLECTION, embedding_function=None, metadata={'hnsw:space': 'cosine', 'source': path.name, 'pdf_sha256': digest})
    collection.add(ids=[r['id'] for r in records], documents=[r['text'] for r in records],
                   metadatas=[r['metadata'] for r in records], embeddings=vectors)
    manifest = {'created_utc': datetime.now(timezone.utc).isoformat(), 'source': path.name, 'pdf_sha256': digest,
                'page_count': len(pages), 'chunks': len(records), 'embedding_model': MODEL, 'embedding_revision': REVISION,
                'dimensions': len(vectors[0]), 'max_chunk_tokens': max(lengths), 'max_chars': MAX_CHARS,
                'overlap_chars': OVERLAP_CHARS, 'collection': COLLECTION, 'ocr_pages': quality['ocr_pages']}
    manifest_path.write_text(json.dumps(manifest, indent=2))
    ARTIFACTS.mkdir(exist_ok=True)
    (ARTIFACTS / 'ingestion_report.json').write_text(json.dumps({**manifest, 'quality': quality}, indent=2))
    (ARTIFACTS / 'extracted_pages.json').write_text(json.dumps(pages, indent=2))
    (ARTIFACTS / 'chunks.json').write_text(json.dumps(records, indent=2))
    print(json.dumps(manifest, indent=2))
    return manifest
