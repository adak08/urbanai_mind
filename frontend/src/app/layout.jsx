import "maplibre-gl/dist/maplibre-gl.css";
import "@fontsource-variable/manrope";
import "@fontsource-variable/space-grotesk";
import "./globals.css";
import WorkspaceNav from "./workspace-nav";
import DesignProvider from "./design-provider";
import SessionRefresh from "./account/session-refresh";
import { headers } from "next/headers";

export const metadata = {
  title: "UrbanMind AI",
  description: "Explore the Chandigarh pilot boundary and H3 cells in 2D.",
};

export default async function RootLayout({ children }) {
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  return (
    <html lang="en" suppressHydrationWarning>
      <body><DesignProvider nonce={nonce}><SessionRefresh /><WorkspaceNav>{children}</WorkspaceNav></DesignProvider></body>
    </html>
  );
}
