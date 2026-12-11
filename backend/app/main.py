import re
import secrets

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from openai import AsyncOpenAI

from .config import Settings, get_settings
from .schemas import (
    GeneratedContent,
    GenerateRequest,
    GenerateResponse,
    HealthResponse,
)

VERSION = "0.1.0"

app = FastAPI(title="Hackstack API", version=VERSION)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def require_api_key(
    x_api_key: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    expected = settings.INTERNAL_API_KEY
    if not expected:
        return  # auth disabled when no key is configured
    if not x_api_key or not secrets.compare_digest(
        x_api_key.encode(), expected.encode()
    ):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


@app.get("/")
async def root() -> dict[str, str]:
    return {"name": "Hackstack API", "docs": "/docs", "health": "/health"}


@app.get("/health", response_model=HealthResponse)
async def health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    if not settings.SUPABASE_URL:
        return HealthResponse(version=VERSION, supabase="not_configured")
    url = settings.SUPABASE_URL.rstrip("/") + "/auth/v1/health"
    key = settings.SUPABASE_SERVICE_ROLE_KEY or ""
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            r = await client.get(url, headers={"apikey": key})
        if r.status_code < 400:
            return HealthResponse(version=VERSION, supabase="connected")
        return HealthResponse(
            version=VERSION, supabase="error", supabase_detail=f"HTTP {r.status_code}"
        )
    except httpx.HTTPError as exc:
        return HealthResponse(
            version=VERSION,
            supabase="error",
            supabase_detail=type(exc).__name__,
        )


def _mock(prompt: str) -> GeneratedContent:
    text = " ".join(prompt.split())
    title = text if len(text) <= 60 else text[:57].rstrip() + "..."
    title = title[:1].upper() + title[1:]
    words = re.findall(r"[A-Za-z0-9']+", text.lower())
    stop = {"the", "a", "an", "and", "or", "for", "to", "of", "in", "on", "with", "is", "it", "my", "that", "this"}
    tags: list[str] = []
    for w in words:
        if len(w) > 3 and w not in stop and w not in tags:
            tags.append(w)
        if len(tags) == 4:
            break
    return GeneratedContent(
        title=title,
        summary=f"A concise take on: {title}. This is a mocked response; set OPENAI_API_KEY for live output.",
        key_points=[
            f"Core idea: {title}",
            f"Your prompt had {len(words)} words",
            "Define the smallest demo that proves it",
            "Add OPENAI_API_KEY to enable real generations",
        ],
        tags=tags or ["idea"],
    )


@app.post(
    "/api/generate",
    response_model=GenerateResponse,
    dependencies=[Depends(require_api_key)],
)
async def generate(
    body: GenerateRequest, settings: Settings = Depends(get_settings)
) -> GenerateResponse:
    if not settings.OPENAI_API_KEY:
        return GenerateResponse(
            **_mock(body.prompt).model_dump(), model="mock", mocked=True
        )

    client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
    try:
        completion = await client.beta.chat.completions.parse(
            model=settings.OPENAI_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "Turn the user's prompt into a short title, a 1-2 sentence summary, 3-5 key points and 2-5 lowercase tags.",
                },
                {"role": "user", "content": body.prompt},
            ],
            response_format=GeneratedContent,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Model request failed: {type(exc).__name__}") from exc

    parsed = completion.choices[0].message.parsed
    if parsed is None:
        raise HTTPException(status_code=502, detail="Model returned no structured output")
    return GenerateResponse(
        **parsed.model_dump(), model=settings.OPENAI_MODEL, mocked=False
    )
