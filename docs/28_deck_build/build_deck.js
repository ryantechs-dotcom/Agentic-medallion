// Build the final-presentation deck (v2) with pptxgenjs.
//
//   NODE_PATH=<dir containing pptxgenjs> node build_deck.js [--theme slate|ink|dark]
//       [--sample] [--out file.pptx]
//
// --sample builds only the three theme-sampler slides. Numbers come from the repo (results/
// metrics.json, configs/*.yaml, corpus manifest, eval/p2 ground truth), never typed by hand,
// except the few counts that live only in the decision log or tracker (cited in the notes).
"use strict";
const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");

// apply_theme.js comes from the pptx skill; PPTX_SKILL_DIR is the folder that holds scripts/.
const SKILL = process.env.PPTX_SKILL_DIR;
if (!SKILL) throw new Error("set PPTX_SKILL_DIR (see docs/28_deck_build/README.md)");
const { applyTheme } = require(SKILL + "/scripts/apply_theme.js");

const REPO = path.resolve(__dirname, "..", "..");
const args = process.argv.slice(2);
const argVal = (flag, dflt) => {
  const i = args.indexOf(flag);
  return i >= 0 ? args[i + 1] : dflt;
};
const THEME_KEY = argVal("--theme", "slate");
const SAMPLE = args.includes("--sample");
// --additions builds only the v4 additions (tokenomics, other models, scale, cost detail),
// for Slides > Import slides into the v3 deck.
const ADDITIONS = args.includes("--additions");
const OUT = argVal("--out", ADDITIONS
  ? path.join(__dirname, "out", "28_deck_v4_additions.pptx")
  : path.join(__dirname, "out", `28_deck_v2_${THEME_KEY}.pptx`));

// ---------------------------------------------------------------- themes
// Scheme slots: dk1 text, lt1 slide background, dk2 title-slide surface, lt2 card fill,
// accent1 highlight, accent2-4 bronze/silver/gold, accent5 alert, accent6 muted text.
const THEMES = {
  slate: {
    name: "Slate and Amber",
    colors: {
      dk1: "1B2A3A", lt1: "F1F3F6", dk2: "1B2A3A", lt2: "FFFFFF",
      accent1: "E8A33D", accent2: "C47A3A", accent3: "8F9BA8", accent4: "D4AF37",
      accent5: "C0392B", accent6: "5F6B7A", hlink: "1B2A3A", folHlink: "5F6B7A",
    },
    hex: { highlight: "E8A33D", comparator: "B9C2CC", grid: "D9DEE5", axis: "5F6B7A",
      label: "1B2A3A" },
    dark: false,
    onAccentIsText: true, // amber fill takes ink text
  },
  ink: {
    name: "Ink and Medallion",
    colors: {
      dk1: "1B2A3A", lt1: "FFFFFF", dk2: "142130", lt2: "EEF1F5",
      accent1: "1B2A3A", accent2: "B0753C", accent3: "8C96A0", accent4: "C9A227",
      accent5: "C0392B", accent6: "5F6B7A", hlink: "1B2A3A", folHlink: "5F6B7A",
    },
    hex: { highlight: "1B2A3A", comparator: "C5CCD4", grid: "E3E7EC", axis: "5F6B7A",
      label: "1B2A3A" },
    dark: false,
    onAccentIsText: false,
  },
  dark: {
    name: "Dark Executive",
    colors: {
      dk1: "F3F4F6", lt1: "141A22", dk2: "0B0F14", lt2: "222B36",
      accent1: "F2A93B", accent2: "D08A4E", accent3: "B4BDC7", accent4: "D9B648",
      accent5: "F0605D", accent6: "9AA3AF", hlink: "F2A93B", folHlink: "9AA3AF",
    },
    hex: { highlight: "F2A93B", comparator: "4A5563", grid: "2A3340", axis: "9AA3AF",
      label: "F3F4F6" },
    dark: true,
    onAccentIsText: false,
  },
};
const THEME = THEMES[THEME_KEY];
if (!THEME) throw new Error(`unknown theme ${THEME_KEY}`);
THEME.headFontFace = "Cambria";
THEME.bodyFontFace = "Calibri";

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5 in, same as v1
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "Can AI read the manual, and check it against the data?";
pres.author = "ADSP 32018 team";
const C = pres.SchemeColor;

// Semantic roles -> scheme slots.
const R = {
  bg: C.background1,
  text: C.text1,
  muted: C.accent6,
  card: C.background2,
  surface: C.text2,
  onSurface: THEME.dark ? C.text1 : C.background1,
  accent: C.accent1,
  onAccent: THEME.onAccentIsText ? C.text1 : C.background1,
  bronze: C.accent2,
  silver: C.accent3,
  gold: C.accent4,
  alert: C.accent5,
};
const LAYER = { bronze: R.bronze, silver: R.silver, gold: R.gold };
const P_LAYER = { P1: "bronze", P2: "silver", P3: "gold" };

const W = 13.333;
const M = 0.6; // side margin
const CW = W - 2 * M; // content width

// ---------------------------------------------------------------- data from the repo
const readText = (p) => fs.readFileSync(path.join(REPO, p), "utf8");
const readJson = (p) => JSON.parse(readText(p));

// Minimal reader for two-level YAML: value of `key` inside top-level `section`.
function yamlVal(text, section, key) {
  const block = text.split(/^(?=\S)/m).find((b) => b.startsWith(`${section}:`));
  const m = block && block.match(new RegExp(`^\\s+${key}:\\s*([^#\\s]+)`, "m"));
  if (!m) throw new Error(`yaml: ${section}.${key} not found`);
  return m[1].replace(/^"|"$/g, "");
}
const BASE = readText("configs/base.yaml");
const CFG = {
  k: Number(yamlVal(BASE, "retrieval", "k")),
  rrfK: Number(yamlVal(BASE, "retrieval", "rrf_k")),
  candidates: Number(yamlVal(BASE, "retrieval", "candidates")),
  maxQueries: Number(yamlVal(BASE, "verify", "max_queries")),
  maxRows: Number(yamlVal(BASE, "verify", "max_rows")),
  sqlTimeout: Number(yamlVal(BASE, "verify", "timeout_s")),
  embed: yamlVal(BASE, "retrieval", "embedding_model").split("/").pop(),
  model: yamlVal(BASE, "generation", "model"),
};
const P2CFG = readText("configs/p2.yaml");
const p2num = (re) => {
  const m = P2CFG.match(re);
  if (!m) throw new Error(`p2.yaml: ${re} not found`);
  return Number(m[1]);
};
const P2 = {
  singleSteps: p2num(/single:\s*\n\s+max_steps:\s*(\d+)/),
  retrieverSteps: p2num(/retriever_max_steps:\s*(\d+)/),
  verifierSteps: p2num(/verifier_max_steps:\s*(\d+)/),
  revisions: p2num(/revision_rounds:\s*(\d+)/),
};
const CORPUS = readJson("corpus/corpus_v1.manifest.json");
const N_PASSAGES = 1325; // D21 table: structure chunks of corpus_v1 (not stored in a file)
const N_DEV = 77; // P1 dev split size (D23 dev run)
const PROFILE = { tables: 105, columns: 1335 }; // tracker #7 note (profile reproduced)

// P1 numbers: mean and range over the test repeats, from the summary built by
// scripts/p1_results_table.py (it refuses mixed commits, dirty or incomplete runs).
const SUMMARY_DIR = "results/2026-11-27_p1_test_summary";
const SUM = readJson(`${SUMMARY_DIR}/summary.json`);
const COND = { c1: "c1_closed_book", c2: "c2_long_context", c3: "c3_rag", c4: "c4_rag_verify" };
const stat3 = (c, key) => {
  const m = SUM.conditions[COND[c]].metrics[key];
  if (!m) throw new Error(`summary.json: ${COND[c]}.${key} not found`);
  return m;
};
const N_REP = Math.min(...Object.values(COND).map((k) => SUM.conditions[k].n_repeats));
const f3 = (v) => v.toFixed(3);
const fmt = (n) => Math.round(n).toLocaleString("en-US");
// Headline comparison is answerable accuracy: C2 skips the unanswerable questions, so its
// overall score covers fewer questions than C1/C3/C4. Overall is shown for reference only.
const acc = (c) => stat3(c, "answerable_accuracy").mean;
const accAll = (c) => stat3(c, "accuracy").mean;
const qacc = (c, q) => stat3(c, `accuracy_qtype_${q}`).mean;
const needAcc = (c) => stat3(c, "accuracy_needs_data_yes").mean;
const ratio = (key) => stat3("c4", key).mean / stat3("c3", key).mean;
const N_TEST = stat3("c4", "n").mean;
const N_ANS = stat3("c4", "answerable_n").mean;
const N_C2 = stat3("c2", "n").mean;
const SPREAD = Object.fromEntries(Object.keys(COND).map((c) => {
  const m = stat3(c, "answerable_accuracy");
  return [c, m.max - m.min];
}));
const MAX_SPREAD = Object.entries(SPREAD).sort((a, b) => b[1] - a[1])[0]; // [cond, spread]
const MEAN_OF = `mean of ${N_REP} test repeats`;

// P2 draft ground truth rows used for the worked example.
function parseCsv(text) {
  const rows = [];
  let row = [];
  let cur = "";
  let q = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (q) {
      if (ch === "\"" && text[i + 1] === "\"") { cur += "\""; i++; }
      else if (ch === "\"") q = false;
      else cur += ch;
    } else if (ch === "\"") q = true;
    else if (ch === ",") { row.push(cur); cur = ""; }
    else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(cur); rows.push(row); row = []; cur = "";
    } else cur += ch;
  }
  if (cur || row.length) { row.push(cur); rows.push(row); }
  const [head, ...body] = rows.filter((r) => r.length > 1);
  return body.map((r) => Object.fromEntries(head.map((h, i) => [h, r[i]])));
}
const GT = parseCsv(readText("eval/p2/p2_ground_truth_draft.csv"));
const gt = (id) => {
  const r = GT.find((x) => x.gt_id === id);
  if (!r) throw new Error(`ground truth ${id} not found`);
  return r;
};

// ---------------------------------------------------------------- layouts
const KICKER = { x: M, y: 0.42, w: CW, h: 0.3 };
const TITLE = { x: M, y: 0.72, w: CW, h: 1.1 };
const SOURCE = { x: M, y: 6.93, w: 11.2, h: 0.3 };

pres.defineSlideMaster({
  title: "TITLE",
  background: { color: R.surface },
  objects: [
    { placeholder: { options: {
      name: "title", type: "title", x: 0.8, y: 1.75, w: 8.3, h: 2.4, fontSize: 44, bold: true,
      color: R.onSurface, valign: "top", align: "left", margin: 0,
    }, text: "" } },
    { placeholder: { options: {
      name: "body", type: "body", x: 0.8, y: 3.65, w: 7.6, h: 1.0, fontSize: 18,
      color: R.onSurface, valign: "top", align: "left", margin: 0,
    }, text: "" } },
  ],
});

pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: R.bg },
  objects: [
    { placeholder: { options: {
      name: "kicker", type: "body", ...KICKER, fontSize: 11, bold: true, charSpacing: 2,
      color: R.muted, valign: "top", align: "left", margin: 0,
    }, text: "" } },
    { placeholder: { options: {
      name: "title", type: "title", ...TITLE, fontSize: 30, bold: true, color: R.text,
      valign: "top", align: "left", margin: 0,
    }, text: "" } },
    { placeholder: { options: {
      name: "source", type: "body", ...SOURCE, fontSize: 10, color: R.muted, valign: "top",
      align: "left", margin: 0,
    }, text: "" } },
  ],
  slideNumber: { x: W - M - 0.6, y: 6.93, w: 0.6, h: 0.3, fontSize: 10, color: R.muted,
    align: "right", margin: 0 },
});

// ---------------------------------------------------------------- drawing helpers
let shapeId = 0;
const nm = (base) => `${base}-${++shapeId}`;
const NONE = { type: "none" };

function contentSlide(section, kicker, title, source) {
  const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: section });
  s.addText(kicker.toUpperCase(), { placeholder: "kicker" });
  s.addText(title, { placeholder: "title" });
  if (source) s.addText(source, { placeholder: "source" });
  return s;
}

function label(s, text, x, y, w, color = R.muted, align = "left") {
  s.addText(text.toUpperCase(), {
    x, y, w, h: 0.28, fontSize: 10.5, bold: true, charSpacing: 1.5, color, margin: 0,
    align, valign: "top", isTextBox: true, objectName: nm("label"),
  });
}

function text(s, t, x, y, w, h, o = {}) {
  s.addText(t, { x, y, w, h, fontSize: 14, color: R.text, margin: 0, valign: "top",
    isTextBox: true, objectName: nm(o.name || "text"), ...o });
}

// Card with a bold heading line and an optional sub line.
function box(s, { x, y, w, h, head, sub, fill = R.card, color = R.text, subColor = R.muted,
  headSize = 15, subSize = 13, line, align = "left", valign = "middle", name = "box" }) {
  const runs = [{ text: head, options: { bold: true, fontSize: headSize, color,
    breakLine: Boolean(sub) } }];
  if (sub) runs.push({ text: sub, options: { fontSize: subSize, color: subColor } });
  s.addText(runs, {
    shape: pres.shapes.RECTANGLE, x, y, w, h, fill: { color: fill },
    line: line ? { color: line, width: 1 } : NONE,
    margin: 12, valign, align, isTextBox: true, paraSpaceAfter: 2, objectName: nm(name),
  });
}

// Layer "highlighter": a light tint of the layer color with a thin outline in full color.
function layerTint(s, layer, x, y, w, h, name) {
  s.addShape(pres.shapes.RECTANGLE, {
    x, y, w, h, fill: { color: LAYER[layer], transparency: 78 },
    line: { color: LAYER[layer], width: 1.25 }, objectName: nm(name || `tint-${layer}`),
  });
}

function dot(s, x, y, d, color) {
  s.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color }, line: NONE,
    objectName: nm("dot") });
}

function node(s, n, x, y, color = R.text, onColor = R.bg, d = 0.36) {
  dot(s, x, y, d, color);
  s.addText(String(n), { x, y, w: d, h: d, fontSize: 12, bold: true, color: onColor,
    align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: nm("node") });
}

// Straight arrow (or plain segment) from (x1, y1) to (x2, y2).
function arrow(s, x1, y1, x2, y2, { color = R.muted, width = 1.25, head = true } = {}) {
  s.addShape(pres.shapes.LINE, {
    x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.abs(x2 - x1) || 0.001,
    h: Math.abs(y2 - y1) || 0.001, flipV: (y2 < y1) !== (x2 < x1), flipH: x2 < x1,
    line: { color, width, ...(head ? { endArrowType: "triangle" } : {}) },
    objectName: nm("arrow"),
  });
}

function pill(s, t, x, y, w, color = R.muted, fill = R.card) {
  s.addText(t, {
    shape: pres.shapes.ROUNDED_RECTANGLE, rectRadius: 0.17, x, y, w, h: 0.34,
    fill: { color: fill }, line: { color, width: 0.75 }, fontSize: 11, color,
    align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: nm("pill"),
  });
}

// P1/P2/P3 chip in its layer's highlight.
function pChip(s, p, x, y, d = 0.62) {
  layerTint(s, P_LAYER[p], x, y, d, d, `chip-${p}`);
  s.addText(p, { x, y, w: d, h: d, fontSize: 15, bold: true, color: R.text, align: "center",
    valign: "middle", margin: 0, isTextBox: true, objectName: nm(`chip-${p}-t`) });
}

// Dashed panel for work a teammate still owes.
function pending(s, { x, y, w, h, title, items }) {
  s.addShape(pres.shapes.RECTANGLE, { x, y, w, h, fill: { color: R.card },
    line: { color: R.muted, width: 1, dashType: "dash" }, objectName: nm("pending") });
  label(s, title, x + 0.25, y + 0.22, w - 0.5, R.muted);
  s.addText(items.map((t, i) => ({ text: t, options: { bullet: { indent: 14 },
    breakLine: i < items.length - 1 } })), {
    x: x + 0.25, y: y + 0.58, w: w - 0.5, h: h - 0.75, fontSize: 14, color: R.text,
    margin: 0, valign: "top", paraSpaceAfter: 6, isTextBox: true, objectName: nm("todo"),
  });
}

function stat(s, num, lab, x, y, w, numSize = 36) {
  s.addText([
    { text: num, options: { fontSize: numSize, bold: true, color: R.text, breakLine: true,
      fontFace: THEME.headFontFace } },
    { text: lab, options: { fontSize: 12, color: R.muted } },
  ], { x, y, w, h: 1.15, margin: 0, valign: "top", isTextBox: true, objectName: nm("stat") });
}

const GRID = THEME.hex.grid;
const TCELL = [0.02, 0.08, 0.02, 0.08]; // table cell margins are inches (text boxes: points)
const cell = (t, o = {}) => ({ text: t, options: {
  border: [NONE, NONE, { pt: 0.75, color: GRID }, NONE], color: R.text, valign: "middle",
  ...o } });

// Medallion slabs used on the title and closing slides.
function layerSlabs(s) {
  const layers = [
    { key: "gold", name: "Gold", sub: "one team\u2019s rules", w: 1.9 },
    { key: "silver", name: "Silver", sub: "the shared standard", w: 2.75 },
    { key: "bronze", name: "Bronze", sub: "the original records", w: 3.6 },
  ];
  const right = W - 0.8;
  layers.forEach((l, i) => {
    const y = 3.05 + i * 0.98;
    s.addShape(pres.shapes.RECTANGLE, { x: right - l.w, y, w: l.w, h: 0.8,
      fill: { color: LAYER[l.key], transparency: 88 }, line: { color: LAYER[l.key],
        width: 1.25 }, objectName: `slab-${l.key}` });
    s.addText([
      { text: l.name, options: { bold: true, fontSize: 14, color: LAYER[l.key],
        breakLine: true } },
      { text: l.sub, options: { fontSize: 11 } },
    ], {
      x: right - l.w, y, w: l.w, h: 0.8, color: R.onSurface, margin: 10, valign: "middle",
      align: "left", isTextBox: true, objectName: `slab-label-${l.key}`,
    });
  });
}

// ---------------------------------------------------------------- 1. title
function slideTitle() {
  const s = pres.addSlide({ masterName: "TITLE", sectionTitle: "Opening" });
  s.addText("ADSP 32018  \u00b7  NLP AND AGENTIC AI  \u00b7  FINAL PROJECT", {
    x: 0.8, y: 1.2, w: 8, h: 0.3, fontSize: 12, bold: true, charSpacing: 2,
    color: R.onSurface, transparency: 35, margin: 0, isTextBox: true, objectName: "kicker",
  });
  s.addText("Can AI read the manual, and check it against the data?", { placeholder: "title" });
  s.addText("Retrieval and agents for building clean Bronze, Silver and Gold data layers on "
    + "messy hospital records", { placeholder: "body", transparency: 20 });
  s.addText("Ryan  \u00b7  Skylar  \u00b7  Jack  \u00b7  Nikhil        December 2026", {
    x: 0.8, y: 5.95, w: 7.5, h: 0.35, fontSize: 13, color: R.onSurface, transparency: 35,
    margin: 0, isTextBox: true, objectName: "team",
  });
  layerSlabs(s);
  s.addNotes("Speaker: Nikhil (about 0:45). Opening: the problem and the team. The title is "
    + "the research question in plain words: can retrieval (RAG) and agents read the "
    + "documentation AND verify it against the data, to help build Bronze/Silver/Gold layers? "
    + "TODO Nikhil: confirm full names for the team line. Source: docs/PROJECT_CONTEXT.md.");
}

// ---------------------------------------------------------------- 2. answer up front
function slideSummary() {
  const s = contentSlide("Opening", "Executive summary  \u00b7  Nikhil",
    "Reading the manual helped a little; checking it against the data helped most",
    `Source: ${SUMMARY_DIR}/summary.json (accuracy on the ${N_ANS} answerable test `
    + `questions, ${MEAN_OF})`);
  const xQ = 1.55;
  const wQ = 4.7;
  const xF = 6.6;
  const wF = 4.75;
  const xS = 11.6;
  label(s, "The question", xQ, 2.05, wQ);
  label(s, "What we found", xF, 2.05, wF);
  label(s, "Status", xS, 2.05, 1.1);
  const rows = [
    { p: "P1", q: "Does giving the model the manual (RAG), and letting it query the data, "
      + "make its answers more accurate?",
    f: [
      { text: `${f3(acc("c1"))}  \u2192  ${f3(acc("c3"))}  \u2192  ${f3(acc("c4"))}`,
        options: { fontSize: 22, bold: true, color: R.text, breakLine: true,
          fontFace: THEME.headFontFace } },
      { text: `mean of ${N_REP} repeats: memory \u2192 + manual \u2192 + data check`,
        options: { fontSize: 13, color: R.muted } },
    ], done: true },
    { p: "P2", q: "Can agents map each hospital column to the shared standard, and is one "
      + "agent or a team of three better?",
    f: [{ text: "Both agent designs are built (#14, #15); test runs pending (#18)",
      options: { fontSize: 15, color: R.muted } }], done: false },
    { p: "P3", q: "Can an AI sort the conflicts it finds, so each one reaches the right "
      + "human reviewer?",
    f: [{ text: "Conflict candidates collected while mapping; classification pending (#20)",
      options: { fontSize: 15, color: R.muted } }], done: false },
  ];
  rows.forEach((r, i) => {
    const y = 2.45 + i * 1.38;
    pChip(s, r.p, M, y + 0.2);
    text(s, r.q, xQ, y + 0.12, wQ, 0.95, { fontSize: 15, valign: "middle" });
    s.addText(r.f, { x: xF, y: y + 0.12, w: wF, h: 0.95, margin: 0, valign: "middle",
      isTextBox: true, objectName: nm("finding") });
    pill(s, r.done ? "Result" : "Pending", xS, y + 0.42, 1.1,
      r.done ? R.text : R.muted, r.done ? R.accent : R.card);
    if (i < rows.length - 1) {
      s.addShape(pres.shapes.LINE, { x: M, y: y + 1.24, w: CW, h: 0,
        line: { color: GRID, width: 0.75 }, objectName: nm("rule") });
    }
  });
  s.addNotes("Speaker: Nikhil (about 0:45). Answer first. P1: on the test split "
    + `(${MEAN_OF}), accuracy on the ${N_ANS} answerable questions was ${f3(acc("c1"))} from memory only, ${f3(acc("c3"))} with retrieved `
    + `documentation (RAG, C3) and ${f3(acc("c4"))} when the model could also query the data `
    + "(C4). P2 and P3 results are pending: update this slide when #18 and #20 land. Numbers "
    + "come from the run folders' metrics.json.");
}

// ---------------------------------------------------------------- 3. the problem
function slideProblem() {
  const s = contentSlide("The problem", "The problem  \u00b7  Nikhil",
    "Every messy database comes with a manual, and the two drift apart",
    "Source: docs/PROJECT_CONTEXT.md (research framing)");
  // Left: data vs manual.
  s.addText([
    { text: "The data", options: { bold: true, fontSize: 16, breakLine: true } },
    { text: "what was actually recorded", options: { fontSize: 12, color: R.muted } },
  ], { shape: pres.shapes.CAN, x: M + 0.1, y: 2.25, w: 2.3, h: 2.35, fill: { color: R.card },
    line: { color: R.muted, width: 1 }, color: R.text, align: "center", valign: "middle",
    margin: 8, isTextBox: true, objectName: "icon-data" });
  s.addText([
    { text: "The manual", options: { bold: true, fontSize: 16, breakLine: true } },
    { text: "what it is supposed to mean", options: { fontSize: 12, color: R.muted } },
  ], { shape: pres.shapes.FLOWCHART_DOCUMENT, x: 4.05, y: 2.25, w: 2.3, h: 2.35,
    fill: { color: R.card }, line: { color: R.muted, width: 1 }, color: R.text,
    align: "center", valign: "middle", margin: 8, isTextBox: true,
    objectName: "icon-manual" });
  s.addText("\u2260", { x: 3.0, y: 2.95, w: 1.0, h: 0.9, fontSize: 40, bold: true,
    color: R.alert, align: "center", valign: "middle", margin: 0, isTextBox: true,
    objectName: "neq" });
  s.addText("Can an AI read the manual and check it against the data, before anyone builds "
    + "reports on top of it?", {
    shape: pres.shapes.RECTANGLE, x: M, y: 5.05, w: 5.75, h: 1.35, fill: { color: R.accent },
    line: NONE, fontSize: 17, bold: true, color: R.onAccent, margin: 16, valign: "middle",
    isTextBox: true, objectName: "question" });
  // Right: symptoms.
  const xR = 7.15;
  const wR = W - M - xR;
  label(s, "What a messy system of record looks like", xR, 2.1, wR);
  const items = [
    ["Overloaded tables", "One table holds many kinds of facts, told apart only by codes."],
    ["Scattered documentation", "The rules live in codebooks, specs and release notes, "
      + "not in the data itself."],
    ["Codes that change meaning", "The same field or ID can mean different things across "
      + "releases."],
  ];
  items.forEach(([h, d], i) => {
    const y = 2.55 + i * 1.3;
    node(s, i + 1, xR, y + 0.04);
    s.addText([
      { text: h, options: { bold: true, fontSize: 16, color: R.text, breakLine: true } },
      { text: d, options: { fontSize: 14, color: R.text } },
    ], { x: xR + 0.55, y, w: wR - 0.55, h: 1.1, margin: 0, valign: "top", isTextBox: true,
      paraSpaceAfter: 3, objectName: nm("symptom") });
  });
  s.addNotes("Speaker: Nikhil (about 1:00). Many organizations have a system of record "
    + "that is badly structured: overloaded tables, logic that only makes sense if you read "
    + "scattered documentation, and codes that changed meaning over time "
    + "(docs/PROJECT_CONTEXT.md). Our question: can an LLM retrieve that documentation AND "
    + "verify it against the actual data, instead of relying on either alone? Example of an "
    + "overloaded table: MIMIC chartevents, where every charted measurement shares one "
    + "table and is told apart by an item code.");
}

// ---------------------------------------------------------------- 4. datasets
function slideDatasets() {
  const s = contentSlide("The problem", "The problem  \u00b7  Nikhil, with Jack",
    "Our test bed: one hospital\u2019s records, the same records in a shared standard, and a "
    + "national survey",
    "Source: docs/PROJECT_CONTEXT.md; tracker #7 profile; corpus_v1 manifest; eval split "
    + `sizes (${N_DEV} dev, D23; ${N_TEST} test, metrics.json)`);
  const cw = (CW - 2 * 0.3) / 3;
  const cards = [
    { role: "The messy source", name: "Hospital ICU records", src: "MIMIC-IV demo, v1.0",
      body: "100 patients from a Boston hospital: admissions, lab tests, prescriptions, "
        + "diagnoses. Many codes are local to this hospital." },
    { role: "The answer key", name: "The same 100 patients", src: "MIMIC-IV demo in OMOP",
      body: "Converted by another team into OMOP, a standard format shared across "
        + "hospitals. Shows where each field should end up." },
    { role: "The thick manual", name: "National health survey", src: "CDC NHANES 2017-2018",
      body: "Interviews, exams and lab tests, with codebooks that define every question "
        + "and its special answer codes." },
  ];
  cards.forEach((c, i) => {
    const x = M + i * (cw + 0.3);
    const y = 2.1;
    s.addShape(pres.shapes.RECTANGLE, { x, y, w: cw, h: 2.7, fill: { color: R.card },
      line: NONE, objectName: nm("dataset") });
    label(s, c.role, x + 0.25, y + 0.22, cw - 0.5);
    s.addText([
      { text: c.name, options: { bold: true, fontSize: 18, color: R.text, breakLine: true } },
      { text: c.src, options: { fontSize: 12, color: R.muted } },
    ], { x: x + 0.25, y: y + 0.55, w: cw - 0.5, h: 0.75, margin: 0, valign: "top",
      isTextBox: true, objectName: nm("dataset-name") });
    text(s, c.body, x + 0.25, y + 1.38, cw - 0.5, 1.2);
  });
  const sw = CW / 4;
  [
    [fmt(PROFILE.tables), "tables profiled"],
    [fmt(PROFILE.columns), "columns profiled"],
    [fmt(CORPUS.records), "manual sections in the search corpus"],
    [fmt(N_DEV + N_TEST), `test questions (${N_DEV} dev, ${N_TEST} test)`],
  ].forEach(([n, l], i) => stat(s, n, l, M + i * sw, 5.0, sw - 0.2));
  s.addText([
    { text: "PENDING  ", options: { bold: true, color: R.muted, charSpacing: 1.5 } },
    { text: "Jack: one EDA figure, share of 7/9 codes (#8)   \u00b7   Nikhil: text EDA "
      + "headline, token and vocabulary stats (#10, PR #14)", options: { color: R.muted } },
  ], { x: M, y: 6.4, w: CW, h: 0.3, fontSize: 11, margin: 0, isTextBox: true,
    objectName: "pending-line" });
  s.addNotes("Speaker: Nikhil, with Jack for the tabular EDA (about 1:30). Sources: "
    + "docs/PROJECT_CONTEXT.md (datasets); tracker #7 note (profile reproduced: 1,335 "
    + "columns, 105 tables); tracker #5 / D13 (corpus_v1.jsonl, 1,270 records); P1 eval set: "
    + "77 dev (D23 dev run) + 55 test (n_questions_in_split in the test metrics.json). Key "
    + "pitfall to say: OMOP demo was built from MIMIC v1.0 while current docs describe v2.x. "
    + "Plain-language terms: MIMIC = the messy source; OMOP = a common data model many "
    + "hospitals use, here one ETL team's conversion of the same patients (our answer key); "
    + "NHANES = the documentation-heavy survey. TODO Nikhil / Jack: EDA figure and text EDA "
    + "headline.");
}

// ---------------------------------------------------------------- 5. manual vs data
function slideManualVsData() {
  const s = contentSlide("The problem", "The problem  \u00b7  Nikhil",
    "The manual and the data often disagree, and a model cannot guess which one is right",
    "Source: NHANES 2017-2018 codebooks; D10 (DMDHHSZA = 0 should match 6,183 rows); "
    + "MIMIC-IV v1.0 data vs v2.x documentation (CLAUDE.md pitfalls)");
  const xMan = 3.0;
  const wMan = 4.35;
  const xNe = xMan + wMan + 0.15;
  const xData = xNe + 0.6;
  const wData = W - M - xData;
  label(s, "The manual says", xMan, 2.05, wMan);
  label(s, "The data shows", xData, 2.05, wData, R.alert);
  const rows = [
    {
      topic: "Survey codes", where: "NHANES codebook",
      manual: "Answers of 7 and 9 mean \u201crefused\u201d and \u201cdon\u2019t know\u201d. "
        + "They are not quantities.",
      data: "The 7s and 9s sit in the same column as real answers, so a plain average "
        + "counts refusals as values.",
    },
    {
      topic: "Stored zeros", where: "NHANES data files",
      manual: "A value of 0 means none, e.g. no children under 5 in the household.",
      data: "Zero is stored as 5.4 \u00d7 10\u207b\u2077\u2079, so asking for the zeros "
        + "returns no rows instead of 6,183.",
    },
    {
      topic: "Version gap", where: "MIMIC-IV docs vs data",
      manual: "Describes the current release (v2.x), where patient tables sit in the "
        + "\u201chosp\u201d module.",
      data: "Our records are the older v1.0 release, where those tables sit in a separate "
        + "\u201ccore\u201d module.",
    },
  ];
  rows.forEach((r, i) => {
    const y = 2.42 + i * 1.4;
    const h = 1.2;
    node(s, i + 1, M, y + 0.08);
    s.addText([
      { text: r.topic, options: { bold: true, fontSize: 16, color: R.text, breakLine: true } },
      { text: r.where, options: { fontSize: 12, color: R.muted } },
    ], { x: M + 0.5, y: y + 0.02, w: 1.85, h: 0.9, margin: 0, valign: "top",
      isTextBox: true, objectName: nm("topic") });
    s.addText(r.manual, {
      shape: pres.shapes.RECTANGLE, x: xMan, y, w: wMan, h, fill: { color: R.card },
      line: NONE, fontSize: 15, color: R.text, margin: 14, valign: "middle", isTextBox: true,
      objectName: nm("manual"),
    });
    s.addText("\u2260", {
      x: xNe, y: y + h / 2 - 0.22, w: 0.44, h: 0.44, fontSize: 20, bold: true,
      color: R.alert, align: "center", valign: "middle", margin: 0, isTextBox: true,
      objectName: nm("neq"),
    });
    s.addText(r.data, {
      shape: pres.shapes.RECTANGLE, x: xData, y, w: wData, h, fill: { color: R.card },
      line: { color: R.alert, width: 1 }, fontSize: 15, color: R.text, margin: 14,
      valign: "middle", isTextBox: true, objectName: nm("data"),
    });
  });
  s.addNotes("Speaker: Nikhil (about 1:15). Three real examples from our data of the manual "
    + "and the data disagreeing. (1) NHANES special codes 7/9 (77/99, 777/999) mean refused / "
    + "don't know and must not be treated as values (CLAUDE.md pitfalls). (2) Every NHANES "
    + "value documented as 0 is stored as 5.397605346934028e-79, the SAS transport encoding "
    + "of zero; DMDHHSZA = 0 should match 6,183 rows but WHERE x = 0 returns none (D10). "
    + "(3) The OMOP demo was built from MIMIC-IV v1.0, which has a core module; current MIMIC "
    + "docs describe v2.x, where core was merged into hosp (CLAUDE.md). Point: retrieval "
    + "alone repeats the manual; only checking the data catches these.");
}

// ---------------------------------------------------------------- 6. medallion
function slideMedallion() {
  const s = contentSlide("The problem", "The approach  \u00b7  Nikhil",
    "We clean data in three layers: keep the original, translate it to a standard, then "
    + "apply one team\u2019s rules",
    "Source: docs/PROJECT_CONTEXT.md (research framing); CLAUDE.md research question");
  const gap = 0.45;
  const cw = (CW - 2 * gap) / 3;
  const cols = [
    { key: "bronze", name: "Bronze", what: "Keep the original",
      ours: "A frozen copy of the source data, opened read-only",
      p: "P1", who: "Ryan", ai: "Answers questions about the raw tables and codes" },
    { key: "silver", name: "Silver", what: "Translate to the shared standard",
      ours: "Hospital columns mapped to the standard\u2019s fields and codes",
      p: "P2", who: "Skylar", ai: "Agents propose the mapping, with evidence" },
    { key: "gold", name: "Gold", what: "Apply one team\u2019s rules",
      ours: "Judgment calls and thresholds that one team agrees on",
      p: "P3", who: "Jack", ai: "Conflicts are classified and sent to a human reviewer" },
  ];
  cols.forEach((c, i) => {
    const x = M + i * (cw + gap);
    layerTint(s, c.key, x, 2.15, cw, 1.05, `layer-${c.key}`);
    s.addText([
      { text: c.name, options: { bold: true, fontSize: 20, breakLine: true } },
      { text: c.what, options: { fontSize: 14 } },
    ], { x, y: 2.15, w: cw, h: 1.05, color: R.text, margin: 14, valign: "middle",
      isTextBox: true, objectName: nm("layer-head") });
    if (i < 2) arrow(s, x + cw + 0.08, 2.675, x + cw + gap - 0.08, 2.675);
    label(s, "In our project", x, 3.5, cw);
    text(s, c.ours, x, 3.8, cw, 0.75, { fontSize: 15 });
    label(s, "Where AI helps", x, 4.7, cw);
    s.addShape(pres.shapes.RECTANGLE, { x, y: 5.0, w: cw, h: 1.0, fill: { color: R.card },
      line: NONE, objectName: nm("ai-card") });
    pChip(s, c.p, x + 0.2, 5.19, 0.62);
    s.addText([
      { text: `${c.p}  \u00b7  ${c.who}`, options: { bold: true, fontSize: 13,
        breakLine: true } },
      { text: c.ai, options: { fontSize: 13 } },
    ], { x: x + 1.0, y: 5.0, w: cw - 1.15, h: 1.0, color: R.text, margin: 0,
      valign: "middle", isTextBox: true, objectName: nm("ai-text") });
  });
  text(s, "Fixes live in code between layers; the source data is never edited.", M, 6.3,
    CW, 0.35, { italic: true, color: R.muted });
  s.addNotes("Speaker: Nikhil (about 1:15). Bronze = unchanged source; Silver = mappings any "
    + "team would agree on; Gold = one team's rules. Fixes live in code between layers, never "
    + "in the source. Sources: docs/PROJECT_CONTEXT.md (research framing), CLAUDE.md research "
    + "question. Problem-to-layer placement is a simplification for the talk; P1 also covers "
    + "OMOP and NHANES docs.");
}

// ---------------------------------------------------------------- 7. RAG pipeline
function slideRagPipeline() {
  const s = contentSlide("The RAG system", "The RAG system  \u00b7  Ryan  \u00b7  Problem 1",
    "Retrieval finds the right page of the manual by searching two ways at once",
    `Source: configs/base.yaml (k = ${CFG.k}, RRF k = ${CFG.rrfK}, ${CFG.candidates} `
    + `candidates per search, ${CFG.embed}); corpus_v1 manifest (${fmt(CORPUS.records)} `
    + `sections); D21 (${fmt(N_PASSAGES)} passages)`);
  const bw = 2.05;
  const step = (CW - bw) / 4;
  const xs = [0, 1, 2, 3, 4].map((i) => M + i * step);
  const mid = 3.0;
  const bh = 1.1;
  const fh = 0.86;
  const yA = mid - 0.1 - fh;
  const yB = mid + 0.1;
  box(s, { x: xs[0], y: mid - bh / 2, w: bw, h: bh, head: "Documentation",
    sub: `${fmt(CORPUS.records)} sections`, name: "rag-docs" });
  box(s, { x: xs[1], y: mid - bh / 2, w: bw, h: bh, head: "Passages",
    sub: `${fmt(N_PASSAGES)}, cut at headings`, name: "rag-passages" });
  box(s, { x: xs[2], y: yA, w: bw, h: fh, head: "Keyword search",
    sub: `BM25  \u00b7  top ${CFG.candidates}`, name: "rag-bm25" });
  box(s, { x: xs[2], y: yB, w: bw, h: fh, head: "Meaning search",
    sub: `Embeddings  \u00b7  top ${CFG.candidates}`, name: "rag-dense" });
  box(s, { x: xs[3], y: mid - bh / 2, w: bw, h: bh, head: "Merge rankings",
    sub: "Reciprocal rank fusion", name: "rag-rrf" });
  box(s, { x: xs[4], y: mid - bh / 2, w: bw, h: bh, head: `Top ${CFG.k} \u2192 Claude`,
    sub: "Answer with citations", fill: R.accent, color: R.onAccent, subColor: R.onAccent,
    name: "rag-answer" });
  const g = 0.06;
  arrow(s, xs[0] + bw + g, mid, xs[1] - g, mid);
  arrow(s, xs[1] + bw + g, mid, xs[2] - g, yA + fh / 2);
  arrow(s, xs[1] + bw + g, mid, xs[2] - g, yB + fh / 2);
  arrow(s, xs[2] + bw + g, yA + fh / 2, xs[3] - g, mid);
  arrow(s, xs[2] + bw + g, yB + fh / 2, xs[3] - g, mid);
  arrow(s, xs[3] + bw + g, mid, xs[4] - g, mid);
  [
    "MIMIC, OMOP and NHANES manuals, codebooks and table specs",
    "Cut along the manual\u2019s own headings, so each passage covers one topic",
    "Keyword search catches exact codes like SMQ040; meaning search catches paraphrases",
    "A passage ranked high by either search rises to the top",
    "Cites the passages it used, or says the manual does not answer",
  ].forEach((t, i) => text(s, t, xs[i], 4.3, bw, 1.25));
  label(s, "Where we built this in class", M, 5.68, CW);
  [
    "A1  \u00b7  HTML cleaning", "A3  \u00b7  chunking", "A1 BM25  \u00b7  A2 embeddings",
    "Ex 6.1  \u00b7  hybrid + RRF", "A3  \u00b7  abstention",
  ].forEach((t, i) => pill(s, t, xs[i], 6.02, bw));
  s.addNotes("Speaker: Ryan (about 1:15). This is condition 3, our RAG champion. The "
    + `corpus has ${fmt(CORPUS.records)} documentation sections (corpus_v1 manifest), split `
    + `along their headings into ${fmt(N_PASSAGES)} passages (structure chunking, which beat `
    + "every fixed-size window on recall@5 and MRR on dev, D21). Each question runs two "
    + `searches: BM25 keyword search and dense search with ${CFG.embed}; each contributes `
    + `${CFG.candidates} candidates, merged by reciprocal rank fusion (k = ${CFG.rrfK}). `
    + `The top ${CFG.k} passages go to Claude with the frozen answer_v2 prompt, which `
    + "requires citations and allows abstaining. Course links: HTML cleaning, TF-IDF/BM25 "
    + "and GloVe (Assignment 1); embeddings and recall metrics (Assignment 2); chunking, "
    + "abstention and faithfulness (Assignment 3); hybrid BM25 + dense with RRF and cited "
    + "answers (Exercise 6.1). SMQ040 is an illustrative NHANES variable name.");
}

// ---------------------------------------------------------------- 8. four conditions
function slideConditions() {
  const s = contentSlide("The RAG system", "The RAG system  \u00b7  Ryan  \u00b7  Problem 1",
    "We compared four ways to answer, each adding one ingredient",
    "Source: D20 (model, backend, judge); D21 (C3 retriever); D22 (judge validation); "
    + "D23 (C4 design)");
  const bw = (CW - 3 * 0.24) / 4;
  const base = 5.65;
  const steps = [
    { c: "C1", name: "Closed book", d: "Model memory only. No documents.", h: 1.55 },
    { c: "C2", name: "Whole document", d: "The correct document pasted in: the best case "
      + "for reading alone.", h: 2.05, add: "+ the document" },
    { c: "C3", name: "RAG", d: `The top ${CFG.k} passages from the two-way search.`,
      h: 2.55, add: "+ search" },
    { c: "C4", name: "RAG + data check", d: `C3, plus up to ${CFG.maxQueries} read-only `
      + "database queries whose results join the evidence.", h: 3.05, add: "+ data check" },
  ];
  steps.forEach((st, i) => {
    const x = M + i * (bw + 0.24);
    const y = base - st.h;
    const hi = i === 3;
    s.addText([
      { text: st.c, options: { bold: true, fontSize: 12, charSpacing: 1.5,
        color: hi ? R.onAccent : R.muted, breakLine: true } },
      { text: st.name, options: { bold: true, fontSize: 17, color: hi ? R.onAccent : R.text,
        breakLine: true } },
      { text: st.d, options: { fontSize: 13, color: hi ? R.onAccent : R.text } },
    ], { shape: pres.shapes.RECTANGLE, x, y, w: bw, h: st.h,
      fill: { color: hi ? R.accent : R.card }, line: NONE, margin: 14, valign: "top",
      paraSpaceAfter: 3, isTextBox: true, objectName: nm(`cond-${st.c}`) });
    if (st.add) {
      text(s, st.add, x, y - 0.36, bw, 0.3, { fontSize: 13, bold: true, color: R.muted });
    }
  });
  s.addText([
    { text: "Held fixed: ", options: { bold: true } },
    { text: `the same model (${CFG.model}), answer prompt and judge. C4 differs from C3 only `
      + "in access to the data, so their gap can be attributed to it.", options: {
      breakLine: true } },
    { text: "Judge check: ", options: { bold: true } },
    { text: "30 hand-labeled answers; the AI judge was stricter than the human, never more "
      + "lenient." },
  ], { x: M, y: 5.85, w: CW, h: 0.85, fontSize: 13, color: R.text, margin: 0,
    paraSpaceAfter: 4, valign: "top", isTextBox: true, objectName: "held-fixed" });
  s.addNotes("Speaker: Ryan (about 1:30). Sources: D20 (model, backend, judge), D21 (C3 "
    + "champion hybrid + structure, k = 5), D23 (C4 fixed pipeline: one planning call, <= 3 "
    + "queries, row cap 50, 10 s timeout), D22 (judge validation: agreement 0.50, kappa "
    + "0.25; all 15 disagreements had the judge stricter). C2 scores answerable questions "
    + "only.");
}

// ---------------------------------------------------------------- 9. C4 pipeline
function slideC4() {
  const s = contentSlide("The RAG system", "The RAG system  \u00b7  Ryan  \u00b7  Problem 1",
    "Condition 4 fact-checks the manual against the data before it answers",
    `Source: D23; configs/base.yaml (verify: max_queries = ${CFG.maxQueries}, max_rows = `
    + `${CFG.maxRows}, timeout_s = ${CFG.sqlTimeout}); medrag/verify/checks.py`);
  const bw = 2.05;
  const step = (CW - bw) / 4;
  const xs = [0, 1, 2, 3, 4].map((i) => M + i * step);
  const y = 2.15;
  const bh = 1.4;
  const boxes = [
    ["Question", "A documentation question from the eval set"],
    ["Retrieve", `Top ${CFG.k} passages, exactly as in C3`],
    ["Plan checks", `One model call writes up to ${CFG.maxQueries} read-only SQL queries`],
    ["Run on the data", `Each query runs once: up to ${CFG.maxRows} rows, `
      + `${CFG.sqlTimeout} s`],
    ["Answer", "Passages + query results as evidence; cites both"],
  ];
  boxes.forEach(([h, sub], i) => box(s, { x: xs[i], y, w: bw, h: bh, head: h, sub,
    valign: "top", fill: i === 4 ? R.accent : R.card, color: i === 4 ? R.onAccent : R.text,
    subColor: i === 4 ? R.onAccent : R.muted, name: `c4-${i}` }));
  for (let i = 0; i < 4; i++) arrow(s, xs[i] + bw + 0.06, y + bh / 2, xs[i + 1] - 0.06,
    y + bh / 2);
  // Database under "Run on the data".
  const dbX = xs[3] + 0.25;
  const dbW = bw - 0.5;
  s.addText([
    { text: "Database", options: { bold: true, fontSize: 14, breakLine: true } },
    { text: "read-only snapshot", options: { fontSize: 12, color: R.muted } },
  ], { shape: pres.shapes.CAN, x: dbX, y: 4.0, w: dbW, h: 1.2, fill: { color: R.card },
    line: { color: R.muted, width: 1 }, color: R.text, align: "center", valign: "middle",
    margin: 6, isTextBox: true, objectName: "c4-db" });
  arrow(s, xs[3] + bw * 0.38, y + bh + 0.05, xs[3] + bw * 0.38, 4.0);
  arrow(s, xs[3] + bw * 0.62, 4.0, xs[3] + bw * 0.62, y + bh + 0.05);
  // Why fixed.
  const wf = xs[2] + bw - M;
  s.addShape(pres.shapes.RECTANGLE, { x: M, y: 3.95, w: wf, h: 1.3, fill: { color: R.card },
    line: NONE, objectName: "c4-why" });
  label(s, "Why a fixed pipeline", M + 0.22, 4.12, wf - 0.44);
  text(s, "C4 differs from C3 in one thing only, access to the data, so the accuracy gap "
    + "can be attributed to it. An open agent loop (retry failed SQL, search again) is "
    + "future work.", M + 0.22, 4.45, wf - 0.44, 0.75);
  // Guardrails.
  label(s, "Guardrails", M, 5.62, CW);
  ["SELECT-only SQL", `\u2264 ${CFG.maxQueries} queries per question`,
    `\u2264 ${CFG.maxRows} rows per query`, `${CFG.sqlTimeout} s timeout`,
    "Results cited as [sql:N]"].forEach((t, i) => pill(s, t, xs[i], 5.95, bw));
  s.addNotes("Speaker: Ryan (about 1:15). C4 pipeline (D23): C3 retrieval unchanged (hybrid "
    + `+ structure, k = ${CFG.k}), then one planning call (verify_plan_v1) writes up to `
    + `${CFG.maxQueries} read-only SELECT queries; sql_tool.run_sql runs each once (row cap `
    + `${CFG.maxRows}, ${CFG.sqlTimeout} s timeout); each result is appended as a passage `
    + "[sql:N]; the answer call uses the frozen answer_v2 prompt. Fixed, not an agent loop, "
    + "because the claude_cli backend makes single tool-less calls (D20) and so the C3 vs C4 "
    + "gap is attributable to data access. The planner only sees table and column hints "
    + "derived from the retrieved docs, nothing question-specific.");
}

// ---------------------------------------------------------------- 10. P1 results
function slideP1Results() {
  const s = contentSlide("The RAG system", "Results  \u00b7  Ryan  \u00b7  Problem 1",
    `Checking the data raised accuracy from ${f3(acc("c3"))} to ${f3(acc("c4"))}; `
    + "retrieval alone trailed the whole document",
    `Source: ${SUMMARY_DIR}/summary.json (scripts/p1_results_table.py; ${N_REP} test `
    + `repeats per condition, all at commit ${SUM.git_commit})`);
  label(s, `Answerable accuracy (n = ${N_ANS})  \u00b7  mean of ${N_REP} repeats, line = range`,
    M, 2.05, 6.6);
  // Bars drawn as shapes: Google Slides imports a native chart without its number format
  // and category labels, and this deck is presented from Slides.
  const bars = [["c1", "C1 Memory"], ["c2", "C2 Whole doc"], ["c3", "C3 RAG"],
    ["c4", "C4 + data check"]];
  const baseY = 5.95;
  const maxH = 3.2;
  const bw = 1.05;
  const pitch = 1.55;
  s.addShape(pres.shapes.LINE, { x: M, y: baseY, w: pitch * 4 - 0.1, h: 0,
    line: { color: GRID, width: 1 }, objectName: "p1-baseline" });
  bars.forEach(([c, name], i) => {
    const m = stat3(c, "answerable_accuracy");
    const v = m.mean;
    const x = M + 0.25 + i * pitch;
    const h = v * maxH;
    const hi = c === "c4";
    s.addShape(pres.shapes.RECTANGLE, { x, y: baseY - h, w: bw, h,
      fill: { color: hi ? R.accent : C.accent3, transparency: hi ? 0 : 45 }, line: NONE,
      objectName: `p1-bar-${c}` });
    // Range over repeats: a thin line with caps from min to max.
    const cx = x + bw / 2;
    const yMax = baseY - m.max * maxH;
    const yMin = baseY - m.min * maxH;
    if (m.max > m.min) {
      s.addShape(pres.shapes.LINE, { x: cx, y: yMax, w: 0, h: yMin - yMax,
        line: { color: R.text, width: 1.25 }, objectName: `p1-range-${c}` });
      [yMax, yMin].forEach((yy) => s.addShape(pres.shapes.LINE, { x: cx - 0.09, y: yy,
        w: 0.18, h: 0, line: { color: R.text, width: 1.25 }, objectName: nm("cap") }));
    }
    const top = Math.min(baseY - h, yMax);
    text(s, f3(v), x - 0.2, top - 0.68, bw + 0.4, 0.36, { fontSize: 16, bold: true,
      align: "center", fontFace: THEME.headFontFace });
    text(s, m.max > m.min ? `${f3(m.min)}\u2013${f3(m.max)}` : `same in ${N_REP} of ${N_REP}`,
      x - 0.3, top - 0.34, bw + 0.6, 0.28, { fontSize: 11, color: R.muted, align: "center" });
    text(s, name, x - 0.25, baseY + 0.1, bw + 0.5, 0.3, { fontSize: 12, color: R.muted,
      align: "center" });
  });
  // Detail table.
  const xT = 7.35;
  const wT = W - M - xT;
  const colW = [1.95, ...Array(4).fill((wT - 1.95) / 4)];
  const hd = (t, hi) => cell(t, { bold: true, fontSize: 12, color: hi ? R.text : R.muted,
    align: "center" });
  const conds = ["c1", "c2", "c3", "c4"];
  const row = (name, fn, f = f3) => [cell(name, { fontSize: 13 }), ...conds.map((c) => {
    const v = fn(c);
    return cell(v === null ? "n/a" : f(v), { fontSize: 13, align: "center",
      bold: c === "c4", color: v === null ? R.muted : R.text });
  })];
  const rows = [
    [cell("", {}), ...["C1", "C2", "C3", "C4"].map((t, i) => hd(t, i === 3))],
    row("All questions*", accAll),
    row("Lookup", (c) => qacc(c, "lookup")),
    row("Multi-step", (c) => qacc(c, "multihop")),
    row("Conflict", (c) => qacc(c, "conflict")),
    row("Needs the data", needAcc),
    row("Hallucination \u2193", (c) => (c === "c2" ? null
      : stat3(c, "hallucination_rate").mean)),
    row("Input tokens \u2193", (c) => stat3(c, "mean_input_tokens").mean, fmt),
    row("Latency, s \u2193", (c) => stat3(c, "mean_latency_s").mean, (v) => v.toFixed(1)),
  ];
  label(s, "By question type, and cost  \u00b7  means", xT, 2.05, wT);
  s.addTable(rows, { x: xT, y: 2.4, w: wT, colW, rowH: 0.37, fontFace: THEME.bodyFontFace,
    margin: TCELL, objectName: "p1-table" });
  text(s, `* Reference only: C1, C3 and C4 on all ${N_TEST} questions, C2 on its `
    + `${N_C2} (it skips the ${N_TEST - N_C2} unanswerable ones). Hallucination = answering `
    + "an unanswerable question. \u2193 = lower is better. Ranges: table.md in the source "
    + "folder.",
    xT, 5.95, wT, 0.75, { fontSize: 11, color: R.muted });
  s.addNotes("Speaker: Ryan (about 2:00). Numbers are read by build_deck.js from "
    + `${SUMMARY_DIR}/summary.json, built by scripts/p1_results_table.py from the 12 test run `
    + `folders (${N_REP} repeats x 4 conditions, one commit, ${SUM.git_commit}). Bars are the `
    + "mean over repeats; the line is the min-max range. C3 and C4 gave the same answerable "
    + "accuracy in all three repeats; C1 and C2 moved a little (C2 the most, "
    + `${f3(SPREAD.c2)}). Conditions are compared on answerable accuracy (n = ${N_ANS}) `
    + `because C2 skips the ${N_TEST - N_C2} unanswerable questions; on that basis C3 (RAG) `
    + "is behind C2, not tied. Overall accuracy is in the table for reference. Hallucination "
    + "on unanswerable questions was 0 for C1, C3 and C4 in every repeat (C2 has none). "
    + "Dev comparison for context (D23): C3 0.857 vs C4 0.922.");
}

// ---------------------------------------------------------------- 11. helps and fails
function slideHelpsFails() {
  const s = contentSlide("The RAG system", "Results  \u00b7  Ryan  \u00b7  Problem 1",
    "The data check pays off on hard questions, at about twice the cost",
    `Source: ${SUMMARY_DIR}/summary.json (${MEAN_OF}); failure modes from the dev run `
    + "(D23, D10)");
  label(s, `C3 \u2192 C4 accuracy by question type (${MEAN_OF})`, M, 2.05, 6.4);
  const X0 = M + 1.95;
  const X1 = M + 6.2;
  const sx = (v) => X0 + v * (X1 - X0);
  const cats = [
    ["Lookup", (c) => qacc(c, "lookup")],
    ["Multi-step", (c) => qacc(c, "multihop")],
    ["Conflict", (c) => qacc(c, "conflict")],
    ["Needs the data", needAcc],
  ];
  cats.forEach(([name, fn], i) => {
    const y = 2.75 + i * 0.68;
    const a = fn("c3");
    const b = fn("c4");
    text(s, name, M, y - 0.16, 1.85, 0.32, { fontSize: 15, bold: true });
    s.addShape(pres.shapes.LINE, { x: X0, y, w: X1 - X0, h: 0, line: { color: GRID,
      width: 1 }, objectName: nm("track") });
    if (b > a) {
      s.addShape(pres.shapes.LINE, { x: sx(a), y, w: sx(b) - sx(a), h: 0,
        line: { color: R.accent, width: 3 }, objectName: nm("gain") });
    }
    dot(s, sx(a) - 0.1, y - 0.1, 0.2, R.muted);
    dot(s, sx(b) - 0.11, y - 0.11, 0.22, R.accent);
    if (b > a) {
      text(s, f3(a), sx(a) - 0.75, y - 0.15, 0.6, 0.3, { fontSize: 12, color: R.muted,
        align: "right" });
      text(s, f3(b), sx(b) + 0.15, y - 0.15, 0.6, 0.3, { fontSize: 13, bold: true });
    } else {
      text(s, `${f3(b)}, no change`, sx(b) - 1.95, y - 0.15, 1.8, 0.3, { fontSize: 12,
        color: R.muted, align: "right" });
    }
  });
  // Axis + legend.
  [0, 0.5, 1].forEach((v) => text(s, v === 0 ? "0" : v.toFixed(1), sx(v) - 0.3, 5.3, 0.6,
    0.25, { fontSize: 11, color: R.muted, align: "center" }));
  dot(s, X0, 5.68, 0.16, R.muted);
  text(s, "C3 RAG", X0 + 0.25, 5.62, 1.2, 0.28, { fontSize: 12, color: R.muted, valign: "middle" });
  dot(s, X0 + 1.4, 5.68, 0.16, R.accent);
  text(s, "C4 + data check", X0 + 1.65, 5.62, 1.8, 0.28, { fontSize: 12, color: R.muted,
    valign: "middle" });
  // Cost.
  stat(s, `${ratio("mean_input_tokens").toFixed(1)}\u00d7`, "input tokens vs C3", M, 6.0,
    1.9, 26);
  stat(s, `${ratio("mean_latency_s").toFixed(1)}\u00d7`, "latency vs C3 (two model calls)",
    M + 2.1, 6.0, 3.0, 26);
  // Failure modes.
  const xR = 7.45;
  const wR = W - M - xR;
  label(s, "How it fails  \u00b7  dev-split examples", xR, 2.05, wR, R.alert);
  [
    ["Data overrides the manual", "The answer quoted the right codebook entry, then "
      + "concluded from the query results instead."],
    ["Data artifacts mislead", "Zeros stored as 5.4 \u00d7 10\u207b\u2077\u2079 made a "
      + "\u201c= 0\u201d check find no rows."],
    ["Answering the unanswerable", "The queries computed a value the manual does not "
      + "define, so the model gave one."],
  ].forEach(([h, d], i) => {
    const y = 2.5 + i * 1.3;
    node(s, i + 1, xR, y + 0.03, R.alert, C.background2);
    s.addText([
      { text: h, options: { bold: true, fontSize: 15, color: R.text, breakLine: true } },
      { text: d, options: { fontSize: 14, color: R.text } },
    ], { x: xR + 0.55, y, w: wR - 0.55, h: 1.15, margin: 0, valign: "top", isTextBox: true,
      paraSpaceAfter: 3, objectName: nm("failure") });
  });
  s.addNotes("Speaker: Ryan (about 1:30). Gains and cost ratios computed from the C3 and C4 "
    + "test summary (mean of the repeats) by build_deck.js. Lookups were already answered by RAG alone, so "
    + "the check adds nothing there; the gains are on multi-step, conflict and needs-the-data "
    + "questions. Failure modes are from the DEV run (D23): NH-026 (data overrode the "
    + "codebook), NH-035 (~5.4e-79 stored zeros, D10), NH-052 (unanswerable question "
    + "answered with a computed median). Say these are dev examples.");
}

// ---------------------------------------------------------------- 12. one mapping
function slideMappingExample() {
  const r = gt("P2-002");
  const yob = gt("P2-004");
  const s = contentSlide("Agentic workflows", "Agentic workflows  \u00b7  Skylar  \u00b7  "
    + "Problem 2",
    "An agent\u2019s job: say where each hospital column belongs in the standard, and prove it",
    `Source: eval/p2/p2_ground_truth_draft.csv (${r.gt_id}, ${yob.gt_id}; draft answer key, `
    + `${r.split} table); OHDSI ETL ${r.etl_evidence}`);
  const tblOpts = (x, w) => ({ x, y: 2.5, w, colW: [1.55, w - 1.55], rowH: 0.48,
    fontFace: THEME.bodyFontFace, margin: TCELL });
  const hl = { fill: { color: LAYER.silver, transparency: 75 }, bold: true };
  // Left: hospital record.
  const wL = 3.35;
  label(s, `Hospital record  \u00b7  ${r.source_table}`, M, 2.1, wL);
  s.addTable([
    [cell("subject_id", { fontSize: 13 }), cell("patient number", { fontSize: 13,
      color: R.muted })],
    [cell(r.source_column, { fontSize: 13, ...hl }), cell("\u201cF\u201d or \u201cM\u201d",
      { fontSize: 13, ...hl })],
    [cell("anchor_age", { fontSize: 13 }), cell("age at a reference year", { fontSize: 13,
      color: R.muted })],
  ], tblOpts(M, wL));
  text(s, "The hospital writes gender as a letter.", M, 4.15, wL, 0.6, { color: R.muted });
  // Right: standard record.
  const xR = W - M - wL;
  label(s, `Standard record  \u00b7  ${r.target_table}`, xR, 2.1, wL);
  s.addTable([
    [cell("person_id", { fontSize: 13 }), cell("new ID from the standard", { fontSize: 13,
      color: R.muted })],
    [cell("gender_concept_id", { fontSize: 12, ...hl }), cell("8532 = FEMALE",
      { fontSize: 13, ...hl })],
    [cell("year_of_birth", { fontSize: 13 }), cell("anchor_year \u2212 anchor_age",
      { fontSize: 13, color: R.muted })],
  ], { ...tblOpts(xR, wL), colW: [1.75, wL - 1.75] });
  text(s, "The standard uses numbered concepts that every hospital shares, so studies can "
    + "pool data.", xR, 4.15, wL, 0.8, { color: R.muted });
  // Center: the spec.
  const xC = M + wL + 0.55;
  const wC = xR - 0.55 - xC;
  s.addShape(pres.shapes.RECTANGLE, { x: xC, y: 2.1, w: wC, h: 4.45, fill: { color: R.card },
    line: { color: R.accent, width: 1.5 }, objectName: "spec-card" });
  label(s, `Mapping spec  \u00b7  ${r.gt_id}`, xC + 0.25, 2.3, wC - 0.5);
  const fields = [
    ["From", `${r.source_table}.${r.source_column}`],
    ["To", `${r.target_table}.${r.target_field}`],
    ["Type", r.mapping_type.replace("_", " ")],
    ["Rule", r.transform_rule.replace(/->/g, "→")],
    ["Evidence", `ETL code ${r.etl_evidence}`],
    ["Check", "SQL compares every patient\u2019s gender with the standard table"],
  ];
  fields.forEach(([k, v], i) => {
    const y = 2.72 + i * 0.6;
    text(s, k.toUpperCase(), xC + 0.25, y + 0.03, 1.0, 0.3, { fontSize: 10.5, bold: true,
      color: R.muted, charSpacing: 1.5 });
    text(s, v, xC + 1.25, y, wC - 1.5, 0.55, { fontSize: 14 });
  });
  arrow(s, M + wL + 0.08, 3.22, xC - 0.08, 3.22);
  arrow(s, xC + wC + 0.08, 3.22, xR - 0.08, 3.22);
  text(s, "What a correct answer looks like, taken from our draft answer key.", M, 5.35,
    wL, 0.9, { fontSize: 13, italic: true, color: R.muted });
  s.addNotes("Speaker: Skylar (about 1:00). NEW in v2: a worked example so the audience "
    + "knows what a mapping spec is before the agent architectures. Row P2-002 of "
    + "eval/p2/p2_ground_truth_draft.csv (dev table patients): gender maps to "
    + "person.gender_concept_id with F -> 8532 (FEMALE), M -> 8507 (MALE), else 0, evidence "
    + "etl/etl/cdm_person.sql:107-111. year_of_birth = anchor_year - anchor_age is row "
    + "P2-004. The ground truth is still a draft (author Claude (draft), not yet reviewed, "
    + "#12): say so if asked. TODO Skylar: check wording, or swap for a reviewed row.");
}

// ---------------------------------------------------------------- 13. single vs multi
function slideAgents() {
  const s = contentSlide("Agentic workflows", "Agentic workflows  \u00b7  Skylar  \u00b7  "
    + "Problem 2",
    "We compare one agent working alone with a team of three specialists",
    "Source: D25; configs/p2.yaml (step budgets, revision rounds); src/medrag_p2/agents.py "
    + "and tools.py (answer-key guard)");
  const x0 = 2.7;
  const bw = 1.75;
  const g = (W - M - x0 - 5 * bw) / 4;
  const xs = [0, 1, 2, 3, 4].map((i) => x0 + i * (bw + g));
  const yA = 2.2;
  const hA = 1.0;
  const yB = 3.6;
  const hB = 1.05;
  // Lane labels.
  s.addText([
    { text: "CHALLENGER", options: { bold: true, fontSize: 10.5, charSpacing: 1.5,
      color: R.muted, breakLine: true } },
    { text: "Single agent", options: { bold: true, fontSize: 17, color: R.text } },
  ], { x: M, y: yA, w: 1.95, h: hA, margin: 0, valign: "middle", isTextBox: true,
    objectName: "lane-a" });
  s.addText([
    { text: "CHAMPION", options: { bold: true, fontSize: 10.5, charSpacing: 1.5,
      color: R.muted, breakLine: true } },
    { text: "Team of three", options: { bold: true, fontSize: 17, color: R.text } },
  ], { x: M, y: yB, w: 1.95, h: hB, margin: 0, valign: "middle", isTextBox: true,
    objectName: "lane-b" });
  const sm = { headSize: 14, subSize: 12 };
  // Lane A.
  box(s, { x: xs[0], y: yA, w: bw, h: hA, head: "Source table", sub: "MIMIC v1.0, raw",
    ...sm });
  box(s, { x: xs[1], y: yA, w: xs[3] + bw - xs[1], h: hA,
    head: `One agent, \u2264 ${P2.singleSteps} steps`,
    sub: "search_docs  \u00b7  profile_column  \u00b7  run_sql", ...sm });
  box(s, { x: xs[4], y: yA, w: bw, h: hA, head: "Mapping specs", sub: "one per column",
    fill: R.accent, color: R.onAccent, subColor: R.onAccent, ...sm });
  arrow(s, xs[0] + bw + 0.05, yA + hA / 2, xs[1] - 0.05, yA + hA / 2);
  arrow(s, xs[3] + bw + 0.05, yA + hA / 2, xs[4] - 0.05, yA + hA / 2);
  // Lane B.
  const team = [
    ["Source table", "MIMIC v1.0, raw"],
    ["1  Retriever", `docs + column profiles, \u2264 ${P2.retrieverSteps} steps`],
    ["2  Proposer", "writes the specs, 1 call, no tools"],
    ["3  Verifier", `checks claims in SQL, \u2264 ${P2.verifierSteps} steps`],
    ["Mapping specs", "with evidence"],
  ];
  team.forEach(([h, sub], i) => box(s, { x: xs[i], y: yB, w: bw, h: hB, head: h, sub,
    fill: i === 4 ? R.accent : R.card, color: i === 4 ? R.onAccent : R.text,
    subColor: i === 4 ? R.onAccent : R.muted, valign: "top", ...sm }));
  for (let i = 0; i < 4; i++) arrow(s, xs[i] + bw + 0.05, yB + hB / 2, xs[i + 1] - 0.05,
    yB + hB / 2);
  // Revision loop: verifier -> proposer.
  const yL = yB + hB + 0.32;
  const xv = xs[3] + bw * 0.35;
  const xp = xs[2] + bw * 0.5;
  arrow(s, xv, yB + hB, xv, yL, { head: false, color: R.alert });
  arrow(s, xv, yL, xp, yL, { head: false, color: R.alert });
  arrow(s, xp, yL, xp, yB + hB + 0.03, { color: R.alert });
  text(s, `rejected: revise ${P2.revisions === 1 ? "once" : `${P2.revisions}x`}`,
    xp + 0.08, yB + hB + 0.02, xv - xp - 0.16, 0.28, { fontSize: 11.5, color: R.alert,
      align: "center" });
  // needs_human.
  const xn = xs[3] + bw * 0.72;
  const yN = yL + 0.2;
  arrow(s, xn, yB + hB, xn, yN, { color: R.alert });
  s.addText([
    { text: "Still rejected \u2192 needs_human", options: { bold: true, breakLine: true } },
    { text: "a person decides on a decision card", options: { color: R.muted } },
  ], { shape: pres.shapes.RECTANGLE, x: xs[3], y: yN, w: xs[4] + bw - xs[3], h: 0.72,
    fill: { color: R.card }, line: { color: R.alert, width: 1 }, fontSize: 12.5,
    color: R.text, margin: 10, valign: "middle", isTextBox: true, objectName: "needs-human" });
  pill(s, "Ex 7  \u00b7  tool-using agent", M, yB + hB + 0.25, 1.95);
  s.addText([
    { text: "GUARD  ", options: { bold: true, color: R.alert, charSpacing: 1.5 } },
    { text: "Agents cannot query the answer key (the OMOP tables); they learn the standard "
      + "only from its specification in the corpus." },
  ], { x: M, y: 6.35, w: CW, h: 0.35, fontSize: 13, color: R.text, margin: 0,
    isTextBox: true, objectName: "guard" });
  s.addNotes("Speaker: Skylar (about 1:45). Source: D25 and src/medrag_p2/agents.py. Same "
    + "model, base prompt and tools for both; only the role prompts and the pipeline differ. "
    + "Step budgets are not equalized, so cost (calls, tokens, latency) is reported. The "
    + "guard (src/medrag_p2/tools.py) refuses SQL naming the OMOP, v2.2 or NHANES schemas "
    + "and counts blocked attempts. Budgets read from configs/p2.yaml. TODO Skylar: check "
    + "wording; update if the step-budget handling changes (forced finish proposed on "
    + "Ryan's fixes PR).");
}

// ---------------------------------------------------------------- 14. P2 results
function slideP2Results() {
  const s = contentSlide("Agentic workflows", "Results  \u00b7  Skylar  \u00b7  Problem 2",
    "Results pending: which design maps more columns correctly, and at what cost",
    "Source: metric names from src/medrag_p2/scoring.py and D25; test tables per D24");
  const wT = 7.2;
  const metrics = [
    "Mapping F1 (strict / lenient)", "Top-1 / top-3 accuracy", "Mapping-type accuracy",
    "Specs with valid evidence", "Verifier catch / false-alarm rate",
    "Model calls  \u00b7  tokens  \u00b7  latency", "needs_human specs",
  ];
  const pend = (t = "pending") => cell(t, { fontSize: 13, color: R.muted, italic: true,
    align: "center" });
  const rows = [
    [cell("Test split, mean and range of repeats", { fontSize: 12, bold: true,
      color: R.muted }), cell("Single", { fontSize: 12, bold: true, color: R.muted,
      align: "center" }), cell("Team", { fontSize: 12, bold: true, color: R.muted,
      align: "center" })],
    ...metrics.map((m, i) => [cell(m, { fontSize: 14 }), i === 4 ? pend("n/a") : pend(),
      pend()]),
  ];
  label(s, "What we will report", M, 2.05, wT);
  s.addTable(rows, { x: M, y: 2.4, w: wT, colW: [4.4, 1.4, 1.4], rowH: 0.46,
    fontFace: THEME.bodyFontFace, margin: TCELL, objectName: "p2-table" });
  pending(s, { x: M + wT + 0.45, y: 2.05, w: CW - wT - 0.45, h: 3.0,
    title: "Pending  \u00b7  Skylar (#18, #25)", items: [
      "Fill from the #18 test runs\u2019 metrics.json, built by script",
      "Ground truth: 77 draft rows (33 dev / 44 test) to freeze first (#12)",
      "Add a per-table breakdown if time allows",
      "Cleaning-rule accuracy: limitation or hand-scored sample",
    ] });
  s.addNotes("Speaker: Skylar (about 1:30). PLACEHOLDER. Metric names from "
    + "src/medrag_p2/scoring.py and D25. No P2 run exists yet (04_results/p2 empty on "
    + "2026-11-27); test tables per D24: transfers, diagnoses_icd, prescriptions, "
    + "procedures_icd; dev: patients, admissions.");
}

// ---------------------------------------------------------------- 15. decision card
function slideDecisionCard() {
  const s = contentSlide("Agentic workflows", "Human in the loop  \u00b7  Skylar  \u00b7  "
    + "Demo",
    "When the agents cannot settle a mapping, a person decides on one card",
    "Source: card fields from src/medrag_p2/CLAUDE.md (#19)");
  const wC = 7.35;
  const x = M;
  const y = 2.05;
  s.addShape(pres.shapes.RECTANGLE, { x, y, w: wC, h: 4.6, fill: { color: R.card },
    line: { color: R.muted, width: 0.75 }, shadow: { type: "outer", blur: 6, offset: 2,
      angle: 90, color: "000000", opacity: 0.12 }, objectName: "card" });
  label(s, "Decision card  \u00b7  needs_human spec", x + 0.3, y + 0.22, wC - 0.6);
  const field = (name, fx, fy, fw, lines = 1) => {
    text(s, name.toUpperCase(), fx, fy, fw, 0.25, { fontSize: 10, bold: true, color: R.muted,
      charSpacing: 1.5 });
    for (let k = 0; k < lines; k++) {
      s.addShape(pres.shapes.RECTANGLE, { x: fx, y: fy + 0.32 + k * 0.24, w: fw * (k ? 0.7
        : 1), h: 0.13, fill: { color: R.bg }, line: NONE, objectName: nm("ph") });
    }
  };
  const ix = x + 0.3;
  const iw = wC - 0.6;
  const hw = (iw - 0.3) / 2;
  field("Question", ix, y + 0.65, iw, 1);
  field("Doc evidence", ix, y + 1.35, hw, 2);
  field("Data evidence", ix + hw + 0.3, y + 1.35, hw, 2);
  field("Impact", ix, y + 2.25, hw, 1);
  field("Proposed default", ix + hw + 0.3, y + 2.25, hw, 1);
  text(s, "OPTIONS", ix, y + 3.3, iw, 0.25, { fontSize: 10, bold: true, color: R.muted,
    charSpacing: 1.5 });
  ["Option A", "Option B"].forEach((o, i) => {
    s.addText(o, { shape: pres.shapes.ROUNDED_RECTANGLE, rectRadius: 0.08,
      x: ix + i * 1.55, y: y + 3.7, w: 1.4, h: 0.5, fill: { color: R.bg },
      line: { color: R.muted, width: 0.75 }, fontSize: 13, color: R.text, align: "center",
      valign: "middle", margin: 0, isTextBox: true, objectName: nm("option") });
  });
  s.addText("Approve", { shape: pres.shapes.ROUNDED_RECTANGLE, rectRadius: 0.08,
    x: x + wC - 0.3 - 1.6, y: y + 3.7, w: 1.6, h: 0.5, fill: { color: R.accent }, line: NONE,
    fontSize: 14, bold: true, color: R.onAccent, align: "center", valign: "middle",
    margin: 0, isTextBox: true, objectName: "approve" });
  pending(s, { x: M + wC + 0.45, y: 2.05, w: CW - wC - 0.45, h: 2.35,
    title: "Pending  \u00b7  Skylar (#19)", items: [
      "A real needs_human spec from a multi-agent dev run fills this card",
      "Live demo: card \u2192 approve \u2192 rule applied",
      "Record a backup video for the rehearsal (#30)",
    ] });
  s.addNotes("Speaker: Skylar (about 1:30). PLACEHOLDER. Card fields from "
    + "src/medrag_p2/CLAUDE.md (question, doc evidence, data evidence, impact, proposed "
    + "default, 2-3 options; approving applies the rule). Needs needs_human specs from #18 "
    + "dev runs.");
}

// ---------------------------------------------------------------- 16. conflicts + ops
function slideConflictsOps() {
  const s = contentSlide("Close", "Conflicts and Model Ops  \u00b7  Jack  \u00b7  Problem 3",
    "Conflicts surfaced while mapping, and what running this in production needs",
    "Source: D24 data findings (counts under review in #12); docs/contracts.md section 10");
  const wL = 6.0;
  label(s, "Conflicts found while mapping", M, 2.05, wL, R.alert);
  [
    ["Lab test IDs renumbered", "The same lab test has a different ID in another release."],
    ["Older procedures dropped", "ICD-9 procedure codes are missing from the standard "
      + "tables."],
    ["Dates from the wrong column", "Procedure dates come from discharge time, not the "
      + "procedure date."],
    ["Diagnoses counted twice", "Some diagnoses land in two standard tables."],
  ].forEach(([h, d], i) => {
    const y = 2.5 + i * 0.95;
    node(s, i + 1, M, y + 0.03, R.alert, C.background2);
    s.addText([
      { text: h, options: { bold: true, fontSize: 15, breakLine: true } },
      { text: d, options: { fontSize: 13.5 } },
    ], { x: M + 0.55, y, w: wL - 0.55, h: 0.85, color: R.text, margin: 0, valign: "top",
      isTextBox: true, objectName: nm("conflict") });
  });
  text(s, "Counts are still under review in #12 before they are quoted.", M, 6.35, wL, 0.3,
    { fontSize: 12, italic: true, color: R.muted });
  pending(s, { x: M + wL + 0.5, y: 2.05, w: CW - wL - 0.5, h: 2.6,
    title: "Pending  \u00b7  Jack (#20, #21)", items: [
      "P3: conflict classification result, if run",
      "Deployment diagram: LLM, vector DB, orchestration (#20)",
      "Prompt versioning + hallucination / drift monitoring (#21)",
      "Inputs: P1 hallucination rates; P2 blocked_tool_calls (#18)",
    ] });
  s.addNotes("Speaker: Jack (about 2:00). PLACEHOLDER for Model Ops. Conflict candidates "
    + "from D24 data findings: 80 lab itemids renumbered; all ICD-9 (401) and some ICD-10 "
    + "procedures missing (16 in D24 vs 12 by person + code, under review); chartdate "
    + "ignored (3 of 337 / 309 rows match, under review); 35 diagnosis entries from 13 codes "
    + "in both condition_occurrence and observation. Prompt versioning facts: "
    + "docs/contracts.md section 10. Counts are kept off the slide until #12 confirms them.");
}

// ---------------------------------------------------------------- 17. limits
function slideLimits() {
  const s = contentSlide("Close", "What we can claim  \u00b7  Nikhil",
    "What we can claim so far, and what limits it",
    `Source: ${SUMMARY_DIR}/summary.json; CLAUDE.md pitfalls; `
    + "docs/PROJECT_CONTEXT.md");
  const wL = 6.2;
  label(s, "Findings", M, 2.05, wL);
  const finds = [
    ["P1", `Checking the data beat RAG alone (${f3(acc("c3"))} \u2192 ${f3(acc("c4"))} on `
      + `answerable test questions, ${MEAN_OF}), mostly on conflict, multi-step and `
      + "needs-the-data questions."],
    ["P1", "The check roughly doubles cost, and can mislead when the data has artifacts."],
    ["P2", "Pending: Skylar, from #18."],
  ];
  finds.forEach(([p, t], i) => {
    const y = 2.5 + i * 1.15;
    pChip(s, p, M, y, 0.55);
    text(s, t, M + 0.8, y - 0.02, wL - 0.8, 1.0, { fontSize: 16,
      color: p === "P2" ? R.muted : R.text });
  });
  const xR = M + wL + 0.5;
  const cw = (W - M - xR - 0.3) / 2;
  label(s, "Limits", xR, 2.05, cw * 2 + 0.3);
  [
    ["100", "patients: distribution checks are weak"],
    ["1", "ETL team\u2019s choices = our answer key"],
    ["v1.0", "data vs v2.x docs (a deliberate test case)"],
    [String(N_REP), "test repeats only; answerable accuracy moved by up to "
      + `${MAX_SPREAD[1].toFixed(2)} between them (${MAX_SPREAD[0].toUpperCase()})`],
  ].forEach(([n, l], i) => {
    const x = xR + (i % 2) * (cw + 0.3);
    const y = 2.45 + Math.floor(i / 2) * 2.05;
    s.addShape(pres.shapes.RECTANGLE, { x, y, w: cw, h: 1.8, fill: { color: R.card },
      line: NONE, objectName: nm("limit") });
    stat(s, n, l, x + 0.25, y + 0.25, cw - 0.5, 34);
  });
  s.addNotes("Speaker: Nikhil (about 1:15). P1 numbers are means over the test repeats from "
    + "results/2026-11-27_p1_test_summary/summary.json. Limitations from CLAUDE.md pitfalls and docs/PROJECT_CONTEXT.md. Also "
    + "mention: the judge is the same model as the generator and was stricter than the "
    + "human (D22); runs go through the Claude Code harness on one seat (D20). TODO Nikhil: "
    + "add P2 conclusion once #18 and #23 land.");
}

// ---------------------------------------------------------------- 18. questions
function slideQuestions() {
  const s = pres.addSlide({ masterName: "TITLE", sectionTitle: "Close" });
  s.addText("Questions", { placeholder: "title" });
  s.addText("Code, prompts and run folders live in one repo; every number traces to a "
    + "results folder", { x: 0.8, y: 2.75, w: 7.6, h: 1.0, fontSize: 18,
    color: R.onSurface, transparency: 20, margin: 0, valign: "top", isTextBox: true,
    objectName: "subtitle" });
  layerSlabs(s);
  s.addNotes("All (about 1:00 plus questions). Total talk about 15:00 in v1; v2 adds slides "
    + "2, 3, 5, 7, 9 and 12, so owners should trim to hold the time.");
}

// ================================================================ v4 additions
// Numbers come from additions_numbers.json, written by additions_numbers.py from the P1 test
// summary (2026-12-01), the 12 P1 test run folders, the 2 P2 dev runs and the snapshot.
const ADD = readJson("docs/28_deck_build/additions_numbers.json");
const A1 = ADD.p1.conditions;
const AC = (c) => A1[COND[c]];
const A_SUMMARY = `results/${ADD.p1.summary}/summary.json`;
const A_REP = A1.c4_rag_verify.folders.length;
const P2D = ADD.p2_test;
const P2SUM = readJson(`results/${P2D.summary}/summary.json`).architectures;
const p2f1 = (arch) => P2SUM[arch].metrics.overall.f1.mean;
const MIMIC = ADD.mimic_v1_0;
const usd = (v, d = 3) => `$${v.toFixed(d)}`;
const pct = (v) => `${Math.round(v * 100)}%`;
const COST_NOTE = "$ = list-price estimate the Claude CLI reports per call, not a bill: all runs "
  + "used one Claude seat (D20)";
const CONDS = [["c1", "C1 Memory"], ["c2", "C2 Whole doc"], ["c3", "C3 RAG"],
  ["c4", "C4 + data check"]];

// ---------------------------------------------------------------- A1. tokenomics (main)
function slideTokenomics() {
  const tokShare = AC("c4").mean_input_tokens / AC("c2").mean_input_tokens;
  const dCost = AC("c4").answer_usd_per_question - AC("c3").answer_usd_per_question;
  const dAcc = AC("c4").answerable_accuracy - AC("c3").answerable_accuracy;
  const s = contentSlide("The RAG system", "Tokenomics  ·  Ryan  ·  Problem 1",
    "Checking the data scores higher than pasting in the whole document, with "
    + `${pct(tokShare)} of its tokens`,
    `Source: ${A_SUMMARY} (accuracy, tokens, latency); answer_cost_usd_estimate / n in each `
    + `test run’s metrics.json. All values: mean of ${A_REP} test repeats.`);
  // Scatter drawn with shapes (Google Slides drops native chart formatting on import).
  label(s, "Answerable accuracy vs input tokens per question", M, 2.05, 6.6);
  const X0 = M + 0.75;
  const X1 = M + 6.55;
  const Y0 = 6.0; // accuracy 0.6
  const Y1 = 2.75; // accuracy 0.9
  const lo = Math.log10(1000);
  const hi = Math.log10(50000);
  const sx = (t) => X0 + (Math.log10(t) - lo) / (hi - lo) * (X1 - X0);
  const sy = (a) => Y0 - (a - 0.6) / 0.3 * (Y0 - Y1);
  [0.6, 0.7, 0.8, 0.9].forEach((a) => {
    s.addShape(pres.shapes.LINE, { x: X0, y: sy(a), w: X1 - X0, h: 0,
      line: { color: GRID, width: 0.75 }, objectName: nm("ygrid") });
    text(s, a.toFixed(1), X0 - 0.55, sy(a) - 0.13, 0.42, 0.26, { fontSize: 11,
      color: R.muted, align: "right" });
  });
  [1000, 3000, 10000, 30000].forEach((t) => text(s, fmt(t), sx(t) - 0.45, Y0 + 0.08, 0.9,
    0.26, { fontSize: 11, color: R.muted, align: "center" }));
  text(s, "Mean input tokens per question (log scale)", X0, Y0 + 0.38, X1 - X0, 0.28,
    { fontSize: 11, color: R.muted, align: "center" });
  const place = { c1: [0.18, -0.12], c2: [-2.25, 0.12], c3: [0.18, -0.02],
    c4: [0.2, -0.3] };
  CONDS.forEach(([c, name]) => {
    const a = AC(c);
    const x = sx(a.mean_input_tokens);
    const y = sy(a.answerable_accuracy);
    const hiC = c === "c4";
    const d = hiC ? 0.3 : 0.24;
    dot(s, x - d / 2, y - d / 2, d, hiC ? R.accent : C.accent3);
    const [dx, dy] = place[c];
    s.addText([
      { text: name, options: { bold: true, fontSize: 13, color: R.text, breakLine: true } },
      { text: `${f3(a.answerable_accuracy)}  ·  ${fmt(a.mean_input_tokens)} tokens`,
        options: { fontSize: 11, color: R.muted } },
    ], { x: x + dx, y: y + dy - 0.2, w: 2.1, h: 0.5, margin: 0, valign: "top",
      align: dx < 0 ? "right" : "left", isTextBox: true, objectName: nm("pt-label") });
  });
  // Right: per-question cost table and the C3 -> C4 trade.
  const xT = 7.75;
  const wT = W - M - xT;
  label(s, "Per question", xT, 2.05, wT);
  const colW = [1.75, 1.05, 1.0, wT - 3.8];
  const hd = (t) => cell(t, { bold: true, fontSize: 12, color: R.muted, align: "center" });
  const rows = [[cell("", {}), hd("Tokens in"), hd("$ est."), hd("Latency")]];
  CONDS.forEach(([c, name]) => {
    const a = AC(c);
    const b = c === "c4";
    const o = { fontSize: 13, align: "center", bold: b };
    rows.push([cell(name, { fontSize: 13, bold: b }), cell(fmt(a.mean_input_tokens), o),
      cell(usd(a.answer_usd_per_question), o), cell(`${a.mean_latency_s.toFixed(1)} s`, o)]);
  });
  s.addTable(rows, { x: xT, y: 2.4, w: wT, colW, rowH: 0.4, fontFace: THEME.bodyFontFace,
    margin: TCELL, objectName: "tok-table" });
  stat(s, `+${usd(dCost, 2)}`, "more per question, C3 → C4", xT, 4.6, 2.3, 30);
  stat(s, `+${f3(dAcc)}`, "answerable accuracy, C3 → C4", xT + 2.45, 4.6, wT - 2.45, 30);
  text(s, `${COST_NOTE}. The judge adds ${usd(Math.min(...CONDS.map(([c]) =>
    AC(c).judge_usd_per_question)), 3)}–${usd(Math.max(...CONDS.map(([c]) =>
    AC(c).judge_usd_per_question)), 3)} per question.`, xT, 5.75, wT, 0.8,
  { fontSize: 11, color: R.muted });
  s.addNotes("Speaker: Ryan (about 0:45). Tokens are the bill: every model call is priced "
    + "per token, so cost per question follows input tokens. C2, the whole document, reads "
    + `${fmt(AC("c2").mean_input_tokens)} input tokens per question; C4 reads `
    + `${fmt(AC("c4").mean_input_tokens)}, ${pct(tokShare)} of that, and scores higher on the `
    + `answerable questions (${f3(AC("c4").answerable_accuracy)} vs `
    + `${f3(AC("c2").answerable_accuracy)}). Retrieval keeps the context small; the data `
    + `check adds about ${usd(dCost, 2)} per question over plain RAG for +${f3(dAcc)} accuracy. `
    + "C2 also only works when you already know which document to paste in. Sources: "
    + `${A_SUMMARY} for accuracy, tokens and latency (git commit ${ADD.p1.git_commit}); cost `
    + "per question = answer_cost_usd_estimate / n in each test run's metrics.json, mean of "
    + `${A_REP} repeats (C4 includes the planner call). Cost is the CLI's list-price `
    + "estimate, not a bill: runs went through one Claude seat (D20). Numbers collected by "
    + "docs/28_deck_build/additions_numbers.py.");
}

// ---------------------------------------------------------------- A2. other models (backup)
function slideOtherModels() {
  const s = contentSlide("Appendix", "Backup  ·  Other AI models",
    "Swapping the model is one config line; retrieval, SQL checks and scoring stay the same",
    `Source: configs/base.yaml (generation.model = ${CFG.model}); `
    + "src/medrag/generation/llm.py (get_backend); D20. Only this model was run.");
  const steps = [
    ["Question", "from the eval set", false],
    ["Retrieve", "BM25 + embeddings", false],
    ["Plan checks", "writes SQL (C4)", true],
    ["Run SQL", "read-only, capped", false],
    ["Answer", "cites evidence", true],
    ["Judge", "scores the answer", true],
  ];
  const bw = 1.72;
  const step = (CW - bw) / (steps.length - 1);
  const y = 2.2;
  const bh = 0.95;
  steps.forEach(([h, sub, llm], i) => {
    const x = M + i * step;
    box(s, { x, y, w: bw, h: bh, head: h, sub, fill: llm ? R.accent : R.card,
      color: llm ? R.onAccent : R.text, subColor: llm ? R.onAccent : R.muted,
      headSize: 14, subSize: 12, name: `om-${h}` });
    if (i > 0) arrow(s, x - step + bw + 0.05, y + bh / 2, x - 0.05, y + bh / 2);
  });
  dot(s, M, y + bh + 0.22, 0.16, R.accent);
  text(s, "Uses the LLM (the P2 agents too)", M + 0.25, y + bh + 0.16, 3.4, 0.28,
    { fontSize: 12, color: R.muted, valign: "middle" });
  s.addShape(pres.shapes.RECTANGLE, { x: M + 3.7, y: y + bh + 0.22, w: 0.16, h: 0.16,
    fill: { color: R.card }, line: { color: R.muted, width: 0.75 }, objectName: nm("key") });
  text(s, "No LLM: unchanged by a model swap", M + 3.95, y + bh + 0.16, 4.0, 0.28,
    { fontSize: 12, color: R.muted, valign: "middle" });
  const cols = [
    ["How to swap", R.muted, [
      `One line in configs/base.yaml: generation.model (now ${CFG.model})`,
      "One backend function per vendor, picked by get_backend() (today: claude_cli, fake)",
      "Contract: JSON that fits the answer schema, plus token usage and cost",
    ]],
    ["What to re-check", R.muted, [
      "Re-run the dev set before trusting a new model (our monitoring rule)",
      "Reliable JSON output and tool calls: the P2 agents depend on both",
      "A judge from another model family removes our same-model judge limit",
    ]],
    ["What we expect  ·  untested", R.alert, [
      "Smaller models lean more on retrieval and the data check, as C1 → C4 shows for "
        + "memory vs evidence",
      "Planner and judge are short calls: a cheaper model there cuts cost most safely",
      "Patient data needs a model inside the data-use agreement: an approved cloud service "
        + "or a local open-weight model",
    ]],
  ];
  const cw = (CW - 2 * 0.4) / 3;
  cols.forEach(([head, color, items], i) => {
    const x = M + i * (cw + 0.4);
    label(s, head, x, 4.0, cw, color);
    s.addText(items.map((t, j) => ({ text: t, options: { bullet: { indent: 14 },
      breakLine: j < items.length - 1 } })), { x, y: 4.35, w: cw, h: 2.4, fontSize: 14,
      color: R.text, margin: 0, valign: "top", paraSpaceAfter: 8, isTextBox: true,
      objectName: nm("om-col") });
  });
  s.addNotes("Backup for Q&A: how would this work with other AI models? The model is a config "
    + `value (configs/base.yaml generation.model = ${CFG.model}) behind a backend interface: `
    + "get_backend() in src/medrag/generation/llm.py picks claude_cli (headless Claude Code on "
    + "a seat) or fake (dry runs). A new vendor needs one function that returns schema-valid "
    + "JSON plus usage and cost; retrieval (BM25, bge-small, RRF), the SQL guardrails, the "
    + "eval set and the scoring do not use the LLM. We only ran one model (D20: Claude seat, "
    + "no API credits), so the right-hand column is expectation, not result. Any model change "
    + "means re-running the dev set first, the same rule as the monitoring plan.");
}

// ---------------------------------------------------------------- A3. scale + real data
function slideScale() {
  const c4 = AC("c4");
  const s = contentSlide("Appendix", "Backup  ·  Scale and real data",
    "The model writes the rules; SQL applies them to every row",
    "Source: snapshot information_schema (MIMIC-IV demo v1.0); PhysioNet MIMIC-IV demo page "
    + "(identical schema, 100 patients, no notes); PhysioNet GPT guidance (2023); "
    + "configs/base.yaml");
  stat(s, `${MIMIC.tables} · ${MIMIC.columns}`, "tables · columns in our MIMIC "
    + "v1.0 demo; the full release has the same schema", M, 2.05, 3.6, 34);
  stat(s, `${MIMIC.patients}`, "patients in the demo; real data adds rows, not columns",
    M + 4.0, 2.05, 3.6, 34);
  stat(s, `≤ ${CFG.maxQueries} × ${CFG.maxRows}`, "queries × rows the model "
    + "sees per question, at any data size", M + 8.0, 2.05, CW - 8.0, 34);
  const cw = (CW - 2 * 0.4) / 3;
  const cols = [
    ["Grows with the data", R.muted, [
      "SQL run time and storage: queries run in the database (DuckDB), not in the model",
      "Statistical power: with more than 100 patients, rare codes and distribution checks "
        + "become meaningful",
    ]],
    ["Stays flat", R.muted, [
      `Documentation: ${fmt(CORPUS.records)} sections whatever the patient count`,
      `Tokens per question: about ${fmt(c4.mean_input_tokens)} for C4 today`,
      `Columns to map: same ${MIMIC.columns}, so P2 cost per column holds`,
    ]],
    ["What real patient data changes", R.alert, [
      "Access under a data-use agreement: no online chat tools, only approved cloud model "
        + "services (PhysioNet)",
      "Queries should return counts, not patient rows",
      `Re-tune the ${CFG.sqlTimeout} s timeout and ${CFG.maxRows}-row cap`,
      "Clinical notes (not in the demo) would grow the corpus",
    ]],
  ];
  cols.forEach(([head, color, items], i) => {
    const x = M + i * (cw + 0.4);
    if (i < 2) {
      s.addShape(pres.shapes.RECTANGLE, { x, y: 3.55, w: cw, h: 3.2, fill: { color: R.card },
        line: NONE, objectName: nm("sc-panel") });
    }
    const pad = i < 2 ? 0.25 : 0;
    label(s, head, x + pad, 3.75, cw - 2 * pad, color);
    s.addText(items.map((t, j) => ({ text: t, options: { bullet: { indent: 14 },
      breakLine: j < items.length - 1 } })), { x: x + pad, y: 4.1, w: cw - 2 * pad, h: 2.55,
      fontSize: 14, color: R.text, margin: 0, valign: "top", paraSpaceAfter: 8,
      isTextBox: true, objectName: nm("sc-col") });
  });
  s.addNotes("Backup for Q&A: how does this scale, and does it work on real data? The key "
    + "design point: the model never reads the table. In P1 it sees retrieved passages and at "
    + `most ${CFG.maxQueries} query results of ${CFG.maxRows} rows (configs/base.yaml verify); `
    + "in P2 it writes a mapping spec per column, and SQL applies that rule to every row. So "
    + "token cost scales with questions and columns, and only the database work scales with "
    + `rows. Our MIMIC-IV v1.0 demo has ${MIMIC.tables} tables and ${MIMIC.columns} columns `
    + "(information_schema of the snapshot). PhysioNet's demo page: 'All tables from MIMIC-IV "
    + "were included in the demo dataset' and 'The demo shares an identical schema and "
    + "structure to the equivalent version of MIMIC-IV'; it excludes free-text notes. Real "
    + "data: full MIMIC-IV is credentialed access under a data-use agreement; PhysioNet's 2023 "
    + "guidance prohibits sending it to online platforms like ChatGPT and points to cloud "
    + "services (Azure OpenAI with human review opted out, Amazon Bedrock, Vertex AI, "
    + "Anthropic Claude). Sources: physionet.org/content/mimic-iv-demo/1.0/, "
    + "physionet.org/news/post/gpt-responsible-use. We did not run on full MIMIC.");
}

// ---------------------------------------------------------------- A4. cost detail (backup)
function slideCostDetail() {
  const sg = P2D.single;
  const mt = P2D.multi;
  const s = contentSlide("Appendix", "Backup  ·  Tokenomics detail",
    "Cost grows with questions and columns, not with rows",
    `Source: ${A_SUMMARY} and the P1 test runs’ metrics.json and outputs.jsonl (mean of `
    + `${A_REP} repeats); results/${P2D.summary}/summary.json`);
  // P1 table.
  const wL = 6.55;
  label(s, `P1  ·  per question  ·  test, mean of ${A_REP} repeats`, M, 2.05, wL);
  const colL = [1.75, 0.95, 0.95, 0.95, 0.95, wL - 5.55];
  const hd = (t) => cell(t, { bold: true, fontSize: 12, color: R.muted, align: "center" });
  const rows = [[cell("", {}), hd("Tokens in"), hd("Tokens out"), hd("$ answer"),
    hd("$ judge"), hd("Cached in")]];
  CONDS.forEach(([c, name]) => {
    const a = AC(c);
    const o = { fontSize: 13, align: "center", bold: c === "c4" };
    rows.push([cell(name, { fontSize: 13, bold: c === "c4" }), cell(fmt(a.mean_input_tokens), o),
      cell(fmt(a.mean_output_tokens), o), cell(usd(a.answer_usd_per_question), o),
      cell(usd(a.judge_usd_per_question), o), cell(pct(a.cache_read_share_of_input), o)]);
  });
  s.addTable(rows, { x: M, y: 2.4, w: wL, colW: colL, rowH: 0.4, fontFace: THEME.bodyFontFace,
    margin: TCELL, objectName: "cost-p1" });
  text(s, "Cached in = share of input tokens read from the prompt cache (cheaper per token).",
    M, 4.5, wL, 0.3, { fontSize: 11, color: R.muted });
  // P2 test table.
  const xR = M + wL + 0.5;
  const wR = W - M - xR;
  label(s, `P2  ·  per run of ${sg.n_columns} test columns  ·  mean of ${sg.n_repeats}`, xR,
    2.05, wR);
  const colR = [wR - 2.6, 1.3, 1.3];
  const rowsR = [[cell("", {}), hd("Single"), hd("Team of 3")]];
  [
    ["Strict F1", (a) => f3(p2f1(a === sg ? "single" : "multi"))],
    ["Model calls", (a) => fmt(a.model_calls)],
    ["Input tokens", (a) => fmt(a.input_tokens)],
    ["Output tokens", (a) => fmt(a.output_tokens)],
    ["$ estimate", (a) => usd(a.cost_usd_estimate, 2)],
    ["$ per column", (a) => usd(a.usd_per_column)],
    ["Latency", (a) => `${fmt(a.latency_s)} s`],
  ].forEach(([n, f]) => rowsR.push([cell(n, { fontSize: 13 }),
    cell(f(sg), { fontSize: 13, align: "center" }), cell(f(mt), { fontSize: 13,
      align: "center" })]));
  s.addTable(rowsR, { x: xR, y: 2.4, w: wR, colW: colR, rowH: 0.34,
    fontFace: THEME.bodyFontFace, margin: TCELL, objectName: "cost-p2" });
  text(s, "The single agent is both more accurate and cheaper (D29 verdict: single).", xR,
    5.2, wR, 0.3, { fontSize: 11, color: R.muted });
  // Budget rule and levers.
  const lo = sg.usd_per_column * MIMIC.columns;
  const hiV = mt.usd_per_column * MIMIC.columns;
  label(s, "Budget rule", M, 5.0, wL);
  text(s, [
    { text: `P1: questions × ${usd(AC("c4").answer_usd_per_question)} (C4)   `
      + `P2: columns × ${usd(sg.usd_per_column, 2)}–${usd(mt.usd_per_column, 2)}`,
    options: { bold: true, breakLine: true } },
    { text: `Rough projection at test rates: mapping all ${MIMIC.columns} MIMIC v1.0 columns `
      + `≈ ${usd(lo, 0)}–${usd(hiV, 0)}, the same for 100 patients or the full release.`,
    options: { color: R.muted } },
  ], M, 5.3, wL, 0.75, { fontSize: 14 });
  label(s, "Levers", xR, 5.45, wR);
  ["Prompt caching", "Smaller planner + judge", `Fewer passages (k = ${CFG.k})`,
    "Cache retrieval"].forEach((t, i) => pill(s, t, xR + (i % 2) * (wR / 2 + 0.05),
    5.78 + Math.floor(i / 2) * 0.44, wR / 2 - 0.05));
  text(s, COST_NOTE + ".", M, 6.45, CW - 1.0, 0.3, { fontSize: 11, color: R.muted });
  s.addNotes("Backup for Q&A: where does tokenomics come in? Every call is billed per input "
    + "and output token, so cost per question (P1) and per column (P2) is the unit. P1 numbers "
    + `are means over the ${A_REP} test repeats (${A_SUMMARY}; costs = answer and judge `
    + "cost estimates / n per run; cached share from usage in outputs.jsonl). P2 numbers are "
    + `the cost block of the P2 test runs, mean of ${sg.n_repeats} repeats per design `
    + `(results/${P2D.summary}/summary.json, commit ${P2D.git_commit}). Strict F1 was `
    + `${f3(p2f1("single"))} for the single agent vs ${f3(p2f1("multi"))} for the team, so the `
    + `cheaper design also won (D29). The team used ${fmt(mt.model_calls)} model calls vs `
    + `${fmt(sg.model_calls)} and left ${mt.needs_human_specs.toFixed(1)} specs per run for a `
    + "human. The projection multiplies the test cost per column by the number of columns in "
    + `the MIMIC v1.0 schema (${MIMIC.columns}); it is a rough linear estimate, not a run, and `
    + "the 4 test tables may not be typical. Levers we have not tested: prompt caching "
    + "(already visible in the cached share), a smaller model for the planner and judge, "
    + "fewer passages, caching retrieval. "
    + COST_NOTE + ".");
}

// ---------------------------------------------------------------- A5. bridge (main)
const ST = ADD.stoptime;
const DECISION_LOG = "Drive 04_results/p2/2026-12-05_p2_decision_card/decisions.jsonl";

function slideBridge() {
  const s = contentSlide("From answers to layers", "From answers to layers  ·  Ryan → Skylar",
    "How a checked answer becomes a layer rule: the model drafts it, SQL applies it, a "
    + "person signs off",
    `Source: src/medrag/tools.py; ${ST.doc}; snapshot query; ${DECISION_LOG}; report draft `
    + "2.5, 4.1");
  // Top: the five steps, tagged with the layer each one feeds.
  const gap = 0.32;
  const bw = (CW - 4 * gap) / 5;
  const steps = [
    ["bronze", "Bronze", "Raw tables + docs", "Frozen snapshot, opened read-only; "
      + `${fmt(CORPUS.records)} doc sections`],
    [null, "P1 tools", "Ask and check", "Retrieve the doc section, then query the data "
      + "(search_docs, profile_column, run_sql)"],
    [null, "P1 + P2", "Draft the rule", "Cleaning rules from P1 findings (special codes, "
      + "stored zeros); mapping specs from P2's agents"],
    ["silver", "Silver", "Apply in SQL, preview", "The rule runs over every row; the source "
      + "is never edited"],
    ["gold", "Gold", "A person signs off", "Judgment calls approved on a decision card, "
      + "and logged"],
  ];
  steps.forEach(([layer, tag, head, sub], i) => {
    const x = M + i * (bw + gap);
    label(s, tag, x, 2.0, bw, layer ? LAYER[layer] : R.muted);
    if (layer) {
      layerTint(s, layer, x, 2.32, bw, 1.55, `step-tint-${layer}`);
      s.addText([
        { text: head, options: { bold: true, fontSize: 15, color: R.text, breakLine: true } },
        { text: sub, options: { fontSize: 12, color: R.muted } },
      ], { x, y: 2.32, w: bw, h: 1.55, margin: 12, valign: "top", isTextBox: true,
        paraSpaceAfter: 2, objectName: nm("step") });
    } else {
      box(s, { x, y: 2.32, w: bw, h: 1.55, head, sub, headSize: 15, subSize: 12,
        valign: "top", name: "step" });
    }
    if (i < 4) arrow(s, x + bw + 0.04, 3.1, x + bw + gap - 0.04, 3.1);
  });
  text(s, "P2's agents call the same three tools as P1's data check, so every mapping "
    + "carries a doc citation and a query result as evidence.", M, 3.97, CW, 0.3,
  { fontSize: 12, color: R.muted });
  // Bottom: one real column, end to end.
  label(s, `One real column, end to end  ·  prescriptions.stoptime (P2 test, ${ST.run})`,
    M, 4.42, CW);
  const trace = [
    ["Doc", `${ST.doc}: “The prescribed start and stop time for the medication.”`],
    ["SQL", `${fmt(ST.inverted)} of ${fmt(ST.rows)} rows stop before they start; `
      + `${ST.null} are empty`],
    ["Agent", `maps it to ${ST.target.split(".")[1]}; the verifier flags the fix-up rule `
      + "for a person"],
    ["Person", `${ST.reviewer} approves an edited rule: an empty or inverted end becomes `
      + "the start time"],
    ["Silver", `preview: ${fmt(ST.n_changed)} of ${fmt(ST.n_rows)} rows change; the `
      + "original stoptime stays in Bronze"],
  ];
  const wT = 7.8;
  trace.forEach(([k, t], i) => {
    const y = 4.78 + i * 0.36;
    const color = k === "Silver" ? LAYER.silver : k === "Person" ? LAYER.gold : R.muted;
    text(s, k.toUpperCase(), M, y + 0.02, 0.85, 0.3, { fontSize: 10.5, bold: true, color,
      charSpacing: 1.5 });
    text(s, t, M + 0.9, y, wT - 0.9, 0.34, { fontSize: 13 });
  });
  s.addImage({ path: path.join(__dirname, "figures", "stoptime_conflict_evidence.png"),
    x: M + wT + 0.25, y: 4.72, w: 4.33 * 0.92, h: 1.88 * 0.92,
    altText: "Histogram: how long before their start the 755 inverted stop times fall" });
  // Honest status line.
  s.addShape(pres.shapes.RECTANGLE, { x: M, y: 6.6 - 0.02, w: 0.07, h: 0.3,
    fill: { color: R.accent }, line: NONE, objectName: nm("status-edge") });
  text(s, "Today the output is approved rules and a Silver preview; building the full Silver "
    + "and Gold tables from those rules is the next step.", M + 0.2, 6.6, CW - 0.2, 0.3,
  { fontSize: 13, bold: true });
  s.addNotes("Speaker: Ryan (about 0:45), then hand to Skylar. This is how question answering "
    + "turns into layers. Step 1: Bronze is the frozen snapshot plus the documentation "
    + `corpus (${fmt(CORPUS.records)} sections, corpus/corpus_v1.manifest.json). Step 2: the `
    + "model asks and checks: it retrieves the doc section, then runs SQL. These are the "
    + "search_docs, profile_column and run_sql tools in src/medrag/tools.py; P2's runner calls "
    + "the same tools (src/medrag_p2/run.py imports medrag.tools), so P1's data check is the "
    + "engine of P2's agents. Step 3: the checked answers become rules. From P1: special codes "
    + "(7/9, 77/99) set aside and the stored 5.4e-79 zeros rounded (D10, report 2.5). From P2: "
    + "a mapping spec per column with evidence. Step 4: SQL applies the rule to every row and "
    + "writes a Silver preview; the source is never edited. Step 5: judgment calls go to a "
    + "person on the decision card and are logged; that is where one team's (Gold) choices "
    + `live. The example: ${ST.doc} only says "the prescribed start and stop time"; SQL finds `
    + `${ST.inverted} of ${ST.rows} rows where stoptime < starttime and ${ST.null} empty. The `
    + `team design mapped it to ${ST.target}; the verifier left it for a person. `
    + `${ST.reviewer} approved an edited rule (${ST.rule}); ${ST.n_changed} of ${ST.n_rows} `
    + `rows changed in the preview. Logged note: "${ST.note}". Be honest: nothing builds the `
    + "full Silver or Gold tables yet (report 4.1); the output is rules plus a preview CSV. "
    + `Numbers: docs/28_deck_build/additions_numbers.py (snapshot query + ${DECISION_LOG}).`);
}

// ---------------------------------------------------------------- A6. close (main)
function slideClose() {
  const s = contentSlide("Close", "Back to the problem  ·  Nikhil",
    "Back to the problem: AI did the reading, checking and drafting; people signed off",
    `Source: ${SUMMARY_DIR}; results/${P2D.summary}; ${DECISION_LOG}; CLAUDE.md pitfalls`);
  const wL = 6.75;
  label(s, "The messy system of record  →  what the AI did", M, 2.05, wL);
  const sg = P2SUM.single.metrics;
  const rows = [
    ["P1", "Docs drift from the data", `With the data check, conflict questions rose from `
      + `${f3(qacc("c3", "conflict"))} to ${f3(qacc("c4", "conflict"))} (C3 → C4).`],
    ["P1", "Facts only the data knows", `Needs-the-data questions rose from `
      + `${f3(needAcc("c3"))} to ${f3(needAcc("c4"))}.`],
    ["P2", "Mapping to the standard (Silver)", `A single agent reached strict F1 `
      + `${f3(p2f1("single"))} with ${f3(sg.evidence.evidence_valid_share.mean)} valid `
      + `evidence, at ${fmt(P2D.single.model_calls)} model calls vs `
      + `${fmt(P2D.multi.model_calls)} for the team.`],
    ["P3", "Judgment calls (Gold)", `A person decided on the card: ${fmt(ST.n_changed)} of `
      + `${fmt(ST.n_rows)} rows changed, and the decision is logged.`],
    ["!", "Still a person's job", "Stored artifacts (zeros saved as 5.4 × 10⁻⁷⁹) mislead "
      + "the check, so a person writes that cleaning rule."],
  ];
  rows.forEach(([p, head, t], i) => {
    const y = 2.42 + i * 0.8;
    if (p === "!") {
      node(s, "!", M + 0.09, y + 0.07, R.alert, C.background2);
    } else {
      pChip(s, p, M, y, 0.55);
    }
    s.addText([
      { text: head, options: { bold: true, fontSize: 14, color: R.text, breakLine: true } },
      { text: t, options: { fontSize: 13, color: R.text } },
    ], { x: M + 0.75, y: y - 0.04, w: wL - 0.75, h: 0.76, margin: 0, valign: "top",
      isTextBox: true, objectName: nm("circle-row") });
  });
  const xR = M + wL + 0.45;
  const cw = (W - M - xR - 0.25) / 2;
  label(s, "Limits", xR, 2.05, cw * 2 + 0.25);
  [
    [String(MIMIC.patients), "patients: distribution checks are weak"],
    ["1", "ETL team’s choices = our answer key"],
    ["v1.0", "data vs v2.x docs (a deliberate test case)"],
    [String(N_REP), "test repeats; answerable accuracy moved by up to "
      + `${MAX_SPREAD[1].toFixed(2)} between them (${MAX_SPREAD[0].toUpperCase()})`],
    [String(N_ANS), "answerable test questions: gaps under about 0.1 cannot be separated"],
    [String(P2D.single.n_columns), "P2 test columns; cleaning-rule accuracy not scored"],
  ].forEach(([n, l], i) => {
    const x = xR + (i % 2) * (cw + 0.25);
    const y = 2.42 + Math.floor(i / 2) * 1.3;
    s.addShape(pres.shapes.RECTANGLE, { x, y, w: cw, h: 1.18, fill: { color: R.card },
      line: NONE, objectName: nm("limit") });
    s.addText([
      { text: n, options: { fontSize: 24, bold: true, color: R.text, breakLine: true,
        fontFace: THEME.headFontFace } },
      { text: l, options: { fontSize: 11, color: R.muted } },
    ], { x: x + 0.18, y: y + 0.1, w: cw - 0.36, h: 1.0, margin: 0, valign: "top",
      isTextBox: true, objectName: nm("limit-text") });
  });
  s.addText("AI does the reading, checking and drafting; people sign off. Next: build the "
    + "full Silver and Gold tables from approved rules.", {
    shape: pres.shapes.RECTANGLE, x: M, y: 6.38, w: CW, h: 0.46, fill: { color: R.accent },
    line: NONE, fontSize: 14, bold: true, color: R.onAccent, margin: 10, valign: "middle",
    isTextBox: true, objectName: "close-band" });
  s.addNotes("Speaker: Nikhil (about 0:50). Come back to the opening slide: a messy system of "
    + "record whose manual drifts from its data. Docs drift: conflict questions went from "
    + `${f3(qacc("c3", "conflict"))} to ${f3(qacc("c4", "conflict"))} once the model could `
    + `check the data; needs-the-data questions from ${f3(needAcc("c3"))} to `
    + `${f3(needAcc("c4"))} (${SUMMARY_DIR}/summary.json, ${MEAN_OF}). Overall, checking the `
    + "data is clearly ahead of memory and RAG (paired tests); it is not separable from "
    + `reading the whole document on ${N_ANS} questions. Mapping: single agent strict F1 `
    + `${f3(p2f1("single"))} vs ${f3(p2f1("multi"))} for the team of three, at less than half `
    + "the model calls; the team's verifier caught 25% of wrong specs and flagged 13% of "
    + `right ones (results/${P2D.summary}/summary.json). Judgment: ${ST.reviewer} approved the `
    + `stoptime rule on the card, ${ST.n_changed} of ${ST.n_rows} rows (${DECISION_LOG}). `
    + "Where it fails: zeros stored as 5.4e-79 (D10) made a '= 0' check find nothing, so that "
    + "cleaning rule stays a human one. Limits: CLAUDE.md pitfalls and docs/PROJECT_CONTEXT.md; "
    + "also the judge is the same model as the generator and was stricter than the human "
    + "(D22), and runs went through the Claude Code harness on one seat (D20). Close on the "
    + "band: AI does the reading, checking and drafting; people sign off. Building the full "
    + "Silver and Gold tables from the approved rules is the next step.");
}

// ---------------------------------------------------------------- build
const DECK = [
  ["Opening", [slideTitle, slideSummary]],
  ["The problem", [slideProblem, slideDatasets, slideManualVsData, slideMedallion]],
  ["The RAG system", [slideRagPipeline, slideConditions, slideC4, slideP1Results,
    slideHelpsFails]],
  ["Agentic workflows", [slideMappingExample, slideAgents, slideP2Results,
    slideDecisionCard]],
  ["Close", [slideConflictsOps, slideLimits, slideQuestions]],
];
const SAMPLER = [
  ["Opening", [slideTitle]],
  ["The problem", [slideManualVsData]],
  ["The RAG system", [slideRagPipeline]],
];

const ADDITION_SLIDES = [
  ["The RAG system", [slideTokenomics]],
  ["Appendix", [slideOtherModels, slideScale, slideCostDetail]],
  ["From answers to layers", [slideBridge]],
  ["Close", [slideClose]],
];

async function main() {
  for (const [section, fns] of ADDITIONS ? ADDITION_SLIDES : SAMPLE ? SAMPLER : DECK) {
    pres.addSection({ title: section });
    fns.forEach((fn) => fn());
  }
  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, { name: THEME.name, colors: THEME.colors });
  console.log(`wrote ${OUT} (${THEME.name})`);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
