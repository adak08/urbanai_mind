"use client";

import Link from "next/link";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { AnimatePresence, m } from "motion/react";
import { ArrowRight, ArrowUp, BookOpen, Layers3, PanelLeft, Plus, Sparkles, Square, X } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import { cityProfileCategories } from "../cell-city-profile";
import AgentExecution, { agentIds, agentStatuses } from "./agent-execution";

const PilotMap = dynamic(() => import("../pilot-map"), { ssr: false, loading: () => <div className="urban-skeleton" aria-label="Loading map"><span /><span /></div> });
const ScenarioMap = dynamic(() => import("../scenario-map"), { ssr: false });

const CONVERSATIONS = "/copilot/api";
const CELL = /^8[89][0-9a-f]{13}$/;
const SUGGESTIONS = [
  "What are Chandigarh's environmental problems and possible solutions?",
  "Investigate Chandigarh footpath accessibility",
  "What is the latest Chandigarh PM2.5 reading?",
  "What is UrbanMind AI?",
];

function updateUrl(id) {
  const url = new URL(window.location.href);
  url.searchParams.delete("alert");
  url.searchParams.delete("incident");
  url.searchParams.delete("report");
  url.searchParams.delete("cell");
  url.searchParams.delete("kind");
  if (id) {
    url.searchParams.set("chat", id);
    url.searchParams.delete("new");
  } else {
    url.searchParams.delete("chat");
    url.searchParams.set("new", "1");
  }
  window.history.replaceState(null, "", url);
}

function applyMap(selection, actions = []) {
  const next = { ...selection };
  const focus = actions.find((item) => item.type === "select_cell" && [8, 9].includes(item.resolution) &&
    item.cell_ids?.length === 1 && CELL.test(item.cell_ids[0]));
  if (focus) {
    next.cellId = focus.cell_ids[0];
    next.resolution = focus.resolution;
    next.highlights = [];
    next.fitCells = null;
  }
  for (const item of actions) {
    const ids = Array.isArray(item.cell_ids) ? item.cell_ids.filter((id) => CELL.test(id)).slice(0, 7) : [];
    if (item.type === "highlight_features" && item.resolution === next.resolution) next.highlights = ids;
    if (item.type === "fit_bounds" && item.resolution === next.resolution) next.fitCells = ids;
    if (item.type === "clear_highlights") next.highlights = [];
    if (item.type === "set_filter" && ["all", "partial", "full"].includes(item.filter)) next.filter = item.filter;
    if (item.type === "set_layer" && ["pilot_grid", "sidewalk_sample", "critical_facilities", "station_observations", "pm25_forecast"].includes(item.layer)) next.layer = item.layer;
    if (item.type === "set_profile_layer" && Object.hasOwn(cityProfileCategories, item.category)) next.profileLayer = item.category;
  }
  return next;
}

function checkedLink(value) {
  if (typeof value !== "string" || /[\\\x00-\x20]/.test(value)) return undefined;
  if (value.startsWith("/") && !value.startsWith("//")) return value;
  try {
    return new URL(value).protocol === "https:" ? value : undefined;
  } catch {
    return undefined;
  }
}

const evidenceKey = (item) => JSON.stringify([item.scope, item.source_url, item.freshness, item.valid_at]);

function Answer({ turn, regenerate, eligible, showMap }) {
  const [copied, setCopied] = useState(false);
  const citations = turn.citations ?? [];
  const evidence = [...new Map((turn.cityEvidence ?? []).map((item) => [evidenceKey(item), item])).values()];
  const content = turn.answer || (turn.protected ? "This restricted answer is available during its original session." :
    "The saved answer is unavailable.");

  async function copy() {
    try {
      await navigator.clipboard.writeText(content);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return <div className="um-assistant">
    <span className="um-assistant-label"><Sparkles size={13} /> City Copilot</span>
    <div className="um-markdown"><Markdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}
      disallowedElements={["img"]}
      urlTransform={(url) => checkedLink(url) ?? ""}>{content}</Markdown></div>
    {(citations.length > 0 || evidence.length > 0) && <ul className="um-evidence" aria-label="Evidence">
      {citations.map((item) => <li key={item.url}>
        <a href={checkedLink(item.url)} target="_blank" rel="noreferrer">{item.title} · PDF page {item.page}</a>
        <small>{item.version}{item.financial_year && " · " + item.financial_year}</small>
      </li>)}
      {evidence.map((item) => <li key={evidenceKey(item)}>
        <a href={checkedLink(item.source_url)}>{item.source}</a>
        <small>{item.scope} · {item.kind} · {item.freshness}{item.valid_at && " · " + item.valid_at}</small>
      </li>)}
    </ul>}
    {turn.limitations?.length > 0 && <ul className="um-limitations">{turn.limitations.map((text) => <li key={text}>{text}</li>)}</ul>}
    <div className="um-response-actions">
      {turn.answer && <button type="button" onClick={copy}>{copied ? "Copied" : "Copy"}</button>}
      {eligible && <button type="button" onClick={regenerate}>Regenerate</button>}
      {turn.map_actions?.length > 0 && <button type="button" onClick={showMap}>Show map result</button>}
      {turn.scenario && <>
        <button type="button" onClick={showMap}>Show hypothetical repairs</button>
        <Link prefetch={false} className="p-[5px] underline" href={`/reports/official/maintenance?scenario=${turn.scenario.scenario_id}`}>Open saved scenario</Link>
      </>}
      {turn.tools?.length > 0 && <details>
        <summary>Tool activity</summary>
        <ul>{turn.tools.map((tool) => <li key={tool.name}>{tool.name.replaceAll("_", " ")} · {tool.status.replaceAll("_", " ")}</li>)}</ul>
      </details>}
    </div>
  </div>;
}

async function readStream(response, receive) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let remainder = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      remainder += value;
      let index;
      while ((index = remainder.indexOf("\n\n")) !== -1) {
        const record = remainder.slice(0, index);
        remainder = remainder.slice(index + 2);
        if (record.startsWith("data: ")) receive(JSON.parse(record.slice(6)));
      }
    }
  } finally {
    reader.releaseLock();
  }
}

function fromHistory(turn) {
  return { ...turn, id: turn.investigation_id, cityEvidence: turn.city_evidence };
}

function fromAnswer(question, result) {
  return {
    id: result.investigation_id, question, answer: result.answer, citations: result.evidence,
    cityEvidence: (result.sections ?? []).flatMap((section) => section.city_evidence ?? []),
    tools: result.tools, limitations: result.limitations, map_actions: result.map_actions, scenario: result.scenario,
    protected: result.history_retained === false || (result.tools ?? []).some((tool) => ["get_my_reports", "search_incidents", "get_inspection_priority",
      "simulate_maintenance", "draft_maintenance_ticket", "get_early_warning", "detect_road_damage", "get_report_tracking"].includes(tool.name)),
  };
}

function initialSelection(cell) {
  return { resolution: CELL.test(cell) ? Number(cell[1]) : 8, cellId: CELL.test(cell) ? cell : "", highlights: [] };
}

export default function CopilotChat({ documents, initialThread, alert, incident, report, alertKind, cell, profile }) {
  const [thread, setThread] = useState(initialThread);
  const [threads, setThreads] = useState([]);
  const [turns, setTurns] = useState([]);
  const [draft, setDraft] = useState(alert ? (alertKind === "reports"
    ? "Investigate this warning and compare verified incidents nearby."
    : "Investigate this warning and check the latest reading at this station.")
    : report ? "Show the status and map cell for this report."
      : incident ? "Draft a maintenance ticket for this incident."
        : cell ? (profile ? "Summarize the reviewed city profile in this cell and explain what is missing." : "Summarize this cell.") : "");
  const [selection, setSelection] = useState(() => initialSelection(cell));
  const [source, setSource] = useState("");
  const [sidebar, setSidebar] = useState(true);
  const [mobileSidebar, setMobileSidebar] = useState(false);
  const [mapOpen, setMapOpen] = useState(false);
  const [mapScenario, setMapScenario] = useState(null);
  const [contextOpen, setContextOpen] = useState(false);
  const [handoff, setHandoff] = useState({ alert, incident, report });
  const [pending, setPending] = useState("");
  const [partial, setPartial] = useState("");
  const [stage, setStage] = useState("");
  const [agentProgress, setAgentProgress] = useState({});
  const [error, setError] = useState("");
  const [editor, setEditor] = useState(null);
  const scroll = useRef(null);
  const stick = useRef(true);
  const textarea = useRef(null);
  const request = useRef(null);
  const initialLoad = useRef(null);
  const title = threads.find((item) => item.conversation_id === thread)?.title ?? "City Copilot";

  const refreshThreads = useCallback(async () => {
    const response = await fetch(CONVERSATIONS);
    if (response.ok) setThreads(await response.json());
  }, []);

  const selectThread = useCallback(async (id, initial = false) => {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setError("");
    setTurns([]);
    setThread(id);
    setSelection(initialSelection(""));
    setMapOpen(false);
    setMapScenario(null);
    setDraft("");
    setMobileSidebar(false);
    setHandoff({ alert: "", incident: "" });
    setSource("");
    stick.current = true;
    if (!initial) updateUrl(id);
    try {
      if (id) {
        setStage("Loading conversation");
        const response = await fetch(CONVERSATIONS + "/" + id, { signal: controller.signal });
        if (response.status === 404) {
          setThread("");
          updateUrl("");
          setError("This conversation has expired or is unavailable.");
        } else if (response.ok) {
          const history = await response.json();
          setTurns(history.turns.map(fromHistory));
          setSelection(history.turns.reduce((prior, turn) => applyMap(prior, turn.map_actions), initialSelection("")));
        } else setError("Conversation history is temporarily unavailable.");
      }
    } catch {
      if (!controller.signal.aborted) setError("Conversation history is temporarily unavailable.");
    } finally {
      request.current = null;
      setStage("");
    }
  }, []);

  useEffect(() => {
    if (initialLoad.current) return;
    initialLoad.current = true;
    void refreshThreads().then(() => {
      if (initialThread) return selectThread(initialThread, true);
    }).catch(() => setError("Conversation history is temporarily unavailable."));
  }, [initialThread, refreshThreads, selectThread]);

  useLayoutEffect(() => {
    if (textarea.current) {
      textarea.current.style.height = "0px";
      textarea.current.style.height = Math.min(textarea.current.scrollHeight, 150) + "px";
    }
  }, [draft]);

  useLayoutEffect(() => {
    if (stick.current && scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [turns, pending, stage, partial, agentProgress]);

  useEffect(() => () => request.current?.abort(), []);

  async function send(value = draft, regenerate = false) {
    const question = value.trim();
    if (!question || request.current) return;
    if (question.length < 3 || question.length > 300) {
      setError("Enter a message between 3 and 300 characters.");
      return;
    }
    const controller = new AbortController();
    request.current = controller;
    setError("");
    setPending(question);
    setPartial("");
    setDraft("");
    setStage("Connecting to City Copilot");
    setAgentProgress({});
    stick.current = true;
    try {
      const response = await fetch(CONVERSATIONS + "/query", {
        method: "POST", headers: { "Content-Type": "application/json" }, signal: controller.signal,
        body: JSON.stringify({ message: question, regenerate, context: {
          remember: true, conversation_id: thread || null, city_id: "IN-CH", source_key: source || null,
          selected_cell_id: selection.cellId || null, alert_id: handoff.alert || null,
          maintenance_incident_id: handoff.incident || null, report_id: handoff.report || null,
        } }),
      });
      if (!response.ok) throw new Error((await response.json()).detail || "Copilot could not send this message.");
      let completed = false;
      const activity = {};
      await readStream(response, (event) => {
        if (event.type === "stage") setStage(event.label);
        if (event.type === "agent" && agentIds.has(event.agent) && agentStatuses.has(event.status)) {
          activity[event.agent] = event.status;
          setAgentProgress({ ...activity });
        }
        if (event.type === "delta") {
          setStage("");
          setPartial((text) => text + event.text);
        }
        if (event.type === "error") throw new Error(event.message);
        if (event.type !== "answer") return;
        const result = event.result;
        const turn = { ...fromAnswer(question, result), agents: activity };
        setTurns((all) => [...(regenerate ? all.slice(0, -1) : all), turn].slice(-12));
        if (result.conversation_id) {
          setThread(result.conversation_id);
          updateUrl(result.conversation_id);
        }
        if (result.scenario) {
          setMapScenario(result.scenario);
          if (!window.matchMedia("(max-width: 1080px)").matches) setMapOpen(true);
        } else if (result.map_actions?.length) {
          setMapScenario(null);
          setSelection((prior) => applyMap(prior, result.map_actions));
          if (!window.matchMedia("(max-width: 1080px)").matches) setMapOpen(true);
        }
        if (handoff.report) setHandoff({ alert: "", incident: "", report: "" });
        completed = true;
      });
      if (!completed) throw new Error("The response ended before verification finished.");
      void refreshThreads().catch(() => {});
    } catch (failure) {
      if (!controller.signal.aborted) setError(typeof failure.message === "string" ? failure.message : "Copilot is unavailable.");
      if (!regenerate) setDraft(question);
    } finally {
      request.current = null;
      setPending("");
      setPartial("");
      setStage("");
      textarea.current?.focus();
    }
  }

  async function editThread(event) {
    event.preventDefault();
    if (!editor) return;
    const removing = editor.action === "delete";
    try {
      const response = await fetch(CONVERSATIONS + "/" + editor.id, {
        method: removing ? "DELETE" : "PATCH",
        ...(!removing && { headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title: editor.title.trim() }) }),
      });
      if (!response.ok) throw new Error("Unable to " + editor.action + " this conversation.");
      if (removing && editor.id === thread) await selectThread("");
      setEditor(null);
      await refreshThreads();
    } catch (failure) {
      setError(failure.message);
    }
  }

  return <main className={"um-chat" + (sidebar ? " um-sidebar-visible" : "")}>
    {mobileSidebar && <button className="um-mobile-shade" aria-label="Close sidebar" onClick={() => setMobileSidebar(false)} />}
    <m.aside layout className={"um-sidebar" + (mobileSidebar ? " um-mobile-open" : "")} aria-label="Conversation sidebar"
      animate={{ opacity: sidebar || mobileSidebar ? 1 : 0 }} transition={{ duration: .18 }}>
      <div className="um-brand"><strong>Conversation history</strong></div>
      <button className="um-new" type="button" onClick={() => void selectThread("")} disabled={Boolean(stage)}><Plus size={16} /> New chat</button>
      <div className="um-thread-scroll">
        {threads.length > 0 && <h2>Conversations</h2>}
        {threads.map((item) => <div className={"um-thread" + (item.conversation_id === thread ? " um-active" : "")} key={item.conversation_id}>
          <button className="um-thread-title" title={item.title} disabled={Boolean(stage)}
            aria-current={item.conversation_id === thread ? "page" : undefined}
            onClick={() => void selectThread(item.conversation_id)}>{item.title}</button>
          <details className="um-thread-menu">
            <summary aria-label={"Actions for " + item.title}>⋯</summary>
            <div><button onClick={() => setEditor({ action: "rename", id: item.conversation_id, title: item.title })}>Rename</button>
              <button onClick={() => setEditor({ action: "delete", id: item.conversation_id, title: item.title })}>Delete</button></div>
          </details>
        </div>)}
      </div>
    </m.aside>
    <section className="um-work">
      <header className="um-topbar">
        <button className="um-desktop-toggle" aria-label="Conversation history" aria-expanded={sidebar} onClick={() => setSidebar(!sidebar)}><PanelLeft size={17} /></button>
        <button className="um-mobile-toggle" aria-label="Conversation history" aria-expanded={mobileSidebar} onClick={() => setMobileSidebar(!mobileSidebar)}><PanelLeft size={17} /></button>
        <h1>{title}</h1>
        <button className="um-map-toggle" aria-expanded={mapOpen} onClick={() => setMapOpen(!mapOpen)}><Layers3 size={15} /> Map{selection.cellId ? " •" : ""}</button>
      </header>
      <div className="um-body">
        <div className="um-transcript" ref={scroll} onScroll={(event) => {
          const panel = event.currentTarget;
          stick.current = panel.scrollHeight - panel.scrollTop - panel.clientHeight < 100;
        }}>
          <div className="um-thread-content" role="log" aria-label="Conversation" aria-live="polite">
            {!turns.length && !pending && !stage && <section className="um-empty">
              <p className="um-eyebrow">CHANDIGARH</p>
              <h2>What would you like to explore?</h2>
              <p>Ask about city data, government documents, or a place on the map.</p>
              <div className="um-suggestions">{SUGGESTIONS.map((suggestion) =>
                <button key={suggestion} type="button" onClick={() => void send(suggestion)}>{suggestion}<ArrowRight size={14} /></button>)}</div>
            </section>}
            {turns.map((turn, index) => <div key={turn.id} className="um-turn">
              <div className="um-user">{turn.question}</div>
              {turn.agents && Object.keys(turn.agents).length > 0 && <details className="um-run-details">
                <summary>Agent execution</summary><AgentExecution activity={turn.agents} />
              </details>}
              <Answer turn={turn} showMap={() => {
                setMapScenario(turn.scenario ?? null);
                if (!turn.scenario) setSelection((prior) => applyMap(prior, turn.map_actions));
                setMapOpen(true);
              }} eligible={!pending && !stage && !turn.protected && Boolean(turn.answer) && index === turns.length - 1}
                regenerate={() => void send(turn.question, true)} />
            </div>)}
            {pending && <div className="um-user">{pending}</div>}
            {pending && Object.keys(agentProgress).length > 0 && <AgentExecution activity={agentProgress} />}
            {partial && <div className="um-partial"><span className="um-assistant-label"><Sparkles size={13} /> City Copilot</span>
              <p>{partial}</p></div>}
            {stage && <div className="um-stage" role="status"><span className="um-typing" aria-hidden="true"><i /><i /><i /></span>{stage}</div>}
          </div>
        </div>
        <AnimatePresence initial={false}>{mapOpen && <m.aside className="um-map-panel" aria-label="Map results"
          initial={{ x: 22, opacity: 0 }} animate={{ x: 0, opacity: 1 }} exit={{ x: 22, opacity: 0 }} transition={{ duration: .2 }}>
          <div className="um-map-heading"><strong>{mapScenario ? "Maintenance scenario" : "Map results"}</strong>
            {mapScenario && <button type="button" onClick={() => setMapScenario(null)}>Return to pilot map</button>}
            <button aria-label="Close map" onClick={() => setMapOpen(false)}><X size={17} /></button></div>
          {mapScenario ? <ScenarioMap scenario={mapScenario} /> : <PilotMap selection={selection} onSelection={setSelection} enableSidewalk={false} enableProfile />}
        </m.aside>}</AnimatePresence>
      </div>
      <footer className="um-footer">
        <div className="um-composer-wrap">
          {error && <p className="um-error" role="alert">{error}</p>}
          {selection.cellId && <p className="um-context-cell">Selected cell <code>{selection.cellId}</code></p>}
          {(handoff.alert || handoff.incident || handoff.report) && <p className="um-context-cell">
            {handoff.alert ? "Warning attached" : handoff.report ? "Report attached" : "Incident attached"}{" "}
            <button type="button" onClick={() => setHandoff({ alert: "", incident: "" })}>Clear attachment</button>
          </p>}
          {contextOpen && <label className="um-source">Search within
            <select value={source} onChange={(event) => setSource(event.target.value)} aria-label="Search within">
              <option value="">All indexed PDFs</option>
              {documents.map((doc) => <option value={doc.source_key} key={doc.source_key}>{doc.title}</option>)}
            </select>
          </label>}
          <form className="um-composer" onSubmit={(event) => { event.preventDefault(); void send(); }}>
            <textarea ref={textarea} value={draft} onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault();
                  void send();
                }
              }} rows={1} maxLength={300} aria-label="Message City Copilot" placeholder="Ask City Copilot…" />
            <div className="um-composer-actions">
              <button type="button" aria-expanded={contextOpen} onClick={() => setContextOpen(!contextOpen)}>
                <BookOpen size={14} /> {source ? "Document selected" : "Documents"}
              </button>
              {pending ? <button type="button" onClick={() => request.current?.abort()}><Square size={13} /> Stop</button> :
                <button className="um-send" type="submit" disabled={Boolean(stage) || draft.trim().length < 3}>Send <ArrowUp size={14} /></button>}
            </div>
          </form>
          <p className="um-retention">History keeps up to 12 turns for seven days. Avoid sharing personal information.</p>
        </div>
      </footer>
    </section>
    <Dialog open={Boolean(editor)} onOpenChange={(open) => { if (!open) setEditor(null); }}>
      {editor && <DialogContent><form className="um-dialog" onSubmit={editThread}>
        <DialogTitle>{editor.action === "delete" ? "Delete conversation?" : "Rename conversation"}</DialogTitle>
        <DialogDescription className="sr-only">Manage the selected saved conversation.</DialogDescription>
        {editor.action === "rename" ? <label>Title<input autoFocus value={editor.title} maxLength={80} required
          onChange={(event) => setEditor({ ...editor, title: event.target.value })} /></label> :
          <p>This removes “{editor.title}” from your history.</p>}
        <div><button type="button" onClick={() => setEditor(null)}>Cancel</button>
          <button className="um-send" type="submit">{editor.action === "delete" ? "Delete" : "Save"}</button></div>
      </form></DialogContent>}
    </Dialog>
  </main>;
}
