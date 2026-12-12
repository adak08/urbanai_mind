"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTheme } from "next-themes";
import { m } from "motion/react";
import {
  Activity, ArrowRight, Bell, BookOpen, ChevronRight, ClipboardList, Database, FlaskConical,
  Hexagon, LayoutGrid, Map, Menu, MessageSquare, Moon, Search, ShieldCheck, Sun, UserRound, X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from "@/components/ui/dialog";

const city = [
  ["/", "City overview", LayoutGrid], ["/#digital-twin", "Digital twin", Map],
  ["/copilot", "City Copilot", MessageSquare], ["/early-warnings", "Early warnings", Bell],
  ["/government", "Documents", BookOpen],
];
const officialLinks = [
  ["/reports/official", "Review & duplicates", ShieldCheck], ["/reports/official/map", "Incident map", Map],
  ["/reports/official/priority", "Inspection priority", Activity],
  ["/reports/official/maintenance", "Maintenance & scenarios", FlaskConical],
  ["/reports/official/maintenance#citizen-feedback", "Review feedback", ClipboardList],
  ["/reports/official/alerts", "Alert review", Bell],
];

function Brand() {
  return <Link href="/" className="urban-brand">
    <span className="urban-mark"><Hexagon size={23} strokeWidth={1.8} /><span /></span>
    <span>UrbanMind <strong>AI</strong><small>CITY INTELLIGENCE</small></span>
  </Link>;
}

function WorkspaceLinks({ groups, pathname, mobile = false }) {
  return <nav aria-label="UrbanMind workspace" className="urban-menu">
    {groups.map(({ title, items }) => <div className="urban-menu-group" key={title}>
      <p>{title}</p>
      {items.map(([href, label, Icon]) => {
        const active = href === pathname;
        const link = <Link className={`urban-nav-link${active ? " is-current" : ""}`} href={href} aria-current={active ? "page" : undefined}>
          {active && <m.span className="urban-nav-highlight" layoutId={mobile ? "mobile-nav" : "desktop-nav"} />}
          <Icon size={17} strokeWidth={1.8} /><span>{label}</span>{active && <ChevronRight className="urban-nav-arrow" size={13} />}
        </Link>;
        return mobile ? <DialogClose key={href} asChild>{link}</DialogClose> : <div key={href}>{link}</div>;
      })}
    </div>)}
  </nav>;
}

function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  return <Button variant="ghost" size="icon" type="button" aria-label="Switch color theme"
    className="urban-theme-button" onClick={() => setTheme(resolvedTheme === "light" ? "dark" : "light")}>
    <Sun className="icon-to-light" size={18} /><Moon className="icon-to-dark" size={18} />
  </Button>;
}

function WorkspacesSearch({ entries }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  useEffect(() => {
    function shortcut(event) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen((value) => !value);
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, []);
  const filtered = entries.filter(([, label]) => label.toLowerCase().includes(query.trim().toLowerCase()));
  return <Dialog open={open} onOpenChange={(value) => { setOpen(value); if (!value) setQuery(""); }}>
    <DialogTrigger asChild><Button variant="ghost" className="urban-search-button" aria-label="Find a workspace">
      <Search size={17} /><span>Find a workspace</span><kbd>Ctrl K</kbd>
    </Button></DialogTrigger>
    <DialogContent className="urban-command">
      <DialogTitle className="text-lg font-semibold">Find a workspace</DialogTitle>
      <DialogDescription className="sr-only">Search available UrbanMind pages.</DialogDescription>
      <label className="urban-command-input"><Search size={19} /><input autoFocus placeholder="Try Digital twin or Reports"
        value={query} onChange={(event) => setQuery(event.target.value)} /></label>
      <ul>{filtered.map(([href, label, Icon]) => <li key={href}>
        <DialogClose asChild><Link href={href}><Icon size={17} />{label}<ArrowRight size={15} /></Link></DialogClose>
      </li>)}</ul>
      {filtered.length === 0 && <p className="text-sm text-stone-600">No matching workspace.</p>}
    </DialogContent>
  </Dialog>;
}

export default function WorkspaceShell({ role, administrator, children }) {
  const pathname = usePathname();
  const groups = [{ title: "EXPLORE", items: city }, {
    title: "WORKSPACE", items: [
      ["/reports", role === "citizen" ? "My reports" : "Citizen reporting", ClipboardList],
      ["/account?mode=profile", "My account", UserRound],
      ...(role === "official" ? officialLinks : []),
      ...(administrator ? [["/government/admin", "Data administration", Database]] : []),
    ],
  }];
  if (role !== "official" || !administrator) groups.push({ title: "STAFF ACCESS", items: [
    ...(role !== "official" ? [["/reports/official", "Official sign-in", ShieldCheck]] : []),
    ...(!administrator ? [["/government/admin", "Administrator sign-in", Database]] : []),
  ] });
  const entries = groups.flatMap(({ items }) => items);
  const current = entries.find(([href]) => href === pathname)?.[1] ?? "Workspace";
  return <div className="urban-app">
    <aside className="urban-sidebar">
      <Brand />
      <WorkspaceLinks groups={groups} pathname={pathname} />
      <div className="urban-sidebar-footer"><span className="urban-city-dot" />Chandigarh UT <small>INDIA</small></div>
    </aside>
    <div className="urban-main">
      <header className="urban-toolbar">
        <div className="urban-mobile-menu"><Dialog>
          <DialogTrigger asChild><Button variant="ghost" size="icon" aria-label="Open navigation"><Menu size={22} /></Button></DialogTrigger>
          <DialogContent drawer>
            <DialogTitle className="sr-only">UrbanMind workspace</DialogTitle>
            <DialogDescription className="sr-only">Navigate between available workspaces.</DialogDescription>
            <div className="urban-drawer-header"><Brand /><DialogClose asChild><Button variant="ghost" size="icon" aria-label="Close navigation"><X size={19} /></Button></DialogClose></div>
            <WorkspaceLinks groups={groups} pathname={pathname} mobile />
          </DialogContent>
        </Dialog></div>
        <div className="urban-breadcrumb"><span>UrbanMind AI</span><ChevronRight size={13} /><strong>{current}</strong></div>
        <div className="urban-toolbar-actions"><WorkspacesSearch entries={entries} /><ThemeToggle /></div>
      </header>
      <div className="app-content">{children}</div>
    </div>
  </div>;
}
