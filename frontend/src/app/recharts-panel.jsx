"use client";

import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useReducedMotion } from "motion/react";

const tick = { fill: "var(--muted)", fontSize: 11 };
const tooltip = { backgroundColor: "var(--card)", border: "1px solid var(--border)", borderRadius: 8 };

export default function RechartsPanel({ data, variant }) {
  const animate = !useReducedMotion();
  return <ResponsiveContainer width="100%" height="100%" minWidth={0}>
    {variant === "maintenance" ? <BarChart data={data} accessibilityLayer>
      <CartesianGrid stroke="var(--border)" vertical={false} />
      <XAxis dataKey="period" tick={tick} />
      <YAxis width={28} allowDecimals={false} tick={tick} />
      <Tooltip contentStyle={tooltip} itemStyle={{ color: "var(--foreground)" }} cursor={{ fill: "var(--accent-soft)" }} />
      <Bar dataKey="closures" name="Closures" fill="var(--primary)" radius={[4, 4, 0, 0]} isAnimationActive={animate} />
      <Bar dataKey="reopenings" name="Reopenings" fill="#b89aed" radius={[4, 4, 0, 0]} isAnimationActive={animate} />
    </BarChart> : <LineChart data={data} accessibilityLayer>
      <CartesianGrid stroke="var(--border)" vertical={false} />
      <XAxis dataKey="time" tick={tick} interval="preserveStartEnd" minTickGap={26} />
      <YAxis tick={tick} width={38} unit="°" domain={["auto", "auto"]} />
      <Tooltip contentStyle={tooltip} itemStyle={{ color: "var(--foreground)" }} />
      <Line dataKey="value" name="Temperature (°C)" type="monotone" stroke="var(--primary)" strokeWidth={2}
        dot={false} connectNulls={false} isAnimationActive={animate} animationDuration={700} />
    </LineChart>}
  </ResponsiveContainer>;
}
