// The review screen (yarats/web/static/desk.js) in jsdom against a fake server:
// rendering, the keyboard (A-E, 0, arrows, Enter), and accept -> next sheet.
// Run by tests/test_js.py; by hand: node tests/js/desk.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { JSDOM } from "jsdom";

const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");
const src = read("../../yarats/web/static/desk.js");

const row = (p, over = {}) => ({ position: p, options: "ABCD", states: ".F..", auto: "B", final: "B", source: "scan",
  reason: "", reason_text: "", correct: true, crop: `/media/S1-00000000_row${p}.jpg`, ...over });
const sheet = (over = {}) => ({ ok: true, sheet_id: "S1", sheet_id_display: "S1S1-S1S1-S",
  student: { id: "x", name: "Ane Holm", student_no: "1", team: "4" }, status: "needs_ta", status_label: "Flagged",
  status_badge: "warn", section: "flagged", from_pdf: true, blank: false, no_sheet: null, points: 1, max_points: 4,
  pending: [2, 4], needs_accept: true, overlay: "/media/S1-00000000_overlay.jpg", image: "/media/S1-00000000.jpg",
  rows: [row(1), row(2, { auto: "review", final: null, reason: "multiple", reason_text: "More than one mark" }), row(3),
    row(4, { auto: "review", final: null, states: "....", reason: "empty", reason_text: "No answer found" })], ...over });

function setup(page, { flagged = "1", left = "3", skip = true } = {}) {
  const dom = new JSDOM(`<!doctype html><head><meta name="csrf" content="T0KEN"></head><body>${skip ? '<a id="skip" href="/review/S2">Skip</a>' : ""}
    <div id="review" data-sid="S1" data-rat="R1" data-flagged="${flagged}" data-left="${left}"></div></body>`,
  { runScripts: "outside-only", url: "http://x/review/S1" });
  const w = dom.window, calls = [];
  let state = page;
  w.fetch = async (url, opts = {}) => {
    calls.push(`${opts.method || "GET"} ${url}${opts.body ? " " + opts.body : ""}`);
    if (opts.method === "POST") assert.equal(opts.headers["X-CSRF-Token"], "T0KEN");     // every POST carries it
    if (url.endsWith("/answer")) {
      const { position, value } = JSON.parse(opts.body);
      const rows = state.rows.map((r) => (r.position === position ? { ...r, final: value, source: "ta" } : r));
      const pending = rows.filter((r) => r.final === null).map((r) => r.position);
      state = { ...state, rows, pending, status: pending.length ? "needs_ta" : "to_confirm" };
    } else if (url.endsWith("/accept")) state = { ...state, status: "done", needs_accept: false };
    return { status: 200, ok: true, json: async () => JSON.parse(JSON.stringify(state)) };
  };
  w.alert = (m) => calls.push("ALERT " + m);
  const nav = [];
  w.eval(src + "\n;window.__initReview = initReview;");
  const review = w.__initReview(w.document.getElementById("review"));
  review.go = (u) => nav.push(u);                 // record instead of navigating
  return { w, calls, nav, review };
}

const settle = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setTimeout(r, 0)); };
const key = (w, k) => w.document.dispatchEvent(new w.KeyboardEvent("keydown", { key: k, bubbles: true }));
const text = (w, sel) => w.document.querySelector(sel)?.textContent.trim();
const cur = (w) => text(w, ".rrow.cur .rhead b");

// a flagged sheet: the first open row is current; accept waits for every open row
{
  const { w, calls, nav } = setup(sheet());
  await settle();
  assert.equal(text(w, ".side h2"), "Ane Holm");
  assert.equal(w.document.querySelectorAll(".rrow").length, 4);
  assert.equal(w.document.querySelectorAll(".rrow.flagged").length, 2);
  assert.equal(w.document.querySelectorAll(".rrow.flagged .crop").length, 2);
  assert.equal(cur(w), "2");
  assert.match(text(w, "#accept"), /Answer 2 open rows first/);
  assert.ok(w.document.getElementById("accept").disabled);
  assert.equal(w.document.querySelector(".picture img").getAttribute("src"), "/media/S1-00000000_overlay.jpg");

  key(w, "c"); await settle();                                   // answer row 2, move on to the next open row (4)
  assert.equal(calls.at(-1), 'POST /api/sheet/S1/answer {"position":2,"value":"C"}');
  assert.equal(cur(w), "4");
  key(w, "e"); await settle();                                   // row 4 has no E: ignored
  assert.equal(calls.filter((c) => c.includes("/answer")).length, 1);
  key(w, "0"); await settle();                                   // blank
  assert.equal(calls.at(-1), 'POST /api/sheet/S1/answer {"position":4,"value":"blank"}');
  assert.equal(text(w, "#accept"), "Accept and next sheet");
  key(w, "ArrowUp"); await settle();                             // up/down move between flagged rows
  assert.equal(cur(w), "2");

  key(w, "Enter"); await settle();
  assert.equal(calls.at(-1), "POST /api/sheet/S1/accept");
  assert.deepEqual(nav, ["/rats/R1/review?after=S1"]);

  w.document.querySelector(".tabs2 .tab:not(.on)").dispatchEvent(new w.Event("click")); await settle();
  assert.equal(w.document.querySelector(".picture img").getAttribute("src"), "/media/S1-00000000.jpg");
}

// the last flagged sheet: "Accept", then back to the list via /review
{
  const { w } = setup(sheet(), { left: "1", skip: false });
  await settle();
  assert.match(text(w, "#accept"), /first/);
  key(w, "a"); await settle(); key(w, "b"); await settle();
  assert.equal(text(w, "#accept"), "Accept");
}

// a clean sheet opened from the list: no queue, the button goes back to the sheets
{
  const clean = sheet({ status: "done", status_label: "Clean", status_badge: "ok", section: "clean", pending: [],
    needs_accept: false, rows: [row(1), row(2), row(3), row(4)] });
  const { w, calls, nav } = setup(clean, { flagged: "0", left: "3", skip: false });
  await settle();
  assert.equal(text(w, "#accept"), "Back to the sheets");
  key(w, "Enter"); await settle();
  assert.ok(!calls.some((c) => c.includes("/accept")));
  assert.deepEqual(nav, ["/rats/R1"]);
}

// a blank sheet says why it scores 0
{
  const blank = sheet({ status: "done", status_label: "Blank", section: "blank", blank: true, pending: [], needs_accept: false,
    rows: [1, 2, 3, 4].map((p) => row(p, { auto: "blank", final: "blank", states: "...." })) });
  const { w } = setup(blank, { flagged: "0" });
  await settle();
  assert.match(text(w, ".note"), /Blank sheet/);
}

console.log("desk.js review: ok");
