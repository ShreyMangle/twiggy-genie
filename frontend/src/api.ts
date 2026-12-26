export interface UserProfile {
  id: string;
  email: string;
  name: string;
  diet: "veg" | "jain" | "eggetarian" | "nonveg";
  allergens: string[];
  city: string;
  address: string;
  lat: number;
  lng: number;
  default_budget: number;
}

export interface CartItem {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  prep_minutes: number;
  added_by: string;
}

export interface CartData {
  empty: boolean;
  restaurant: {
    id: string;
    name: string;
    city: string;
    cuisine: string;
    is_open: boolean;
    travel_minutes: number;
  } | null;
  items: CartItem[];
  item_count: number;
  subtotal: number;
  delivery_fee: number;
  total: number;
  eta_minutes: number;
  delivery_address: string;
  default_budget: number;
  exceeds_budget: boolean;
  requires_high_value_confirm: boolean;
}

export interface OrderData {
  order_id: string;
  restaurant_id: string;
  restaurant_name: string;
  status: "PLACED" | "ACCEPTED" | "PREPARING" | "OUT_FOR_DELIVERY" | "DELIVERED" | "CANCELLED";
  total_amount: number;
  eta_minutes: number;
  delivery_address: string;
  placed_at: string;
  updated_at: string;
  items: Array<{
    dish_id: string;
    name: string;
    quantity: number;
    unit_price: number;
    line_total: number;
    added_by: string;
  }>;
  timeline: Array<{
    status: string;
    note: string;
    timestamp: string;
  }>;
}

export interface ToolTrace {
  tool: string;
  args: Record<string, unknown>;
  is_error?: boolean;
  duration_ms?: number;
  result?: Record<string, unknown>;
  status?: "running" | "done";
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system_order";
  content: string;
  tool_calls?: ToolTrace[];
  latency_ms?: number;
  cost_usd?: number;
  order_event?: {
    order_id: string;
    status: string;
    note: string;
    restaurant_name?: string;
  };
}

export interface ContextPrefs {
  preferences: {
    has_history: boolean;
    total_orders?: number;
    favorite_restaurants: string[];
    frequent_dishes: Array<{ dish_id: string; name: string; restaurant: string; count: number }>;
    last_order: {
      restaurant_name: string;
      items: Array<{ dish_id: string; name: string; quantity: number }>;
    } | null;
  };
  context: {
    ist_time: string;
    meal_slot: string;
    weather: { temp_c: number; condition: string; suggestion: string };
  };
}

export const API_BASE = ((import.meta as unknown as { env?: Record<string, string> }).env?.VITE_API_URL || "").replace(/\/+$/, "");

export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

async function apiFetch<T>(path: string, token: string | null, opts: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(opts.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  let resp: Response;
  try {
    resp = await fetch(apiUrl(path), { ...opts, headers });
  } catch {
    throw new Error(
      "Unable to reach Twiggy API (the server may be waking up or VITE_API_URL is misconfigured). Please retry in a few seconds."
    );
  }
  const ct = resp.headers.get("content-type") || "";
  if (ct.includes("text/html")) {
    throw new Error(
      "Twiggy API returned HTML instead of JSON. Ensure VITE_API_URL is set to the Render backend URL in Vercel."
    );
  }
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const detailMsg = typeof data?.detail === "string" ? data.detail : data?.detail?.message;
    const msg = detailMsg || data?.message || `HTTP ${resp.status}`;
    throw new Error(msg);
  }
  return data as T;
}

export const api = {
  login: (email: string, password: string) =>
    apiFetch<{ token: string; user: UserProfile }>("/api/auth/login", null, {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  signup: (payload: {
    email: string;
    password: string;
    name: string;
    diet: string;
    allergens: string[];
    city: string;
    address: string;
    default_budget: number;
  }) =>
    apiFetch<{ token: string; user: UserProfile }>("/api/auth/signup", null, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  me: (token: string) => apiFetch<{ user: UserProfile }>("/api/auth/me", token),
  updateProfile: (token: string, payload: Partial<UserProfile>) =>
    apiFetch<{ user: UserProfile }>("/api/auth/me", token, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  getCart: (token: string) => apiFetch<CartData>("/api/cart", token),
  addToCart: (token: string, dish_id: string, quantity = 1, replace_cart = false) =>
    apiFetch<CartData>("/api/cart/items", token, {
      method: "POST",
      body: JSON.stringify({ dish_id, quantity, replace_cart }),
    }),
  searchRestaurants: (
    token: string,
    params: { query?: string; cuisine?: string; max_price?: number; max_eta_minutes?: number; limit?: number }
  ) => {
    const qs = new URLSearchParams();
    if (params.query) qs.set("query", params.query);
    if (params.cuisine) qs.set("cuisine", params.cuisine);
    if (params.max_price) qs.set("max_price", String(params.max_price));
    if (params.max_eta_minutes) qs.set("max_eta_minutes", String(params.max_eta_minutes));
    qs.set("limit", String(params.limit || 12));
    return apiFetch<{
      city: string;
      restaurants: Array<{
        restaurant_id: string;
        name: string;
        cuisine: string;
        rating: number;
        estimated_eta_minutes: number | null;
        min_safe_dish_price: number | null;
        is_open: boolean;
        matching_safe_dishes: Array<{
          dish_id: string;
          name: string;
          price: number;
          veg_type: string;
          spice_level: number;
          eta_minutes: number;
        }>;
      }>;
    }>(`/api/restaurants?${qs.toString()}`, token);
  },
  getMenu: (token: string, restaurantId: string) =>
    apiFetch<{
      restaurant: { id: string; name: string; cuisine: string; rating: number; is_open: boolean; travel_minutes: number };
      dishes: Array<{
        dish_id: string;
        name: string;
        price: number;
        veg_type: string;
        jain_friendly: boolean;
        spice_level: number;
        eta_minutes: number;
      }>;
      excluded_unsafe_count: number;
    }>(`/api/restaurants/${restaurantId}/menu`, token),
  listChatSessions: (token: string) =>
    apiFetch<{
      sessions: Array<{ session_id: string; title: string; message_count: number; updated_at: string }>;
    }>("/api/chat/sessions", token),
  getChatSession: (token: string, sessionId: string) =>
    apiFetch<{
      session_id: string;
      title: string;
      messages: Array<{
        role: "user" | "assistant";
        content: string;
        tool_calls?: ToolTrace[];
        latency_ms?: number;
        cost_usd?: number;
      }>;
    }>(`/api/chat/sessions/${sessionId}`, token),
  updateCartItem: (token: string, dishId: string, quantity: number) =>
    apiFetch<CartData>(`/api/cart/items/${dishId}`, token, {
      method: "PATCH",
      body: JSON.stringify({ quantity }),
    }),
  clearCart: (token: string) => apiFetch<CartData>("/api/cart", token, { method: "DELETE" }),
  previewOrder: (token: string) =>
    apiFetch<{ confirmation_id: string; total: number; requires_high_value_confirmation: boolean }>(
      "/api/orders/preview",
      token,
      { method: "POST" }
    ),
  placeOrder: (token: string, confirmation_id: string, confirm_high_value = false) =>
    apiFetch<OrderData>("/api/orders", token, {
      method: "POST",
      body: JSON.stringify({ confirmation_id, confirm_high_value }),
    }),
  listOrders: (token: string) => apiFetch<{ orders: OrderData[] }>("/api/orders", token),
  cancelOrder: (token: string, orderId: string) =>
    apiFetch<OrderData>(`/api/orders/${orderId}/cancel`, token, { method: "POST", body: JSON.stringify({}) }),
  advanceOrder: (token: string, orderId: string) =>
    apiFetch<OrderData>(`/api/orders/${orderId}/advance`, token, { method: "POST" }),
  getPreferences: (token: string) => apiFetch<ContextPrefs>("/api/preferences", token),
  createGroupOrder: (token: string, title: string, restaurant_id?: string) =>
    apiFetch<{ group_id: string }>("/api/group-orders", token, {
      method: "POST",
      body: JSON.stringify({ title, restaurant_id: restaurant_id || null }),
    }),
  getGroupOrderCatalog: (groupId: string) =>
    apiFetch<{
      group: {
        group_id: string;
        title: string;
        city: string;
        status: string;
        host_name: string;
        host_diet: string;
        host_allergens: string[];
        restaurant: { id: string; name: string; cuisine: string } | null;
        items: Array<{
          id: string;
          participant_name: string;
          dish_id: string;
          dish_name: string;
          price: number;
          quantity: number;
        }>;
        total: number;
      };
      dishes?: Array<{
        dish_id: string;
        name: string;
        price: number;
        veg_type: string;
        spice_level: number;
        eta_minutes: number;
      }>;
      restaurants?: Array<{
        restaurant_id: string;
        name: string;
        cuisine: string;
        rating: number;
        matching_safe_dishes: Array<{
          dish_id: string;
          name: string;
          price: number;
          veg_type: string;
          spice_level: number;
        }>;
      }>;
    }>(`/api/group-orders/${groupId}/catalog`, null),
  addGroupItem: (groupId: string, participant_name: string, dish_id: string, quantity = 1) =>
    apiFetch(`/api/group-orders/${groupId}/items`, null, {
      method: "POST",
      body: JSON.stringify({ participant_name, dish_id, quantity }),
    }),
  importGroupOrder: (token: string, groupId: string) =>
    apiFetch<CartData>(`/api/group-orders/${groupId}/import`, token, { method: "POST" }),
};

export async function streamChatTurn(
  token: string,
  payload: { message: string; session_id: string | null },
  handlers: {
    onSession?: (sessionId: string) => void;
    onToken?: (text: string) => void;
    onToolStart?: (tool: string, args: Record<string, unknown>) => void;
    onToolResult?: (trace: ToolTrace) => void;
    onCartUpdated?: (cart: CartData) => void;
    onOrderUpdated?: (order: OrderData) => void;
    onDone?: (meta: {
      session_id: string;
      text: string;
      tool_calls: ToolTrace[];
      latency_ms: number;
      usage: { cost_usd: number };
      cart: CartData;
    }) => void;
    onError?: (msg: string) => void;
  }
) {
  const resp = await fetch(apiUrl("/api/chat/stream"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(payload),
  });

  if (!resp.ok || !resp.body) {
    const errText = await resp.text();
    throw new Error(errText || `Stream failed (${resp.status})`);
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const dispatchFrame = (part: string) => {
    const lines = part.split("\n");
    let evtType = "message";
    let dataStr = "";
    for (const line of lines) {
      if (line.startsWith("event:")) evtType = line.slice(6).trim();
      else if (line.startsWith("data:")) dataStr += line.slice(5).trim();
    }
    if (!dataStr) return;
    try {
      const parsed = JSON.parse(dataStr);
      if (evtType === "session") handlers.onSession?.(parsed.session_id);
      else if (evtType === "token") handlers.onToken?.(parsed.text);
      else if (evtType === "tool_start") handlers.onToolStart?.(parsed.tool, parsed.args);
      else if (evtType === "tool_result") handlers.onToolResult?.(parsed);
      else if (evtType === "cart_updated") handlers.onCartUpdated?.(parsed.cart);
      else if (evtType === "order_updated") handlers.onOrderUpdated?.(parsed.order);
      else if (evtType === "done") handlers.onDone?.(parsed);
      else if (evtType === "error") handlers.onError?.(parsed.message || "Error");
    } catch {
      // Ignore partial non-JSON frame
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer = (buffer + decoder.decode(value, { stream: true })).replace(/\r\n/g, "\n");

    const parts = buffer.split("\n\n");
    buffer = parts.pop() || "";

    for (const part of parts) {
      dispatchFrame(part);
    }
  }
  buffer = (buffer + decoder.decode()).replace(/\r\n/g, "\n").trim();
  if (buffer) {
    for (const part of buffer.split("\n\n")) {
      dispatchFrame(part);
    }
  }
}
