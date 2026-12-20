// The tRAT scratchcard (yarats/web/static/scratch.js) in jsdom against a fake server:
// two taps to scratch, the server's answer (right, wrong, another phone first), a
// dropped connection, and another phone's scratch arriving while a letter is chosen.
// Run by tests/test_js.py; by hand: node tests/js/scratch.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { JSDOM } from "jsdom";

const src = readFileSync(new URL("../../yarats/web/static/scratch.js", import.meta.url), "utf8");

const q = (n, over = {}) => ({ n, letters: "ABCD", seen: 0, scratched: [], found: false, point: false, counts: true,
  ...over });
const open = (over = {}) => ({ team: "4", title: "RAT 3", state: "open", points: 0, max: 3,
  questions: [q(1), q(2), q(3)], ...over });

function setup(card, server) {
  const dom = new JSDOM(`<!doctype html><body>
    <header><div id="timer" hidden></div><div id="score"></div></header><p id="message" hidden></p><p id="net" hidden></p>
    <main id="card" data-poll="3600"></main><div id="toast" hidden></div>
    <script type="application/json" id="data">${JSON.stringify(card)}</script></body>`,
  { runScripts: "outside-only", url: "http://x/t/TOKEN", pretendToBeVisual: true });
  const w = dom.window, calls = [];
  w.fetch = async (url, opts = {}) => {
    calls.push(`${opts.method || "GET"} ${url}${opts.body ? " " + opts.body : ""}`);
    const out = await server(url, opts);
    return { status: 200, ok: true, json: async () => JSON.parse(JSON.stringify(out)) };
  };
  w.eval(src);
  return { w, calls };
}

const settle = async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setTimeout(r, 0)); };
const button = (w, n, letter) => [...w.document.querySelectorAll(`#q${n} .letter`)]
  .find((b) => b.querySelector(".l").textContent === letter);
const toast = (w) => w.document.getElementById("toast").textContent;

// before the TA opens it: no card, it waits
{
  const { w } = setup({ team: "4", title: "RAT 3", state: "waiting", points: 0, max: 3 }, async () => ({}));
  assert.match(w.document.getElementById("card").textContent, /hasn't started yet/);
  assert.equal(w.document.querySelectorAll(".letter").length, 0);
  w.close();
}

// one tap chooses, the second scratches; the server says whether it was right
{
  const { w, calls } = setup(open(), async (url, opts) => {
    const { question, letter, seen } = JSON.parse(opts.body);
    assert.deepEqual([question, letter, seen], [2, "C", 0]);
    return { result: "right", card: open({ points: 1, questions: [q(1), q(2, { seen: 1, found: true, point: true,
      scratched: [{ letter: "C", right: true }] }), q(3)] }) };
  });
  assert.equal(w.document.querySelectorAll(".letter").length, 12);
  button(w, 2, "C").click();
  assert.equal(calls.length, 0);                                     // chosen, not sent
  assert.ok(button(w, 2, "C").classList.contains("armed"));
  assert.match(button(w, 2, "C").textContent, /Tap again/);
  button(w, 2, "C").click();
  assert.ok(button(w, 2, "C").classList.contains("pending"));        // checking: not shown as right yet
  assert.ok(button(w, 1, "A").disabled);                             // one scratch at a time
  await settle();
  assert.equal(calls.length, 1);
  assert.ok(button(w, 2, "C").classList.contains("right"));
  assert.ok(button(w, 2, "A").disabled);                             // the question is done
  assert.match(toast(w), /C is right: 1 point/);
  assert.match(w.document.getElementById("score").textContent, /1 of 3/);
  w.close();
}

// another phone scratched first: the card is shown as it is now
{
  const { w } = setup(open(), async () => ({ result: "stale", card: open({ questions: [q(1, { seen: 1,
    scratched: [{ letter: "D", right: false }] }), q(2), q(3)] }) }));
  button(w, 1, "B").click(); button(w, 1, "B").click();
  await settle();
  assert.match(toast(w), /Another phone scratched question 1 first/);
  assert.ok(button(w, 1, "D").classList.contains("wrong"));
  assert.ok(!button(w, 1, "B").disabled && !button(w, 1, "B").classList.contains("wrong"));   // B wasn't scratched
  w.close();
}

// no connection: the same scratch is sent again until an answer comes
{
  let tries = 0;
  const { w, calls } = setup(open(), async () => {
    if (++tries === 1) throw new Error("offline");
    return { result: "wrong", card: open({ questions: [q(1), q(2), q(3, { seen: 1,
      scratched: [{ letter: "A", right: false }] })] }) };
  });
  button(w, 3, "A").click(); button(w, 3, "A").click();
  await settle();
  assert.match(w.document.getElementById("net").textContent, /No connection/);
  await new Promise((r) => setTimeout(r, 2200));
  await settle();
  assert.equal(calls.length, 2);
  assert.equal(calls[0], calls[1]);                                  // the same scratch, the same `seen`
  assert.ok(w.document.getElementById("net").hidden);
  assert.match(toast(w), /Not A/);
  w.close();
}

// a chosen letter is dropped when another phone's scratch on that question arrives
{
  const { w } = setup(open(), async () => open({ questions: [q(1, { seen: 1,
    scratched: [{ letter: "C", right: false }] }), q(2), q(3)] }));
  button(w, 1, "B").click();
  assert.ok(button(w, 1, "B").classList.contains("armed"));
  w.document.dispatchEvent(new w.Event("visibilitychange"));        // poll now
  await settle();
  assert.ok(!button(w, 1, "B").classList.contains("armed"));
  assert.ok(button(w, 1, "C").classList.contains("wrong"));
  w.close();
}

// a poll sends the card's version; "same" keeps the card (a chosen letter stays chosen) and
// only moves the time left; a new version brings the new card
{
  let reply = { v: "v1", same: true, left: 30 };
  const { w, calls } = setup(open({ v: "v1", left: 90 }), async () => reply);
  button(w, 2, "B").click();
  w.document.dispatchEvent(new w.Event("visibilitychange"));        // poll now
  await settle();
  assert.equal(calls[0], "GET /t/TOKEN/card?v=v1");
  assert.ok(button(w, 2, "B").classList.contains("armed"));         // not re-drawn
  assert.equal(w.document.getElementById("timer").textContent, "00:30");
  reply = open({ v: "v2", left: 30, questions: [q(1), q(2, { seen: 1, scratched: [{ letter: "D", right: false }] }),
    q(3)] });
  w.document.dispatchEvent(new w.Event("visibilitychange"));
  await settle();
  assert.ok(button(w, 2, "D").classList.contains("wrong"));         // the other phone's scratch
  assert.ok(!button(w, 2, "B").classList.contains("armed"));        // so the choice is dropped
  w.document.dispatchEvent(new w.Event("visibilitychange"));
  await settle();
  assert.equal(calls.at(-1), "GET /t/TOKEN/card?v=v2");
  w.close();
}

// the last question found: the score is saved, the tab may be closed
{
  const { w } = setup(open({ points: 2, questions: [q(1, { found: true, point: true, seen: 1 }),
    q(2, { found: true, point: true, seen: 1 }), q(3)] }), async () => ({ result: "right",
    card: open({ points: 3, questions: [1, 2, 3].map((n) => q(n, { found: true, point: true, seen: 1,
      scratched: [{ letter: "A", right: true }] })) }) }));
  button(w, 3, "A").click(); button(w, 3, "A").click();
  await settle();
  const done = w.document.querySelector(".finished").textContent;
  assert.match(done, /Nice job, Team 4!/);
  assert.match(done, /You got 3 of 3 points/);
  assert.match(done, /saved\. You may close this tab now/);
  assert.equal(w.document.querySelectorAll(".letter").length, 0);
  w.close();
}

// closed by the TA, or cancelled
{
  const { w } = setup({ team: "4", title: "RAT 3", state: "closed", points: 2, max: 3 }, async () => ({}));
  assert.match(w.document.querySelector(".finished").textContent, /closed\.You got 2 of 3 points/);
  w.close();
  const d = setup({ team: "4", title: "RAT 3", state: "closed", done: true, points: 3, max: 3 }, async () => ({}));
  assert.match(d.w.document.querySelector(".finished").textContent, /Nice job, Team 4!You got 3 of 3 points/);
  d.w.close();                                    // done, then closed by itself: still the team's "Nice job"
  const c = setup({ team: "4", title: "RAT 3", state: "cancelled", points: 0, max: 3 }, async () => ({}));
  assert.match(c.w.document.getElementById("card").textContent, /cancelled.*iRAT score counts/);
  c.w.close();
}

// the staff's message: shown in every state; a new one flashes and buzzes, a cleared one goes
{
  const msg = (text, at) => ({ message: { text, at } });
  let next = { team: "4", title: "RAT 3", state: "waiting", points: 0, max: 3, v: "2",
               ...msg("5 minutes left", "2026-12-20T11:40:00+00:00") };
  const { w } = setup({ team: "4", title: "RAT 3", state: "waiting", points: 0, max: 3, v: "1",
                        ...msg("Starting soon", "2026-12-20T11:30:00+00:00") }, async () => next);
  const buzz = [];
  Object.defineProperty(w.navigator, "vibrate", { value: (p) => buzz.push(p), configurable: true });
  const el = w.document.getElementById("message");
  assert.equal(el.hidden, false);
  assert.match(el.textContent, /Starting soon/);
  assert.ok(!el.classList.contains("new") && buzz.length === 0);     // there when the page opened: not new
  w.document.dispatchEvent(new w.Event("visibilitychange"));
  await settle();
  assert.match(el.textContent, /5 minutes left/);
  assert.ok(el.classList.contains("new") && buzz.length === 1);
  next = { ...next, v: "3", state: "open", questions: [q(1)] };       // the card changes, the message doesn't
  w.document.dispatchEvent(new w.Event("visibilitychange"));
  await settle();
  assert.equal(buzz.length, 1);
  next = { team: "4", title: "RAT 3", state: "open", points: 0, max: 3, v: "4", questions: [q(1)] };
  w.document.dispatchEvent(new w.Event("visibilitychange"));
  await settle();
  assert.equal(el.hidden, true);
  w.close();
  const none = setup(open(), async () => ({}));
  assert.equal(none.w.document.getElementById("message").hidden, true);
  none.w.close();
  const tricky = setup(open(msg("<b>hi</b>", "2026-12-20T11:30:00+00:00")), async () => ({}));
  assert.equal(tricky.w.document.querySelector("#message .text").textContent, "<b>hi</b>");   // text, never HTML
  tricky.w.close();
}

// a time limit: the phone counts down, stays at 00:00, and has none without a limit
{
  const { w } = setup(open({ left: 90 }), async () => open({ left: 0 }));
  const timer = w.document.getElementById("timer");
  assert.equal(timer.hidden, false);
  assert.equal(timer.textContent, "01:30");
  assert.ok(!timer.classList.contains("up"));
  w.close();
  const up = setup(open({ left: 0 }), async () => ({}));
  const t2 = up.w.document.getElementById("timer");
  assert.equal(t2.textContent, "00:00");
  assert.ok(t2.classList.contains("up"));
  up.w.close();
  const none = setup(open(), async () => ({}));
  assert.equal(none.w.document.getElementById("timer").hidden, true);
  none.w.close();
}

console.log("scratch.js: ok");
