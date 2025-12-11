import os
from typing import AsyncGenerator, List, Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from app.goal_planner import (
    PlanResponse,
    plan_goal,
    stream_plan_goal,
)

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3")

app = FastAPI(title="FastAPI Ollama Chat", version="0.1.0")

# Allow local clients (including VS Code webviews) to call the API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class Message(BaseModel):
    role: str = Field(..., description="Message role: system, user, or assistant.")
    content: str = Field(..., description="Message content.")

    @field_validator("role")
    def validate_role(cls, value: str) -> str:
        allowed = {"system", "user", "assistant"}
        if value not in allowed:
            raise ValueError(f"role must be one of {allowed}")
        return value

    @field_validator("content")
    def validate_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("content cannot be empty")
        return value


class ChatRequest(BaseModel):
    prompt: Optional[str] = Field(None, description="Simple prompt for quick use.")
    messages: Optional[List[Message]] = Field(
        None,
        description="Full message history. If provided, prompt is ignored.",
    )
    model: Optional[str] = Field(
        None, description="Override model name. Defaults to OLLAMA_MODEL env."
    )
    stream: Optional[bool] = Field(
        False, description="If true, stream the response back chunk-by-chunk."
    )

    @field_validator("messages", mode="before")
    def empty_list_to_none(cls, value):
        # Avoid sending empty lists through to Ollama
        if value == []:
            return None
        return value

    @field_validator("prompt")
    def prompt_or_messages(cls, value, info):
        messages = info.data.get("messages") if info else None
        if value is None and not messages:
            raise ValueError("Provide either prompt or messages.")
        if value is not None and not value.strip():
            raise ValueError("prompt cannot be empty")
        return value.strip() if value is not None else value


class ChatResponse(BaseModel):
    reply: str
    model: str


class PlanRequest(BaseModel):
    goal: str = Field(..., description="High-level goal to decompose.")
    model: Optional[str] = Field(
        None, description="Override model name. Defaults to OLLAMA_MODEL env."
    )
    stream: Optional[bool] = Field(
        False, description="If true, stream the plan as it is generated."
    )

    @field_validator("goal")
    def validate_goal(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("goal cannot be empty")
        return value.strip()


async def call_ollama_chat(
    messages: List[Message], model: str, base_url: str
) -> ChatResponse:
    url = f"{base_url.rstrip('/')}/api/chat"
    # Set stream=False to receive a single JSON object instead of NDJSON chunks
    payload = {
        "model": model,
        "messages": [msg.model_dump() for msg in messages],
        "stream": False,
    }
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(url, json=payload)
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Failed to reach Ollama at {base_url}: {exc}",
        ) from exc

    if resp.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail=f"Ollama returned {resp.status_code}: {resp.text}",
        )

    data = resp.json()
    reply_text = data.get("message", {}).get("content")
    if not reply_text:
        raise HTTPException(
            status_code=502,
            detail="Ollama response missing message content.",
        )
    return ChatResponse(reply=reply_text, model=model)


async def stream_ollama_chat(
    messages: List[Message], model: str, base_url: str
) -> AsyncGenerator[bytes, None]:
    url = f"{base_url.rstrip('/')}/api/chat"
    payload = {
        "model": model,
        "messages": [msg.model_dump() for msg in messages],
        "stream": True,
    }
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            async with client.stream("POST", url, json=payload) as resp:
                if resp.status_code != 200:
                    text = await resp.aread()
                    raise HTTPException(
                        status_code=502,
                        detail=f"Ollama returned {resp.status_code}: {text.decode(errors='ignore')}",
                    )
                async for line in resp.aiter_lines():
                    if not line:
                        continue
                    yield line.encode() + b"\n"
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Failed to reach Ollama at {base_url}: {exc}",
        ) from exc


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    model = request.model or OLLAMA_MODEL
    if request.messages:
        messages = request.messages
    else:
        if request.prompt is None or not request.prompt.strip():
            # Extra safety: avoid constructing an empty user message
            raise HTTPException(
                status_code=422, detail="prompt is required when messages are not provided"
            )
        messages = [
            Message(role="system", content="You are a helpful assistant."),
            Message(role="user", content=request.prompt.strip()),
        ]
    if request.stream:
        generator = stream_ollama_chat(
            messages=messages, model=model, base_url=OLLAMA_BASE_URL
        )
        # Ollama streams NDJSON; we pass it through as text/event-stream-ish lines
        return StreamingResponse(generator, media_type="text/event-stream")

    return await call_ollama_chat(
        messages=messages, model=model, base_url=OLLAMA_BASE_URL
    )


@app.post("/goals/plan", response_model=PlanResponse)
async def plan(request: PlanRequest):
    model = request.model or OLLAMA_MODEL
    if request.stream:
        generator = stream_plan_goal(
            goal=request.goal, model=model, base_url=OLLAMA_BASE_URL
        )
        return StreamingResponse(generator, media_type="text/event-stream")
    return await plan_goal(goal=request.goal, model=model, base_url=OLLAMA_BASE_URL)

