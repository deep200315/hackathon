from typing import Literal

from pydantic import BaseModel, Field

SupabaseState = Literal["connected", "not_configured", "error"]


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    version: str
    supabase: SupabaseState
    supabase_detail: str | None = None


class GenerateRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)


class GeneratedContent(BaseModel):
    """Structured output requested from the model."""

    title: str
    summary: str
    key_points: list[str]
    tags: list[str]


class GenerateResponse(GeneratedContent):
    model: str
    mocked: bool
