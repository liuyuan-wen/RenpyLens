// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import Information from "./Information";
import { call, native } from "../api";
import { frontendFailure } from "../logs";
import type { Log } from "../domain";
import messages from "../../../assets/locales/en_US.json";

vi.mock("../api", () => ({call:vi.fn(),native:{open:vi.fn(),window:vi.fn()}}));
afterEach(() => {cleanup();vi.restoreAllMocks();vi.resetAllMocks();});

test("a stable update offered to preview users opens its release page", async () => {
  const client = new QueryClient({defaultOptions:{queries:{retry:false,staleTime:Infinity}}});
  client.setQueryData(["application"], {version:"v2.0.0-preview", messages, settings:{shortcuts:{}}});
  const page = "https://github.com/liuyuan-wen/RenpyLens/releases/tag/v2.0.0";
  vi.mocked(call).mockResolvedValue({available:true,tag_name:"v2.0.0",html_url:page,body:"",published_at:""} as never);
  vi.mocked(native.open).mockResolvedValue(undefined);
  render(<Information page="about"/>, {
    wrapper:({children})=><QueryClientProvider client={client}>{children}</QueryClientProvider>,
  });
  fireEvent.click(screen.getByRole("button",{name:messages["desktop.check_updates"]}));
  expect(call).toHaveBeenCalledWith("updates.check");
  fireEvent.click(await screen.findByRole("button",{name:messages["dialog.update_open_release"]}));
  expect(native.open).toHaveBeenCalledWith(page);
});

const entry=(id:number, extra:Partial<Log>={}):Log=>({id,time:id,message:`Log ${id}`,level:"INFO",module:"system",...extra});
function setup(initial: Log[] = [], saved: Log[] = []) {
  let height=1000;
  const positions=new WeakMap<HTMLElement,number>();
  vi.spyOn(HTMLElement.prototype,"scrollHeight","get").mockImplementation(()=>height);
  vi.spyOn(HTMLElement.prototype,"clientHeight","get").mockReturnValue(200);
  vi.spyOn(HTMLElement.prototype,"scrollTop","get").mockImplementation(function(this:HTMLElement){return positions.get(this)||0;});
  vi.spyOn(HTMLElement.prototype,"scrollTop","set").mockImplementation(function(this:HTMLElement,value:number){positions.set(this,Math.max(0,Math.min(value,height-200)));});
  const client=new QueryClient({defaultOptions:{queries:{retry:false,staleTime:Infinity}}});
  client.setQueryData(["application"],{messages:{...messages,"desktop.nav.log":"运行日志"},settings:{shortcuts:{}}});
  client.setQueryData(["logs"],initial);
  vi.mocked(call).mockImplementation(async(method,params)=>{
    if(method==="logs.query") {
      const { after_id = 0, before_id = 0, limit = 2000 } = (params || {}) as {
        after_id?: number; before_id?: number; limit?: number;
      };
      const matching = saved.filter(row => row.id > after_id && (!before_id || row.id < before_id));
      return {entries:matching.slice(-limit),cursor:matching.at(-1)?.id || 0,session_id:"run",has_more:matching.length > limit} as never;
    }
    if(method==="logs.sessions")return [{id:"run",current:true}] as never;
    if(method==="logs.status")return {active:false,expires_at:0,log_to_file:true,log_retention_days:3} as never;
    return {exported:true} as never;
  });
  const view=render(<Information page="log"/>,{wrapper:({children})=><QueryClientProvider client={client}>{children}</QueryClientProvider>});
  const element=screen.getByRole("log",{name:"运行日志"});
  return {...view,client,element,update:async(rows:Log[],nextHeight=1000)=>{
    height=nextHeight;act(()=>client.setQueryData(["logs"],rows));
    await waitFor(()=>expect(element.textContent).toContain(rows.at(-1)?.message));
  }};
}

test("default log page has a small toolbar and collapses technical details",async()=>{
  const {update}=setup();
  await update([entry(1,{details:{error_code:"INTERNAL",job_id:"job-one"}})]);
  expect(screen.getByRole("button",{name:"Export diagnostics"})).toBeTruthy();
  expect(screen.getByRole("switch",{name:"Problems only"})).toBeTruthy();
  expect(screen.queryByRole("button",{name:"Pause updates"})).toBeNull();
  expect(screen.queryByText(/INTERNAL/)).toBeNull();
  fireEvent.click(screen.getByRole("button",{name:/Log 1/}));
  expect(screen.getByText(/INTERNAL/)).toBeTruthy();
});

test("opening logs fills in startup entries missed by the live subscription", async () => {
  const saved = Array.from({ length: 8 }, (_, index) => entry(index + 1));
  setup(saved.slice(3), saved);

  await screen.findByRole("button", { name: /Log 1$/ });
  expect(screen.getByRole("button", { name: /Log 8$/ })).toBeTruthy();
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Next" }).disabled).toBe(true);
});

test("log pagination moves one page at a time in both directions", async () => {
  const saved = Array.from({ length: 213 }, (_, index) => entry(index + 1));
  setup([], saved);
  const next = screen.getByRole<HTMLButtonElement>("button", { name: "Next" });
  const previous = screen.getByRole<HTMLButtonElement>("button", { name: "Previous" });
  await screen.findByText("Log 213");
  expect(screen.getByText("100 records · Page 1")).toBeTruthy();
  expect(screen.getByText(/Page 1$/)).toBeTruthy();
  expect(previous.disabled).toBe(true);
  expect(next.disabled).toBe(false);

  fireEvent.click(next);
  await screen.findByText("Log 113");
  expect(screen.getByText(/Page 2$/)).toBeTruthy();
  expect(previous.disabled).toBe(false);
  expect(next.disabled).toBe(false);

  fireEvent.click(next);
  await screen.findByRole("button", { name: /Log 1$/ });
  expect(screen.getByText(/Page 3$/)).toBeTruthy();
  expect(next.disabled).toBe(true);
  expect(screen.queryByText("Log 113")).toBeNull();

  fireEvent.click(previous);
  await screen.findByText("Log 113");
  expect(screen.getByText(/Page 2$/)).toBeTruthy();
  expect(screen.queryByText("Log 213")).toBeNull();

  fireEvent.click(previous);
  await screen.findByText("Log 213");
  expect(screen.getByText(/Page 1$/)).toBeTruthy();
  expect(previous.disabled).toBe(true);
});

test("scrolling away from the bottom pauses follow until the reader scrolls back",async()=>{
  const {element,update}=setup();
  await update([entry(1)]);expect(element.scrollTop).toBe(800);
  fireEvent.scroll(element,{target:{scrollTop:300}});
  await update([entry(1),entry(2)],1400);expect(element.scrollTop).toBe(300);
  fireEvent.scroll(element,{target:{scrollTop:1200}});
  await update([entry(2),entry(3)],1600);expect(element.scrollTop).toBe(1400);
});

test("diagnostic export ignores search and problem filters even without core state",async()=>{
  const {update,client}=setup();
  await update([entry(1),entry(2,{message:"Failure",level:"ERROR"})]);
  fireEvent.change(screen.getByRole("textbox",{name:"Search logs"}),{target:{value:"Failure"}});
  fireEvent.click(screen.getByRole("switch",{name:"Problems only"}));
  act(()=>client.setQueryData(["application"],null));
  fireEvent.click(screen.getByRole("button",{name:"Export diagnostics"}));
  await waitFor(()=>expect(call).toHaveBeenCalledWith("logs.export_diagnostics",{session_id:""}));
  expect(vi.mocked(call).mock.calls.some(([name])=>name==="logs.export")).toBe(false);
});

test("related records clear the problems filter and search by task identity",async()=>{
  const {update}=setup();
  await update([entry(1,{level:"ERROR",details:{job_id:"job-one"}})]);
  fireEvent.click(screen.getByRole("switch",{name:"Problems only"}));
  fireEvent.click(screen.getByRole("button",{name:/Log 1/}));
  fireEvent.click(screen.getByRole("button",{name:"Related records"}));
  expect((screen.getByRole("textbox",{name:"Search logs"}) as HTMLInputElement).value).toBe("job-one");
  expect(screen.getByRole("switch",{name:"Problems only"}).getAttribute("aria-checked")).toBe("false");
});

test("search reaches records outside the live buffer",async()=>{
  const {element,update}=setup();await update([entry(2001)]);
  vi.mocked(call).mockImplementation(async(method,params)=>{
    if(method==="logs.query")return {entries:(params as {search?:string})?.search==="Archived"?[entry(1,{message:"Archived operation"})]:[],cursor:1,has_more:false,session_id:"run"} as never;
    return [] as never;
  });
  fireEvent.change(screen.getByRole("textbox",{name:"Search logs"}),{target:{value:"Archived"}});
  await waitFor(()=>expect(element.textContent).toContain("Archived operation"));
  expect(call).toHaveBeenCalledWith("logs.query",expect.objectContaining({disk:true,search:"Archived",limit:100}),
    expect.objectContaining({signal:expect.anything()}));
});

test("temporary capture starts from more and displays its expiry",async()=>{
  const {client}=setup();
  fireEvent.pointerDown(screen.getByRole("button",{name:"More"}),{button:0,ctrlKey:false});
  const item=await screen.findByRole("menuitem",{name:"Record translation details (10 min)"});
  vi.mocked(call).mockResolvedValueOnce({active:true,expires_at:Date.now()/1000+600} as never);
  fireEvent.click(item);
  await waitFor(()=>expect(call).toHaveBeenCalledWith("logs.capture",{enabled:true}));
  act(()=>client.setQueryData(["log-status"],{active:true,expires_at:Date.now()/1000+600}));
  expect(screen.getByRole("status").textContent).toContain("Records dialogue");
});

test("frontend failure metadata contains code locations rather than exception text",()=>{
  const value=frontendFailure({name:"TypeError",stack:"TypeError: private dialogue\n    at render (http://localhost:1420/src/Page.tsx:24:7)"});
  expect(value.error_type).toBe("TypeError");
  expect(value.locations).toEqual([{file:"Page.tsx",line:24,column:7,function:"render"}]);
  expect(JSON.stringify(value.locations)).not.toContain("private");
});
