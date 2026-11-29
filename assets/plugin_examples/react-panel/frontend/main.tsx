import React, {useState} from "react";
import {createRoot} from "react-dom/client";
import {PluginProvider, DeclarativePanel} from "@renpylens/web-sdk/react";
import {host as runtimeHost, ServiceError} from "@renpylens/web-sdk";
import {createMockHost} from "@renpylens/web-sdk/mock";
import {Button, Field, Input} from "@renpylens/ui";
import "@renpylens/ui/styles.css";
import definition from "./definition.json";
import type {} from "./services";

// The preview supplies the same declared contract; production calls the worker.
const host = import.meta.env.DEV ? createMockHost({definition}) : runtimeHost;
function Measure() {
  const [text,setText] = useState("Hello world"), [result,setResult] = useState("");
  const measure = async () => {
    try {
      const value = import.meta.env.DEV ? {characters:[...text].length,words:text.trim().split(/\s+/).length} :
        await host.services.require("example.react-panel.inspect").call("measure",{text});
      setResult(`${value.characters} characters · ${value.words} words`);
    } catch (error) { setResult(error instanceof ServiceError ? `${error.code}: ${error.message}` : String(error)); }
  };
  return <section><Field label="Text"><Input value={text} onChange={(event)=>setText(event.target.value)} /></Field>
    <Button onClick={()=>void measure()}>Measure in plugin</Button><output>{result}</output></section>;
}
createRoot(document.getElementById("root")!).render(<PluginProvider host={host} definition={definition}>
  <Measure /><DeclarativePanel />
</PluginProvider>);
