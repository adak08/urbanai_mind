"use client";

import { m } from "motion/react";

export function MotionEntry({ children, className }) {
  return <m.div className={className} initial={{ opacity: 0, y: 6 }} whileInView={{ opacity: 1, y: 0 }}
    viewport={{ once: true }} transition={{ duration: .22 }}>{children}</m.div>;
}
