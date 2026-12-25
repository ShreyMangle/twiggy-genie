import React, { useState } from "react";
import { ChevronDown, ChevronRight, ShieldAlert, CheckCircle2, Loader2, Wrench } from "lucide-react";
import { ToolTrace } from "../api";

export const ToolTraceList: React.FC<{ traces: ToolTrace[] }> = ({ traces }) => {
  const [openIdx, setOpenIdx] = useState<number | null>(null);

  if (!traces.length) return null;

  return (
    <div className="mb-2.5 space-y-1.5">
      {traces.map((t, idx) => {
        const isOpen = openIdx === idx;
        const isRunning = t.status === "running";
        return (
          <div
            key={`${t.tool}-${idx}`}
            className={`rounded-xl border text-xs transition ${
              t.is_error
                ? "bg-amber-50/80 border-amber-200"
                : "bg-stone-50 border-stone-200/90"
            }`}
          >
            <button
              type="button"
              onClick={() => setOpenIdx(isOpen ? null : idx)}
              className="w-full px-3 py-2 flex items-center justify-between gap-2 text-left"
            >
              <div className="flex items-center gap-2 min-w-0">
                {isRunning ? (
                  <Loader2 className="w-3.5 h-3.5 text-orange-500 animate-spin shrink-0" />
                ) : t.is_error ? (
                  <ShieldAlert className="w-3.5 h-3.5 text-amber-600 shrink-0" />
                ) : (
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                )}
                <Wrench className="w-3 h-3 text-stone-400 shrink-0" />
                <span className="font-mono font-semibold text-stone-800 truncate">{t.tool}</span>
                <span className="text-stone-400 truncate font-mono text-[11px]">
                  ({Object.entries(t.args || {})
                    .slice(0, 3)
                    .map(([k, v]) => `${k}=${JSON.stringify(v)}`)
                    .join(", ")})
                </span>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                {t.is_error && (
                  <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 font-semibold text-[10px]">
                    GUARDRAIL
                  </span>
                )}
                {t.duration_ms !== undefined && (
                  <span className="text-[11px] text-stone-400 font-mono">{t.duration_ms}ms</span>
                )}
                {isOpen ? (
                  <ChevronDown className="w-3.5 h-3.5 text-stone-400" />
                ) : (
                  <ChevronRight className="w-3.5 h-3.5 text-stone-400" />
                )}
              </div>
            </button>
            {isOpen && (
              <div className="px-3 pb-2.5 pt-1 border-t border-stone-200/60 space-y-1.5">
                <div className="text-[11px] text-stone-500 font-mono">
                  Args: {JSON.stringify(t.args)}
                </div>
                {t.result && (
                  <pre className="bg-white border border-stone-200 rounded-lg p-2 text-[11px] font-mono text-stone-700 overflow-x-auto max-h-48">
                    {JSON.stringify(t.result, null, 2)}
                  </pre>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
};
