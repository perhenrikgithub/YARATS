// The RAT editor (yarats/web/static/editor.js) in jsdom against a fake server: the
// preview (KaTeX, **bold**, *italic*, `code`), autosave, adding and moving questions,
// options and the correct one, and a save that someone else's came before.
// Run by tests/test_js.py; by hand: node tests/js/editor.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { JSDOM } from "jsdom";

const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");
const desk = read("../../yarats/web/static/desk.js");
const katex = read("../../yarats/web/static/katex/katex.min.js");
const editor = read("../../yarats/web/static/editor.js");
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

const doc = () => ({ id: "r1", revision: 3, state: "draft", number: 4, topic: "", date: "", editable: true, locked: "",
  title: "RAT 4", updated: null, updated_by: null, problems: [{ q: 1, field: "correct", text: "No correct option marked" }],
  questions: [{ id: "q01", text: "", note: "", correct: null, options: [..."abcd"].map((id) => ({ id, text: "" })) }] });

function setup(start = doc(), reply = null) {
  const dom = new JSDOM(`<!doctype html><head><meta name="csrf" content="T0KEN"></head><body>
    <h2 id="ed-title"></h2><span id="ed-status"></span><span id="ed-count"></span><ol id="ed-nav"></ol>
    <div id="ed-problems"></div><div id="editor"></div></body>`, { runScripts: "outside-only", url: "http://x/rats/r1/edit" });
  const w = dom.window, puts = [];
  w.fetch = async (url, opts = {}) => {
    assert.equal(opts.headers["X-CSRF-Token"], "T0KEN");
    const body = JSON.parse(opts.body);
    puts.push({ url, ...body });
    const out = reply ? reply(body, url) : { ...body, id: "r1", revision: body.revision + 1, problems: [], changes: [] };
    return { status: 200, ok: true, json: async () => out };
  };
  w.confirm = () => true;
  w.eval(katex);
  // one eval: in a page the two <script>s share their top-level names, separate strict evals don't
  w.eval(desk + "\n" + editor.replace('"use strict";', "") + "\n;window.__init = initEditor; window.__render = renderText;");
  const ed = w.__init(w.document.getElementById("editor"), start, { questions: 20, min_options: 2, max_options: 5 });
  const $ = (s) => w.document.querySelector(s);
  const $$ = (s) => [...w.document.querySelectorAll(s)];
  const type = (el, value) => { el.value = value; el.dispatchEvent(new w.Event("input", { bubbles: true })); };
  return { w, ed, $, $$, type, puts };
}

// ---- the preview
{
  const { w } = setup();
  const r = w.__render("**Bold** *it* `a_b` and $\\frac{1}{2}$, cost \\$5");
  assert.match(r.html, /<b>Bold<\/b> <i>it<\/i> <code>a_b<\/code>/);
  assert.match(r.html, /class="katex"/);
  assert.match(r.html, /cost \$5$/);
  assert.equal(r.errors.length, 0);
  const bad = w.__render("Broken $\\frac{1}{$ here");
  assert.equal(bad.errors.length, 1);
  assert.match(bad.html, /class="texerr"/);
  assert.equal(w.__render("Unclosed $x").html, "Unclosed $x");          // stays text until it is closed
}

// ---- the sample sheets: a question too long to print is named, with a link to it
{
  const { w, ed, $ } = setup();
  $("#editor").insertAdjacentHTML("beforebegin", '<button id="pv"></button><div id="ed-latex"></div>');
  w.fetch = async () => ({ ok: true, status: 200, json: async () => ({ ok: true, length: "1 page", url: "/x.pdf",
    too_long: [1], too_long_text: "Question 1 is too long to print" }) });
  await ed.preview($("#pv"));
  assert.match($("#ed-latex .latexerr").textContent, /Question 1 is too long to print\. The sheets can't be built/);
  assert.equal($("#ed-latex a").getAttribute("href"), "#q-q01");
}

// ---- typing, autosave, structure
{
  const { w, ed, $, $$, type, puts } = setup();
  assert.equal($("#ed-count").textContent, "1 / 20");
  assert.ok(!$("#editor").textContent.includes("null"), "no stray null");
  assert.match($("#ed-problems").textContent, /No correct option marked/);
  type($('[data-field="q:q01:text"]'), "If $R = 2$ then");
  assert.match($('[data-field="q:q01:text"]').parentElement.querySelector(".preview").innerHTML, /katex/);
  type($('[data-field="q:q01:o:a"]'), "4");
  $$("input[type=radio]")[1].dispatchEvent(new w.Event("change"));     // b is correct
  await wait(900);
  assert.equal(puts.length, 1, "one save for the burst of changes");
  assert.equal(puts[0].revision, 3);
  assert.equal(puts[0].questions[0].text, "If $R = 2$ then");
  assert.equal(puts[0].questions[0].correct, "b");
  assert.match($("#ed-status").textContent, /Saved/);
  assert.match($("#ed-problems").textContent, /No problems/);           // the server's answer replaces them

  $(".addq").click();                                                   // a second question, focused
  assert.equal($$(".edq").length, 2);
  assert.equal(w.document.activeElement.dataset.field, "q:q02:text");
  type($('[data-field="q:q02:text"]'), "Second");
  assert.equal($('[aria-label="Move up"]'), null, "no moving: every sheet is shuffled");
  ed.doc.questions.reverse(); ed.render();                              // (the order the tests below expect)
  $$(".edq")[1].querySelector(".edopts > .btn").click();                // a fifth option, then no more
  assert.equal(ed.doc.questions[1].options.length, 5);
  assert.equal($$(".edq")[1].querySelector(".edopts > .btn"), null);
  await wait(900);
  assert.equal(puts.length, 2);
  assert.equal(puts[1].revision, 4);
  assert.deepEqual(puts[1].questions.map((q) => q.id), ["q02", "q01"]);
  $$('[aria-label="Delete the question"]')[0].click();
  assert.deepEqual(ed.doc.questions.map((q) => q.id), ["q01"]);
  assert.ok($('[aria-label="Delete the question"]').disabled, "the last question stays");
}

// ---- someone else saved first
{
  const { $, type, puts } = setup(doc(), () => ({ ok: false, error: "conflict", revision: 9,
    hint: "Kari saved this RAT after you opened it." }));
  type($('[data-field="topic"]'), "Transport");
  assert.equal($("#ed-title").textContent, "RAT 4 · Transport");
  await wait(900);
  assert.equal(puts.length, 1);
  assert.match($("#editor").textContent, /Not saved\. Kari saved/);
  type($('[data-field="topic"]'), "Transport layer");
  await wait(900);
  assert.equal(puts.length, 1, "no more saves after a conflict");
}

// ---- read-only
{
  const { $, $$ } = setup({ ...doc(), editable: false, locked: "Only the course's admins change its RATs." });
  assert.ok($$("textarea, input").every((i) => i.disabled));
  assert.equal($(".addq"), null);
}
// ---- the sheets are built: text fixes only, and the scoring
{
  const opts = [..."abcd"].map((id) => ({ id, text: id.toUpperCase() }));
  const fixDoc = { ...doc(), mode: "fix", answered: true, problems: [],
    questions: [{ id: "q01", text: "Which?", note: "", correct: "a", accepted: [], counts: true, scoring_reason: "", options: opts }],
    changes: [{ at: "2027-02-10T10:00:00+00:00", who: "Kari", summary: "Question 1: the text", old: "Whch?", new: "Which?",
      reason: null, kind: "text" }, { at: "2027-02-10T09:00:00+00:00", who: "Kari", summary: "Question 2: the text",
      old: "How many hosts can an IPv4 subnet with prefix /24 address? Leave out the network and broadcast addresses.",
      new: "How many hosts can an IPv4 subnet with prefix /24 address? Leave out the network and broadcast addresses, and the router.",
      reason: null, kind: "text" }] };
  const after = { ...fixDoc, revision: 5,
    questions: [{ ...fixDoc.questions[0], accepted: ["a", "b"], scoring_reason: "B too" }],
    changes: [{ at: "2027-02-11T10:00:00+00:00", who: "Kari", summary: "Question 1: scoring", old: "“A” gives the point",
      new: "“A” and “B” give the point", reason: "B too", kind: "scoring" }, ...fixDoc.changes] };
  const impact = { changed: 3, students: 20, before: 61, after: 64, max_before: 10, max_after: 10, hand_scores: 0 };
  const reply = (body, url) => !url.endsWith("/scoring") ? { ...body, revision: body.revision + 1, problems: [], changes: fixDoc.changes }
    : body.dry_run ? { ok: true, impact } : { ok: true, impact, doc: after };
  const { w, ed, $, $$, puts } = setup(fixDoc, reply);
  const confirms = [];
  w.confirm = (m) => { confirms.push(m); return true; };
  assert.match($(".fixnote").textContent, /The sheets are built/);
  assert.equal($(".fixnote form"), null, "answers are in: no Edit the questions");
  assert.equal($('[aria-label="Move up"]'), null);
  assert.equal($(".addq"), null);
  assert.ok($$("input[type=radio]").every((r) => r.disabled));
  assert.ok(!$('[data-field="q:q01:text"]').disabled, "text can still be fixed");
  assert.match($("#ed-changes").textContent, /Whch\?.*Which\?/);
  const long = $$("#ed-changes .diff")[1];                                // a change at the end of a long text
  assert.equal(long.querySelector("ins").textContent, ", and the router");
  assert.equal(long.querySelector("del"), null);
  assert.equal(long.textContent, "… out the network and broadcast addresses, and the router.");
  $$(".edq button").find((b) => b.textContent.includes("Scoring")).click();
  assert.ok($(".scoring"));
  $$(".scoring .scorebox input")[1].click();                               // B gives the point too
  $(".scoring textarea").value = "B too";
  $$(".scoring button").find((b) => b.textContent.startsWith("Save")).click();
  await wait(50);
  assert.deepEqual(puts.map((p) => [p.url, p.dry_run]), [["/api/rats/r1/scoring", true], ["/api/rats/r1/scoring", false]]);
  assert.deepEqual(puts[1].accepted, ["a", "b"]);
  assert.equal(puts[1].reason, "B too");
  assert.match(confirms[0], /3 of 20 .*61 % now, 64 % after/s);
  assert.equal($(".scoring"), null, "the panel closes");
  assert.match($(".edq .badge").textContent, /2 options give the point/);
  assert.equal(ed.revision, 5);
  assert.match($("#ed-changes").textContent, /Why: B too/);
}
console.log("editor.test.mjs: ok");
