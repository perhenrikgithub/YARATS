// The tRAT scratchcard on a team's phone (scratch.py, docs/website.md).
//
// The phone never knows the answers: a letter shows as right or wrong only when the
// server has saved the scratch and says so. Tapping a letter arms it ("Tap again to
// scratch"); the second tap sends it. With the scratch goes `seen`, how many scratches
// the phone knew of on that question: if another phone came first, the server
// refuses it and the phone shows the card as it is now. A scratch that gets no answer
// (a dropped connection) is sent again, unchanged, until one comes; the server
// recognises a repeat. The card is fetched every few seconds, so every phone on the
// team shows the others' scratches; the fetch sends the card's version (`v`), and when
// nothing changed the server says only that ("same", and the seconds left), which is
// most fetches and saves the server building the card. With a time limit, the card says how many seconds
// are left (`left`); the phone counts down from it, and stays at 00:00 once it is
// reached (the tRAT may close by itself then, or when the TA closes it). The staff may
// send the phones a line ("5 minutes left", `message`); it shows under the header in
// every state, and when a new one arrives the bar flashes and the phone buzzes (where
// the browser lets it).
"use strict";

(() => {
  const root = document.getElementById("card");
  const scoreEl = document.getElementById("score");
  const netEl = document.getElementById("net");
  const toastEl = document.getElementById("toast");
  const timerEl = document.getElementById("timer");
  const messageEl = document.getElementById("message");
  const base = location.pathname.replace(/\/+$/, "");
  const POLL = (Number(root.dataset.poll) || 3) * 1000;
  const ARMED_MS = 4000;

  let card = JSON.parse(document.getElementById("data").textContent);
  let armed = null;          // {n, letter, seen}: tapped once
  let armTimer = null;
  let pending = null;        // {n, letter, seen}: sent, no answer yet
  let toastTimer = null;
  let deadline = null;       // when the time is up, by this phone's clock (null: no time limit)
  let messageAt = null;      // when the message this phone shows was sent (null: none)
  let started = false;       // drawn once: a message arriving after that is new

  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (k === "class") el.className = v;
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) {
      if (kid === null || kid === undefined || kid === false) continue;
      el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }

  function toast(text, kind) {
    toastEl.textContent = text;
    toastEl.className = "toast " + (kind || "");
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toastEl.hidden = true; }, 4500);
  }

  function network(problem) {
    netEl.hidden = !problem;
    netEl.textContent = problem || "";
  }

  // ---- the time left ------------------------------------------------------------------
  const two = (n) => String(n).padStart(2, "0");

  function syncTimer() {
    if (card.state !== "open" || typeof card.left !== "number") deadline = null;
    else {
      const next = Date.now() + card.left * 1000;
      if (deadline === null || Math.abs(next - deadline) > 2000) deadline = next;   // no jitter from the network
    }
    tickTimer();
  }

  function tickTimer() {
    if (!timerEl) return;
    timerEl.hidden = deadline === null;
    if (deadline === null) return;
    const s = Math.max(0, Math.ceil((deadline - Date.now()) / 1000)), h = Math.floor(s / 3600);
    timerEl.textContent = (h ? `${h}:${two(Math.floor(s / 60) % 60)}` : two(Math.floor(s / 60))) + `:${two(s % 60)}`;
    timerEl.classList.toggle("low", s > 0 && s <= 60);
    timerEl.classList.toggle("up", s === 0);
  }

  // ---- the staff's message ------------------------------------------------------------
  function showMessage() {
    if (!messageEl) return;
    const m = card.message;
    if (!m) { messageEl.hidden = true; messageEl.textContent = ""; messageAt = null; return; }
    if (m.at === messageAt && !messageEl.hidden) return;
    messageAt = m.at;
    const t = new Date(m.at);
    messageEl.textContent = "";
    messageEl.append(h("i", { class: "fa-solid fa-bullhorn", "aria-hidden": "true" }),
      h("span", { class: "text" }, m.text),
      isNaN(t) ? null : h("small", null, `${two(t.getHours())}:${two(t.getMinutes())}`));
    messageEl.hidden = false;
    if (!started) return;
    messageEl.classList.remove("new");
    void messageEl.offsetWidth;                   // restart the flash
    messageEl.classList.add("new");
    if (navigator.vibrate) navigator.vibrate([200, 100, 200]);
  }

  // ---- drawing ---------------------------------------------------------------------
  function render() {
    showMessage();
    scoreEl.textContent = "";
    if (card.state === "open" || card.state === "closed") {
      scoreEl.append(h("b", null, card.points), h("span", null, ` of ${card.max}`),
                     h("small", null, card.state === "open" ? "points so far" : "points"));
    }
    root.textContent = "";
    if (card.state === "waiting") {
      root.append(h("section", { class: "waiting" },
        h("i", { class: "fa-solid fa-hourglass-half", "aria-hidden": "true" }),
        h("p", null, h("b", null, "The tRAT hasn't started yet.")),
        h("p", null, "This page opens the card by itself when the TA starts it. Keep it open.")));
      return;
    }
    if (card.state === "cancelled") {
      root.append(h("section", { class: "waiting" },
        h("i", { class: "fa-solid fa-ban", "aria-hidden": "true" }),
        h("p", null, h("b", null, "The tRAT is cancelled.")),
        h("p", null, "It doesn't count: your iRAT score counts for it instead."),
        h("p", null, "You may close this tab now.")));
      return;
    }
    const left = card.state === "open" ? card.questions.filter((q) => !q.found).length : 0;
    if (card.state === "closed" || !left) {
      root.append(finished());
      return;
    }
    root.append(h("p", { class: "hint" },
      "Agree on an answer, then tap its letter twice: once to choose it, once to scratch it."));
    for (const q of card.questions) root.append(question(q));
  }

  // every question answered (`done`; the tRAT may have closed since), or the TA closed
  // the tRAT: the score is saved on the server
  function finished() {
    const all = card.done || card.state === "open";
    return h("section", { class: "finished" },
      h("i", { class: "fa-solid " + (all ? "fa-trophy" : "fa-flag-checkered"), "aria-hidden": "true" }),
      h("h2", null, all ? `Nice job, Team ${card.team}!` : "The tRAT is closed."),
      h("p", { class: "big" }, "You got ", h("b", null, `${card.points} of ${card.max}`),
        card.max === 1 ? " point." : " points."),
      h("p", null, "Your score is saved. You may close this tab now."));
  }

  function question(q) {
    const scratched = new Map(q.scratched.map((s) => [s.letter, s.right]));
    const row = h("section", { class: "q" + (q.found ? " found" : ""), id: `q${q.n}` });
    const status = q.found ? (q.point ? "1 point" : "0 points: not the first scratch")
                           : q.scratched.length ? "Try again" : "";
    row.append(h("div", { class: "qhead" }, h("span", { class: "num" }, q.n),
      h("span", { class: "qstatus" + (q.found ? (q.point ? " good" : " meh") : "") },
        status, q.counts ? null : " (doesn't count)")));
    const letters = h("div", { class: "letters", style: `--n: ${q.letters.length}` });
    for (const letter of q.letters) {
      const done = scratched.has(letter);
      const isPending = pending && pending.n === q.n && pending.letter === letter;
      const isArmed = armed && armed.n === q.n && armed.letter === letter;
      let cls = "letter", label = letter, aria = `Question ${q.n}, ${letter}`;
      if (done) {
        cls += scratched.get(letter) ? " right" : " wrong";
        aria += scratched.get(letter) ? ": right" : ": wrong";
      } else if (isPending) { cls += " pending"; aria += ": checking"; }
      else if (isArmed) { cls += " armed"; aria += ": tap again to scratch"; }
      const disabled = done || q.found || (pending && !isPending);
      const btn = h("button", { class: cls, type: "button", "aria-label": aria, disabled: disabled,
                                onclick: () => tap(q, letter) },
        h("span", { class: "l" }, label),
        done ? h("i", { class: "fa-solid " + (scratched.get(letter) ? "fa-star" : "fa-xmark"),
                         "aria-hidden": "true" }) : null,
        isPending ? h("i", { class: "fa-solid fa-spinner fa-spin", "aria-hidden": "true" }) : null,
        isArmed ? h("small", null, "Tap again") : null);
      letters.append(btn);
    }
    row.append(letters);
    return row;
  }

  // ---- scratching -------------------------------------------------------------------
  function tap(q, letter) {
    if (pending) return;
    if (armed && armed.n === q.n && armed.letter === letter) {
      clearTimeout(armTimer);
      armed = null;
      pending = { n: q.n, letter, seen: q.seen };
      render();
      send();
      return;
    }
    armed = { n: q.n, letter, seen: q.seen };
    clearTimeout(armTimer);
    armTimer = setTimeout(() => { armed = null; render(); }, ARMED_MS);
    render();
  }

  async function send() {
    const p = pending;
    try {
      const r = await fetch(base + "/scratch", {
        method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ question: p.n, letter: p.letter, seen: p.seen }), cache: "no-store" });
      if (r.status === 404) { location.reload(); return; }
      if (!r.ok) throw new Error(String(r.status));
      const out = await r.json();
      network("");
      pending = null;
      card = out.card;
      render();
      syncTimer();
      say(out.result, p);
    } catch (e) {
      network("No connection. Trying again… (your scratch is kept)");
      setTimeout(() => { if (pending === p) send(); }, 2000);
    }
  }

  function say(result, p) {
    const q = (card.questions || []).find((x) => x.n === p.n);
    if (result === "right") toast(q && q.point ? `★ ${p.letter} is right: 1 point!` : `★ ${p.letter} is right.`, "good");
    else if (result === "wrong") toast(`✗ Not ${p.letter}. Talk it over and try again.`, "bad");
    else if (result === "stale") toast(`Another phone scratched question ${p.n} first. Here is the card as it is now.`, "info");
    else if (result === "found") toast(`Question ${p.n} is answered already.`, "info");
    else if (result === "closed") toast("The tRAT is closed: no more scratches.", "info");
    // "repeat": the scratch was saved before, its answer got lost on the way; the card shows it
    const el = document.getElementById(`q${p.n}`);
    if (el && el.scrollIntoView && result === "stale") el.scrollIntoView({ block: "center", behavior: "smooth" });
  }

  // ---- keeping up with the other phones ---------------------------------------------
  async function poll() {
    if (pending || document.hidden) return;
    try {
      const url = base + "/card" + (card.v ? "?v=" + encodeURIComponent(card.v) : "");
      const r = await fetch(url, { headers: { Accept: "application/json" }, cache: "no-store" });
      if (r.status === 404) { location.reload(); return; }
      if (!r.ok) throw new Error(String(r.status));
      const next = await r.json();
      network("");
      if (pending) return;
      if (next.same && next.v === card.v) {   // nothing new on the card; the time left may have moved
        card.left = next.left;
        syncTimer();
        return;
      }
      const same = JSON.stringify({ ...next, left: undefined }) === JSON.stringify({ ...card, left: undefined });
      card.left = next.left;
      if (!same) {
        card = next;
        if (armed) {                         // another phone scratched that question: choose again
          const q = (card.questions || []).find((x) => x.n === armed.n);
          if (!q || q.seen !== armed.seen) armed = null;
        }
        render();
      }
      syncTimer();
    } catch (e) {
      network("No connection. The card may be out of date.");
    }
  }

  render();
  started = true;
  syncTimer();
  setInterval(poll, POLL);
  setInterval(tickTimer, 1000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
})();
