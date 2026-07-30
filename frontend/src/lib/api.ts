/**
 * Typed API client.
 *
 * Handles token storage, automatic refresh on 401, and turns the backend's
 * structured error envelope into a rich `ApiError` the UI can react to
 * (e.g. showing the exact remaining capacity when a van is full).
 */

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") ?? "http://localhost:8000";
export const API_URL = `${API_BASE}/api/v1`;
export const WS_URL =
  process.env.NEXT_PUBLIC_WS_URL?.replace(/\/$/, "") ??
  API_BASE.replace(/^http/, "ws");

const ACCESS_KEY = "nirmol.access";
const REFRESH_KEY = "nirmol.refresh";
const USER_KEY = "nirmol.user";

export class ApiError extends Error {
  code: string;
  status: number;
  details: Record<string, unknown>;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }

  /** True when the failure is something the user can act on themselves. */
  get isActionable() {
    return [
      "VAN_OVER_CAPACITY",
      "TRUCK_OVER_CAPACITY",
      "STS_OVER_CAPACITY",
      "TRIP_LIMIT_REACHED",
      "DRIVING_HOURS_EXCEEDED",
      "DUPLICATE_REQUEST",
      "INVALID_STATE_TRANSITION",
    ].includes(this.code);
  }
}

/* ------------------------------------------------------------------ tokens */

export const tokens = {
  get access() {
    if (typeof window === "undefined") return null;
    return localStorage.getItem(ACCESS_KEY);
  },
  get refresh() {
    if (typeof window === "undefined") return null;
    return localStorage.getItem(REFRESH_KEY);
  },
  set(access: string, refresh: string) {
    localStorage.setItem(ACCESS_KEY, access);
    localStorage.setItem(REFRESH_KEY, refresh);
    // Mirrored into a cookie so the websocket handshake can authenticate.
    document.cookie = `nirmol_access=${access}; path=/; max-age=43200; SameSite=Lax`;
  },
  clear() {
    localStorage.removeItem(ACCESS_KEY);
    localStorage.removeItem(REFRESH_KEY);
    localStorage.removeItem(USER_KEY);
    document.cookie = "nirmol_access=; path=/; max-age=0";
  },
};

export type Role =
  | "ADMIN"
  | "AREA_HEAD"
  | "STS_MANAGER"
  | "LANDFILL_MANAGER"
  | "VAN_DRIVER"
  | "HOUSE_OWNER";

export interface User {
  id: string;
  email: string;
  full_name: string;
  phone?: string | null;
  role: Role;
  area_id?: string | null;
  sts_id?: string | null;
  landfill_id?: string | null;
  is_active: boolean;
  trust_score: number;
  language?: string;
}

export const session = {
  get user(): User | null {
    if (typeof window === "undefined") return null;
    const raw = localStorage.getItem(USER_KEY);
    return raw ? (JSON.parse(raw) as User) : null;
  },
  set user(u: User | null) {
    if (u) localStorage.setItem(USER_KEY, JSON.stringify(u));
    else localStorage.removeItem(USER_KEY);
  },
};

/* ---------------------------------------------------------------- requests */

let refreshInFlight: Promise<boolean> | null = null;

async function tryRefresh(): Promise<boolean> {
  if (refreshInFlight) return refreshInFlight;

  refreshInFlight = (async () => {
    const refresh = tokens.refresh;
    if (!refresh) return false;
    try {
      const res = await fetch(`${API_URL}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refresh }),
      });
      if (!res.ok) return false;
      const data = await res.json();
      tokens.set(data.access_token, data.refresh_token);
      return true;
    } catch {
      return false;
    } finally {
      refreshInFlight = null;
    }
  })();

  return refreshInFlight;
}

interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  auth?: boolean;
  retry?: boolean;
}

export async function request<T = unknown>(
  path: string,
  { body, auth = true, retry = true, ...init }: RequestOptions = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  if (body !== undefined) headers.set("Content-Type", "application/json");
  if (auth) {
    const token = tokens.access;
    if (token) headers.set("Authorization", `Bearer ${token}`);
  }

  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });

  if (res.status === 401 && auth && retry) {
    if (await tryRefresh()) {
      return request<T>(path, { body, auth, retry: false, ...init });
    }
    tokens.clear();
    if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
      window.location.href = "/login";
    }
    throw new ApiError(401, "UNAUTHORIZED", "Your session has expired. Please sign in again.");
  }

  if (res.status === 204) return undefined as T;

  const text = await res.text();
  const payload = text ? JSON.parse(text) : null;

  if (!res.ok) {
    const code = payload?.code ?? "REQUEST_FAILED";
    const message = payload?.message ?? `Request failed with status ${res.status}`;
    throw new ApiError(res.status, code, message, payload?.details ?? {});
  }

  return payload as T;
}

export const api = {
  get: <T>(path: string, init?: RequestOptions) => request<T>(path, { ...init, method: "GET" }),
  post: <T>(path: string, body?: unknown, init?: RequestOptions) =>
    request<T>(path, { ...init, method: "POST", body }),
  patch: <T>(path: string, body?: unknown, init?: RequestOptions) =>
    request<T>(path, { ...init, method: "PATCH", body }),
  del: <T>(path: string, init?: RequestOptions) => request<T>(path, { ...init, method: "DELETE" }),
};

/* -------------------------------------------------------------------- auth */

export async function login(email: string, password: string) {
  const data = await request<{ user: User; tokens: { access_token: string; refresh_token: string } }>(
    "/auth/login",
    { method: "POST", body: { email, password }, auth: false },
  );
  tokens.set(data.tokens.access_token, data.tokens.refresh_token);
  session.user = data.user;
  return data.user;
}

export async function registerResident(payload: {
  email: string;
  password: string;
  full_name: string;
  phone?: string;
}) {
  const data = await request<{ user: User; tokens: { access_token: string; refresh_token: string } }>(
    "/auth/register",
    { method: "POST", body: payload, auth: false },
  );
  tokens.set(data.tokens.access_token, data.tokens.refresh_token);
  session.user = data.user;
  return data.user;
}

export async function logout() {
  const refresh = tokens.refresh;
  try {
    if (refresh) await request("/auth/logout", { method: "POST", body: { refresh_token: refresh } });
  } catch {
    /* signing out locally is what matters */
  }
  tokens.clear();
}

/** Landing route for each role. */
export const HOME_FOR: Record<Role, string> = {
  ADMIN: "/admin",
  AREA_HEAD: "/area",
  STS_MANAGER: "/station",
  LANDFILL_MANAGER: "/landfill",
  VAN_DRIVER: "/driver",
  HOUSE_OWNER: "/my-bin",
};

export const ROLE_LABEL: Record<Role, string> = {
  ADMIN: "City Administrator",
  AREA_HEAD: "Area Head",
  STS_MANAGER: "Station Manager",
  LANDFILL_MANAGER: "Landfill Manager",
  VAN_DRIVER: "Van Driver",
  HOUSE_OWNER: "Resident",
};
