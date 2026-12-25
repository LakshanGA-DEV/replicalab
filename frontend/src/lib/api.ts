import type { components } from "./schema";

export type Schemas = components["schemas"];
export type S<K extends keyof Schemas> = Schemas[K];

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: unknown = null,
    readonly traceId = "",
  ) {
    super(message);
  }
}

type Options = { method?: string; json?: unknown; form?: FormData; signal?: AbortSignal };

export async function api<T>(path: string, { method, json, form, signal }: Options = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method: method ?? (json !== undefined || form ? "POST" : "GET"),
      headers: { "X-Requested-With": "replicalab", ...(json !== undefined ? { "Content-Type": "application/json" } : {}) },
      body: form ?? (json !== undefined ? JSON.stringify(json) : undefined),
      credentials: "same-origin",
      signal,
    });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
    throw new ApiError(0, "offline", "The server cannot be reached. Check your connection and try again.");
  }
  if (response.status === 204) return undefined as T;
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const e = body?.error;
    if (!e) throw new ApiError(response.status, "unreachable", "The API is not answering. Is the backend running?");
    throw new ApiError(response.status, e.code, e.message, e.details, e.trace_id);
  }
  return body as T;
}

export const message = (error: unknown) => (error instanceof Error ? error.message : "Something went wrong.");
