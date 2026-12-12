"use client";

import { useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import { ArrowDownRight, ArrowLeft, ArrowRight, ArrowUpRight, Crosshair, MapPin, Sparkles } from "lucide-react";
import { buttonVariants } from "@/components/ui/button";

export default function LandingHero({ cells, snapshot }) {
  const root = useRef(null);
  const uid = useId().replaceAll(":", "");
  const [selection, setSelection] = useState(null);
  const [hover, setHover] = useState(null);
  const mid = cells.findIndex((cell) => cell.id === "883d10d201fffff");
  const index = selection ?? Math.max(0, mid);
  const current = cells[index];
  const active = hover == null ? current : cells[hover];
  const location = active?.center;
  const twinLink = current ? `/?cell=${current.id}#digital-twin` : "#digital-twin";

  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let scope;
    let cancelled = false;
    import("animejs").then(({ createScope, createTimeline, stagger }) => {
      if (cancelled || !root.current) return;
      scope = createScope({ root: root.current }).add(() => {
        const entry = createTimeline({ defaults: { ease: "outCubic" } });
        entry.add("[data-hero-reveal]", { translateY: [10, 0], opacity: [0, 1], duration: 620, delay: stagger(70) }, 0);
        entry.add("[data-hero-cell]", { opacity: [0.3, 1], duration: 450, delay: stagger(7, { from: "center" }) }, 100);
        entry.add("[data-hero-pattern]", { opacity: [0.28, 0.67], duration: 950 }, 50);
      });
    });
    return () => { cancelled = true; scope?.revert(); };
  }, []);

  function step(amount) {
    if (cells.length) setSelection((index + amount + cells.length) % cells.length);
  }

  return <section ref={root} className="urban-hero" aria-labelledby="landing-title">
    <svg className="urban-hero-grid" aria-hidden="true" width="100%" height="100%">
      <defs>
        <pattern id={`${uid}-hex`} patternUnits="userSpaceOnUse" width="70" height="81">
          <path d="M35 0 70 20.25 70 60.75 35 81 0 60.75 0 20.25Z M0 0v20.25 M70 0v20.25" fill="none" stroke="#49745b" strokeWidth=".65" />
        </pattern>
        <linearGradient id={`${uid}-fade`}><stop offset="25%" stopColor="#000" /><stop offset="100%" stopColor="#fff" /></linearGradient>
        <mask id={`${uid}-mask`}><rect width="100%" height="100%" fill={`url(#${uid}-fade)`} /></mask>
      </defs>
      <rect data-hero-pattern width="100%" height="100%" fill={`url(#${uid}-hex)`} opacity=".67" mask={`url(#${uid}-mask)`} />
    </svg>
    <div className="urban-hero-copy">
      <p data-hero-reveal className="urban-hero-eyebrow"><MapPin size={13} /> CHANDIGARH UT <span /> INDIA</p>
      <h1 data-hero-reveal id="landing-title">Chandigarh<br /><em>City Intelligence.</em></h1>
      <p data-hero-reveal className="urban-hero-description">Explore the 2D digital twin, review city evidence, and investigate local issues with AI.</p>
      <div data-hero-reveal className="urban-hero-actions">
        <Link href="#digital-twin" className={buttonVariants({ className: "hero-primary" })}>Explore the digital twin <ArrowUpRight size={17} /></Link>
        <Link href="/copilot" className={buttonVariants({ variant: "secondary", className: "hero-secondary" })}><Sparkles size={16} /> Ask Copilot</Link>
      </div>
    </div>
    <div className="urban-hero-map">
      {cells.length ? <>
        <div className="hero-map-calibration" aria-hidden="true"><Crosshair size={15} /><span>H3 / 08</span></div>
        <svg viewBox="0 0 380 270" className="hero-city-geometry" role="img" aria-label="Overview of the Chandigarh H3 pilot grid. Use the cell navigation buttons to select a cell.">
          <g aria-hidden="true">
            {cells.map((cell, i) => <path data-hero-cell key={cell.id} d={cell.shape}
              className={`hero-cell${active?.id === cell.id ? " hero-cell-active" : ""}`}
              onPointerEnter={() => setHover(i)} onPointerLeave={() => setHover(null)} onClick={() => setSelection(i)} />)}
            {location && <g className="hero-map-focus"><circle cx={location[0]} cy={location[1]} r="13" /><circle cx={location[0]} cy={location[1]} r="3" /></g>}
          </g>
        </svg>
        <div className="hero-map-caption">
          <span><strong>H3 grid preview</strong><small>Approximate OSM boundary {snapshot ? `· ${snapshot}` : ""}</small></span>
          <div className="hero-map-controls">
            <button type="button" onClick={() => step(-1)} aria-label="Previous H3 preview cell"><ArrowLeft size={15} /></button>
            <button type="button" onClick={() => step(1)} aria-label="Next H3 preview cell"><ArrowRight size={15} /></button>
            <Link href={twinLink} aria-label={`Open H3 cell ${current.id} in the digital twin`}><ArrowDownRight size={15} /></Link>
          </div>
        </div>
      </> : <p className="hero-grid-unavailable"><Crosshair size={24} /> Pilot grid unavailable</p>}
    </div>
  </section>;
}
