import React, { useEffect, useState } from "react";
import { Users, Plus, ShieldCheck, ArrowLeft } from "lucide-react";
import { api } from "../api";

export const GroupOrderPage: React.FC<{ groupId: string }> = ({ groupId }) => {
  const [data, setData] = useState<Awaited<ReturnType<typeof api.getGroupOrderCatalog>> | null>(null);
  const [name, setName] = useState("Friend");
  const [selectedRestId, setSelectedRestId] = useState<string | null>(null);
  const [dishes, setDishes] = useState<
    Array<{ dish_id: string; name: string; price: number; veg_type: string; spice_level: number }>
  >([]);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const load = async () => {
    try {
      const res = await api.getGroupOrderCatalog(groupId);
      setData(res);
      if (res.dishes) {
        setDishes(res.dishes);
      } else if (res.restaurants && res.restaurants.length > 0) {
        const first = res.restaurants[0];
        setSelectedRestId(first.restaurant_id);
        setDishes(first.matching_safe_dishes);
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not load group order");
    }
  };

  useEffect(() => {
    load();
  }, [groupId]);

  const handleAdd = async (dishId: string) => {
    setErr(null);
    setMsg(null);
    try {
      await api.addGroupItem(groupId, name || "Friend", dishId, 1);
      setMsg("Added to group basket!");
      await load();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to add dish");
    }
  };

  return (
    <div className="min-h-screen bg-stone-50 p-4 md:p-8">
      <div className="max-w-3xl mx-auto space-y-5">
        <a
          href="/"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-stone-600 hover:text-stone-900"
        >
          <ArrowLeft className="w-4 h-4" /> Back to Twiggy Genie
        </a>

        {data ? (
          <>
            <div className="bg-white rounded-3xl border border-stone-200 p-6 shadow-sm">
              <div className="flex items-start justify-between gap-4 flex-wrap">
                <div>
                  <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-orange-100 text-orange-700 text-xs font-semibold mb-2">
                    <Users className="w-3.5 h-3.5" /> Group Order Link
                  </div>
                  <h1 className="text-2xl font-bold text-stone-900">{data.group.title}</h1>
                  <p className="text-sm text-stone-500 mt-0.5">
                    Hosted by {data.group.host_name} in {data.group.city}
                    {data.group.restaurant ? ` • ${data.group.restaurant.name}` : ""}
                  </p>
                </div>
                <div className="bg-emerald-50 border border-emerald-200 rounded-2xl px-3.5 py-2 text-xs text-emerald-900 flex items-center gap-2">
                  <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
                  <span>
                    Host guardrails active: <b>{data.group.host_diet}</b>
                    {data.group.host_allergens.length > 0
                      ? ` • No ${data.group.host_allergens.join(", ")}`
                      : ""}
                  </span>
                </div>
              </div>

              <div className="mt-4">
                <label className="block text-xs font-semibold text-stone-600 mb-1">Your Name</label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="px-3.5 py-2 rounded-xl border border-stone-200 text-sm w-60"
                />
              </div>
            </div>

            {err && <div className="bg-red-50 border border-red-200 text-red-700 text-sm p-3 rounded-2xl">{err}</div>}
            {msg && (
              <div className="bg-emerald-50 border border-emerald-200 text-emerald-800 text-sm p-3 rounded-2xl">
                {msg}
              </div>
            )}

            <div className="grid md:grid-cols-5 gap-5">
              <div className="md:col-span-3 bg-white rounded-3xl border border-stone-200 p-5 shadow-sm">
                <h2 className="font-bold text-stone-900 mb-3">Safe Dishes</h2>
                {data.restaurants && !data.group.restaurant && (
                  <div className="flex gap-1.5 overflow-x-auto pb-3 mb-3 border-b border-stone-100">
                    {data.restaurants.map((r) => (
                      <button
                        key={r.restaurant_id}
                        onClick={() => {
                          setSelectedRestId(r.restaurant_id);
                          setDishes(r.matching_safe_dishes);
                        }}
                        className={`px-3 py-1.5 rounded-xl text-xs font-medium shrink-0 border ${
                          selectedRestId === r.restaurant_id
                            ? "bg-orange-500 text-white border-orange-500"
                            : "bg-stone-50 text-stone-700 border-stone-200"
                        }`}
                      >
                        {r.name}
                      </button>
                    ))}
                  </div>
                )}
                <div className="space-y-2.5 max-h-96 overflow-y-auto pr-1">
                  {dishes.map((d) => (
                    <div
                      key={d.dish_id}
                      className="flex items-center justify-between p-3 rounded-2xl border border-stone-100 hover:border-orange-200 bg-stone-50/50"
                    >
                      <div>
                        <div className="font-semibold text-sm text-stone-900">{d.name}</div>
                        <div className="text-xs text-stone-500">
                          ₹{d.price} • {d.veg_type} • Spice {d.spice_level}/5
                        </div>
                      </div>
                      <button
                        onClick={() => handleAdd(d.dish_id)}
                        className="px-3 py-1.5 rounded-xl bg-orange-500 hover:bg-orange-600 text-white text-xs font-semibold flex items-center gap-1"
                      >
                        <Plus className="w-3.5 h-3.5" /> Add
                      </button>
                    </div>
                  ))}
                </div>
              </div>

              <div className="md:col-span-2 bg-white rounded-3xl border border-stone-200 p-5 shadow-sm h-fit">
                <h2 className="font-bold text-stone-900 mb-3">Shared Basket</h2>
                {data.group.items.length === 0 ? (
                  <p className="text-xs text-stone-500">No items added yet. Pick a dish on the left!</p>
                ) : (
                  <div className="space-y-2.5">
                    {data.group.items.map((it) => (
                      <div key={it.id} className="flex justify-between text-sm border-b border-stone-100 pb-2">
                        <div>
                          <div className="font-medium text-stone-900">
                            {it.quantity}× {it.dish_name}
                          </div>
                          <div className="text-xs text-stone-400">Added by {it.participant_name}</div>
                        </div>
                        <div className="font-semibold text-stone-800">₹{it.price * it.quantity}</div>
                      </div>
                    ))}
                    <div className="pt-2 flex justify-between font-bold text-stone-900">
                      <span>Group Total</span>
                      <span>₹{data.group.total}</span>
                    </div>
                    <p className="text-[11px] text-stone-500">
                      The host can click &ldquo;Import Group Basket&rdquo; inside Twiggy Genie to review & checkout.
                    </p>
                  </div>
                )}
              </div>
            </div>
          </>
        ) : (
          <div className="bg-white rounded-3xl p-8 text-center text-sm text-stone-500">
            {err || "Loading group order..."}
          </div>
        )}
      </div>
    </div>
  );
};
