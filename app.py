"""Run with python app.py. Only the web/ directory is publicly mounted."""
import hashlib
import os
from time import perf_counter
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ask import answer_with_trace, retriever
from titancloud.config import CORPUS_NAME, PDF_PATH, ROOT
from titancloud.generation import APIError

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


@app.middleware("http")
async def local_only(request: Request, call_next):
    origin = request.headers.get("origin")
    if origin and origin != str(request.base_url).rstrip("/"):
        return JSONResponse({"detail": "Use the local app."}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    )
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    return response


def index():
    try:
        return retriever()
    except (OSError, RuntimeError, KeyError, ValueError) as exc:
        raise HTTPException(503, "Index unavailable. Run python ingest.py and restart the app.") from exc


def pdf_matches(engine):
    return PDF_PATH.is_file() and hashlib.sha256(PDF_PATH.read_bytes()).hexdigest() == engine.manifest["pdf_sha256"]


@app.get("/api/status")
def status():
    engine = index()
    return {"source": CORPUS_NAME, "pages": engine.manifest["page_count"],
            "chunks": len(engine.records), "corpus": engine.manifest["pdf_sha256"],
            "pdf": pdf_matches(engine), "ai": bool(os.getenv("GEMINI_API_KEY", "").strip()),
            "model": os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")}


@app.get("/api/pdf")
def pdf():
    if not pdf_matches(index()):
        raise HTTPException(404, "The original PDF is missing or differs from the indexed version.")
    return FileResponse(PDF_PATH, media_type="application/pdf")


def passage(record):
    return {"id": record["id"], "page": record["metadata"]["page"], "text": record["text"]}


@app.get("/api/pages")
def pages():
    return [passage(r) for r in index().records]


class Query(BaseModel):
    question: str = Field(min_length=1, max_length=1200)
    mode: Literal["ask", "search"] = "ask"
    page: int | None = Field(default=None, ge=1, le=50)


@app.post("/api/query")
def query(payload: Query):
    question = payload.question.strip()
    if not question:
        raise HTTPException(422, "Enter a question or a search term.")
    engine = index()
    started = perf_counter()
    try:
        if payload.mode == "search":
            records = engine.retrieve(question, page=payload.page)
            result = {}
            evidence = []
        else:
            result, trace = answer_with_trace(question, page=payload.page)
            records, evidence = trace["retrieved"], trace["evidence"]
    except APIError as exc:
        message = str(exc).replace(str(ROOT / ".env"), ".env")
        raise HTTPException(502, message) from exc
    except (OSError, TimeoutError) as exc:
        raise HTTPException(503, "Connection unavailable. Check Gemini and the local model cache.") from exc
    hits = [{**passage(record), "rank": record["rank"],
             "quotes": [item["quote"] for item in evidence if item["chunk_id"] == record["id"]]}
            for record in records]
    return {**result, "hits": hits, "seconds": round(perf_counter() - started, 2)}


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8766, proxy_headers=False)
