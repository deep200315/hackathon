"""Model clients: the ModelClient protocol, Gemini over REST (urllib only), a scripted client, a cache.

The API key is read from the environment, sent only as the x-goog-api-key header, and never logged.
"""
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Protocol, Tuple

from mira.audit import LeakAudit

DEFAULT_MODEL = "gemini-2.5-flash-lite"
GEMINI_URL = "https://generativelanguage.googleapis.com"
TIMEOUT_SECONDS = 20
Message = Dict[str, Any]


class ModelError(RuntimeError):
    """A model call failed. Messages never contain request headers or the API key."""


class ToolCall(NamedTuple):
    """A function call the model asked for."""
    name: str
    args: Dict[str, Any]
    signature: Optional[str] = None   # Gemini 'thoughtSignature', echoed back when present


class Usage(NamedTuple):
    """Token counts of one model turn."""
    prompt_tokens: int
    output_tokens: int


@dataclass
class ModelTurn:
    """What the model said: text, or tool calls to run, plus token usage."""
    text: Optional[str]
    tool_calls: List[ToolCall] = field(default_factory=list)
    usage: Usage = Usage(0, 0)
    cached: bool = False
    finish_reason: Optional[str] = None   # Gemini 'finishReason' (STOP, MAX_TOKENS, MALFORMED_FUNCTION_CALL, ...)

    @property
    def empty(self) -> bool:
        """No text and no tool call: live Gemini sometimes ends a turn like this (0 output tokens)."""
        return not self.tool_calls and not (self.text or "").strip()


class ModelClient(Protocol):
    """Anything that can take a conversation and return the model's next turn."""

    def generate(self, system: str, messages: List[Message], tools: List[dict]) -> ModelTurn: ...


# ---- scripted (tests and the offline demo) ---------------------------------------------------

def parse_script_turn(raw: dict) -> ModelTurn:
    """Build a turn from JSON: {"tool_calls": [{"name", "args"}]} or {"text": "..."} plus optional "usage"."""
    calls = [ToolCall(c["name"], c.get("args", {})) for c in raw.get("tool_calls", [])]
    return ModelTurn(raw.get("text"), calls, Usage(*raw.get("usage", [0, 0])), finish_reason=raw.get("finish_reason"))


class ScriptedClient:
    """Replays a fixed list of turns and records every request it receives."""

    model = "scripted"

    def __init__(self, turns: List[ModelTurn]) -> None:
        self._turns = list(turns)
        self.requests: List[Tuple[str, List[Message], List[dict]]] = []

    def generate(self, system: str, messages: List[Message], tools: List[dict]) -> ModelTurn:
        self.requests.append((system, [dict(m) for m in messages], tools))
        if not self._turns:
            raise ModelError("scripted client has no more turns")
        return self._turns.pop(0)


# ---- Gemini ------------------------------------------------------------------------------------

def _function_declaration(tool: dict) -> dict:
    declaration = {"name": tool["name"], "description": tool["description"]}
    if tool.get("parameters", {}).get("properties"):
        declaration["parameters"] = tool["parameters"]
    return declaration


def _model_parts(message: Message) -> List[dict]:
    parts: List[dict] = [{"text": message["text"]}] if message.get("text") else []
    for call in message.get("tool_calls", []):
        part: Dict[str, Any] = {"functionCall": {"name": call["name"], "args": call["args"]}}
        if call.get("signature"):
            part["thoughtSignature"] = call["signature"]
        parts.append(part)
    return parts


def _contents(messages: List[Message]) -> List[dict]:
    """Messages to Gemini contents; consecutive tool results share one user content, and a user message that
    follows them (the one-time nudge after an empty reply) joins that content, so roles still alternate."""
    contents: List[dict] = []
    for message in messages:
        if message["role"] == "user":
            if contents and contents[-1]["role"] == "user":
                contents[-1]["parts"].append({"text": message["text"]})
                contents[-1].pop("tool_results", None)
                continue
            contents.append({"role": "user", "parts": [{"text": message["text"]}]})
        elif message["role"] == "model":
            contents.append({"role": "model", "parts": _model_parts(message)})
        else:
            response = {"functionResponse": {"name": message["name"], "response": {"result": message["result"]}}}
            if contents and contents[-1].get("tool_results"):
                contents[-1]["parts"].append(response)
            else:
                contents.append({"role": "user", "parts": [response], "tool_results": True})
    return [{k: v for k, v in content.items() if k != "tool_results"} for content in contents]


class GeminiClient:
    """Gemini generateContent over REST: one retry on 429/5xx, 20 s timeout, temperature 0."""

    def __init__(self, api_key: str, model: str = DEFAULT_MODEL, base_url: str = GEMINI_URL,
                 retry_delay: float = 1.0) -> None:
        self._api_key = api_key
        self.model = model
        self._base_url = base_url
        self._retry_delay = retry_delay

    def __repr__(self) -> str:
        return "GeminiClient(model={!r})".format(self.model)

    @classmethod
    def from_env(cls) -> Optional["GeminiClient"]:
        """A client from GEMINI_API_KEY (and optional GEMINI_MODEL), or None when no key is set."""
        key = os.environ.get("GEMINI_API_KEY")
        return cls(key, os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL) if key else None

    def build_body(self, system: str, messages: List[Message], tools: List[dict]) -> dict:
        """The JSON request body."""
        return {"systemInstruction": {"parts": [{"text": system}]},
                "contents": _contents(messages),
                "tools": [{"functionDeclarations": [_function_declaration(t) for t in tools]}],
                "generationConfig": {"temperature": 0}}

    def build_request(self, system: str, messages: List[Message], tools: List[dict]) -> urllib.request.Request:
        """The HTTP request; the key travels only in the x-goog-api-key header."""
        url = "{}/v1beta/models/{}:generateContent".format(self._base_url, self.model)
        data = json.dumps(self.build_body(system, messages, tools)).encode("utf-8")
        return urllib.request.Request(url, data=data, method="POST", headers={
            "Content-Type": "application/json", "x-goog-api-key": self._api_key})

    @staticmethod
    def parse_response(data: dict) -> ModelTurn:
        """Read text, function calls and token usage out of a generateContent response."""
        candidates = data.get("candidates") or []
        if not candidates:
            raise ModelError("model returned no candidates")
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p["text"] for p in parts if "text" in p) or None
        calls = [ToolCall(p["functionCall"]["name"], p["functionCall"].get("args", {}), p.get("thoughtSignature"))
                 for p in parts if "functionCall" in p]
        meta = data.get("usageMetadata", {})
        output = meta.get("candidatesTokenCount", 0) + meta.get("thoughtsTokenCount", 0)
        return ModelTurn(text, calls, Usage(meta.get("promptTokenCount", 0), output),
                         finish_reason=candidates[0].get("finishReason"))

    def generate(self, system: str, messages: List[Message], tools: List[dict]) -> ModelTurn:
        """Call the model; retry once when the service answers 429 or 5xx."""
        request = self.build_request(system, messages, tools)
        for attempt in (1, 2):
            try:
                with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                    return self.parse_response(json.load(response))
            except urllib.error.HTTPError as error:
                error.close()
                if attempt == 1 and (error.code == 429 or error.code >= 500):
                    time.sleep(self._retry_delay)
                    continue
                raise ModelError("model call failed with HTTP {}".format(error.code)) from None
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
                raise ModelError("model call failed: " + type(error).__name__) from None
        raise ModelError("model call failed")  # pragma: no cover - the loop always returns or raises


# ---- cache -------------------------------------------------------------------------------------

def _turn_to_json(turn: ModelTurn) -> dict:
    return {"text": turn.text, "usage": list(turn.usage), "finish_reason": turn.finish_reason,
            "tool_calls": [{"name": c.name, "args": c.args, "signature": c.signature} for c in turn.tool_calls]}


def _turn_from_json(raw: dict) -> ModelTurn:
    """A cached turn; lines written before finish_reason existed still load."""
    calls = [ToolCall(c["name"], c["args"], c.get("signature")) for c in raw["tool_calls"]]
    return ModelTurn(raw["text"], calls, Usage(*raw["usage"]), finish_reason=raw.get("finish_reason"))


class CachedClient:
    """Replays identical requests from a JSON Lines file, so a repeat costs no model call."""

    def __init__(self, inner: ModelClient, path: Path, model: str) -> None:
        self._inner = inner
        self._path = path
        self.model = model
        self._turns: Dict[str, dict] = {}
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                entry = json.loads(line)
                self._turns[entry["key"]] = entry["turn"]

    def _key(self, system: str, messages: List[Message], tools: List[dict]) -> str:
        payload = json.dumps([self.model, system, messages, tools], sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def generate(self, system: str, messages: List[Message], tools: List[dict]) -> ModelTurn:
        key = self._key(system, messages, tools)
        if key in self._turns:
            return replace(_turn_from_json(self._turns[key]), cached=True)
        turn = self._inner.generate(system, messages, tools)
        if turn.empty:
            return turn   # never cache an empty reply: a replay must not repeat the failure
        self._turns[key] = _turn_to_json(turn)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as sink:
            sink.write(json.dumps({"key": key, "turn": self._turns[key]}) + "\n")
        return turn

    def purge(self, audit: LeakAudit) -> None:
        """Drop cached replies that quote a forgotten text, in memory and on disk."""
        keep = {k: t for k, t in self._turns.items() if not audit.leaks(json.dumps(t, ensure_ascii=False))}
        if len(keep) == len(self._turns):
            return
        self._turns = keep
        with self._path.open("w", encoding="utf-8") as sink:
            for key, turn in keep.items():
                sink.write(json.dumps({"key": key, "turn": turn}) + "\n")
