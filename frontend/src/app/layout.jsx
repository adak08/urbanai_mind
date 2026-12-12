import "maplibre-gl/dist/maplibre-gl.css";
import "@fontsource-variable/manrope";
import "@fontsource-variable/space-grotesk";
import "./globals.css";
import WorkspaceNav from "./workspace-nav";
import DesignProvider from "./design-provider";

export const metadata = {
  title: "UrbanMind AI",
  description: "Explore the Chandigarh pilot boundary and H3 cells in 2D.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body><DesignProvider><WorkspaceNav>{children}</WorkspaceNav></DesignProvider></body>
    </html>
  );
}
