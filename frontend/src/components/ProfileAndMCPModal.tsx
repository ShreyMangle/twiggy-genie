import React, { useState } from "react";
import { Check, Copy, Key, Shield, Terminal, X } from "lucide-react";
import { api, API_BASE, UserProfile } from "../api";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const ALLERGENS = ["peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish"];

interface Props {
  token: string;
  user: UserProfile;
  initialTab?: "profile" | "mcp";
  onClose: () => void;
  onUpdated: (user: UserProfile) => void;
}

export const ProfileAndMCPModal: React.FC<Props> = ({ token, user, initialTab = "profile", onClose, onUpdated }) => {
  const [tab, setTab] = useState<"profile" | "mcp">(initialTab);
  const [diet, setDiet] = useState<UserProfile["diet"]>(user.diet);
  const [allergens, setAllergens] = useState<string[]>(user.allergens);
  const [city, setCity] = useState(user.city);
  const [address, setAddress] = useState(user.address);
  const [budget, setBudget] = useState(user.default_budget);
  const [saving, setSaving] = useState(false);
  const [copied, setCopied] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const toggleAllergen = (a: string) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setErr(null);
    try {
      const res = await api.updateProfile(token, {
        diet,
        allergens,
        city,
        address,
        default_budget: budget,
      });
      onUpdated(res.user);
      onClose();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to save profile");
    } finally {
      setSaving(false);
    }
  };

  const mcpUrl = `${API_BASE || window.location.origin}/mcp`;
  const mcpConfig = JSON.stringify(
    {
      mcpServers: {
        twiggy: {
          url: mcpUrl,
          headers: {
            Authorization: `Bearer ${token}`,
          },
        },
      },
    },
    null,
    2
  );

  const copyConfig = () => {
    navigator.clipboard.writeText(mcpConfig);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="fixed inset-0 z-50 bg-stone-900/40 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="bg-white rounded-3xl max-w-lg w-full shadow-2xl border border-stone-200 overflow-hidden">
        <div className="flex items-center justify-between px-6 py-4 border-b border-stone-100">
          <div className="flex gap-2">
            <button
              onClick={() => setTab("profile")}
              className={`px-3 py-1.5 rounded-xl text-xs font-semibold flex items-center gap-1.5 transition ${
                tab === "profile" ? "bg-orange-100 text-orange-700" : "text-stone-500 hover:bg-stone-100"
              }`}
            >
              <Shield className="w-3.5 h-3.5" /> Safety & Delivery Profile
            </button>
            <button
              onClick={() => setTab("mcp")}
              className={`px-3 py-1.5 rounded-xl text-xs font-semibold flex items-center gap-1.5 transition ${
                tab === "mcp" ? "bg-stone-900 text-white" : "text-stone-500 hover:bg-stone-100"
              }`}
            >
              <Terminal className="w-3.5 h-3.5" /> Connect MCP Client
            </button>
          </div>
          <button onClick={onClose} className="p-1.5 rounded-full hover:bg-stone-100 text-stone-500">
            <X className="w-4 h-4" />
          </button>
        </div>

        {tab === "profile" ? (
          <form onSubmit={handleSave} className="p-6 space-y-4">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-1">Dietary Rule</label>
                <select
                  value={diet}
                  onChange={(e) => setDiet(e.target.value as UserProfile["diet"])}
                  className="w-full px-3 py-2 rounded-xl border border-stone-200 text-sm bg-white"
                >
                  <option value="veg">Veg (No meat/egg)</option>
                  <option value="jain">Jain (Veg + Jain-friendly)</option>
                  <option value="eggetarian">Eggetarian (Veg + Egg)</option>
                  <option value="nonveg">Non-Veg (All dishes)</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-1">City</label>
                <select
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-stone-200 text-sm bg-white"
                >
                  {CITIES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-stone-600 mb-1.5">Blocked Allergens (Enforced in Code)</label>
              <div className="flex flex-wrap gap-1.5">
                {ALLERGENS.map((a) => (
                  <button
                    type="button"
                    key={a}
                    onClick={() => toggleAllergen(a)}
                    className={`px-3 py-1 rounded-full text-xs font-medium border transition ${
                      allergens.includes(a)
                        ? "bg-red-50 border-red-300 text-red-700"
                        : "bg-stone-50 border-stone-200 text-stone-600 hover:bg-stone-100"
                    }`}
                  >
                    {allergens.includes(a) ? `✕ ${a}` : a}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-stone-600 mb-1">Delivery Address</label>
              <input
                type="text"
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                className="w-full px-3.5 py-2 rounded-xl border border-stone-200 text-sm"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-stone-600 mb-1">Default Budget (₹)</label>
              <input
                type="number"
                value={budget}
                onChange={(e) => setBudget(Number(e.target.value) || 500)}
                className="w-full px-3.5 py-2 rounded-xl border border-stone-200 text-sm"
              />
            </div>

            {err && <p className="text-xs text-red-600 bg-red-50 p-2 rounded-lg">{err}</p>}

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={onClose}
                className="px-4 py-2 rounded-xl text-sm text-stone-600 hover:bg-stone-100"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="px-5 py-2 rounded-xl text-sm font-semibold bg-orange-500 hover:bg-orange-600 text-white"
              >
                {saving ? "Saving..." : "Save Guardrails"}
              </button>
            </div>
          </form>
        ) : (
          <div className="p-6 space-y-4">
            <div className="text-xs text-stone-600 leading-relaxed">
              Connect Claude Desktop, Cursor, or MCP Inspector to Twiggy&apos;s remote{" "}
              <span className="font-mono font-semibold text-stone-900">Streamable HTTP</span> server using your personal bearer token:
            </div>
            <div className="bg-stone-50 border border-stone-200 rounded-xl p-3 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <Key className="w-4 h-4 text-orange-500 shrink-0" />
                <span className="font-mono text-xs truncate text-stone-800">{mcpUrl}</span>
              </div>
              <span className="text-[11px] font-medium text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full">
                Bearer Auth
              </span>
            </div>
            <div className="relative">
              <pre className="bg-stone-900 text-stone-100 rounded-2xl p-4 text-xs font-mono overflow-x-auto leading-relaxed">
                {mcpConfig}
              </pre>
              <button
                onClick={copyConfig}
                className="absolute top-3 right-3 px-2.5 py-1.5 rounded-lg bg-stone-700 hover:bg-stone-600 text-white text-xs flex items-center gap-1"
              >
                {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                {copied ? "Copied" : "Copy"}
              </button>
            </div>
            <p className="text-[11px] text-stone-500">
              For automated evals, mint a fresh isolated token anytime via{" "}
              <code className="font-mono bg-stone-100 px-1 py-0.5 rounded">POST /api/eval/token</code>.
            </p>
          </div>
        )}
      </div>
    </div>
  );
};
