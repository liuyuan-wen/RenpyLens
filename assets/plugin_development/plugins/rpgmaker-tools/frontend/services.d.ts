// Generated from plugin.json. Do not edit.
import "@renpylens/web-sdk/services";
declare module "@renpylens/web-sdk/services" {
  interface ServiceParams {
    "renpylens-tools.rpgmaker.control": { "status": {  }; "configure": { "game_id": string; "options": Record<string, unknown> } };
  }
  interface ServiceResults {
    "renpylens-tools.rpgmaker.control": { "status": Record<string, unknown>; "configure": Record<string, unknown> };
  }
  interface ServiceProgress {
    "renpylens-tools.rpgmaker.control": { "status": unknown; "configure": unknown };
  }
  interface ServiceEvents {
  }
}
