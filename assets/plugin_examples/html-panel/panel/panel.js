import { host } from "./vendor/index.js";
await host.followTheme();
async function refresh() {
  const status = document.getElementById("status");
  try {
    const page = await host.texts.query({ limit: 200 });
    const body = document.getElementById("texts");
    body.replaceChildren();
    for (const entry of page.entries) {
      const row = document.createElement("tr");
      for (const value of [entry.source, entry.translation]) {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.append(cell);
      }
      body.append(row);
    }
    status.textContent = `${page.entries.length} / ${page.total}`;
  } catch (error) {
    status.textContent = String(error);
  }
}
document.getElementById("refresh").addEventListener("click", refresh);
await refresh();
