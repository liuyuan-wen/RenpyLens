// Generated from plugin.json. Do not edit.
import "@renpylens/web-sdk/services";
declare module "@renpylens/web-sdk/services" {
  interface ServiceParams {
    "example.react-panel.inspect": { "measure": { "text": string } };
  }
  interface ServiceResults {
    "example.react-panel.inspect": { "measure": { "characters": number; "words": number } };
  }
  interface ServiceProgress {
    "example.react-panel.inspect": { "measure": unknown };
  }
  interface ServiceEvents {
  }
}
