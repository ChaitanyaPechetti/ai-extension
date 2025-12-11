# FastAPI + Ollama Chat Agent

Simple FastAPI service that proxies chat requests to a local Ollama instance running `llama3`.

## Setup

1) Ensure Ollama is running locally and the `llama3` model is pulled.  
2) Install deps (preferably in a virtual environment):
```
pip install -r requirements.txt
```

## Configuration

- `OLLAMA_BASE_URL` (default `http://localhost:11434`)
- `OLLAMA_MODEL` (default `llama3`)

## Run

Start the API (dev):
```
uvicorn app.main:app --reload
```

## Usage

Basic prompt:
```
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"prompt": "Hello!"}'
```

With message list:
```
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
        "model": "llama3",
        "messages": [
          {"role": "system", "content": "You are concise."},
          {"role": "user", "content": "Explain FastAPI in one line"}
        ]
      }'
```

## Flow (end-to-end)

```mermaid
flowchart TD
  client[Client (Postman/curl/app)] --> api[FastAPI /chat endpoint]
  api --> validate[Validate request\nprompt or messages present]
  validate -->|build payload| ollama[Ollama /api/chat\nstream: false]
  ollama --> response[Model reply JSON]
  response --> api
  api --> client
```

## Streaming usage

- Set `stream: true` in the request body to receive streamed chunks.
- The API responds with `text/event-stream` (newline-delimited chunks from Ollama).

Example (curl):
```
curl -N -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
        "stream": true,
        "messages": [
          {"role": "system", "content": "You are concise."},
          {"role": "user", "content": "Give me 3 bullet points about FastAPI."}
        ]
      }'
```

## Goal planning (task decomposition)

Non-streaming:
```
curl -X POST http://localhost:8000/goals/plan \
  -H "Content-Type: application/json" \
  -d '{
        "goal": "Migrate a Flask app to FastAPI",
        "model": "llama3"
      }'
```
Response shape:
```
{
  "steps": [
    {"title": "...", "detail": "..."}
  ],
  "model": "llama3"
}
```

Streaming:
```
curl -N -X POST http://localhost:8000/goals/plan \
  -H "Content-Type: application/json" \
  -d '{
        "goal": "Prepare a demo for the new API",
        "stream": true
      }'
```
This returns `text/event-stream` with incremental lines from Ollama.

## Flask search agent (mock search + llama3 synthesis)

Endpoints (Flask app on port 5000):
- `POST /search` — body: `{ "query": "...", "top_n": 5 }` → returns mock ranked results.
- `POST /search/answer` — body: `{ "query": "...", "top_n": 5, "stream": false }` → returns synthesized best answer + citations. Set `stream: true` to stream tokens.

Run:
```
export OLLAMA_BASE_URL=http://localhost:11434
export OLLAMA_MODEL=llama3
export SEARCH_TOP_N=5
python flask_app.py
```
Windows (PowerShell):
```
$env:OLLAMA_BASE_URL="http://localhost:11434"
$env:OLLAMA_MODEL="llama3"
$env:SEARCH_TOP_N="5"
python flask_app.py
```

Examples:
- Non-stream answer:
```
curl -X POST http://localhost:5000/search/answer \
  -H "Content-Type: application/json" \
  -d '{"query":"How to build a simple Flask API?"}'
```
- Streamed answer:
```
curl -N -X POST http://localhost:5000/search/answer \
  -H "Content-Type: application/json" \
  -d '{"query":"Explain llama3 local setup","stream":true}'
```

Prompt-based agent:
- Non-stream:
```
curl -X POST http://localhost:5000/prompt \
  -H "Content-Type: application/json" \
  -d '{"prompt":"Give me three ideas for a Flask project."}'
```
- Streamed:
```
curl -N -X POST http://localhost:5000/prompt \
  -H "Content-Type: application/json" \
  -d '{"prompt":"Summarize llama3 capabilities","stream":true}'
```

Notes:
- Uses a mock search provider (no external APIs needed). Swap in real providers later by adding keys and a provider implementation.
- Ollama `llama3` must be available and `ollama serve` running.

