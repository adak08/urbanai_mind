"use client";

import { useEffect, useRef } from "react";
import { Check, CircleDot, Compass, Database, ScanLine, ShieldCheck } from "lucide-react";

const agents = [
  ["supervisor", "Supervisor", Compass], ["geospatial", "Geospatial", ScanLine],
  ["urban_data", "Urban Data", Database], ["verification", "Verification", ShieldCheck],
];
const labels = { running: "Running", complete: "Complete", skipped: "Skipped", failed: "Failed", waiting: "Waiting" };
export const agentIds = new Set(agents.map(([id]) => id));
export const agentStatuses = new Set(["running", "complete", "skipped", "failed"]);

export default function AgentExecution({ activity }) {
  const root = useRef(null);
  const running = agents.find(([id]) => activity[id] === "running")?.[0];
  useEffect(() => {
    if (!running || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let detached = false;
    let scope;
    import("animejs").then(({ animate, createScope }) => {
      if (detached || !root.current) return;
      scope = createScope({ root: root.current }).add(() => {
        animate("[data-agent-wave='running']", { strokeDashoffset: [32, 0], opacity: [.35, 1], duration: 520, ease: "outCubic" });
      });
    });
    return () => { detached = true; scope?.revert(); };
  }, [running]);

  return <section ref={root} className="urban-agents" aria-label="Agent execution">
    <h3><CircleDot size={13} /> Agent execution</h3>
    <ol>{agents.map(([id, label, Icon]) => {
      const state = activity[id] ?? "waiting";
      return <li key={id} data-state={state}>
        <span className="urban-agent-symbol">
          {state === "complete" ? <Check size={16} /> : <Icon size={16} />}
          <svg width="30" height="30" viewBox="0 0 30 30" aria-hidden="true">
            <circle data-agent-wave={state} cx="15" cy="15" r="14" fill="none" pathLength="32" strokeDasharray="32" />
          </svg>
        </span>
        <span><strong>{label}</strong><small>{labels[state]}</small></span>
      </li>;
    })}</ol>
  </section>;
}
