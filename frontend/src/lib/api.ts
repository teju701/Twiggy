import type {
  AuthResponse,
  Cart,
  DietType,
  Order,
  Profile,
  SessionConstraints,
} from "./types";

async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  token?: string
): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const res = await fetch(path, { ...options, headers });
  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const errBody = (await res.json()) as {
        detail?: string | { message?: string };
      };
      if (typeof errBody.detail === "string") {
        message = errBody.detail;
      } else if (errBody.detail && typeof errBody.detail.message === "string") {
        message = errBody.detail.message;
      }
    } catch {
      // ignore non-JSON error
    }
    throw new Error(message);
  }
  return (await res.json()) as T;
}

export async function signup(payload: {
  email: string;
  password: string;
  name: string;
  address: string;
  city: string;
  diet: DietType;
  allergens: string[];
  default_budget: number;
}): Promise<AuthResponse> {
  return apiFetch<AuthResponse>("/api/auth/signup", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function login(payload: {
  email: string;
  password: string;
}): Promise<AuthResponse> {
  return apiFetch<AuthResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function createDemoToken(payload: {
  diet: DietType;
  allergens: string[];
  city: string;
  budget: number;
}): Promise<{ token: string }> {
  return apiFetch<{ token: string }>("/api/eval/token", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function getProfile(token: string): Promise<Profile> {
  return apiFetch<Profile>("/api/profile", {}, token);
}

export async function updateProfile(
  token: string,
  payload: {
    name?: string;
    address?: string;
    city?: string;
    diet?: DietType;
    allergens?: string[];
    default_budget?: number;
  }
): Promise<Profile> {
  return apiFetch<Profile>(
    "/api/profile",
    {
      method: "PUT",
      body: JSON.stringify(payload),
    },
    token
  );
}

export async function getCart(token: string): Promise<Cart> {
  return apiFetch<Cart>("/api/cart", {}, token);
}

export async function setCartItem(
  token: string,
  dish_id: string,
  quantity: number
): Promise<Cart> {
  return apiFetch<Cart>(
    "/api/cart/items",
    {
      method: "POST",
      body: JSON.stringify({ dish_id, quantity }),
    },
    token
  );
}

export async function listOrders(token: string): Promise<Order[]> {
  return apiFetch<Order[]>("/api/orders", {}, token);
}

export async function cancelOrder(token: string, orderId: string): Promise<Order> {
  return apiFetch<Order>(`/api/orders/${orderId}/cancel`, { method: "POST" }, token);
}

export async function streamOrderStatus(
  token: string,
  orderId: string,
  onStatus: (order: Order) => void,
  signal: AbortSignal
): Promise<void> {
  const res = await fetch(`/api/orders/${orderId}/stream`, {
    headers: { Authorization: `Bearer ${token}` },
    signal,
  });
  if (!res.ok || !res.body) {
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (!signal.aborted) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let sepIndex = buffer.indexOf("\n\n");
    while (sepIndex !== -1) {
      const rawBlock = buffer.slice(0, sepIndex);
      buffer = buffer.slice(sepIndex + 2);
      const dataLines: string[] = [];
      for (const line of rawBlock.split("\n")) {
        if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (dataLines.length > 0) {
        const order = JSON.parse(dataLines.join("\n")) as Order;
        onStatus(order);
      }
      sepIndex = buffer.indexOf("\n\n");
    }
  }
}

export interface ChatStreamHandlers {
  onToolCall: (tool: string, args: Record<string, unknown>) => void;
  onToolResult: (tool: string, result: Record<string, unknown>) => void;
  onMessage: (text: string) => void;
  onDone: (payload: {
    session_id: string;
    reply: string;
    session_constraints: SessionConstraints;
    pending_confirmation_id: string | null;
    awaiting_confirmation: boolean;
    awaiting_high_value_confirmation: boolean;
  }) => void;
  onError: (detail: string) => void;
}

export async function streamChatTurn(
  token: string,
  message: string,
  sessionId: string | null,
  handlers: ChatStreamHandlers
): Promise<void> {
  const res = await fetch("/api/chat/stream", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ message, session_id: sessionId }),
  });
  if (!res.ok || !res.body) {
    throw new Error(`Chat stream failed (HTTP ${res.status})`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let sepIndex = buffer.indexOf("\n\n");
    while (sepIndex !== -1) {
      const rawBlock = buffer.slice(0, sepIndex);
      buffer = buffer.slice(sepIndex + 2);

      let eventType = "message";
      const dataLines: string[] = [];
      for (const line of rawBlock.split("\n")) {
        if (line.startsWith("event:")) {
          eventType = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }

      if (dataLines.length > 0) {
        const parsed = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
        if (eventType === "tool_call") {
          handlers.onToolCall(
            String(parsed.tool ?? ""),
            (parsed.arguments as Record<string, unknown>) ?? {}
          );
        } else if (eventType === "tool_result") {
          handlers.onToolResult(
            String(parsed.tool ?? ""),
            (parsed.result as Record<string, unknown>) ?? {}
          );
        } else if (eventType === "message") {
          handlers.onMessage(String(parsed.text ?? ""));
        } else if (eventType === "done") {
          handlers.onDone({
            session_id: String(parsed.session_id ?? ""),
            reply: String(parsed.reply ?? ""),
            session_constraints:
              (parsed.session_constraints as SessionConstraints) ?? {},
            pending_confirmation_id:
              typeof parsed.pending_confirmation_id === "string"
                ? parsed.pending_confirmation_id
                : null,
            awaiting_confirmation: Boolean(parsed.awaiting_confirmation),
            awaiting_high_value_confirmation: Boolean(
              parsed.awaiting_high_value_confirmation
            ),
          });
        } else if (eventType === "error") {
          handlers.onError(String(parsed.detail ?? "Chat error"));
        }
      }
      sepIndex = buffer.indexOf("\n\n");
    }
  }
}
