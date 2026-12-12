"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function SessionRefresh() {
  const router = useRouter();
  useEffect(() => {
    async function check() {
      if (document.visibilityState === "hidden") return;
      try {
        await navigator.locks.request("urbanmind-account-refresh", async () => {
          const status = await fetch("/api/account/status", { cache: "no-store" });
          if (status.ok && (await status.json()).refresh_needed) {
            const refreshed = await fetch("/api/account/refresh", { method: "POST" });
            if (refreshed.ok || refreshed.status === 401) router.refresh();
          }
        });
      } catch { /* A temporary offline state will retry when the tab regains focus. */ }
    }
    if (!navigator.locks) return;
    void check();
    const timer = setInterval(check, 30000);
    window.addEventListener("focus", check);
    return () => { clearInterval(timer); window.removeEventListener("focus", check); };
  }, [router]);
  return null;
}
