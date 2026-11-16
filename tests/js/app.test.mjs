// Drives yarats/web/static/app.js in jsdom against a fake server and prints a
// snapshot of the page after every step (structure, text, buttons, server calls).
// tests/test_js.py compares it with app.snapshot.txt. Setup once: cd tests/js && npm install
// Usage: node tests/js/app.test.mjs [app.js]   (regenerate: ... > tests/js/app.snapshot.txt)
import { readFileSync } from "node:fs";
import { JSDOM } from "jsdom";

const appPath = process.argv[2] || new URL("../../yarats/web/static/app.js", import.meta.url).pathname;
const src = readFileSync(appPath, "utf8");

function sheet(over = {}) {
  const rows = [1, 2, 3].map((p) => ({ position: p, options: "ABCD", states: ".F..", auto: "B", final: "B",
    source: "scan", reason: "", reason_text: "", correct: true, crop: `/media/S1-00000000_row${p}.jpg` }));
  return { ok: true, sheet_id: "S1", sheet_id_display: "S1S1-S1S1-S", student: { id: "x", name: "Ane Holm", student_no: "515102", team: "1" },
    status: "to_confirm", status_label: "Ready to confirm", status_badge: "info", points: 2, max_points: 3, pending: [],
    needs_confirm: true, scanned_at: "now", overlay: "/media/S1-00000000_overlay.jpg", rows, ...over };
}
const flagged = () => { const s = sheet({ status: "needs_ta", status_label: "Needs TA", status_badge: "warn", pending: [2] });
  s.rows[1] = { ...s.rows[1], final: null, auto: "review", reason: "multiple", reason_text: "More than one mark" }; return s; };
const prog = (missing) => ({ expected: 3, scanned: 3 - missing, needs_ta: 0, to_confirm: 1, done: 0, missing });

function setup(responses) {
  const dom = new JSDOM(`<!doctype html><body><p id="progress"></p><input id="photo" type="file" hidden>
    <div id="status"></div><div id="result"></div><div id="sheet" data-sid="S1"></div></body>`, { runScripts: "outside-only", url: "http://x/" });
  const w = dom.window, calls = [];
  w.fetch = async (url, opts = {}) => {
    const body = opts.body && typeof opts.body === "string" ? opts.body : opts.body ? "[form " + [...opts.body.keys()].join(",") + "]" : "";
    calls.push(`${opts.method || "GET"} ${url} ${body}`);
    const r = responses(url, opts);
    return { status: 200, ok: true, json: async () => JSON.parse(JSON.stringify(r)) };
  };
  w.alert = (m) => calls.push("ALERT " + m);
  w.URL.createObjectURL = () => "blob:x"; w.URL.revokeObjectURL = () => {};
  w.eval(src + "\n;window.__renderSheet = renderSheet; window.__initScan = initScan; window.__initSheet = initSheet;");
  return { w, calls };
}

const tick = () => new Promise((r) => setTimeout(r, 0));
const settle = async () => { for (let i = 0; i < 20; i++) await tick(); };

function snap(w, root) {
  const out = [];
  const rootText = [...root.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent.trim()).join(" ").trim();
  if (rootText) out.push(`"${rootText}"`);
  if (root.className) out.push(`(class ${root.className})`);
  const walk = (el, d) => {
    for (const c of el.children) {
      const t = c.tagName.toLowerCase();
      const own = [...c.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent.trim()).join(" ").trim();
      const attrs = [c.className && `.${c.className}`, c.disabled && "[disabled]", c.getAttribute("for") && `[for=${c.getAttribute("for")}]`,
        c.getAttribute("href") && `[href=${c.getAttribute("href")}]`, c.getAttribute("src") && `[src=${c.getAttribute("src")}]`,
        c.hasAttribute("open") && "[open]"].filter(Boolean).join("");
      out.push("  ".repeat(d) + t + attrs + (own ? ` "${own}"` : ""));
      walk(c, d + 1);
    }
  };
  walk(root, 0);
  if (root.textContent.includes("null") || root.textContent.includes("undefined")) out.push("!! null/undefined in page text");
  return out.join("\n");
}

const find = (w, sel, text) => [...w.document.querySelectorAll(sel)].find((e) => e.textContent.trim() === text);
const steps = [];
const record = (name, w, calls, ...ids) => {
  steps.push(`### ${name}\n` + ids.map((id) => `#${id}\n` + snap(w, w.document.getElementById(id))).join("\n") + "\ncalls: " + calls.splice(0).join(" | "));
};

// ---- sheet page ----
{
  let state = flagged();
  const { w, calls } = setup((url) => {
    if (url.endsWith("/answer")) { state = sheet(); return state; }
    if (url.endsWith("/confirm")) { state = sheet({ status: "done", status_label: "Done", status_badge: "ok", needs_confirm: false, overlay: null,
      rows: sheet().rows.map((r) => ({ ...r, crop: null })) }); return state; }
    return state;
  });
  w.__initSheet(w.document.getElementById("sheet")); await settle();
  record("sheet page: flagged row", w, calls, "sheet");
  find(w, "#sheet .pending button", "C").dispatchEvent(new w.Event("click")); await settle();
  record("sheet page: answered", w, calls, "sheet");
  find(w, "#sheet button", "Confirm").dispatchEvent(new w.Event("click")); await settle();
  record("sheet page: confirmed", w, calls, "sheet");
}
{
  const s = sheet({ status: "not_scanned", status_label: "Not scanned", status_badge: "muted", needs_confirm: false, overlay: null, pending: [],
    rows: sheet().rows.map((r) => ({ ...r, final: null, auto: null, states: null, source: null, crop: null })) });
  const { w, calls } = setup(() => s);
  w.__initSheet(w.document.getElementById("sheet")); await settle();
  record("sheet page: not scanned (enter by hand)", w, calls, "sheet");
}

// ---- scan screen ----
{
  let next = null;            // what POST /api/scan returns next
  let missing = 1;
  const { w, calls } = setup((url, opts) => {
    if (url === "/api/scan") return next;
    if (url === "/api/progress") return prog(missing);
    if (url.endsWith("/answer")) return sheet();
    if (url.endsWith("/confirm")) return { ...sheet({ status: "done", status_label: "Done", status_badge: "ok", needs_confirm: false }), progress: prog(missing) };
    if (url.endsWith("/discard")) return { ...sheet({ status: "not_scanned", status_label: "Not scanned", status_badge: "muted", needs_confirm: false }), progress: prog(missing + 1) };
    return {};
  });
  w.__initScan();
  const input = w.document.getElementById("photo");
  const takePhoto = async () => {
    Object.defineProperty(input, "files", { value: [new w.Blob(["x"], { type: "image/jpeg" })], configurable: true });
    input.dispatchEvent(new w.Event("change")); await settle();
  };
  const ids = ["progress", "status", "result"];

  next = { ...flagged(), progress: prog(1) };
  await takePhoto(); record("scan: flagged row", w, calls, ...ids);
  find(w, "#result .pending button", "Blank").dispatchEvent(new w.Event("click")); await settle();
  record("scan: flagged row answered", w, calls, ...ids);
  find(w, "#result button", "Confirm").dispatchEvent(new w.Event("click")); await settle();
  record("scan: confirmed", w, calls, ...ids);

  missing = 0; next = { ...sheet(), progress: prog(0) };
  await takePhoto(); record("scan: last sheet, ready to confirm", w, calls, ...ids);
  find(w, "#result label", "Retake photo").dispatchEvent(new w.Event("click")); await settle();
  record("scan: retake, camera cancelled", w, calls, ...ids);

  missing = 1; next = { ...sheet(), progress: prog(1) };
  await takePhoto();
  find(w, "#result label", "Confirm and scan next").dispatchEvent(new w.Event("click")); await settle();
  record("scan: confirm and scan next, camera cancelled", w, calls, ...ids);

  next = { ...sheet(), progress: prog(1) };
  await takePhoto();
  find(w, "#result label", "Confirm and scan next").dispatchEvent(new w.Event("click"));
  next = { ...flagged(), progress: prog(1) };
  await takePhoto(); record("scan: confirm and scan next, then the next photo", w, calls, ...ids);

  next = { ok: false, duplicate: true, sheet_id: "S1", student: sheet().student, status: "done", error: "already scanned",
    hint: "Ane Holm's sheet is already in. Replace it with this photo?" };
  await takePhoto(); record("scan: duplicate", w, calls, ...ids);
  next = { ...sheet(), replaced: true, progress: prog(1) };
  find(w, "#result button", "Replace").dispatchEvent(new w.Event("click")); await settle();
  record("scan: replaced", w, calls, ...ids);

  next = { ok: false, error: "sheet QR could not be read", hint: "Hold the phone steady.", ask_sheet_id: true };
  await takePhoto(); record("scan: QR unreadable", w, calls, ...ids);
}

console.log(steps.join("\n\n"));
