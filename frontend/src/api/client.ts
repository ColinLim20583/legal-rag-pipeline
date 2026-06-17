import type { QueryResponse, User } from "../types";

const TOKEN_STORAGE_KEY = "legal_rag_token";

// NOTE: this uses sessionStorage for the demo login token, which is fine
// for this Phase 1 mock-auth scaffold but should be replaced with a
// proper httpOnly cookie session once this integrates with a real
// identity provider -- a JS-readable token is not appropriate for
// handling real client-confidential access in production.
function getToken(): string | null {
  return sessionStorage.getItem(TOKEN_STORAGE_KEY);
}

function setToken(token: string): void {
  sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
}

export function clearToken(): void {
  sessionStorage.removeItem(TOKEN_STORAGE_KEY);
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const response = await fetch(`/api${path}`, {
    ...options,
    headers: {
      ...(options.body && !(options.body instanceof FormData)
        ? { "Content-Type": "application/json" }
        : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  });

  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed: ${response.status}`);
  }

  return response.json();
}

export async function login(userId: string): Promise<void> {
  const data = await request<{ access_token: string }>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ user_id: userId }),
  });
  setToken(data.access_token);
}

export async function getCurrentUser(): Promise<User> {
  return request<User>("/auth/me");
}

export async function askQuery(query: string, matterId?: string): Promise<QueryResponse> {
  return request<QueryResponse>("/query", {
    method: "POST",
    body: JSON.stringify({ query, matter_id: matterId ?? null }),
  });
}

export function isLoggedIn(): boolean {
  return getToken() !== null;
}
