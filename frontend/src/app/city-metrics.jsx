"use client";

import { useEffect, useRef } from "react";
import Link from "next/link";
import { ArrowUpRight, Bell, Footprints, Grid2X2, Route } from "lucide-react";
import { m } from "motion/react";

const format = new Intl.NumberFormat("en-IN");
const definitions = [
  ["cells", "H3 pilot cells", "Resolution 8 overview", Grid2X2, "#b7f17e", "#7fb861", "#digital-twin"],
  ["roads", "Mapped roads", "OSM selected road classes", Route, "#8edbd0", "#4ba99d", "#digital-twin"],
  ["footpaths", "Mapped footways", "OSM footway and pedestrian ways", Footprints, "#c3b4f7", "#a88dea", "#digital-twin"],
  ["warnings", "Active public warnings", "Monitored sources only", Bell, "#ffca81", "#e59c53", "/early-warnings"],
];

function Counter({ value }) {
  const number = useRef(null);
  useEffect(() => {
    if (!Number.isFinite(value) || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let scope;
    let detached = false;
    import("animejs").then(({ animate, createScope }) => {
      if (detached || !number.current) return;
      const target = { count: Math.round(value * 0.72) };
      scope = createScope().add(() => animate(target, {
        count: value, duration: 720, ease: "outCubic",
        onUpdate: () => { if (number.current) number.current.textContent = format.format(Math.round(target.count)); },
      }));
    });
    return () => { detached = true; scope?.revert(); };
  }, [value]);
  if (value == null) return "N/A";
  return <><span ref={number} aria-hidden="true">{format.format(value)}</span><span className="sr-only">{format.format(value)}</span></>;
}

export default function CityMetrics({ values, sources }) {
  return <section className="urban-metrics" aria-label="Chandigarh pilot statistics">
    {definitions.map(([key, title, fallback, Icon, accent, ink, href]) => {
      const source = sources[key];
      return <m.article initial={false} whileHover={{ y: -3 }} transition={{ duration: .18 }} className="urban-metric" key={key}
        style={{ "--metric-accent": accent, "--metric-ink": ink }}>
        <div className="urban-metric-top">
          <span className="urban-metric-icon"><Icon size={17} strokeWidth={1.8} /></span>
          <Link href={href} aria-label={`Explore ${title.toLowerCase()}`}><ArrowUpRight size={16} /></Link>
        </div>
        <div className="urban-metric-value"><Counter value={values[key]} /></div>
        <h2>{title}</h2>
        <p>{fallback}{source?.freshness === "stale" ? " · stale" : ""}</p>
      </m.article>;
    })}
  </section>;
}
