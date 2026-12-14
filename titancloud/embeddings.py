"""The same pinned local embedding model for indexing and query vectors."""
from functools import lru_cache
from .config import MODEL, REVISION

@lru_cache(maxsize=1)
def model():
    from sentence_transformers import SentenceTransformer
    try:
        return SentenceTransformer(MODEL, revision=REVISION, device='cpu', local_files_only=True)
    except OSError:
        # First installation may download public model weights; subsequent runs are offline.
        return SentenceTransformer(MODEL, revision=REVISION, device='cpu')

def embed(texts):
    return model().encode(texts, normalize_embeddings=True, show_progress_bar=False).tolist()
