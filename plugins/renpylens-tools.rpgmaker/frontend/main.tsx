import React from "react";
import { createRoot } from "react-dom/client";
import { host } from "@renpylens/web-sdk";
import { GameToolsSettings } from "@renpylens-tools/settings-ui";
import type {} from "./services";
import definition from "./definition.json";

const service = host.services.require("renpylens-tools.rpgmaker.control");
createRoot(document.getElementById("root")!).render(
  <GameToolsSettings definition={definition} service={service} />,
);
