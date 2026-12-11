const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
const API_KEY = process.env.NEXT_PUBLIC_INTERNAL_API_KEY;

export class ApiError extends Error {
  status: number;
  body: unknown;
  constructor(message: string, status: number, body?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (!headers.has("Accept")) headers.set("Accept", "application/json");
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (API_KEY) headers.set("X-API-Key", API_KEY);

  let res: Response;
  try {
    res = await fetch(`${API_URL}${path.startsWith("/") ? path : `/${path}`}`, { ...init, headers });
  } catch {
    throw new ApiError(`Cannot reach the API at ${API_URL}`, 0);
  }

  const text = await res.text();
  let data: unknown = undefined;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!res.ok) {
    const detail =
      data && typeof data === "object" && "detail" in data
        ? String((data as { detail: unknown }).detail)
        : res.statusText;
    throw new ApiError(detail || `Request failed (${res.status})`, res.status, data);
  }
  return data as T;
}

export type SupabaseStatus = "connected" | "not_configured" | "error";

export interface HealthResponse {
  status: "ok";
  version: string;
  supabase: SupabaseStatus;
  supabase_detail?: string | null;
}

export interface GenerateResponse {
  title: string;
  summary: string;
  key_points: string[];
  tags: string[];
  model: string;
  mocked: boolean;
}

export const getHealth = () => apiFetch<HealthResponse>("/health");

export const generate = (prompt: string) =>
  apiFetch<GenerateResponse>("/api/generate", {
    method: "POST",
    body: JSON.stringify({ prompt }),
  });
