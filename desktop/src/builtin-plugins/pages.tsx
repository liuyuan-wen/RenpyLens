import React, { lazy } from "react";
import { Home, LibraryBig, PanelsTopLeft, Network, Languages, Blocks, SlidersHorizontal, ScrollText, Info, Component, ScanText } from "lucide-react";
import { Button, Empty } from "@renpylens/ui";
import type { BuiltinModule } from "../features/registry";
const HomePage = lazy(() => import("../pages/Home"));
const Library = lazy(() => import("../pages/Library"));
const Workbench = lazy(() => import("../pages/Workbench"));
const Settings = lazy(() => import("../pages/Settings"));
const TranslationSettings = lazy(() => import("../pages/TranslationSettings"));
const Services = lazy(() => import("../pages/Services"));
const Plugins = lazy(() => import("../pages/Plugins"));
const Information = lazy(() => import("../pages/Information"));
const Components = lazy(() => import("../pages/Information").then(({ Components }) => ({ default: Components })));
const OcrSettingsSection = lazy(() => import("../features/ocr"));
export const modules: BuiltinModule[] = [
  ({
    id: "home",
    icon: Home,
    page: ({ services }) => (
      <HomePage navigate={(page, options) => void services.navigate(page, options)} />
    ),
  }),
  ({
    id: "library",
    icon: LibraryBig,
    commands: ["games.add", "games.scan_start"],
    page: ({ services }) => (
      <Library
        initialGameId={services.pageGameId}
        navigate={(page) => void services.navigate(page)}
        notify={services.notify}
        registerDrop={services.registerPageDrop}
      />
    ),
  }),
  ({
    id: "workbench",
    icon: PanelsTopLeft,
    page: ({ services }) =>
      services.detached ? (
        <Empty title={services.text("desktop.workbench_detached")}>
          <Button
            onClick={() =>
              void services
                .window("focus_workbench")
                .catch((e) => services.notify(String(e)))
            }
          >
            {services.text("desktop.activate")}
          </Button>
          <Button
            onClick={() =>
              void services
                .window("dock_workbench")
                .catch((e) => services.notify(String(e)))
            }
          >
            {services.text("desktop.dock")}
          </Button>
        </Empty>
      ) : (
        <Workbench registerFlush={services.registerWorkbenchFlush} />
      ),
  }),
  ({
    id: "translation",
    icon: Languages,
    page: ({ services }) => <TranslationSettings tab={services.pageTab} section={services.pageSection} />,
  }),
  ({
    id: "services",
    icon: Network,
    page: ({ services }) => (
      <Services navigate={(page) => void services.navigate(page)} section={services.pageSection} provider={services.pageProvider} />
    ),
  }),
  ({
    id: "ocr",
    icon: ScanText,
    page: ({ services }) => <OcrSettingsSection services={services} />,
    commands: [
      "ocr.start",
      "ocr.control",
      "ocr.status",
      "ocr.models",
      "ocr.vision_models",
      "ocr.preview.input",
      "ocr.preview.status",
      "ocr.preview.process",
      "ocr.preview.recognize",
      "ocr.preview.translate",
      "ocr.preview.cancel",
      "ocr.preview.clear",
    ],
  }),
  ({
    id: "application",
    icon: SlidersHorizontal,
    page: ({ services }) => <Settings page="application" tab={services.pageTab} section={services.pageSection} />,
  }),
  ({
    id: "plugins",
    icon: Blocks,
    page: ({ services }) => <Plugins registerDrop={services.registerPageDrop} notify={services.notify} navigate={services.navigate} flushSaves={services.flush} />,
  }),
  ({
    id: "log",
    icon: ScrollText,
    nav: "bottom",
    page: () => <Information page="log" />,
  }),
  ({
    id: "about",
    icon: Info,
    nav: "bottom",
    page: () => <Information page="about" />,
  }),
  ({
    id: "components",
    icon: Component,
    nav: "hidden",
    page: () => <Components />,
  }),
];
