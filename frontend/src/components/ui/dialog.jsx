"use client";

import * as DialogPrimitive from "@radix-ui/react-dialog";
import { m } from "motion/react";

export const Dialog = DialogPrimitive.Root;
export const DialogTrigger = DialogPrimitive.Trigger;
export const DialogClose = DialogPrimitive.Close;
export const DialogTitle = DialogPrimitive.Title;
export const DialogDescription = DialogPrimitive.Description;

export function DialogContent({ children, className = "", drawer = false }) {
  return <DialogPrimitive.Portal>
    <DialogPrimitive.Overlay asChild><m.div className="ui-dialog-overlay" initial={{ opacity: 0 }} animate={{ opacity: 1 }} /></DialogPrimitive.Overlay>
    <DialogPrimitive.Content asChild>
      <m.div className={`ui-dialog ${drawer ? "ui-dialog-drawer" : ""} ${className}`}
        initial={drawer ? { x: -24, opacity: 0 } : { y: 10, opacity: 0 }}
        animate={drawer ? { x: 0, opacity: 1 } : { y: 0, opacity: 1 }} transition={{ duration: 0.2 }}>
        {children}
      </m.div>
    </DialogPrimitive.Content>
  </DialogPrimitive.Portal>;
}
