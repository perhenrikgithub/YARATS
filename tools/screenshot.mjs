// Screenshots of the running site in headless Chrome: to look at a page after changing it.
//
//   node tools/screenshot.mjs [--phone] [--email E] <base url> <out dir> <path=name[@actions]> ...
//
//   --email E    sign in first as E; the password comes from the environment, YARATS_PASSWORD
//   --phone      a phone's screen (390 x 760, touch) instead of a laptop's (1280 x 900)
//   --insecure   accept any certificate (Caddy's own for localhost, in a local compose test)
//   path=name    open base + path, save <out dir>/<name>.png (the whole page, at most 4000 px)
//   @actions     before the shot, "|"-separated: click:<css>, open:<css> (a <details>),
//                log:<js expression> (prints its value); the shot is then the screen only
//
//   YARATS_PASSWORD=demo-yarats-2026 node tools/screenshot.mjs --email anna@example.no \
//     http://127.0.0.1:8001 /tmp/shots "/=home" "/rats/x-rat01/edit=editor@click:#ed-preview"
//
// Chrome: CHROME in the environment, else the usual places on macOS and Linux. Needs Node 22+.
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const args = process.argv.slice(2);
const flag = (name) => { const i = args.indexOf(name); return i < 0 ? null : args.splice(i, 1)[0]; };
const option = (name) => { const i = args.indexOf(name); return i < 0 ? null : args.splice(i, 2)[1]; };
const phone = flag("--phone"), insecure = flag("--insecure"), email = option("--email");
const [base, out, ...shots] = args;
if (!base || !out || !shots.length) { console.error("usage: see the top of tools/screenshot.mjs"); process.exit(2); }

const chrome = [process.env.CHROME, "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"].find((p) => p && existsSync(p));
if (!chrome) { console.error("Chrome not found: set CHROME"); process.exit(2); }
const screen = phone ? { width: 390, height: 760, deviceScaleFactor: 2, mobile: true }
                     : { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false };

mkdirSync(out, { recursive: true });
const profile = mkdtempSync(join(out, ".chrome-"));
const port = 9300 + Math.floor(Math.random() * 500);
const proc = spawn(chrome, ["--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
  "--no-first-run", ...(insecure ? ["--ignore-certificate-errors"] : []), "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let targets = [];
for (let i = 0; i < 50 && !targets.length; i++) {
  try { targets = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).filter((t) => t.type === "page"); }
  catch { await sleep(200); }
}
const ws = new WebSocket(targets[0].webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener("open", r));
let id = 0;
const waits = new Map();
ws.addEventListener("message", (m) => {
  const d = JSON.parse(m.data);
  if (d.id && waits.has(d.id)) { waits.get(d.id)(d); waits.delete(d.id); }
});
const send = (method, params = {}) => new Promise((r) => { const n = ++id; waits.set(n, r); ws.send(JSON.stringify({ id: n, method, params })); });
const run = async (expr) => (await send("Runtime.evaluate", { expression: expr, returnByValue: true })).result?.result?.value;
const go = async (url) => { await send("Page.navigate", { url }); await sleep(1200); };
await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", screen);

if (email) {
  await go(`${base}/login`);
  const type = async (sel, text) => { await run(`document.querySelector(${JSON.stringify(sel)}).focus()`); await send("Input.insertText", { text }); };
  await type("input[name=email]", email);
  await type("input[name=password]", process.env.YARATS_PASSWORD || "");
  await run("document.querySelector('form').requestSubmit()");
  await sleep(1200);
  console.log("signed in:", await run("location.pathname"));
}

for (const s of shots) {
  const eq = s.indexOf("="), path = s.slice(0, eq), rest = s.slice(eq + 1);
  const at = rest.indexOf("@"), name = at < 0 ? rest : rest.slice(0, at), actions = at < 0 ? [] : rest.slice(at + 1).split("|");
  await go(base + path);
  for (const act of actions.filter(Boolean)) {
    const k = act.indexOf(":"), verb = act.slice(0, k), what = act.slice(k + 1);
    if (verb === "log") { console.log("log:", JSON.stringify(await run(what))); continue; }
    if (verb === "open") { await run(`document.querySelector(${JSON.stringify(what)}).open = true`); await sleep(300); continue; }
    const at_ = await run(`(() => { const e = document.querySelector(${JSON.stringify(what)}); if (!e) return null;
      e.scrollIntoView({ block: "center" }); const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()`);
    if (!at_) { console.log("not found:", what); continue; }
    for (const type of ["mousePressed", "mouseReleased"])
      await send("Input.dispatchMouseEvent", { type, x: at_[0], y: at_[1], button: "left", clickCount: 1 });
    await sleep(600);
  }
  const height = actions.length ? screen.height : Math.min(await run("document.documentElement.scrollHeight"), 4000);
  await send("Emulation.setDeviceMetricsOverride", { ...screen, height });
  await sleep(300);
  const shot = await send("Page.captureScreenshot", { format: "png" });
  writeFileSync(join(out, `${name}.png`), Buffer.from(shot.result.data, "base64"));
  await send("Emulation.setDeviceMetricsOverride", screen);
  console.log("saved", join(out, `${name}.png`));
}
ws.close();
const exited = new Promise((r) => proc.on("exit", r));
proc.kill();
await exited;                                              // then Chrome has let go of its profile
rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
process.exit(0);
