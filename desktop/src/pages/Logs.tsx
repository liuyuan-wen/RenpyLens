import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { skipToken, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, MoreHorizontal } from "lucide-react";
import { call } from "../api";
import { useText } from "../state";
import { useShortcutHandlers, useShortcutTitle } from "../shortcuts";
import { Button, Dialog, ErrorState, Input, Menu, PageHeader, Select, Switch, Field } from "../ui";
import { PageNavigation } from "../components/PageNavigation";
import { logModules, mergeLogPage, readLogPage } from "../logs";
import type { Log } from "../domain";

const empty: Log[] = [];

export default function Logs() {
  const t = useText(), query = useQueryClient();
  const shortcutTitle = useShortcutTitle();
  const [session, setSession] = useState("");
  const [search, setSearch] = useState("");
  const [querySearch, setQuerySearch] = useState("");
  const [problems, setProblems] = useState(false);
  const [modules, setModules] = useState(logModules);
  const [pageCursors, setPageCursors] = useState([0]);
  const before = pageCursors.at(-1) ?? 0;
  const [options, setOptions] = useState(false);
  const [cleanup, setCleanup] = useState(false);
  const [expanded, setExpanded] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const searchInput = useRef<HTMLInputElement>(null);
  const element = useRef<HTMLDivElement>(null);
  const followingRef = useRef(true);
  useShortcutHandlers({ application_search: { run: () => searchInput.current?.focus() } });
  useEffect(() => {
    const timer = setTimeout(() => setQuerySearch(search), 250);
    return () => clearTimeout(timer);
  }, [search]);
  const sessions = useQuery({ queryKey: ["log-sessions"], queryFn: () => call("logs.sessions") });
  const status = useQuery({ queryKey: ["log-status"], queryFn: () => call("logs.status"), refetchInterval: 1000 });
  const current = !session || sessions.data?.find(row => row.id === session)?.current;
  const filtered = Boolean(problems || search || modules.length !== logModules.length);
  const matches = useMemo(() => (row: Log) =>
    (!problems || row.level === "ERROR" || row.level === "WARNING") &&
    modules.includes(row.module || "system") &&
    (!search || JSON.stringify(row).toLocaleLowerCase().includes(search.toLocaleLowerCase())),
    [problems, modules, search]);
  const live = useQuery<Log[]>({ queryKey: ["logs"], queryFn: skipToken });
  const page = useQuery({
    queryKey: ["log-page", session, before, problems, modules, querySearch], gcTime: 0,
    queryFn: ({ signal }) => readLogPage({ session_id: session, before_id: before, problems, modules,
      search: querySearch, disk: Boolean(current && filtered) }, signal),
    enabled: search === querySearch,
  });
  const rows = useMemo(() => current && !before
    ? mergeLogPage(page.data?.entries.filter(matches), (live.data || empty).filter(matches))
    : (page.data?.entries || empty).filter(matches), [current, before, page.data, live.data, matches]);
  const firstId = rows[0]?.id ?? 0;
  const hasOlder = page.data?.has_more || Boolean(current && !before &&
    firstId > (page.data?.entries[0]?.id ?? firstId));
  const pagePending = search !== querySearch || page.isPending;
  useLayoutEffect(() => {
    if (element.current && followingRef.current) element.current.scrollTop = element.current.scrollHeight;
  }, [rows.at(-1)?.id, rows.length, expanded, session, before]);
  const perform = async (action: () => Promise<unknown>) => {
    setError(""); setBusy(true);
    try { await action(); } catch (error) { setError(String(error)); } finally { setBusy(false); }
  };
  const resetPage = () => {
    setPageCursors([0]); followingRef.current = true;
    if (element.current) element.current.scrollTop = element.current.scrollHeight;
  };
  const movePage = (direction: -1 | 1) => {
    followingRef.current = true;
    setPageCursors(cursors => direction < 0 ? cursors.slice(0, -1) : [...cursors, firstId]);
  };
  const capture = () => perform(async () => {
    query.setQueryData(["log-status"], await call("logs.capture", { enabled: !status.data?.active }));
  });
  const preference = (fields: { log_to_file?: boolean; log_retention_days?: number }) => perform(async () => {
    await call("settings.patch", { fields });
    await status.refetch();
  });
  const remaining = Math.max(0, Math.ceil((status.data?.expires_at || 0) - Date.now() / 1000));
  const active = Boolean(status.data?.active);
  return <div className="page-scroll log-page">
    <PageHeader title={t("desktop.nav.log")} actions={<>
      <Button disabled={busy} onClick={() => void perform(() => call("logs.export_diagnostics", { session_id: session }))}>
        <Download size={14} />{t("logs.export_diagnostics")}
      </Button>
      <Menu label={t("logs.more")} icon={<MoreHorizontal size={14} />} items={[
        { id: "capture", label: t(active ? "logs.capture_stop" : "logs.capture_start"), disabled: busy, onSelect: () => void capture() },
        { id: "options", label: t("logs.options"), onSelect: () => setOptions(true) },
        { id: "open", label: t("logs.open"), onSelect: () => void perform(() => call("logs.open")) },
        { id: "cleanup", label: t("logs.cleanup"), onSelect: () => setCleanup(true) },
      ]} />
    </>} />
    <div className="log-toolbar">
      <Select label={t("logs.run")} value={session} onChange={value => {setSession(value); resetPage();}}
        options={[{value:"", label:t("logs.current")}, ...(sessions.data || []).filter(row => !row.current).map(row => ({
          value:row.id, label:new Date(Number(row.id.split("-")[0])).toLocaleString(),
        }))]} />
      <Input ref={searchInput} title={shortcutTitle("application_search", t("logs.search"))} aria-label={t("logs.search")}
        placeholder={t("logs.search")} value={search} onChange={event => {setSearch(event.target.value); resetPage();}} />
      <label className="log-problems"><Switch label={t("logs.problems")} checked={problems}
        onChange={value => {setProblems(value); resetPage();}} />{t("logs.problems")}</label>
    </div>
    {active && <p className="muted log-capture" role="status">{t("logs.capture_remaining", {minutes:Math.ceil(remaining/60)})} · {t("logs.capture_hint")}</p>}
    {status.data?.write_failed && <ErrorState message={t("logs.write_failed")} />}
    {(error || page.error || sessions.error) && <ErrorState message={error || String(page.error || sessions.error)} />}
    <div ref={element} className="logs log-entries" role="log" aria-label={t("desktop.nav.log")} aria-busy={pagePending}
      onScroll={event => {const el=event.currentTarget;
        followingRef.current=el.scrollHeight-el.clientHeight-el.scrollTop<=2;}}>
      {rows.map(row => {
        const id=`${row.session_id}:${row.id}`;
        const key=`logs.event.${row.event}`;
        const translated=t(key);
        const label=translated===key ? row.event || row.message : translated;
        const details=row.details || {};
        const reason=typeof details.reason === "string" ? details.reason : "";
        const reasonKey=`logs.reason.${reason}`;
        const result=typeof details.result === "string" ? details.result : "";
        const resultKey=`logs.result.${result}`;
        const trace=details.job_id || details.request_id || details.operation_id;
        const opened=expanded===id;
        return <div key={id} className={`log-entry log-${row.level || "INFO"}`}>
          <Button className="log-entry-summary" variant="ghost" aria-expanded={opened} onClick={() => setExpanded(opened?"":id)}>
            <time>{new Date(row.time*1000).toLocaleTimeString(undefined,{hour12:false})}</time>
            <span className="log-level">{t(`logs.level.${row.level || "INFO"}`)}</span>
            <span className="log-entry-label">{label}{reason && ` · ${t(reasonKey)===reasonKey?reason:t(reasonKey)}`}
              {result && ` · ${t(resultKey)===resultKey?result:t(resultKey)}`}
              {row.event === "logs.activity_summary" && ` · ${t("logs.count", {count: Number(details.count)})}`}
              {details.duration_ms !== undefined && ` · ${String(details.duration_ms)} ms`}
              {details.repeated !== undefined && ` ×${Number(details.repeated)+1}`}</span>
          </Button>
          {opened && <div className="log-entry-detail">
            {row.message && <pre>{row.message}</pre>}
            <pre>{JSON.stringify({event:row.event, module:row.module, source:row.source, ...details},null,2)}</pre>
            {Boolean(trace) && <Button onClick={() => {setSearch(String(trace));setProblems(false);setModules(logModules);resetPage();}}>{t("logs.related")}</Button>}
          </div>}
        </div>;
      })}
      {!pagePending && !rows.length && <p className="muted">{t("logs.empty")}</p>}
    </div>
    <div className="pagination">
      <PageNavigation canGoBack={before > 0 && !pagePending}
        canGoForward={Boolean(firstId && hasOlder && !pagePending)} onMove={movePage}>
        {!pagePending && `${t("logs.count", {count: rows.length})} · `}{t("logs.page", {page: pageCursors.length})}
      </PageNavigation>
    </div>
    <Dialog open={options} onOpenChange={setOptions} title={t("logs.options")}>
      <Field label={t("logs.modules")}><Menu label={t("logs.modules")} items={logModules.map(id=>({id,label:t(`logs.module.${id}`),
        checked:modules.includes(id),onSelect:()=>{resetPage();setModules(modules.includes(id)?modules.filter(item=>item!==id):[...modules,id]);}}))} /></Field>
      <Field label={t("logs.save_file")}><Switch label={t("logs.save_file")} checked={status.data?.log_to_file ?? true}
        disabled={busy} onChange={value=>void preference({log_to_file:value})} /></Field>
      <Field label={t("logs.retention")}><Select label={t("logs.retention")} value={String(status.data?.log_retention_days || 3)}
        onChange={value=>void preference({log_retention_days:Number(value)})}
        options={[3,7,14,30].map(value=>({value:String(value),label:t("logs.days",{count:value})}))} /></Field>
      <p className="muted">{t("logs.capture_hint")}</p>
    </Dialog>
    <Dialog open={cleanup} onOpenChange={setCleanup} title={t("logs.cleanup")} footer={<>
      <Button onClick={()=>setCleanup(false)}>{t("common.cancel")}</Button>
      <Button variant="danger" disabled={busy} onClick={()=>void perform(async()=>{await call("logs.cleanup");setCleanup(false);setSession("");resetPage();await sessions.refetch();})}>{t("common.confirm")}</Button>
    </>}><p>{t("logs.cleanup_confirm")}</p></Dialog>
  </div>;
}
