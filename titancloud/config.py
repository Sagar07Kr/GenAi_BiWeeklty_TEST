"""Project-relative settings; secrets are loaded without printing them."""
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / '.env')
CORPUS_NAME = 'titancloud_sre_incident_runbook_50p.pdf'
PDF_PATH = ROOT / 'data' / CORPUS_NAME
CHROMA_PATH = Path(os.getenv('CHROMA_PATH', 'storage/chroma'))
if not CHROMA_PATH.is_absolute():
    CHROMA_PATH = ROOT / CHROMA_PATH
ARTIFACTS = ROOT / 'artifacts'
COLLECTION = 'titancloud_runbook_v1'
MODEL = 'sentence-transformers/all-MiniLM-L6-v2'
REVISION = '1110a243fdf4706b3f48f1d95db1a4f5529b4d41'
os.environ.setdefault('ANONYMIZED_TELEMETRY', 'False')
os.environ.setdefault('TOKENIZERS_PARALLELISM', 'false')
