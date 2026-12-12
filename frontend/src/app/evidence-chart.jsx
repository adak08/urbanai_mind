"use client";

import { useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";

const Chart = dynamic(() => import("./recharts-panel"), { ssr: false, loading: () => <span className="chart-skeleton" aria-hidden="true" /> });

export default function EvidenceChart({ title, data, variant = "temperature" }) {
  const anchor = useRef(null);
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    if (!anchor.current || visible) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        setVisible(true);
        observer.disconnect();
      }
    }, { rootMargin: "160px" });
    observer.observe(anchor.current);
    return () => observer.disconnect();
  }, [visible]);
  if (!data.length) return <p className="mt-3 text-sm text-stone-600">{title} · N/A</p>;
  return <figure ref={anchor} className="urban-evidence-chart">
    <figcaption>{title}</figcaption>
    <div className="urban-chart-body">{visible ? <Chart data={data} variant={variant} /> : <span className="chart-skeleton" aria-hidden="true" />}</div>
  </figure>;
}
