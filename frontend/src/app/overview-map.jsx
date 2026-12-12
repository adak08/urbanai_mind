"use client";

import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";

const PilotMap = dynamic(() => import("./pilot-map"), {
  ssr: false,
  loading: () => <div aria-busy="true" aria-label="Loading digital twin" className="urban-skeleton min-h-64"><span /><span /></div>,
});

export default function OverviewMap({ initialCell }) {
  const root = useRef(null);
  const [near, setNear] = useState(Boolean(initialCell));
  useEffect(() => {
    if (!root.current || near) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) { setNear(true); observer.disconnect(); }
    }, { rootMargin: "220px" });
    observer.observe(root.current);
    return () => observer.disconnect();
  }, [near]);
  return <section className="urban-map-panel" id="digital-twin" ref={root} aria-label="Digital twin">
    {near ? <PilotMap key={initialCell} enableProfile initialCell={initialCell} /> :
      <div className="urban-skeleton min-h-64" aria-hidden="true"><span /><span /></div>}
  </section>;
}
