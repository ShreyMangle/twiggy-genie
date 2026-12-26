import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  Clock,
  Copy,
  FastForward,
  MapPin,
  Minus,
  Package,
  Plus,
  Search,
  ShoppingBag,
  Star,
  Store,
  Trash2,
  Users,
  XCircle,
} from "lucide-react";
import { api, CartData, OrderData } from "../api";

const ORDER_STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
const CUISINES = ["", "South Indian", "North Indian", "Biryani", "Chinese", "Street Food", "Healthy", "Desserts", "Seafood"];

interface Props {
  token: string;
  city: string;
  cart: CartData | null;
  orders: OrderData[];
  onCartChange: (c: CartData) => void;
  onOrderChange: () => void;
  onQuickPrompt: (text: string) => void;
}

export const RightPanel: React.FC<Props> = ({
  token,
  city,
  cart,
  orders,
  onCartChange,
  onOrderChange,
  onQuickPrompt,
}) => {
  const [tab, setTab] = useState<"cart" | "orders" | "browse">("cart");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [groupUrl, setGroupUrl] = useState<string | null>(null);
  const [groupId, setGroupId] = useState<string | null>(null);
  const [copiedGroup, setCopiedGroup] = useState(false);

  // Browse state
  const [searchQuery, setSearchQuery] = useState("");
  const [cuisine, setCuisine] = useState("");
  const [restaurants, setRestaurants] = useState<
    Awaited<ReturnType<typeof api.searchRestaurants>>["restaurants"]
  >([]);
  const [selectedMenu, setSelectedMenu] = useState<Awaited<ReturnType<typeof api.getMenu>> | null>(null);

  const activeOrder = orders[0] || null;
  const hadCartItemsRef = useRef(false);
  const knownOrderIdsRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    if (cart && !cart.empty) {
      hadCartItemsRef.current = true;
    }
    if (!hadCartItemsRef.current) {
      orders.forEach((o) => knownOrderIdsRef.current.add(o.order_id));
      return;
    }
    const topOrder = orders[0];
    if (
      cart?.empty &&
      topOrder &&
      topOrder.status === "PLACED" &&
      !knownOrderIdsRef.current.has(topOrder.order_id)
    ) {
      orders.forEach((o) => knownOrderIdsRef.current.add(o.order_id));
      hadCartItemsRef.current = false;
      setTab("orders");
    }
  }, [cart, orders]);

  const loadRestaurants = async (q = searchQuery, c = cuisine) => {
    try {
      const res = await api.searchRestaurants(token, { query: q || undefined, cuisine: c || undefined, limit: 15 });
      setRestaurants(res.restaurants);
    } catch {
      // Ignore transient search error
    }
  };

  useEffect(() => {
    if (tab === "browse") {
      loadRestaurants();
    }
  }, [tab, city]);

  const updateQty = async (dishId: string, qty: number) => {
    setBusy(true);
    setErr(null);
    try {
      onCartChange(await api.updateCartItem(token, dishId, qty));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to update cart");
    } finally {
      setBusy(false);
    }
  };

  const handleBrowseAdd = async (dishId: string) => {
    setBusy(true);
    setErr(null);
    try {
      const updated = await api.addToCart(token, dishId, 1, false);
      onCartChange(updated);
      setTab("cart");
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Failed to add item";
      if (msg.includes("replace_cart")) {
        if (window.confirm(`${msg}\n\nReplace your current cart with this restaurant?`)) {
          onCartChange(await api.addToCart(token, dishId, 1, true));
          setTab("cart");
        }
      } else {
        setErr(msg);
      }
    } finally {
      setBusy(false);
    }
  };

  const handleClear = async () => {
    setBusy(true);
    try {
      hadCartItemsRef.current = false;
      onCartChange(await api.clearCart(token));
    } finally {
      setBusy(false);
    }
  };

  const handleCheckoutClick = async () => {
    if (!cart || cart.empty) return;
    if (cart.requires_high_value_confirm) {
      const ok = window.confirm(
        `High-value guardrail: Your order total is ₹${cart.total}, which exceeds ₹2,000. Confirm placing this order?`
      );
      if (!ok) return;
    }
    setBusy(true);
    setErr(null);
    try {
      const prev = await api.previewOrder(token);
      const placed = await api.placeOrder(token, prev.confirmation_id, prev.requires_high_value_confirmation);
      knownOrderIdsRef.current.add(placed.order_id);
      hadCartItemsRef.current = false;
      onCartChange(await api.getCart(token));
      onOrderChange();
      setTab("orders");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Checkout failed");
    } finally {
      setBusy(false);
    }
  };

  const handleCancelOrder = async (orderId: string) => {
    setBusy(true);
    setErr(null);
    try {
      await api.cancelOrder(token, orderId);
      onOrderChange();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Cancel failed");
    } finally {
      setBusy(false);
    }
  };

  const handleAdvanceOrder = async (orderId: string) => {
    setBusy(true);
    try {
      await api.advanceOrder(token, orderId);
      onOrderChange();
    } finally {
      setBusy(false);
    }
  };

  const handleCreateGroup = async () => {
    setBusy(true);
    setErr(null);
    try {
      const res = await api.createGroupOrder(token, "Team Lunch Order", cart?.restaurant?.id || undefined);
      setGroupId(res.group_id);
      setGroupUrl(`${window.location.origin}/?group=${res.group_id}`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not create group link");
    } finally {
      setBusy(false);
    }
  };

  const handleImportGroup = async () => {
    if (!groupId) return;
    setBusy(true);
    setErr(null);
    try {
      onCartChange(await api.importGroupOrder(token, groupId));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "No items to import yet");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Compact Tab Bar */}
      <div className="bg-white rounded-2xl border border-stone-200/90 p-1.5 grid grid-cols-3 gap-1 shadow-xs">
        <button
          onClick={() => setTab("cart")}
          className={`py-2 rounded-xl text-xs font-semibold flex items-center justify-center gap-1.5 transition ${
            tab === "cart" ? "bg-orange-500 text-white shadow-xs" : "text-stone-600 hover:bg-stone-100"
          }`}
        >
          <ShoppingBag className="w-3.5 h-3.5" />
          Cart {cart && cart.item_count > 0 ? `(${cart.item_count})` : ""}
        </button>
        <button
          onClick={() => setTab("orders")}
          className={`py-2 rounded-xl text-xs font-semibold flex items-center justify-center gap-1.5 transition ${
            tab === "orders" ? "bg-orange-500 text-white shadow-xs" : "text-stone-600 hover:bg-stone-100"
          }`}
        >
          <Package className="w-3.5 h-3.5" />
          Orders {orders.length > 0 ? `(${orders.length})` : ""}
        </button>
        <button
          onClick={() => setTab("browse")}
          className={`py-2 rounded-xl text-xs font-semibold flex items-center justify-center gap-1.5 transition ${
            tab === "browse" ? "bg-orange-500 text-white shadow-xs" : "text-stone-600 hover:bg-stone-100"
          }`}
        >
          <Store className="w-3.5 h-3.5" />
          Browse
        </button>
      </div>

      {err && <div className="bg-red-50 border border-red-200 text-red-700 text-xs p-3 rounded-2xl">{err}</div>}

      {tab === "cart" && (
        <>
          <div className="bg-white rounded-3xl border border-stone-200/90 shadow-sm p-5">
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <ShoppingBag className="w-4 h-4 text-orange-500" />
                <h2 className="font-bold text-sm text-stone-900">Live Cart</h2>
              </div>
              {cart && !cart.empty && (
                <button
                  onClick={handleClear}
                  disabled={busy}
                  className="text-xs text-stone-400 hover:text-red-600 flex items-center gap-1"
                >
                  <Trash2 className="w-3.5 h-3.5" /> Clear
                </button>
              )}
            </div>

            {!cart || cart.empty ? (
              <div className="text-center py-6 text-xs text-stone-400 border border-dashed border-stone-200 rounded-2xl">
                Your cart is empty. Ask Genie or switch to Browse!
              </div>
            ) : (
              <div className="space-y-3">
                {cart.restaurant && (
                  <div className="bg-orange-50/70 border border-orange-100 rounded-2xl px-3.5 py-2.5">
                    <div className="font-semibold text-sm text-stone-900">{cart.restaurant.name}</div>
                    <div className="text-[11px] text-stone-600 flex items-center gap-3 mt-0.5">
                      <span>{cart.restaurant.cuisine}</span>
                      <span className="flex items-center gap-1 text-orange-700 font-medium">
                        <Clock className="w-3 h-3" /> {cart.eta_minutes} mins ETA
                      </span>
                    </div>
                  </div>
                )}

                <div className="divide-y divide-stone-100 max-h-60 overflow-y-auto pr-1">
                  {cart.items.map((item) => (
                    <div key={`${item.dish_id}-${item.added_by}`} className="py-2.5 flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <span
                            className={`w-2 h-2 rounded-full shrink-0 ${
                              item.veg_type === "veg"
                                ? "bg-emerald-500"
                                : item.veg_type === "egg"
                                ? "bg-amber-500"
                                : "bg-red-500"
                            }`}
                          />
                          <span className="text-xs font-semibold text-stone-900 truncate">{item.name}</span>
                        </div>
                        <div className="text-[11px] text-stone-400 mt-0.5">
                          ₹{item.unit_price} • Spice {item.spice_level}/5
                          {item.added_by !== "You" ? ` • by ${item.added_by}` : ""}
                        </div>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <div className="flex items-center border border-stone-200 rounded-lg bg-stone-50">
                          <button
                            disabled={busy}
                            onClick={() => updateQty(item.dish_id, item.quantity - 1)}
                            className="p-1 hover:bg-stone-200/70 rounded-l-lg"
                          >
                            <Minus className="w-3 h-3" />
                          </button>
                          <span className="px-2 text-xs font-semibold">{item.quantity}</span>
                          <button
                            disabled={busy}
                            onClick={() => updateQty(item.dish_id, item.quantity + 1)}
                            className="p-1 hover:bg-stone-200/70 rounded-r-lg"
                          >
                            <Plus className="w-3 h-3" />
                          </button>
                        </div>
                        <span className="text-xs font-bold text-stone-800 w-12 text-right">
                          ₹{item.line_total}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>

                {cart.requires_high_value_confirm && (
                  <div className="bg-amber-50 border border-amber-200 rounded-xl p-2.5 flex items-start gap-2 text-xs text-amber-900">
                    <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                    <span>Total exceeds ₹2,000. Genie requires an extra explicit confirmation.</span>
                  </div>
                )}

                <div className="pt-2 border-t border-stone-100 space-y-1 text-xs">
                  <div className="flex justify-between text-stone-500">
                    <span>Delivery to</span>
                    <span className="truncate max-w-44 flex items-center gap-1 text-stone-700">
                      <MapPin className="w-3 h-3 shrink-0 text-orange-500" />
                      {cart.delivery_address}
                    </span>
                  </div>
                  <div className="flex justify-between text-sm font-bold text-stone-900 pt-1">
                    <span>Total (Free Delivery)</span>
                    <span>₹{cart.total}</span>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2 pt-1">
                  <button
                    onClick={() => onQuickPrompt("preview my order")}
                    className="py-2 rounded-xl border border-stone-200 hover:bg-stone-50 text-xs font-semibold text-stone-700"
                  >
                    Ask Genie Preview
                  </button>
                  <button
                    disabled={busy}
                    onClick={handleCheckoutClick}
                    className="py-2 rounded-xl bg-orange-500 hover:bg-orange-600 text-white text-xs font-semibold shadow-xs disabled:opacity-50"
                  >
                    Preview &amp; Place
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* Group Order Card */}
          <div className="bg-white rounded-3xl border border-stone-200/90 shadow-sm p-5">
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-2">
                <Users className="w-4 h-4 text-orange-500" />
                <h2 className="font-bold text-sm text-stone-900">Group Order</h2>
              </div>
              <span className="text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-full bg-orange-50 text-orange-700">
                Bonus
              </span>
            </div>
            <p className="text-xs text-stone-500 mb-3">
              Share a link so friends can add safe dishes under your dietary guardrails.
            </p>
            {!groupUrl ? (
              <button
                disabled={busy}
                onClick={handleCreateGroup}
                className="w-full py-2 rounded-xl border border-orange-200 bg-orange-50/70 hover:bg-orange-100/70 text-orange-700 text-xs font-semibold transition"
              >
                Create Group Order Link
              </button>
            ) : (
              <div className="space-y-2">
                <div className="flex items-center gap-1.5 bg-stone-50 border border-stone-200 rounded-xl px-2.5 py-1.5">
                  <input
                    readOnly
                    value={groupUrl}
                    className="bg-transparent text-[11px] font-mono text-stone-700 flex-1 outline-none"
                  />
                  <button
                    onClick={() => {
                      navigator.clipboard.writeText(groupUrl);
                      setCopiedGroup(true);
                      setTimeout(() => setCopiedGroup(false), 1500);
                    }}
                    className="p-1 text-stone-600 hover:text-stone-900"
                  >
                    {copiedGroup ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
                  </button>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <a
                    href={groupUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="py-1.5 rounded-xl border border-stone-200 text-center text-xs font-medium text-stone-700 hover:bg-stone-50"
                  >
                    Open Link
                  </a>
                  <button
                    disabled={busy}
                    onClick={handleImportGroup}
                    className="py-1.5 rounded-xl bg-stone-900 hover:bg-stone-800 text-white text-xs font-medium"
                  >
                    Import to Cart
                  </button>
                </div>
              </div>
            )}
          </div>
        </>
      )}

      {tab === "orders" && (
        <div className="bg-white rounded-3xl border border-stone-200/90 shadow-sm p-5 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Package className="w-4 h-4 text-orange-500" />
              <h2 className="font-bold text-sm text-stone-900">Live Order Tracker</h2>
            </div>
            {activeOrder && (
              <span className="font-mono text-[11px] px-2 py-0.5 rounded-full bg-stone-100 text-stone-700">
                {activeOrder.order_id}
              </span>
            )}
          </div>

          {!activeOrder ? (
            <p className="text-xs text-stone-400 py-4 text-center">No orders placed yet.</p>
          ) : (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <div>
                  <div className="font-semibold text-xs text-stone-900">{activeOrder.restaurant_name}</div>
                  <div className="text-[11px] text-stone-500">
                    ₹{activeOrder.total_amount} • {activeOrder.items.length} item(s)
                  </div>
                </div>
                <span
                  className={`px-2.5 py-1 rounded-full text-[11px] font-bold ${
                    activeOrder.status === "DELIVERED"
                      ? "bg-emerald-100 text-emerald-800"
                      : activeOrder.status === "CANCELLED"
                      ? "bg-red-100 text-red-700"
                      : "bg-orange-100 text-orange-800"
                  }`}
                >
                  {activeOrder.status.replace(/_/g, " ")}
                </span>
              </div>

              {activeOrder.status !== "CANCELLED" && (
                <div className="space-y-1.5 pt-1">
                  {ORDER_STEPS.map((st, idx) => {
                    const activeIdx = ORDER_STEPS.indexOf(activeOrder.status);
                    const reached = idx <= activeIdx;
                    const current = idx === activeIdx;
                    return (
                      <div key={st} className="flex items-center gap-2.5 text-xs">
                        <div
                          className={`w-4 h-4 rounded-full flex items-center justify-center text-[10px] font-bold ${
                            reached
                              ? "bg-emerald-500 text-white"
                              : "bg-stone-100 text-stone-400 border border-stone-200"
                          } ${current && activeOrder.status !== "DELIVERED" ? "ring-2 ring-orange-300" : ""}`}
                        >
                          {reached ? "✓" : idx + 1}
                        </div>
                        <span className={reached ? "font-semibold text-stone-800" : "text-stone-400"}>
                          {st.replace(/_/g, " ")}
                        </span>
                      </div>
                    );
                  })}
                </div>
              )}

              <div className="flex gap-2 pt-1">
                {["PLACED", "ACCEPTED", "PREPARING"].includes(activeOrder.status) && (
                  <button
                    disabled={busy}
                    onClick={() => handleCancelOrder(activeOrder.order_id)}
                    className="flex-1 py-1.5 rounded-xl border border-red-200 text-red-600 hover:bg-red-50 text-xs font-medium flex items-center justify-center gap-1"
                  >
                    <XCircle className="w-3.5 h-3.5" /> Cancel
                  </button>
                )}
                {!["DELIVERED", "CANCELLED"].includes(activeOrder.status) && (
                  <button
                    disabled={busy}
                    onClick={() => handleAdvanceOrder(activeOrder.order_id)}
                    className="flex-1 py-1.5 rounded-xl bg-stone-100 hover:bg-stone-200 text-stone-700 text-xs font-medium flex items-center justify-center gap-1"
                  >
                    <FastForward className="w-3.5 h-3.5" /> Next Stage
                  </button>
                )}
              </div>

              {orders.length > 1 && (
                <div className="pt-3 border-t border-stone-100 space-y-2">
                  <div className="text-[11px] font-semibold text-stone-500 uppercase tracking-wider">
                    Past Orders
                  </div>
                  {orders.slice(1, 5).map((o) => (
                    <div key={o.order_id} className="flex justify-between text-xs py-1 border-b border-stone-50">
                      <div>
                        <div className="font-medium text-stone-800">{o.restaurant_name}</div>
                        <div className="text-[11px] text-stone-400">
                          {o.order_id} • {o.status}
                        </div>
                      </div>
                      <span className="font-semibold text-stone-700">₹{o.total_amount}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {tab === "browse" && (
        <div className="bg-white rounded-3xl border border-stone-200/90 shadow-sm p-5 space-y-3">
          {!selectedMenu ? (
            <>
              <div className="flex items-center justify-between">
                <h2 className="font-bold text-sm text-stone-900">Safe Restaurants in {city}</h2>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  loadRestaurants();
                }}
                className="flex gap-1.5"
              >
                <div className="relative flex-1">
                  <Search className="w-3.5 h-3.5 text-stone-400 absolute left-3 top-2.5" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Dish or restaurant..."
                    className="w-full pl-8 pr-2.5 py-1.5 rounded-xl border border-stone-200 text-xs"
                  />
                </div>
                <select
                  value={cuisine}
                  onChange={(e) => {
                    setCuisine(e.target.value);
                    loadRestaurants(searchQuery, e.target.value);
                  }}
                  className="px-2 py-1.5 rounded-xl border border-stone-200 text-xs bg-white"
                >
                  {CUISINES.map((c) => (
                    <option key={c} value={c}>
                      {c || "All Cuisines"}
                    </option>
                  ))}
                </select>
              </form>

              <div className="space-y-2 max-h-[420px] overflow-y-auto pr-1">
                {restaurants.map((r) => (
                  <button
                    key={r.restaurant_id}
                    onClick={async () => setSelectedMenu(await api.getMenu(token, r.restaurant_id))}
                    className="w-full text-left p-3 rounded-2xl border border-stone-100 hover:border-orange-300 bg-stone-50/50 transition"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-xs text-stone-900">{r.name}</span>
                      <span className="text-[11px] font-semibold text-amber-600 flex items-center gap-0.5">
                        <Star className="w-3 h-3 fill-amber-400 text-amber-400" /> {r.rating}
                      </span>
                    </div>
                    <div className="text-[11px] text-stone-500 mt-0.5 flex justify-between">
                      <span>{r.cuisine}</span>
                      <span>
                        {r.estimated_eta_minutes ? `~${r.estimated_eta_minutes}m` : ""}
                        {r.min_safe_dish_price ? ` • From ₹${r.min_safe_dish_price}` : ""}
                      </span>
                    </div>
                  </button>
                ))}
              </div>
            </>
          ) : (
            <>
              <button
                onClick={() => setSelectedMenu(null)}
                className="inline-flex items-center gap-1 text-xs font-semibold text-stone-600 hover:text-stone-900"
              >
                <ArrowLeft className="w-3.5 h-3.5" /> All Restaurants
              </button>
              <div>
                <div className="font-bold text-sm text-stone-900">{selectedMenu.restaurant.name}</div>
                <div className="text-[11px] text-stone-500">
                  {selectedMenu.restaurant.cuisine} • {selectedMenu.dishes.length} safe dishes (
                  {selectedMenu.excluded_unsafe_count} unsafe hidden)
                </div>
              </div>
              <div className="space-y-2 max-h-96 overflow-y-auto pr-1">
                {selectedMenu.dishes.map((d) => (
                  <div
                    key={d.dish_id}
                    className="p-2.5 rounded-2xl border border-stone-100 flex items-center justify-between gap-2 bg-stone-50/50"
                  >
                    <div className="min-w-0">
                      <div className="font-semibold text-xs text-stone-900 truncate">{d.name}</div>
                      <div className="text-[11px] text-stone-500">
                        ₹{d.price} • {d.eta_minutes}m • Spice {d.spice_level}/5
                      </div>
                    </div>
                    <button
                      disabled={busy || !selectedMenu.restaurant.is_open}
                      onClick={() => handleBrowseAdd(d.dish_id)}
                      className="px-2.5 py-1 rounded-xl bg-orange-500 hover:bg-orange-600 text-white text-xs font-semibold shrink-0 disabled:opacity-40"
                    >
                      + Add
                    </button>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
};
