"use client";

import { useEffect } from "react";

export default function LocalAccountRedirect({ origin }) {
  useEffect(() => {
    const target = new URL("/account", origin);
    target.search = window.location.search;
    target.hash = window.location.hash;
    window.location.replace(target.href);
  }, [origin]);

  return <p role="status">Opening the local UrbanMind account page…</p>;
}
