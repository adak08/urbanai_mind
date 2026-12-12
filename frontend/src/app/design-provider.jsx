"use client";

import { LazyMotion, MotionConfig } from "motion/react";
import { ThemeProvider } from "next-themes";

const loadMotion = () => import("./motion-features").then((module) => module.default);

export default function DesignProvider({ children }) {
  return <ThemeProvider attribute="data-theme" defaultTheme="dark" enableSystem={false} disableTransitionOnChange>
    <MotionConfig reducedMotion="user"><LazyMotion features={loadMotion} strict>{children}</LazyMotion></MotionConfig>
  </ThemeProvider>;
}
