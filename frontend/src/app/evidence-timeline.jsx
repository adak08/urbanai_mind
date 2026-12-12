"use client";

import { useEffect, useRef } from "react";

const time = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short",
});

export default function EvidenceTimeline({ entries, label = "Recorded activity" }) {
  const root = useRef(null);
  useEffect(() => {
    if (!root.current || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let scope;
    let detached = false;
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      observer.disconnect();
      import("animejs").then(({ createScope, createTimeline, stagger }) => {
        if (detached || !root.current) return;
        scope = createScope({ root: root.current }).add(() => {
          createTimeline().add("[data-timeline-line]", { strokeDashoffset: [1, 0], duration: 520, ease: "outQuad" }, 0)
            .add("[data-timeline-dot]", { scale: [.65, 1], opacity: [.45, 1], duration: 320, delay: stagger(50) }, 100);
        });
      });
    });
    observer.observe(root.current);
    return () => { detached = true; observer.disconnect(); scope?.revert(); };
  }, []);
  if (!entries.length) return null;
  return <section ref={root} className="urban-timeline" aria-label={label}>
    <h3>{label}</h3>
    <div>
      <svg viewBox="0 0 2 100" preserveAspectRatio="none" aria-hidden="true">
        <line data-timeline-line x1="1" x2="1" y1="0" y2="100" pathLength="1" strokeDasharray="1" vectorEffect="non-scaling-stroke" />
      </svg>
      <ol>{entries.map((event) => <li key={event.id}>
        <span data-timeline-dot aria-hidden="true" />
        <p><strong>{event.title}</strong>{event.at && <time dateTime={event.at}>{time.format(new Date(event.at))} IST</time>}</p>
        {event.detail && <p className="urban-timeline-detail">{event.detail}</p>}
      </li>)}</ol>
    </div>
  </section>;
}
