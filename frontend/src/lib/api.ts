"use client";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function detailMessage(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    const d = detail[0] as { loc?: unknown[]; msg?: string };
    const field = Array.isArray(d.loc) ? String(d.loc[d.loc.length - 1]) : "";
    return field ? `${field.replace(/_/g, " ")}: ${d.msg}` : String(d.msg);
  }
  return "Something went wrong";
}

export async function api<T = unknown>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init;
  const res = await fetch(`/api${path}`, {
    credentials: "same-origin",
    ...rest,
    headers: {
      "x-devpilot": "1",
      ...(json !== undefined ? { "content-type": "application/json" } : {}),
      ...headers,
    },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/")) {
    window.location.href = "/login";
  }
  if (!res.ok) {
    let msg = res.statusText || "Request failed";
    try {
      msg = detailMessage((await res.json()).detail);
    } catch {
      if (res.status >= 500) msg = "The DevPilot server isn't answering. Is the backend running?";
    }
    throw new ApiError(res.status, msg);
  }
  return res.json() as Promise<T>;
}

export const get = <T,>(p: string) => api<T>(p);
export const post = <T,>(p: string, json: unknown = {}) => api<T>(p, { method: "POST", json });
export const put = <T,>(p: string, json: unknown) => api<T>(p, { method: "PUT", json });
export const patch = <T,>(p: string, json: unknown) => api<T>(p, { method: "PATCH", json });
export const del = <T,>(p: string) => api<T>(p, { method: "DELETE" });
