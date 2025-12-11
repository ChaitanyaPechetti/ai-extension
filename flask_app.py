import json
import os
import time
import hashlib
from typing import AsyncGenerator, List, Optional
from functools import lru_cache

import httpx
from flask import Flask, Response, jsonify, request, g
from flask_cors import CORS
from pydantic import BaseModel, Field, ValidationError

from search_providers import SearchResult, get_provider


OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "tinyllama")
SEARCH_TOP_N = int(os.getenv("SEARCH_TOP_N", "5"))
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "120"))
LOG_FILE = os.getenv("FLASK_LOG_FILE", "flask_app.log")
MAX_TOKENS = int(os.getenv("MAX_TOKENS", "200"))  # Limit output length for faster responses
CACHE_TTL = int(os.getenv("CACHE_TTL", "300"))  # Cache TTL in seconds (5 minutes default)

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}}, supports_credentials=False)

# Simple in-memory cache: {cache_key: (response, timestamp)}
_response_cache = {}

def get_cache_key(prompt: str) -> str:
    """Generate cache key from prompt."""
    return hashlib.md5(prompt.encode()).hexdigest()

def get_cached_response(prompt: str) -> Optional[str]:
    """Get cached response if available and not expired."""
    key = get_cache_key(prompt)
    if key in _response_cache:
        response, timestamp = _response_cache[key]
        if time.time() - timestamp < CACHE_TTL:
            logger.info("Cache hit for prompt")
            return response
        else:
            del _response_cache[key]
    return None

def set_cached_response(prompt: str, response: str):
    """Cache a response."""
    key = get_cache_key(prompt)
    _response_cache[key] = (response, time.time())
    logger.info("Cached response")

# Configure logging to file + console
import logging

logger = logging.getLogger("flask_app")
logger.setLevel(logging.INFO)

if not logger.handlers:
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"
    )
    fh = logging.FileHandler(LOG_FILE)
    fh.setFormatter(formatter)
    ch = logging.StreamHandler()
    ch.setFormatter(formatter)
    logger.addHandler(fh)
    logger.addHandler(ch)


class SearchRequest(BaseModel):
    query: str = Field(..., description="User query")
    top_n: int = Field(SEARCH_TOP_N, ge=1, le=20)


class SearchResponse(BaseModel):
    results: List[SearchResult]
    provider: str


class AnswerRequest(BaseModel):
    query: str = Field(..., description="User query")
    top_n: int = Field(SEARCH_TOP_N, ge=1, le=20)
    stream: bool = Field(False, description="Stream the synthesized answer")


class PromptRequest(BaseModel):
    prompt: str = Field(..., description="Direct prompt to the model.")
    stream: bool = Field(False, description="If true, stream the response.")


def build_answer_prompt(results: List[SearchResult], query: str) -> str:
    lines = ["You are a search assistant. Using the results, answer concisely.", ""]
    lines.append(f"Query: {query}")
    lines.append("Results:")
    for r in results:
        lines.append(f"- [{r['rank']}] {r['title']} ({r['url']}) :: {r['snippet']}")
    lines.append("")
    lines.append("Provide a brief answer and cite 1-3 sources by URL.")
    return "\n".join(lines)


@app.before_request
def start_timer():
    g._start_time = time.perf_counter()


@app.after_request
def log_request(response):
    try:
        duration_ms = None
        if hasattr(g, "_start_time"):
            duration_ms = (time.perf_counter() - g._start_time) * 1000
        logger.info(
            "request method=%s path=%s status=%s duration_ms=%.2f",
            request.method,
            request.path,
            response.status_code,
            duration_ms if duration_ms is not None else -1,
        )
    except Exception:
        # Do not block response if logging fails
        pass
    return response


async def call_ollama_answer(
    prompt: str, model: str, base_url: str, use_cache: bool = True
) -> str:
    # Check cache first
    if use_cache:
        cached = get_cached_response(prompt)
        if cached is not None:
            return cached
    
    url = f"{base_url.rstrip('/')}/api/chat"
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "options": {
            "num_predict": MAX_TOKENS,  # Limit output tokens for faster response
        }
    }
    try:
        async with httpx.AsyncClient(timeout=OLLAMA_TIMEOUT) as client:
            resp = await client.post(url, json=payload)
            if resp.status_code != 200:
                raise RuntimeError(f"Ollama error {resp.status_code}: {resp.text}")
            data = resp.json()
            content = data.get("message", {}).get("content")
            if not content:
                raise RuntimeError("Ollama response missing content")
            
            # Cache the response
            if use_cache:
                set_cached_response(prompt, content)
            
            return content
    except httpx.TimeoutException as exc:
        raise RuntimeError(f"Ollama request timed out after {OLLAMA_TIMEOUT}s") from exc
    except httpx.RequestError as exc:
        raise RuntimeError(f"Ollama request failed: {exc}") from exc


async def stream_ollama_answer(
    prompt: str, model: str, base_url: str
) -> AsyncGenerator[bytes, None]:
    url = f"{base_url.rstrip('/')}/api/chat"
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": True,
        "options": {
            "num_predict": MAX_TOKENS,  # Limit output tokens for faster response
        }
    }
    try:
        async with httpx.AsyncClient(timeout=OLLAMA_TIMEOUT) as client:
            async with client.stream("POST", url, json=payload) as resp:
                if resp.status_code != 200:
                    text = await resp.aread()
                    raise RuntimeError(
                        f"Ollama error {resp.status_code}: {text.decode(errors='ignore')}"
                    )
                async for line in resp.aiter_lines():
                    if not line:
                        continue
                    yield line.encode() + b"\n"
    except httpx.TimeoutException as exc:
        raise RuntimeError(f"Ollama request timed out after {OLLAMA_TIMEOUT}s") from exc
    except httpx.RequestError as exc:
        raise RuntimeError(f"Ollama request failed: {exc}") from exc


@app.post("/search")
def search():
    try:
        req = SearchRequest(**request.get_json(force=True))
    except ValidationError as exc:
        return jsonify({"error": exc.errors()}), 422

    provider = get_provider("mock")
    results = provider.search(req.query, req.top_n)
    return jsonify(SearchResponse(results=results, provider="mock").model_dump())


@app.post("/search/answer")
def search_answer():
    try:
        req = AnswerRequest(**request.get_json(force=True))
    except ValidationError as exc:
        return jsonify({"error": exc.errors()}), 422

    provider = get_provider("mock")
    results = provider.search(req.query, req.top_n)
    prompt = build_answer_prompt(results, req.query)

    try:
        if req.stream:
            async def generate():
                async for chunk in stream_ollama_answer(
                    prompt, model=OLLAMA_MODEL, base_url=OLLAMA_BASE_URL
                ):
                    yield chunk

            return Response(generate(), mimetype="text/event-stream")

        # Non-stream path: run async call and return once complete
        import asyncio

        content = asyncio.run(
            call_ollama_answer(prompt, model=OLLAMA_MODEL, base_url=OLLAMA_BASE_URL)
        )
        return jsonify(
            {
                "answer": content,
                "citations": [{"url": r["url"], "title": r["title"]} for r in results[:3]],
                "results": results,
                "model": OLLAMA_MODEL,
            }
        )
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 504


@app.post("/prompt")
def prompt_endpoint():
    try:
        req = PromptRequest(**request.get_json(force=True))
    except ValidationError as exc:
        return jsonify({"error": exc.errors()}), 422

    user_prompt = req.prompt.strip()
    if not user_prompt:
        return jsonify({"error": "prompt cannot be empty"}), 422

    try:
        if req.stream:

            async def generate():
                async for chunk in stream_ollama_answer(
                    user_prompt, model=OLLAMA_MODEL, base_url=OLLAMA_BASE_URL
                ):
                    yield chunk

            return Response(generate(), mimetype="text/event-stream")

        import asyncio

        content = asyncio.run(
            call_ollama_answer(
                user_prompt, model=OLLAMA_MODEL, base_url=OLLAMA_BASE_URL
            )
        )
        return jsonify({"reply": content, "model": OLLAMA_MODEL})
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 504


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)

