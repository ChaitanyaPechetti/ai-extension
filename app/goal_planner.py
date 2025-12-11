import json
from typing import AsyncGenerator, List

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field


class PlanStep(BaseModel):
    title: str = Field(..., description="Short step title")
    detail: str = Field(..., description="What to do for this step")


class PlanResponse(BaseModel):
    steps: List[PlanStep]
    model: str


SYSTEM_PLANNER_PROMPT = (
    "You are a goal decomposition assistant. Given a user's goal, produce a concise plan "
    "with 3-7 steps. Respond in JSON with the shape:\n"
    '{"steps":[{"title":"...", "detail":"..."}]}.\n'
    "Keep steps clear and actionable. Do not include code unless requested."
)


def build_planner_messages(goal: str) -> List[dict]:
    return [
        {"role": "system", "content": SYSTEM_PLANNER_PROMPT},
        {"role": "user", "content": f"Goal: {goal}"},
    ]


def parse_steps_from_text(text: str) -> List[PlanStep]:
    try:
        data = json.loads(text)
        if isinstance(data, dict) and "steps" in data:
            steps = data.get("steps") or []
        elif isinstance(data, list):
            steps = data
        else:
            steps = []
        parsed = []
        for item in steps:
            if isinstance(item, dict):
                title = str(item.get("title") or "").strip() or "Step"
                detail = str(item.get("detail") or "").strip() or "No detail provided."
            else:
                title = "Step"
                detail = str(item)
            parsed.append(PlanStep(title=title, detail=detail))
        if parsed:
            return parsed
    except json.JSONDecodeError:
        pass
    # Fallback: single step with raw text
    return [PlanStep(title="Plan", detail=text.strip() or "Unable to parse plan.")]


async def plan_goal(goal: str, model: str, base_url: str) -> PlanResponse:
    url = f"{base_url.rstrip('/')}/api/chat"
    payload = {
        "model": model,
        "messages": build_planner_messages(goal),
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
            status_code=502, detail="Ollama response missing message content."
        )
    steps = parse_steps_from_text(reply_text)
    return PlanResponse(steps=steps, model=model)


async def stream_plan_goal(
    goal: str, model: str, base_url: str
) -> AsyncGenerator[bytes, None]:
    url = f"{base_url.rstrip('/')}/api/chat"
    payload = {
        "model": model,
        "messages": build_planner_messages(goal),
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

