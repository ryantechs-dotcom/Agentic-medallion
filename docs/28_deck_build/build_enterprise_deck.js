// Build the enterprise storytelling deck on taming messy Systems of Record (SOR)
// with RAG, SQL verification, and tool-using agents.
//
// Usage:
//   NODE_PATH=<node_modules with pptxgenjs> node docs/28_deck_build/build_enterprise_deck.js [--exec]
//
// Every count and metric is read directly from configs/, corpus/, eval/, and results/.
"use strict";

const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");

const REPO = path.resolve(__dirname, "..", "..");
// --exec builds only the 7 light slides of the 8-minute talk; make_8min.py merges them with
// out/28_deck_final.pptx, whose slides become the appendix.
const EXEC = process.argv.includes("--exec");
const OUT = path.join(__dirname, "out",
  EXEC ? "28_deck_8min_slides.pptx" : "sor_rag_agents_story.pptx");
const FIG_DIR = path.join(__dirname, "figures");

// ---------------------------------------------------------------- Slate & Amber Palette
const PAL = {
  ink: "1B2A3A",
  bg: "F1F3F6",
  card: "FFFFFF",
  amber: "E8A33D",
  amberSoft: "FDF3E3",
  bronze: "C47A3A",
  bronzeSoft: "F7EDE4",
  silver: "8F9BA8",
  silverSoft: "EDF0F3",
  gold: "D4AF37",
  goldSoft: "FAF5E3",
  alert: "C0392B",
  alertSoft: "FBECEB",
  muted: "5F6B7A",
  grid: "D9DEE5",
  compBar: "B9C2CC",
  white: "FFFFFF",
};

const FONT = { head: "Cambria", body: "Calibri", mono: "Consolas" };
const W = 13.333;
const H = 7.5;
const M = 0.6;
const CW = W - 2 * M;
const NONE = { type: "none" };

// ---------------------------------------------------------------- Load data dynamically
const readText = (rel) => fs.readFileSync(path.join(REPO, rel), "utf8");
const readJson = (rel) => JSON.parse(readText(rel));

function parseCsv(text) {
  const rows = [];
  let row = [];
  let cur = "";
  let inQuotes = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (inQuotes) {
      if (ch === "\"" && text[i + 1] === "\"") { cur += "\""; i++; }
      else if (ch === "\"") inQuotes = false;
      else cur += ch;
    } else if (ch === "\"") {
      inQuotes = true;
    } else if (ch === ",") {
      row.push(cur); cur = "";
    } else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(cur); rows.push(row); row = []; cur = "";
    } else {
      cur += ch;
    }
  }
  if (cur || row.length) { row.push(cur); rows.push(row); }
  const [head, ...body] = rows.filter((r) => r.length > 1);
  return body.map((r) => Object.fromEntries(head.map((h, idx) => [h, r[idx]])));
}

function yamlVal(text, section, key) {
  const block = text.split(/^(?=\S)/m).find((b) => b.startsWith(`${section}:`));
  const m = block && block.match(new RegExp(`^\\s+${key}:\\s*([^#\\s]+)`, "m"));
  if (!m) throw new Error(`yaml: ${section}.${key} not found`);
  return m[1].replace(/^"|"$/g, "");
}

const BASE = readText("configs/base.yaml");
const P2CFG = readText("configs/p2.yaml");
const p2num = (re) => {
  const m = P2CFG.match(re);
  if (!m) throw new Error(`p2.yaml: ${re} not found`);
  return Number(m[1]);
};

const CFG = {
  k: Number(yamlVal(BASE, "retrieval", "k")),
  rrfK: Number(yamlVal(BASE, "retrieval", "rrf_k")),
  candidates: Number(yamlVal(BASE, "retrieval", "candidates")),
  maxChunkTokens: Number(yamlVal(BASE, "retrieval", "max_chunk_tokens")),
  maxQueries: Number(yamlVal(BASE, "verify", "max_queries")),
  maxRows: Number(yamlVal(BASE, "verify", "max_rows")),
  sqlTimeout: Number(yamlVal(BASE, "verify", "timeout_s")),
  embed: yamlVal(BASE, "retrieval", "embedding_model").split("/").pop(),
  model: yamlVal(BASE, "generation", "model"),
  singleSteps: p2num(/single:\s*\n\s+max_steps:\s*(\d+)/),
  retrieverSteps: p2num(/retriever_max_steps:\s*(\d+)/),
  verifierSteps: p2num(/verifier_max_steps:\s*(\d+)/),
  revisions: p2num(/revision_rounds:\s*(\d+)/),
};

const CORPUS = readJson("corpus/corpus_v1.manifest.json");
const P1_SUM = readJson("results/2026-12-01_p1_test_summary/summary.json");
const P1_PAIRED = readJson("results/2026-12-05_p1_paired_tests_bonferroni/summary.json");
const P1_FAITH = readJson("results/2026-11-27_p1_test_faithfulness/hand_check_scores.json");
const P1_FAITH_SUM = readJson("results/2026-11-27_p1_test_faithfulness/summary.json");
const P2_SUM = readJson("results/2026-12-05_p2_test_summary/summary.json");
const ADD = readJson("docs/28_deck_build/additions_numbers.json");

const QUESTIONS = parseCsv(readText("eval/questions.csv"));
const GT_ROWS = parseCsv(readText("eval/p2/p2_ground_truth.csv"));
const PROFILE_ROWS = parseCsv(readText("results/2026-11-10_p3_profile/column_profile.csv"));

const N_QUESTIONS = QUESTIONS.length;
const N_DEV_Q = QUESTIONS.filter((r) => r.split === "dev").length;
const N_TEST_Q = QUESTIONS.filter((r) => r.split === "test").length;
const N_GT_ROWS = GT_ROWS.length;
const N_GT_TEST_ROWS = GT_ROWS.filter((r) => r.split === "test").length;
const N_GT_TEST_COLS = new Set(
  GT_ROWS.filter((r) => r.split === "test").map((r) => `${r.source_table}.${r.source_column}`)
).size;
const N_PROF_TABLES = new Set(PROFILE_ROWS.map((r) => `${r.schema}.${r.table}`)).size;
const N_PROF_COLS = PROFILE_ROWS.length;
// Structure-aware chunks of corpus_v1 (max_chunk_tokens=300, D18/D21), as indexed by C3.
const N_CHUNKS = readJson("results/2026-11-18_p1_retrieval_hybrid/metrics.json").n_chunks;

const COND = {
  c1: "c1_closed_book",
  c2: "c2_long_context",
  c3: "c3_rag",
  c4: "c4_rag_verify",
};
const stat1 = (c, key) => P1_SUM.conditions[COND[c]].metrics[key];
const acc1 = (c) => stat1(c, "answerable_accuracy").mean;
const qacc1 = (c, q) => stat1(c, `accuracy_qtype_${q}`).mean;
const needAcc1 = (c) => stat1(c, "accuracy_needs_data_yes").mean;
const N_ANS = stat1("c4", "answerable_n").mean;
const N_REP = P1_SUM.conditions[COND.c4].n_repeats;
const N_UNANS = stat1("c4", "n").mean - N_ANS;

const paired = (a, b) => P1_PAIRED.pairs.find((p) => p.a === COND[a] && p.b === COND[b]).stats;
const p2s = P2_SUM.architectures.single.metrics;
const p2m = P2_SUM.architectures.multi.metrics;
const p2dS = ADD.p2_test.single;
const p2dM = ADD.p2_test.multi;
const MIMIC = ADD.mimic_v1_0;
const ST = ADD.stoptime;

const f3 = (v) => v.toFixed(3);
const f1 = (v) => v.toFixed(1);
const fmt = (n) => Math.round(n).toLocaleString("en-US");
const usd = (v, d = 2) => `$${v.toFixed(d)}`;

// ---------------------------------------------------------------- Presentation setup
const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE";
pres.theme = { headFontFace: FONT.head, bodyFontFace: FONT.body };
pres.title = "Taming Messy Systems of Record with RAG and Data-Verifying Agents";
pres.author = "Ryan Dsouza";

let objSeq = 0;
const nm = (base) => `${base}-${++objSeq}`;

pres.defineSlideMaster({
  title: "TITLE_DARK",
  background: { color: PAL.ink },
});

pres.defineSlideMaster({
  title: "CONTENT_SLATE",
  background: { color: PAL.bg },
  slideNumber: {
    x: W - M - 0.6, y: 6.95, w: 0.6, h: 0.28,
    fontSize: 10, fontFace: FONT.body, color: PAL.muted, align: "right", margin: 0,
  },
});

const addedSections = new Set();
function addSlideInSection(masterName, section) {
  if (!addedSections.has(section)) {
    pres.addSection({ title: section });
    addedSections.add(section);
  }
  return pres.addSlide({ masterName, sectionTitle: section });
}

function contentSlide(section, kicker, title, source) {
  const s = addSlideInSection("CONTENT_SLATE", section);
  s.addText(kicker.toUpperCase(), {
    x: M, y: 0.36, w: CW, h: 0.26, fontSize: 10.5, bold: true, charSpacing: 2,
    fontFace: FONT.body, color: PAL.muted, margin: 0, valign: "top", isTextBox: true,
    objectName: nm("kicker"),
  });
  s.addText(title, {
    x: M, y: 0.64, w: CW, h: 1.05, fontSize: 25, bold: true,
    fontFace: FONT.head, color: PAL.ink, margin: 0, valign: "top", isTextBox: true,
    objectName: nm("title"),
  });
  // Thin hairline under title
  s.addShape(pres.shapes.LINE, {
    x: M, y: 1.76, w: CW, h: 0, line: { color: PAL.grid, width: 0.75 }, objectName: nm("hdr-rule"),
  });
  if (source) {
    s.addText(source, {
      x: M, y: 6.95, w: CW - 0.8, h: 0.28, fontSize: 9.5, fontFace: FONT.body,
      color: PAL.muted, margin: 0, valign: "top", isTextBox: true, objectName: nm("source"),
    });
  }
  return s;
}

function label(s, text, x, y, w, color = PAL.muted, align = "left") {
  s.addText(text.toUpperCase(), {
    x, y, w, h: 0.26, fontSize: 10, bold: true, charSpacing: 1.5, fontFace: FONT.body,
    color, margin: 0, align, valign: "top", isTextBox: true, objectName: nm("label"),
  });
}

function txt(s, t, x, y, w, h, o = {}) {
  s.addText(t, {
    x, y, w, h, fontSize: 13.5, fontFace: FONT.body, color: PAL.ink,
    margin: 0, valign: "top", isTextBox: true, objectName: nm(o.name || "txt"), ...o,
  });
}

function card(s, { x, y, w, h, fill = PAL.card, lineColor = null, lineW = 1, name = "card" }) {
  s.addShape(pres.shapes.RECTANGLE, {
    x, y, w, h, fill: { color: fill },
    line: lineColor ? { color: lineColor, width: lineW } : NONE,
    objectName: nm(name),
  });
}

function box(s, { x, y, w, h, head, sub, fill = PAL.card, color = PAL.ink, subColor = PAL.muted,
  headSize = 14, subSize = 11.5, line = null, lineW = 1, align = "left", valign = "middle",
  pad = 10, name = "box" }) {
  const runs = [{
    text: head,
    options: { bold: true, fontSize: headSize, color, fontFace: FONT.body, breakLine: Boolean(sub) },
  }];
  if (sub) runs.push({ text: sub, options: { fontSize: subSize, color: subColor, fontFace: FONT.body } });
  s.addText(runs, {
    shape: pres.shapes.RECTANGLE, x, y, w, h, fill: { color: fill },
    line: line ? { color: line, width: lineW } : NONE,
    margin: pad, valign, align, isTextBox: true, paraSpaceAfter: 2, objectName: nm(name),
  });
}

function badge(s, n, x, y, fill = PAL.ink, textColor = PAL.white, d = 0.34) {
  s.addShape(pres.shapes.OVAL, {
    x, y, w: d, h: d, fill: { color: fill }, line: NONE, objectName: nm("dot"),
  });
  s.addText(String(n), {
    x, y, w: d, h: d, fontSize: 11.5, bold: true, fontFace: FONT.body, color: textColor,
    align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: nm("node"),
  });
}

function arrow(s, x1, y1, x2, y2, { color = PAL.muted, width = 1.25, head = true } = {}) {
  s.addShape(pres.shapes.LINE, {
    x: Math.min(x1, x2), y: Math.min(y1, y2),
    w: Math.abs(x2 - x1) || 0.001, h: Math.abs(y2 - y1) || 0.001,
    flipV: (y2 < y1) !== (x2 < x1), flipH: x2 < x1,
    line: { color, width, ...(head ? { endArrowType: "triangle" } : {}) },
    objectName: nm("arrow"),
  });
}

function pill(s, t, x, y, w, color = PAL.muted, fill = PAL.card, h = 0.34, fontSize = 10.5) {
  s.addText(t, {
    shape: pres.shapes.ROUNDED_RECTANGLE, rectRadius: 0.16, x, y, w, h,
    fill: { color: fill }, line: { color, width: 0.75 }, fontSize, fontFace: FONT.body,
    color, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: nm("pill"),
  });
}

function statTile(s, num, sub, x, y, w, { numColor = PAL.ink, numSize = 30, fill = PAL.card,
  line = null, h = 1.12 } = {}) {
  card(s, { x, y, w, h, fill, lineColor: line, name: "stat-card" });
  s.addText([
    { text: num, options: { fontSize: numSize, bold: true, fontFace: FONT.head, color: numColor,
      breakLine: true } },
    { text: sub, options: { fontSize: 11, fontFace: FONT.body, color: PAL.muted } },
  ], {
    x: x + 0.16, y: y + 0.12, w: w - 0.32, h: h - 0.2, margin: 0, valign: "top",
    isTextBox: true, objectName: nm("stat-txt"),
  });
}

const TCELL = [0.03, 0.08, 0.03, 0.08];
const tcell = (t, o = {}) => ({
  text: t,
  options: {
    border: [NONE, NONE, { pt: 0.75, color: PAL.grid }, NONE],
    color: PAL.ink, valign: "middle", fontFace: FONT.body, ...o,
  },
});

// ================================================================ SLIDE 1: TITLE
function slide1Title() {
  const s = addSlideInSection("TITLE_DARK", "Opening");

  // Accent bar
  s.addShape(pres.shapes.RECTANGLE, {
    x: 0.8, y: 1.12, w: 0.65, h: 0.07, fill: { color: PAL.amber }, line: NONE, objectName: "title-bar",
  });
  s.addText("ENTERPRISE DATA & AI ARCHITECTURE  \u00b7  EMPIRICAL CASE STUDY", {
    x: 0.8, y: 1.32, w: 8.2, h: 0.3, fontSize: 11, bold: true, charSpacing: 2,
    fontFace: FONT.body, color: PAL.amber, margin: 0, isTextBox: true, objectName: "title-kicker",
  });
  s.addText("Taming Messy Systems of Record with RAG and Data-Verifying Agents", {
    x: 0.8, y: 1.75, w: 7.75, h: 2.05, fontSize: 38, bold: true, fontFace: FONT.head,
    color: PAL.white, margin: 0, valign: "top", isTextBox: true, objectName: "title-main",
  });
  s.addText(
    "As enterprises scale, operational databases and their supporting manuals drift apart. "
    + "We tested how hybrid retrieval, read-only SQL checks, and tool-using agents turn "
    + "undocumented legacy tables into governed Bronze, Silver, and Gold data layers.",
    {
      x: 0.8, y: 3.92, w: 7.55, h: 1.35, fontSize: 16.5, fontFace: FONT.body,
      color: "D5DCE4", margin: 0, valign: "top", isTextBox: true, objectName: "title-sub",
    }
  );
  s.addText("Proof-Point Testbed: MIMIC-IV  \u00b7  OMOP CDM  \u00b7  CDC NHANES  |  "
    + `${N_PROF_TABLES} Tables  \u00b7  ${fmt(N_PROF_COLS)} Columns  \u00b7  ${fmt(CORPUS.records)} Doc Sections`, {
    x: 0.8, y: 6.22, w: 8.0, h: 0.32, fontSize: 11.5, fontFace: FONT.body,
    color: "9AA6B4", margin: 0, isTextBox: true, objectName: "title-meta",
  });

  // Medallion architecture slabs on right
  const slabs = [
    { name: "GOLD", sub: "Governed business rules & human sign-off", color: PAL.gold, w: 2.85 },
    { name: "SILVER", sub: "Standardized fields & validated mappings", color: PAL.silver, w: 3.35 },
    { name: "BRONZE", sub: "Immutable raw system of record + manuals", color: PAL.bronze, w: 3.85 },
  ];
  const rightX = W - 0.75;
  slabs.forEach((sl, i) => {
    const y = 2.55 + i * 1.15;
    s.addShape(pres.shapes.RECTANGLE, {
      x: rightX - sl.w, y, w: sl.w, h: 0.92,
      fill: { color: "24364A" }, line: { color: sl.color, width: 1.5 }, objectName: `slab-${i}`,
    });
    s.addShape(pres.shapes.RECTANGLE, {
      x: rightX - sl.w, y, w: 0.08, h: 0.92,
      fill: { color: sl.color }, line: NONE, objectName: `slab-stripe-${i}`,
    });
    s.addText([
      { text: sl.name, options: { bold: true, fontSize: 13, charSpacing: 1.5, color: sl.color, breakLine: true } },
      { text: sl.sub, options: { fontSize: 12.5, color: PAL.white } },
    ], {
      x: rightX - sl.w + 0.22, y, w: sl.w - 0.34, h: 0.92,
      fontFace: FONT.body, margin: 0, valign: "middle", isTextBox: true, objectName: `slab-txt-${i}`,
    });
  });

  s.addNotes(
    "Opening hook: Every growing enterprise relies on Systems of Record (ERP, EHR, billing, CRM). "
    + "Early on, engineers know what every column means. As companies scale through acquisitions, "
    + "new products, and schema migrations, the database and its manuals drift apart. This deck tells "
    + "the story of how RAG paired with live read-only data verification and tool-using agents can "
    + "untangle that debt into clean Medallion layers."
  );
}

// ================================================================ SLIDE 2: THE SCALING PROBLEM
function slide2ScalingProblem() {
  const s = contentSlide(
    "The Problem",
    "Part 1  \u00b7  The problem  \u00b7  The enterprise scaling trap",
    "As enterprises scale, Systems of Record accumulate hidden debt—and manuals drift from reality",
    "Evidence sources: docs/PROJECT_CONTEXT.md; DECISIONS D5, D10, D19, D24; 105-table snapshot profile"
  );

  // Left: Enterprise scaling diagram
  label(s, "How systems of record rot at scale", M, 1.98, 5.75);
  box(s, {
    x: M, y: 2.32, w: 5.75, h: 0.88, fill: PAL.card, line: PAL.grid,
    head: "Day 1: Clean schema + shared tribal context",
    sub: "One team owns the app, the database, and the documentation.",
    headSize: 13.5, subSize: 11.5, valign: "middle",
  });
  arrow(s, M + 2.875, 3.22, M + 2.875, 3.5, { color: PAL.muted });
  box(s, {
    x: M, y: 3.52, w: 5.75, h: 0.88, fill: PAL.silverSoft, line: PAL.silver,
    head: "Growth: M&A, new lines of business, release upgrades",
    sub: "Tables get overloaded; docs update on different schedules than ETL pipelines.",
    headSize: 13.5, subSize: 11.5, valign: "middle",
  });
  arrow(s, M + 2.875, 4.42, M + 2.875, 4.7, { color: PAL.alert });

  // Production data vs Manuals split box
  const dw = 2.48;
  box(s, {
    x: M, y: 4.72, w: dw, h: 1.02, fill: PAL.card, line: PAL.ink,
    head: "Live SOR Data", sub: "What was actually written",
    align: "center", headSize: 14, subSize: 11,
  });
  txt(s, "\u2260", M + dw + 0.05, 4.9, 0.68, 0.68, {
    fontSize: 30, bold: true, color: PAL.alert, align: "center", valign: "middle",
  });
  box(s, {
    x: M + dw + 0.78, y: 4.72, w: dw, h: 1.02, fill: PAL.card, line: PAL.alert,
    head: "Manuals & Wikis", sub: "What docs claim it means",
    align: "center", headSize: 14, subSize: 11,
  });

  // Amber core question box
  s.addText(
    "Core question: Can AI read scattered manuals AND verify them against live tables "
    + "before downstream teams build reports on top?",
    {
      shape: pres.shapes.RECTANGLE, x: M, y: 5.92, w: 5.75, h: 0.85,
      fill: { color: PAL.amber }, line: NONE, fontSize: 13, bold: true, fontFace: FONT.body,
      color: PAL.ink, margin: 12, valign: "middle", isTextBox: true, objectName: "core-q",
    }
  );

  // Right: Four enterprise symptoms with concrete proof points
  const xR = 6.75;
  const wR = W - M - xR;
  label(s, "Four ways enterprise SORs break", xR, 1.98, wR);
  const symptoms = [
    [
      "1", "Overloaded tables",
      "One catch-all table stores dozens of concepts differentiated only by local item codes.",
    ],
    [
      "2", "Scattered institutional knowledge",
      "Business logic lives outside the database—in codebooks, table specs, and ETL scripts.",
    ],
    [
      "3", "Silent schema & code drift",
      "Docs describe the latest release while older records keep the old format; special codes look like real numbers.",
    ],
    [
      "4", "Ingestion & storage artifacts",
      "Export tools encode values differently from the spec, breaking naive SQL filters.",
    ],
  ];
  symptoms.forEach(([num, head, desc], i) => {
    const y = 2.32 + i * 1.03;
    card(s, { x: xR, y, w: wR, h: 0.93, fill: PAL.card, lineColor: i >= 2 ? PAL.alert : null, lineW: 0.75 });
    badge(s, num, xR + 0.16, y + 0.16, i >= 2 ? PAL.alert : PAL.ink, PAL.white, 0.32);
    s.addText([
      { text: head, options: { bold: true, fontSize: 14, color: PAL.ink, breakLine: true } },
      { text: desc, options: { fontSize: 12.5, color: PAL.ink } },
    ], {
      x: xR + 0.6, y: y + 0.06, w: wR - 0.76, h: 0.81,
      fontFace: FONT.body, margin: 0, valign: "middle", isTextBox: true, objectName: nm("symp"),
    });
  });
  txt(s, "Each trait shows up in our test bed: slides 5\u20136.", xR, 6.5, wR, 0.3, {
    fontSize: 11.5, italic: true, color: PAL.muted, name: "trait-footer",
  });

  s.addNotes(
    "Speaker: Nikhil (about 0:45). Keep this general; the details from our data come on slides "
    + "5-6. This is why the problem matters for any scaling organization: when an enterprise grows, "
    + "schemas get overloaded, documentation fragments across wikis/codebooks/release notes, and "
    + "upgrades leave historic tables on older versions. Reading the manual alone repeats stale specs; "
    + "querying data alone risks mistaking sentinel codes like 7/9 or 55555 for real values. "
    + "In our testbed, 12 of 27 shared MIMIC tables changed columns between v1.0 and v2.2, and "
    + "NHANES zeros were exported as 5.4e-79 across 23,897 cells (report draft, tabular EDA). "
    + "One example per trait if asked: (1) overloaded table: MIMIC v1.0 chartevents ("
    + `${fmt(MIMIC.chartevents_rows)} rows) holds every bedside measurement, told apart by itemid `
    + "(snapshot count, additions_numbers.py); (2) scattered knowledge: "
    + `${fmt(CORPUS.records)} doc sections across the MIMIC, OMOP and NHANES documentation `
    + "(corpus_v1.manifest.json); (3) code drift: only 31% of NHANES refused or don't-know cells "
    + "use 7 or 9, the rest use 77, 99, 777, 999 and longer codes (results/2026-11-10_p3_profile; "
    + "the unknown code 55555 is counted separately); (4) storage artifacts: zeros stored as "
    + "5.4e-79, so DMDHHSZA = 0 returns no rows instead of 6,183 (D10)."
  );
}

// ================================================================ SLIDE 2b: OUR PROPOSAL
function slidePlaybook() {
  const s = contentSlide(
    "Our Proposal",
    "Part 1  \u00b7  Our proposal",
    "Our proposal: five steps that turn any messy system of record into medallion layers",
    "Sources: src/medrag/tools.py (search_docs, profile_column, run_sql; src/medrag_p2/run.py "
    + "imports the same tools); corpus/corpus_v1.manifest.json; report draft 4.1"
  );
  label(s, "Five steps, Bronze to Gold", M, 1.95, 5.5);
  txt(s, "Works the same for an ERP, CRM, billing system or hospital record.", M + 5.5, 1.93,
    CW - 5.5, 0.3, { fontSize: 12, italic: true, color: PAL.muted, align: "right",
      name: "pb-sub" });
  const steps = [
    ["Bronze", PAL.bronze, PAL.bronzeSoft, "Freeze and index", "Pipeline",
      "Copy the system of record read-only and index its manuals, codebooks and wikis.",
      `${N_PROF_TABLES} tables profiled; ${fmt(CORPUS.records)} doc sections indexed`],
    ["Bronze", PAL.bronze, PAL.bronzeSoft, "Ask and check", "AI: RAG + SQL",
      "Retrieval finds the manual section; read-only SQL checks it against the data.",
      `Problem 1: ${N_TEST_Q} test questions, four ways to answer`],
    ["Silver", PAL.silver, PAL.silverSoft, "Draft the mapping", "AI agent",
      "An agent maps each column to the target model, with doc and SQL evidence.",
      `Problem 2: ${N_GT_TEST_COLS} test columns mapped to OMOP`],
    ["Silver", PAL.silver, PAL.silverSoft, "Apply and preview", "SQL engine",
      "SQL runs each approved rule on every row; the source is never edited.",
      `stoptime rule: ${fmt(ST.n_changed)} of ${fmt(ST.rows)} rows changed in the preview`],
    ["Gold", PAL.gold, PAL.goldSoft, "Sign off", "A person",
      "Judgment calls are decided on a decision card, and every decision is logged.",
      "the stoptime decision card (slide 13)"],
  ];
  const gap = 0.3;
  const w = (CW - gap * (steps.length - 1)) / steps.length;
  const y0 = 2.38;
  const h = 3.22;
  steps.forEach(([layer, accent, fill, head, who, desc, ours], i) => {
    const x = M + i * (w + gap);
    const isAi = who.startsWith("AI");
    card(s, { x, y: y0, w, h, fill, lineColor: isAi ? PAL.amber : accent, lineW: isAi ? 2 : 1,
      name: "pb-card" });
    s.addShape(pres.shapes.RECTANGLE, {
      x, y: y0, w, h: 0.07, fill: { color: accent }, line: NONE, objectName: nm("pb-stripe"),
    });
    label(s, layer, x + 0.16, y0 + 0.18, w - 0.32, layer === "Gold" ? "8A6D12" : PAL.ink);
    badge(s, i + 1, x + 0.16, y0 + 0.5, PAL.ink, PAL.white, 0.34);
    txt(s, head, x + 0.6, y0 + 0.47, w - 0.7, 0.42, { fontSize: 15, bold: true,
      valign: "middle", name: "pb-head" });
    txt(s, who, x + 0.16, y0 + 0.98, w - 0.32, 0.28, { fontSize: 11.5, bold: true,
      color: isAi ? "B9741A" : PAL.muted, name: "pb-who" });
    txt(s, desc, x + 0.16, y0 + 1.3, w - 0.32, 1.1, { fontSize: 12.5, name: "pb-desc" });
    s.addShape(pres.shapes.LINE, {
      x: x + 0.16, y: y0 + 2.42, w: w - 0.32, h: 0, line: { color: PAL.grid, width: 0.75 },
      objectName: nm("pb-rule"),
    });
    label(s, "In our study", x + 0.16, y0 + 2.5, w - 0.32);
    txt(s, ours, x + 0.16, y0 + 2.76, w - 0.32, 0.42, { fontSize: 11, italic: true,
      color: PAL.muted, name: "pb-ours" });
    if (i < steps.length - 1) {
      arrow(s, x + w + 0.04, y0 + h / 2, x + w + gap - 0.04, y0 + h / 2, { color: PAL.muted });
    }
  });
  s.addText(
    "Per enterprise, only two inputs change: the documents and the target data model. "
    + "The tools, guardrails and sign-off stay the same.",
    {
      shape: pres.shapes.RECTANGLE, x: M, y: 5.8, w: CW, h: 0.55, fill: { color: PAL.amber },
      line: NONE, fontSize: 14, bold: true, fontFace: FONT.body, color: PAL.ink, margin: 12,
      valign: "middle", isTextBox: true, objectName: "pb-band",
    }
  );
  txt(s, "Built and tested here: steps 1\u20133, the Silver preview and the decision card. "
    + "Building the full Silver and Gold tables from approved rules is the next step.",
    M, 6.46, CW, 0.3, { fontSize: 11.5, italic: true, color: PAL.muted, name: "pb-status" });
  s.addNotes(
    "Speaker: Nikhil (about 1:00). This is our proposal for any enterprise, not just hospitals. "
    + "The three layers: Bronze = the original records, kept unchanged; Silver = the shared "
    + "standard (column mappings any team would agree on); Gold = one team's rules. Fixes live in "
    + "code between layers, never in the source. Five steps: (1) freeze the system of record "
    + "read-only and index its documentation; (2) ask and check: retrieval finds the manual section "
    + "and read-only SQL checks it against the data (Problem 1); (3) an agent drafts the mapping of "
    + "each column to the target model, with doc and SQL evidence (Problem 2); (4) SQL applies "
    + "approved rules to every row and writes a Silver preview; (5) a person decides the judgment "
    + "calls on a decision card, and the log is where Gold choices live. What carries over to any "
    + "enterprise: the three tools search_docs, profile_column and run_sql (src/medrag/tools.py; "
    + "P2's runner imports the same tools), the read-only guardrails (one SELECT per query, "
    + `${CFG.maxRows}-row cap, ${CFG.sqlTimeout} s timeout, configs/base.yaml) and the decision `
    + "card. What changes: the documents and the target model (OMOP in our study). P3's conflict "
    + "classifier is scoped out (D28). Be honest: nothing builds the full Silver or Gold tables yet "
    + "(report 4.1); today the output is approved rules plus a Silver preview. Then: here is how we "
    + "tested steps 1-3 and 5."
  );
}

// ================================================================ SLIDE 3: MEDALLION & TESTBED
function slide3MedallionAndTestbed() {
  const s = contentSlide(
    "Architecture & Testbed",
    "Medallion framework & empirical testbed",
    "We built a Medallion testbed where docs and data deliberately disagree to benchmark AI workflows",
    "Sources: docs/PROJECT_CONTEXT.md; results/2026-11-10_p3_profile/column_profile.csv; corpus_v1.manifest.json; eval/"
  );

  // Top: Bronze -> Silver -> Gold
  label(s, "How AI fits into a governed Medallion pipeline (source data is never edited)", M, 1.94, CW);
  const gap = 0.38;
  const lw = (CW - 2 * gap) / 3;
  const layers = [
    {
      name: "BRONZE  \u00b7  Land & Audit",
      bg: PAL.bronzeSoft, accent: PAL.bronze,
      body: "Freeze the raw system of record read-only. Profile columns and index manuals into a searchable corpus.",
      ai: "AI Role: Verified Q&A answers engineering questions about raw codes & drift.",
    },
    {
      name: "SILVER  \u00b7  Standardize & Map",
      bg: PAL.silverSoft, accent: PAL.silver,
      body: "Clean ingestion artifacts, filter non-answer codes, and map source columns to a shared target model.",
      ai: "AI Role: Tool-using agents draft column mapping specs with SQL + doc proof.",
    },
    {
      name: "GOLD  \u00b7  Governed Business Logic",
      bg: PAL.goldSoft, accent: PAL.gold,
      body: "Resolve domain judgment calls, inverted timestamps, and conflicting definitions with an audit trail.",
      ai: "Human Role: Domain owners approve or edit edge-case rules via Decision Cards.",
    },
  ];
  layers.forEach((l, i) => {
    const x = M + i * (lw + gap);
    card(s, { x, y: 2.24, w: lw, h: 1.82, fill: l.bg, lineColor: l.accent, lineW: 1.25 });
    s.addShape(pres.shapes.RECTANGLE, {
      x, y: 2.24, w: lw, h: 0.08, fill: { color: l.accent }, line: NONE, objectName: nm("lbar"),
    });
    s.addText([
      { text: l.name + "\n", options: { bold: true, fontSize: 12.5, color: PAL.ink, breakLine: false } },
      { text: l.body + "\n", options: { fontSize: 11.5, color: PAL.ink } },
      { text: l.ai, options: { bold: true, fontSize: 11, color: PAL.muted } },
    ], {
      x: x + 0.16, y: 2.38, w: lw - 0.32, h: 1.62,
      fontFace: FONT.body, margin: 0, valign: "top", paraSpaceAfter: 4,
      isTextBox: true, objectName: nm("layer-txt"),
    });
    if (i < 2) arrow(s, x + lw + 0.06, 3.15, x + lw + gap - 0.06, 3.15, { color: PAL.ink });
  });

  // Bottom: The Empirical Testbed (3 cards + 4 stats)
  label(s, "Our healthcare proof-point testbed (proxy for multi-source enterprise complexity)", M, 4.24, CW);
  const tw = (CW - 2 * 0.25) / 3;
  const datasets = [
    ["Messy Legacy SOR", "MIMIC-IV Demo (v1.0 & v2.2)",
      `${MIMIC.patients} ICU patients with hospital-local codes. OMOP ETL used v1.0, while docs describe v2.x (deliberate version drift).`],
    ["Target Enterprise Standard", "OMOP CDM v5.3.1 (Demo v0.9)",
      "Same 100 patients mapped by an independent OHDSI ETL team—serves as our Silver mapping ground truth (held off-limits from agents)."],
    ["Thick Supporting Manuals", "CDC NHANES + MIMIC & OMOP Specs",
      "Per-variable HTML codebooks with skip logic and special codes (7/9, 77/99, 55555), plus table & field specifications."],
  ];
  datasets.forEach(([role, title, body], i) => {
    const x = M + i * (tw + 0.25);
    card(s, { x, y: 4.54, w: tw, h: 1.32, fill: PAL.card });
    s.addText([
      { text: role.toUpperCase() + "\n", options: { bold: true, fontSize: 9.5, charSpacing: 1.2, color: PAL.muted } },
      { text: title + "\n", options: { bold: true, fontSize: 13.5, color: PAL.ink } },
      { text: body, options: { fontSize: 11, color: PAL.muted } },
    ], {
      x: x + 0.15, y: 4.64, w: tw - 0.3, h: 1.15, fontFace: FONT.body, margin: 0,
      paraSpaceAfter: 2, isTextBox: true, objectName: nm("ds-txt"),
    });
  });

  const sw = (CW - 3 * 0.2) / 4;
  [
    [fmt(N_PROF_TABLES), "tables profiled in read-only DuckDB"],
    [fmt(N_PROF_COLS), "columns audited for types, nulls & codes"],
    [fmt(CORPUS.records), `doc sections (${fmt(N_CHUNKS)} chunked passages)`],
    [`${N_QUESTIONS} / ${N_GT_ROWS}`, `Q&A items (${N_TEST_Q} test) / mapping targets`],
  ].forEach(([num, lab], i) => {
    statTile(s, num, lab, M + i * (sw + 0.2), 6.0, sw, { h: 0.84, numSize: 22 });
  });

  s.addNotes(
    "To test this without hand-waving, we built a reproducible local DuckDB snapshot covering "
    + `${N_PROF_TABLES} tables and ${fmt(N_PROF_COLS)} columns across MIMIC-IV v1.0, v2.2, `
    + "OMOP CDM v0.9, and NHANES 2017-2018. "
    + "Notice the design: Bronze is frozen read-only; fixes live in versioned SQL/mapping code between layers, "
    + "never mutating source data. Evaluation sets "
    + `(${N_QUESTIONS} Q&A questions split ${N_DEV_Q} dev / ${N_TEST_Q} test, and `
    + `${N_GT_ROWS} P2 reference mappings, ${N_GT_TEST_ROWS} of them test, across `
    + `${N_GT_TEST_COLS} test columns) were frozen before tuning.`
  );
}

// ================================================================ SLIDE 4: VERIFIED RAG ARCHITECTURE
function slide4VerifiedRag() {
  const s = contentSlide(
    "Solution Part 1: Verified RAG",
    "Part 2  \u00b7  Problem 1  \u00b7  How the checked answers work",
    "Hybrid RAG finds the right manual page—then read-only SQL checks fact-check it against live data",
    `Source: configs/base.yaml (k=${CFG.k}, rrf_k=${CFG.rrfK}, candidates=${CFG.candidates}, `
    + `max_queries=${CFG.maxQueries}, max_rows=${CFG.maxRows}, model=${CFG.model}); medrag/verify/checks.py`
  );

  label(s, "Fixed verification pipeline (C4): isolating the impact of live data access", M, 1.95, CW);

  // 6-stage horizontal pipeline
  const bw = 1.78;
  const step = (CW - bw) / 5;
  const xs = [0, 1, 2, 3, 4, 5].map((i) => M + i * step);
  const yMid = 2.95;
  const bh = 1.05;

  box(s, {
    x: xs[0], y: yMid - bh / 2, w: bw, h: bh,
    head: "1. Manuals", sub: `${fmt(CORPUS.records)} sections\n53 source docs`,
    align: "center", headSize: 13, subSize: 11,
  });
  box(s, {
    x: xs[1], y: yMid - bh / 2, w: bw, h: bh,
    head: "2. Structure Chunks", sub: `${fmt(N_CHUNKS)} passages\nsplit at headings`,
    align: "center", headSize: 13, subSize: 11,
  });
  // Parallel retrieval boxes
  const fh = 0.72;
  const yTop = yMid - 0.08 - fh;
  const yBot = yMid + 0.08;
  box(s, {
    x: xs[2], y: yTop, w: bw, h: fh,
    head: "BM25 Keyword", sub: `Top ${CFG.candidates} (exact IDs)`,
    align: "center", headSize: 12.5, subSize: 10.5, pad: 6,
  });
  box(s, {
    x: xs[2], y: yBot, w: bw, h: fh,
    head: "Dense Meaning", sub: `${CFG.embed} · Top ${CFG.candidates}`,
    align: "center", headSize: 12.5, subSize: 10.5, pad: 6,
  });
  box(s, {
    x: xs[3], y: yMid - bh / 2, w: bw, h: bh,
    head: `3. RRF Top-${CFG.k}`, sub: `k=${CFG.rrfK} fusion\nno weights to tune`,
    align: "center", headSize: 13, subSize: 11,
  });
  box(s, {
    x: xs[4], y: yMid - bh / 2, w: bw, h: bh,
    head: "4. SQL Check Plan", sub: `≤${CFG.maxQueries} SELECT queries\n≤${CFG.maxRows} rows · ${CFG.sqlTimeout}s cap`,
    fill: PAL.amberSoft, line: PAL.amber, lineW: 1.25,
    align: "center", headSize: 13, subSize: 11,
  });
  box(s, {
    x: xs[5], y: yMid - bh / 2, w: bw, h: bh,
    head: "5. Verified Answer", sub: "Cites [doc#sec] +\n[sql:N] or abstains",
    fill: PAL.amber, color: PAL.ink, subColor: PAL.ink,
    align: "center", headSize: 13, subSize: 11,
  });

  const g = 0.04;
  arrow(s, xs[0] + bw + g, yMid, xs[1] - g, yMid);
  arrow(s, xs[1] + bw + g, yMid, xs[2] - g, yTop + fh / 2);
  arrow(s, xs[1] + bw + g, yMid, xs[2] - g, yBot + fh / 2);
  arrow(s, xs[2] + bw + g, yTop + fh / 2, xs[3] - g, yMid);
  arrow(s, xs[2] + bw + g, yBot + fh / 2, xs[3] - g, yMid);
  arrow(s, xs[3] + bw + g, yMid, xs[4] - g, yMid);
  arrow(s, xs[4] + bw + g, yMid, xs[5] - g, yMid);

  // DB cylinder below stage 4
  const dbW = 1.5;
  const dbX = xs[4] + (bw - dbW) / 2;
  s.addText([
    { text: "DuckDB Snapshot", options: { bold: true, fontSize: 11.5, breakLine: true } },
    { text: "Read-only · No ext. I/O", options: { fontSize: 10, color: PAL.muted } },
  ], {
    shape: pres.shapes.CAN, x: dbX, y: 3.92, w: dbW, h: 0.88,
    fill: { color: PAL.card }, line: { color: PAL.ink, width: 1 }, color: PAL.ink,
    align: "center", valign: "middle", margin: 4, isTextBox: true, objectName: "db-can",
  });
  arrow(s, xs[4] + bw * 0.38, yMid + bh / 2 + 0.04, xs[4] + bw * 0.38, 3.9, { color: PAL.ink });
  arrow(s, xs[4] + bw * 0.62, 3.9, xs[4] + bw * 0.62, yMid + bh / 2 + 0.04, { color: PAL.ink });

  // Bottom 2 engineering design cards
  const cw2 = (CW - 0.35) / 2;
  card(s, { x: M, y: 5.05, w: cw2, h: 1.65, fill: PAL.card });
  label(s, "Why structure-aware chunking + hybrid retrieval?", M + 0.2, 5.2, cw2 - 0.4, PAL.ink);
  s.addText([
    { text: "\u2022 Structure chunks beat fixed windows on dev ", options: { bold: true } },
    { text: `(recall@5 0.754 vs 0.723; MRR 0.649 vs 0.592). Fixed 60-word windows clipped NHANES code tables before the value list.\n` },
    { text: "\u2022 Two searches cover both failure modes: ", options: { bold: true } },
    { text: "BM25 (with underscore splitting) catches exact identifiers like DIQ010 or icd_code; dense embeddings catch conceptual paraphrases." },
  ], {
    x: M + 0.2, y: 5.5, w: cw2 - 0.4, h: 1.1, fontSize: 12, fontFace: FONT.body,
    color: PAL.ink, margin: 0, paraSpaceAfter: 4, isTextBox: true, objectName: "why-rag",
  });

  const xR = M + cw2 + 0.35;
  card(s, { x: xR, y: 5.05, w: cw2, h: 1.65, fill: PAL.card });
  label(s, "Why fixed read-only SQL checks instead of full-table access?", xR + 0.2, 5.2, cw2 - 0.4, PAL.ink);
  s.addText([
    { text: "\u2022 Strict defense-in-depth guardrails: ", options: { bold: true } },
    { text: "DuckDB parser permits a single SELECT/WITH query only; external file/network access is disabled; outputs capped at 50 rows and 10 s.\n" },
    { text: "\u2022 Controlled experimental isolation: ", options: { bold: true } },
    { text: "Planner only sees schema/column hints for the retrieved passages, proving the gain comes purely from verifying docs against live data." },
  ], {
    x: xR + 0.2, y: 5.5, w: cw2 - 0.4, h: 1.1, fontSize: 12, fontFace: FONT.body,
    color: PAL.ink, margin: 0, paraSpaceAfter: 4, isTextBox: true, objectName: "why-sql",
  });

  s.addNotes(
    "Speaker: Ryan (about 0:50). " + "Here is how we structured Problem 1 to isolate what actually matters. First, we chunked docs "
    + "at natural section boundaries (1,270 sections -> 1,325 chunks <=300 words) because fixed-size "
    + "windows broke code tables mid-way. Second, hybrid search fuses BM25 and bge-small embeddings via "
    + "Reciprocal Rank Fusion. Third, in Condition 4 (C4), a single SQL planning call writes up to 3 "
    + "read-only SELECT checks from table/column hints tied to the retrieved passages. Results return "
    + "as [sql:N] passages alongside doc passages so the final answer prompt can cite both."
  );
}

// ================================================================ SLIDE 5: P1 RESULTS
function slide5P1Results() {
  const s = contentSlide(
    "Empirical Proof 1: Verified Q&A",
    `Part 2  \u00b7  Problem 1  \u00b7  Results  \u00b7  ${N_ANS} answerable test questions`,
    `Verifying manuals against live data lifted accuracy from ${f3(acc1("c3"))} to ${f3(acc1("c4"))} (+${f3(paired("c4", "c3").mean_diff)})`,
    `Source: results/2026-12-01_p1_test_summary/summary.json (${N_REP} test repeats); `
    + "results/2026-12-05_p1_paired_tests_bonferroni/; results/2026-11-27_p1_test_faithfulness/"
  );

  // Left: 4-condition Bar Chart
  const wL = 4.35;
  label(s, `Accuracy across 4 conditions (mean of ${N_REP} repeats)`, M, 1.95, wL);
  const bars = [
    ["c1", "C1\nMemory"],
    ["c2", "C2\nWhole Doc*"],
    ["c3", "C3\nRAG"],
    ["c4", "C4\nRAG + SQL"],
  ];
  const baseY = 5.45;
  const maxH = 2.65;
  const bw = 0.72;
  const pitch = 1.06;
  s.addShape(pres.shapes.LINE, {
    x: M, y: baseY, w: wL - 0.1, h: 0, line: { color: PAL.grid, width: 1 }, objectName: "p1-axis",
  });
  bars.forEach(([c, name], i) => {
    const m = stat1(c, "answerable_accuracy");
    const x = M + 0.14 + i * pitch;
    const h = m.mean * maxH;
    const isC4 = c === "c4";
    s.addShape(pres.shapes.RECTANGLE, {
      x, y: baseY - h, w: bw, h,
      fill: { color: isC4 ? PAL.amber : PAL.compBar }, line: NONE, objectName: `p1-bar-${c}`,
    });
    const cx = x + bw / 2;
    const yMax = baseY - m.max * maxH;
    const yMin = baseY - m.min * maxH;
    if (m.max > m.min) {
      s.addShape(pres.shapes.LINE, {
        x: cx, y: yMax, w: 0, h: yMin - yMax, line: { color: PAL.ink, width: 1.5 }, objectName: nm("whisker"),
      });
    }
    const top = Math.min(baseY - h, yMax);
    txt(s, f3(m.mean), x - 0.12, top - 0.36, bw + 0.24, 0.3, {
      fontSize: 13.5, bold: true, align: "center", fontFace: FONT.head, color: PAL.ink,
    });
    txt(s, name, x - 0.15, baseY + 0.08, bw + 0.3, 0.45, {
      fontSize: 10.5, color: isC4 ? PAL.ink : PAL.muted, bold: isC4, align: "center",
    });
  });
  txt(s, "*C2 receives the full gold doc (oracle-like upper bound for reading alone) & skips unanswerable items.", M, 6.08, wL, 0.5, {
    fontSize: 10, color: PAL.muted,
  });

  // Middle: Dumbbell C3 -> C4 by Question Type
  const xM = 5.2;
  const wM = 4.25;
  label(s, "Where SQL checks pay off (C3 \u2192 C4)", xM, 1.95, wM);
  card(s, { x: xM, y: 2.3, w: wM, h: 3.6, fill: PAL.card });
  const X0 = xM + 1.38;
  const X1 = xM + wM - 0.48;
  const sx = (v) => X0 + v * (X1 - X0);
  const qtypes = [
    ["Lookup (n=27)", () => qacc1("c3", "lookup"), () => qacc1("c4", "lookup")],
    ["Multi-step (n=11)", () => qacc1("c3", "multihop"), () => qacc1("c4", "multihop")],
    ["Conflict (n=9)", () => qacc1("c3", "conflict"), () => qacc1("c4", "conflict")],
    ["Needs data (n=13)", () => needAcc1("c3"), () => needAcc1("c4")],
  ];
  qtypes.forEach(([labelTxt, f3Fn, f4Fn], i) => {
    const y = 2.95 + i * 0.68;
    const a = f3Fn();
    const b = f4Fn();
    txt(s, labelTxt, xM + 0.14, y - 0.14, 1.18, 0.32, { fontSize: 11, bold: true });
    s.addShape(pres.shapes.LINE, {
      x: X0, y, w: X1 - X0, h: 0, line: { color: PAL.grid, width: 1 }, objectName: nm("track"),
    });
    if (b > a) {
      s.addShape(pres.shapes.LINE, {
        x: sx(a), y, w: sx(b) - sx(a), h: 0, line: { color: PAL.amber, width: 3.5 }, objectName: nm("gain"),
      });
    }
    s.addShape(pres.shapes.OVAL, {
      x: sx(a) - 0.08, y: y - 0.08, w: 0.16, h: 0.16, fill: { color: PAL.muted }, line: NONE,
    });
    s.addShape(pres.shapes.OVAL, {
      x: sx(b) - 0.09, y: y - 0.09, w: 0.18, h: 0.18, fill: { color: PAL.amber }, line: NONE,
    });
    if (b > a) {
      txt(s, f3(a), sx(a) - 0.42, y + 0.12, 0.75, 0.25, { fontSize: 10, color: PAL.muted, align: "center" });
      txt(s, f3(b), sx(b) - 0.35, y - 0.32, 0.75, 0.25, { fontSize: 10.5, bold: true, color: PAL.ink, align: "center" });
    } else {
      txt(s, `${f3(b)} (tie)`, sx(b) - 1.12, y - 0.14, 0.96, 0.28, { fontSize: 10, bold: true, color: PAL.muted, align: "right" });
    }
  });
  [0, 0.5, 1.0].forEach((v) => {
    txt(s, v.toFixed(1), sx(v) - 0.22, 5.42, 0.44, 0.22, { fontSize: 9.5, color: PAL.muted, align: "center" });
  });
  // Legend inside card
  s.addShape(pres.shapes.OVAL, { x: xM + 1.38, y: 2.42, w: 0.12, h: 0.12, fill: { color: PAL.muted }, line: NONE });
  txt(s, "C3 RAG", xM + 1.55, 2.38, 0.9, 0.22, { fontSize: 10, color: PAL.muted });
  s.addShape(pres.shapes.OVAL, { x: xM + 2.45, y: 2.42, w: 0.12, h: 0.12, fill: { color: PAL.amber }, line: NONE });
  txt(s, "C4 + SQL", xM + 2.62, 2.38, 1.0, 0.22, { fontSize: 10, bold: true, color: PAL.ink });

  // Cost & Latency summary under middle card
  const tokRatio = (stat1("c4", "mean_input_tokens").mean / stat1("c3", "mean_input_tokens").mean).toFixed(1);
  const latRatio = (stat1("c4", "mean_latency_s").mean / stat1("c3", "mean_latency_s").mean).toFixed(1);
  card(s, { x: xM, y: 6.02, w: wM, h: 0.72, fill: PAL.amberSoft, lineColor: PAL.amber });
  txt(s,
    `Token efficiency: C4 uses ${fmt(stat1("c4", "mean_input_tokens").mean)} input tokens `
    + `(~${pct(stat1("c4", "mean_input_tokens").mean / stat1("c2", "mean_input_tokens").mean)} of `
    + `C2's ${fmt(stat1("c2", "mean_input_tokens").mean)}; ${tokRatio}\u00d7 C3) `
    + `at ${f1(stat1("c4", "mean_latency_s").mean)} s (${latRatio}\u00d7 C3).`,
    xM + 0.14, 6.08, wM - 0.28, 0.6, { fontSize: 11, color: PAL.ink }
  );

  // Right: Key Proof Points & Honest Trade-offs
  const xR = 9.7;
  const wR = W - M - xR;
  label(s, "What the evidence proves", xR, 1.95, wR);
  const p43 = paired("c4", "c3");
  const p41 = paired("c4", "c1");
  const c3Sup = P1_FAITH.by_condition.c3_rag.share_yes;
  const c4Sup = P1_FAITH.by_condition.c4_rag_verify.share_yes;
  const c4Abst = P1_FAITH_SUM.conditions.c4_rag_verify.metrics.answerable_abstained.mean;
  const c3Abst = P1_FAITH_SUM.conditions.c3_rag.metrics.answerable_abstained.mean;

  const takeaways = [
    ["Statistically separable gains", PAL.ink,
      `C4 beats C3 (+${f3(p43.mean_diff)}, 95% CI [${p43.ci95_low.toFixed(3)}, +${p43.ci95_high.toFixed(3)}]) `
      + `and C1 (+${f3(p41.mean_diff)}), surviving Bonferroni correction across all 6 pairs.`],
    ["Fewer abstentions, 0 hallucinations", PAL.ink,
      `Wrong abstentions fell from ${f3(c3Abst)} (C3) to ${f3(c4Abst)} (C4). `
      + `Test hallucination was 0.000 on ${N_UNANS} unanswerable items (though 3/12 failed on dev).`],
    ["Traceability & artifact trade-off", PAL.alert,
      `Blind second-model citation support was ${f3(c4Sup)} (C4) vs ${f3(c3Sup)} (C3) because SQL outputs add un-cited details. `
      + `Raw quirks (5.4e-79 zeros) can also mislead naive SQL checks.`],
  ];
  takeaways.forEach(([h, col, body], i) => {
    const y = 2.3 + i * 1.48;
    card(s, { x: xR, y, w: wR, h: 1.36, fill: PAL.card, lineColor: col === PAL.alert ? PAL.alert : null });
    s.addText([
      { text: h + "\n", options: { bold: true, fontSize: 12.5, color: col } },
      { text: body, options: { fontSize: 11, color: PAL.ink } },
    ], {
      x: xR + 0.14, y: y + 0.1, w: wR - 0.28, h: 1.18, fontFace: FONT.body,
      margin: 0, paraSpaceAfter: 3, isTextBox: true, objectName: nm("tk"),
    });
  });

  s.addNotes(
    "Speaker: Ryan (about 1:00). " + "This is the empirical payoff of data verification. Standard RAG (0.702) slightly trails "
    + "giving the model the full gold document (0.766), and is indistinguishable from closed-book "
    + "memory on 47 test questions. Adding read-only SQL checks lifts accuracy to 0.851—and look where: "
    + "lookups are flat at 0.963, while conflict questions double from 0.333 to 0.704 and needs-data "
    + "questions jump from 0.231 to 0.641. C4 also stays at 8.6k tokens vs C2's 31.7k tokens. "
    + "Important nuance: C4 had lower full doc-citation support (0.682 vs 0.861 via blind Gemini 4 Hydrogen; report draft 3.1 and references) "
    + "because SQL surfaces raw codes whose English meanings weren't always re-cited from the manual."
  );
}

// ================================================================ SLIDE 6: AGENTS FOR SILVER MAPPING
function slide6AgentArchitectures() {
  const s = contentSlide(
    "Solution Part 2: Schema Mapping Agents",
    "Part 2  \u00b7  Problem 2  \u00b7  Agents map columns to the standard",
    "We tested whether a three-specialist agent team maps source tables better than one tool-using agent",
    `Source: configs/p2.yaml; eval/p2/p2_ground_truth.csv (${N_GT_TEST_COLS} test columns, ${N_GT_TEST_ROWS} pairs); `
    + "src/medrag_p2/agents.py & tools.py"
  );

  // Top strip: Worked example of what an agent outputs
  label(s, "What an agent produces per column (example from ground truth)", M, 1.94, CW);
  card(s, { x: M, y: 2.24, w: CW, h: 1.05, fill: PAL.card, lineColor: PAL.silver, lineW: 1.25 });
  const exCols = [
    ["Source Column", "patients.gender (\"F\" / \"M\")"],
    ["Target Field", "person.gender_concept_id (OMOP)"],
    ["Transform Rule", "F \u2192 8532, M \u2192 8507, else 0"],
    ["Required Evidence", "Manual/ETL cite + SQL check on source"],
  ];
  const exW = (CW - 0.4) / 4;
  exCols.forEach(([k, v], i) => {
    const x = M + 0.2 + i * exW;
    s.addText([
      { text: k.toUpperCase() + "\n", options: { bold: true, fontSize: 9.5, charSpacing: 1.2, color: PAL.muted } },
      { text: v, options: { bold: i === 2, fontSize: 12, color: PAL.ink } },
    ], {
      x, y: 2.38, w: exW - 0.15, h: 0.78, fontFace: FONT.body, margin: 0,
      paraSpaceAfter: 3, isTextBox: true, objectName: nm("ex"),
    });
  });

  // Middle: Two Architectures side-by-side / swimlanes
  label(s, "Two architectures sharing the same model, base prompt, tools & answer-key guard", M, 3.45, CW);

  // Swimlane 1: Single Agent
  const yA = 3.8;
  const hA = 0.92;
  box(s, {
    x: M, y: yA, w: 2.15, h: hA, fill: PAL.amberSoft, line: PAL.amber, lineW: 1.25,
    head: "Single Agent", sub: "1 generalist loop", headSize: 14, subSize: 11,
  });
  box(s, {
    x: 3.05, y: yA, w: 2.0, h: hA,
    head: "Source Table", sub: "Schema + row count", headSize: 13, subSize: 11, align: "center",
  });
  box(s, {
    x: 5.35, y: yA, w: 4.85, h: hA,
    head: `Generalist Agent (\u2264 ${CFG.singleSteps} steps / table)`,
    sub: "Direct access: search_docs  \u00b7  profile_column  \u00b7  run_sql",
    headSize: 13.5, subSize: 11, align: "center",
  });
  box(s, {
    x: 10.5, y: yA, w: W - M - 10.5, h: hA,
    fill: PAL.amber, color: PAL.ink, subColor: PAL.ink,
    head: "Mapping Specs", sub: "Validated JSON (proposed)", headSize: 13, subSize: 11, align: "center",
  });
  arrow(s, 2.78, yA + hA / 2, 3.01, yA + hA / 2);
  arrow(s, 5.08, yA + hA / 2, 5.31, yA + hA / 2);
  arrow(s, 10.23, yA + hA / 2, 10.46, yA + hA / 2);

  // Swimlane 2: Team of Three
  const yB = 4.92;
  const hB = 0.98;
  box(s, {
    x: M, y: yB, w: 2.15, h: hB, fill: PAL.card, line: PAL.ink, lineW: 1,
    head: "Team of Three", sub: "Role separation + verifier", headSize: 14, subSize: 11,
  });
  const team = [
    ["1. Retriever", `docs + profiles\n\u2264 ${CFG.retrieverSteps} steps`, 3.05, 2.15],
    ["2. Proposer", "drafts specs\n1 call (no tools)", 5.48, 2.15],
    ["3. Verifier", `checks via SQL\n\u2264 ${CFG.verifierSteps} steps`, 7.91, 2.3],
    ["Verified Specs", "or needs_human\n\u2192 Decision Card", 10.5, W - M - 10.5],
  ];
  team.forEach(([h, sub, x, w], i) => {
    box(s, {
      x, y: yB, w, h: hB, head: h, sub,
      fill: i === 3 ? PAL.ink : PAL.card,
      color: i === 3 ? PAL.white : PAL.ink,
      subColor: i === 3 ? "D5DCE4" : PAL.muted,
      headSize: 13, subSize: 10.5, align: "center",
    });
    if (i > 0) arrow(s, team[i - 1][2] + team[i - 1][3] + 0.04, yB + hB / 2, x - 0.04, yB + hB / 2);
  });
  arrow(s, 2.78, yB + hB / 2, 3.01, yB + hB / 2);
  // Revision arc
  arrow(s, 8.95, yB + hB + 0.04, 8.95, yB + hB + 0.24, { head: false, color: PAL.alert });
  arrow(s, 8.95, yB + hB + 0.24, 6.55, yB + hB + 0.24, { head: false, color: PAL.alert });
  arrow(s, 6.55, yB + hB + 0.24, 6.55, yB + hB + 0.04, { color: PAL.alert });
  txt(s, `Rejected specs loop back once (revision_rounds = ${CFG.revisions}); still unresolved \u2192 human`, 5.4, 6.14, 4.9, 0.26, {
    fontSize: 10, color: PAL.alert, bold: true, align: "center",
  });

  // Guardrails footer pills
  const pw = (CW - 2 * 0.25) / 3;
  pill(s, "Answer-key guard: SQL blocked from OMOP target schema", M, 6.46, pw, PAL.alert, PAL.alertSoft, 0.34, 10.5);
  pill(s, "Forced finish on final step (warnings vs backend errors)", M + pw + 0.25, 6.46, pw, PAL.ink, PAL.card, 0.34, 10.5);
  pill(s, `Scored on ${N_GT_TEST_COLS} held-out columns (${N_GT_TEST_ROWS} pairs)`, M + 2 * (pw + 0.25), 6.46, pw, PAL.ink, PAL.card, 0.34, 10.5);

  s.addNotes(
    "Speaker: Skylar (about 0:50). " + "Moving from Q&A to Silver automation: we ask agents to map messy hospital columns to OMOP CDM fields "
    + "and back each mapping with manual citations and SQL verification. Critically, the OMOP answer-key schema "
    + "lives in the same database, so a strict tool guard blocks any SQL touching omop_demo, v2.2, or NHANES—"
    + "agents must learn OMOP purely from its documentation in the RAG corpus. We compared one generalist agent "
    + "(up to 30 steps with all 3 tools) against a 3-role team (Retriever -> tool-less Proposer -> SQL Verifier "
    + "with 1 revision loop)."
  );
}

// ================================================================ SLIDE 7: P2 RESULTS
function slide7P2Results() {
  const s = contentSlide(
    "Empirical Proof 2: Mapping Agents",
    "Part 2  \u00b7  Problem 2  \u00b7  Results",
    `Simplicity won: one tool-using agent beat the team on strict F1 (${f3(p2s.overall.f1.mean)} vs ${f3(p2m.overall.f1.mean)}) at <50% of calls`,
    `Source: results/2026-12-05_p2_test_summary/summary.json (${P2_SUM.architectures.single.n_repeats} repeats over ${N_GT_TEST_COLS} test columns, commit ${P2_SUM.git_commit}); D29 win rule`
  );

  // Left: Existing 220-DPI Slate & Amber chart
  label(s, "Quality & evidence validity (dot = mean of 3 repeats, line = range)", M, 1.95, 7.2);
  card(s, { x: M, y: 2.28, w: 7.35, h: 3.7, fill: PAL.card });
  s.addImage({
    path: path.join(FIG_DIR, "p2_single_vs_team.png"),
    x: M + 0.12, y: 2.38, w: 7.1, h: 3.37,
    altText: "Single agent vs team of three dumbbell chart",
  });
  txt(s,
    `Pre-registered win rule (D29): Single agent strict F1 range (${f3(p2s.overall.f1.min)}\u2013${f3(p2s.overall.f1.max)}) `
    + `lies completely above the team (${f3(p2m.overall.f1.min)}\u2013${f3(p2m.overall.f1.max)}).`,
    M, 6.08, 7.35, 0.55, { fontSize: 11.5, bold: true, color: PAL.ink }
  );

  // Right: Cost tiles + Why Single Agent Won
  const xR = 8.22;
  const wR = W - M - xR;
  label(s, "Cost per 35-column run (Single vs Team)", xR, 1.95, wR);
  const kw = (wR - 0.18) / 2;
  statTile(s, `${f1(p2dS.model_calls)} vs ${f1(p2dM.model_calls)}`, `Model calls (-${pct(1 - p2dS.model_calls / p2dM.model_calls)})`, xR, 2.28, kw, {
    h: 1.0, numSize: 19.5, numColor: PAL.ink, fill: PAL.amberSoft, line: PAL.amber,
  });
  statTile(s, `${usd(p2dS.cost_usd_estimate, 2)} vs ${usd(p2dM.cost_usd_estimate, 2)}`, `Est. cost / run (-${pct(1 - p2dS.cost_usd_estimate / p2dM.cost_usd_estimate)})`, xR + kw + 0.18, 2.28, kw, {
    h: 1.0, numSize: 19.5, numColor: PAL.ink, fill: PAL.card,
  });
  statTile(s, `${fmt(p2dS.latency_s)}s vs ${fmt(p2dM.latency_s)}s`, `Wall-clock latency (-${pct(1 - p2dS.latency_s / p2dM.latency_s)})`, xR, 3.4, kw, {
    h: 1.0, numSize: 19.5, numColor: PAL.ink, fill: PAL.card,
  });
  statTile(s, `${f3(p2s.evidence.evidence_valid_share.mean)} vs ${f3(p2m.evidence.evidence_valid_share.mean)}`, "Specs w/ valid evidence", xR + kw + 0.18, 3.4, kw, {
    h: 1.0, numSize: 19.5, numColor: PAL.alert, fill: PAL.card,
  });

  // Bottom-right explanation card
  card(s, { x: xR, y: 4.58, w: wR, h: 2.1, fill: PAL.card, lineColor: PAL.ink, lineW: 1 });
  label(s, "Why the single agent won", xR + 0.18, 4.72, wR - 0.36, PAL.ink);
  s.addText([
    { text: "\u2022 Decoupling hurt grounding: ", options: { bold: true } },
    { text: "The team's proposer had no tools and drafted specs from retriever summaries, causing valid evidence to drop to 0.254.\n" },
    { text: "\u2022 Verifier trade-offs: ", options: { bold: true } },
    { text: `The verifier caught ${(p2s_val(p2m.verifier.verifier_catch_rate.mean))}% of wrong initial specs, but flagged ${(p2s_val(p2m.verifier.verifier_false_alarm_rate.mean))}% of right ones and escalated ${f1(p2dM.needs_human_specs)} specs/run.\n` },
    { text: "\u2022 Hardest failure mode: ", options: { bold: true } },
    { text: "Both struggled most on diagnoses_icd (0.567 single vs 0.437 multi), where codes split across multiple target domains." },
  ], {
    x: xR + 0.18, y: 5.02, w: wR - 0.36, h: 1.56, fontSize: 11, fontFace: FONT.body,
    color: PAL.ink, margin: 0, paraSpaceAfter: 4, isTextBox: true, objectName: "p2-why",
  });

  s.addNotes(
    "Speaker: Skylar (about 1:10). " + "This finding is hugely practical for enterprise AI teams: more agents did not equal better "
    + "results. The single generalist agent outperformed the three-role team on strict F1 (0.710 vs 0.667), "
    + "lenient F1 (0.837 vs 0.808), top-1 accuracy (0.667 vs 0.648), and valid evidence share (0.715 vs 0.254)—"
    + "while using less than half the model calls (35 vs 84) and half the cost ($2.79 vs $6.32). "
    + "Giving one strong model direct tool access avoids telephone-game context loss across role handoffs."
  );
}

function p2s_val(v) {
  return (v * 100).toFixed(1);
}

// ================================================================ SLIDE 8: HITL DECISION CARDS
function slide8DecisionCards() {
  const s = contentSlide(
    "Governance & HITL",
    "Part 2  \u00b7  Human in the loop  \u00b7  A real case",
    "When AI spots silent data conflicts, Decision Cards let domain experts approve auditable fixes",
    `Source: prescriptions.stoptime (run ${ST.run}); src/medrag_p2/decision_card.py; decisions.jsonl; report 3.2`
  );

  // Left: 5-step real trace
  label(s, "End-to-end trace: prescriptions.stoptime (18,154 rows)", M, 1.95, 6.85);
  const steps = [
    ["1. Manual", PAL.muted, PAL.card,
      `Docs (${ST.doc}) say simply: "The prescribed start and stop time for the medication."`],
    ["2. SQL Check", PAL.alert, PAL.alertSoft,
      `Data profile & SQL uncover ${fmt(ST.inverted)} of ${fmt(ST.rows)} rows end BEFORE they start (${ST.null} null).`],
    ["3. AI Flag", PAL.ink, PAL.card,
      `Agent maps column to ${ST.target.split(".")[1]} with COALESCE(stoptime, starttime); verifier flags needs_human.`],
    ["4. Decision Card", PAL.gold, PAL.goldSoft,
      `Reviewer sees distribution (${Math.round(ST.share_le_24h * 100)}% \u2264 24 h, median ${f1(ST.median_h)} h, ${ST.over_1d} rows > 1 day) & edits rule: clamp inverted/null ends to starttime.`],
    ["5. Silver Preview", PAL.silver, PAL.silverSoft,
      `Allowlisted SQL rule previews ${fmt(ST.n_changed)} changed rows & logs audit trail. Raw Bronze stays untouched.`],
  ];
  steps.forEach(([tag, accent, fill, body], i) => {
    const y = 2.3 + i * 0.87;
    card(s, { x: M, y, w: 6.85, h: 0.76, fill, lineColor: accent, lineW: 1 });
    s.addText([
      { text: tag.toUpperCase() + "  ", options: { bold: true, fontSize: 10.5, color: (accent === PAL.gold || accent === PAL.silver) ? PAL.ink : accent, charSpacing: 1 } },
      { text: body, options: { fontSize: 11.5, color: PAL.ink } },
    ], {
      x: M + 0.14, y: y + 0.1, w: 6.57, h: 0.56, fontFace: FONT.body,
      margin: 0, valign: "middle", isTextBox: true, objectName: nm("trace"),
    });
  });

  // Right: Real evidence histogram + governance callout
  const xR = 7.75;
  const wR = W - M - xR;
  label(s, "Evidence surfaced on the Decision Card", xR, 1.95, wR);
  card(s, { x: xR, y: 2.3, w: wR, h: 2.55, fill: PAL.card });
  s.addImage({
    path: path.join(FIG_DIR, "stoptime_conflict_evidence.png"),
    x: xR + 0.15, y: 2.42, w: wR - 0.3, h: (wR - 0.3) * (1.88 / 4.33),
    altText: "755 of 18,154 prescription rows end before they start",
  });

  card(s, { x: xR, y: 5.02, w: wR, h: 1.66, fill: PAL.ink });
  label(s, "Why HITL guardrails matter in production", xR + 0.18, 5.16, wR - 0.36, PAL.amber);
  s.addText([
    { text: "\u2022 Safe execution: ", options: { bold: true, color: PAL.amber } },
    { text: "Only allowlisted single-table SQL expressions or value maps run—never arbitrary writes.\n", options: { color: PAL.white } },
    { text: "\u2022 Clear triage: ", options: { bold: true, color: PAL.amber } },
    { text: "AI handles routine drafting (0.908\u20130.913 mapping-type accuracy); humans decide clinical/business ambiguity.", options: { color: PAL.white } },
  ], {
    x: xR + 0.18, y: 5.48, w: wR - 0.36, h: 1.1, fontSize: 11.5, fontFace: FONT.body,
    margin: 0, paraSpaceAfter: 4, isTextBox: true, objectName: "hitl-gov",
  });

  s.addNotes(
    "Speaker: Skylar (about 1:15, with the live demo). " + "This is where AI verification connects back to enterprise governance. In prescriptions.stoptime, "
    + "the manual merely says start and stop time. SQL verification caught 755 rows where stop time "
    + "preceded start time. When the multi-agent verifier flagged that naive COALESCE left those 755 rows "
    + "broken, it routed to a Decision Card. Jack Light reviewed the histogram, edited the SQL rule to clamp "
    + "inverted and null end times to starttime, previewed 769 changed rows read-only, and logged the approval—without "
    + "ever modifying raw Bronze data. Live demo: run the decision card for this spec "
    + "(src/medrag_p2/decision_card.py); the real card is also a backup slide."
  );
}

// ================================================================ SLIDE 9: ENTERPRISE PLAYBOOK
function slide9EnterprisePlaybook() {
  const s = contentSlide(
    "Enterprise Playbook",
    "Part 3  \u00b7  What it takes in production",
    "In production, token costs scale with schema width—not row count—while governance stays human-led",
    `Source: docs/28_deck_build/additions_numbers.json; report draft sections 4.1, 4.2, 7; configs/base.yaml`
  );

  const loProj = usd(p2dS.usd_per_column * MIMIC.columns, 0);
  const hiProj = usd(p2dM.usd_per_column * MIMIC.columns, 0);

  // Top 3 KPI callouts
  const kw = (CW - 0.5) / 3;
  statTile(s, `\u2264 ${CFG.maxQueries} \u00d7 ${CFG.maxRows} rows`, "Max DB rows an LLM sees per question—at 100 or 100M patients", M, 1.98, kw, {
    h: 1.05, numSize: 26, fill: PAL.amberSoft, line: PAL.amber,
  });
  statTile(s, `${loProj}\u2013${hiProj}`, `Projected cost to map all ${MIMIC.columns} MIMIC columns at test rates`, M + kw + 0.25, 1.98, kw, {
    h: 1.05, numSize: 26, fill: PAL.card,
  });
  statTile(s, `0.000`, `Invalid passage citations & test hallucinations across all repeats`, M + 2 * (kw + 0.25), 1.98, kw, {
    h: 1.05, numSize: 26, fill: PAL.card,
  });

  // 3 Playbook Columns
  const cols = [
    ["1. Economics Scale with Schemas", PAL.ink, [
      "SQL executes inside the database engine (DuckDB/warehouse); the LLM reads only summaries and column profiles.",
      `Verified Q&A costs ~${usd(ADD.p1.conditions.c4_rag_verify.answer_usd_per_question, 3)}/question vs ${usd(ADD.p1.conditions.c2_long_context.answer_usd_per_question, 2)} for whole-doc context.`,
      "Use prompt caching and route planning/judging to smaller models to cut recurring spend.",
    ]],
    ["2. Model Ops & Data Security", PAL.ink, [
      "Keep Bronze immutable; version every prompt (SHA-256), corpus manifest, and config per run.",
      "Run scheduled dev-canary checks whenever upstream docs, models, or schemas refresh.",
      "For PHI/PII or regulated SORs, swap the backend interface to approved cloud VPCs or local open-weight models.",
    ]],
    ["3. Design Takeaways for Teams", PAL.amber, [
      "Don't stop at RAG: adding live read-only SQL checks drives +14.9 pts accuracy where manuals drift.",
      "Prefer one well-tooled agent (0.710 F1) over complex multi-agent chains until data proves otherwise.",
      "Keep humans governing subtle artifacts (5.4e-79 zeros, inverted dates, ETL policy choices).",
    ]],
  ];

  const cw = (CW - 0.5) / 3;
  cols.forEach(([head, barCol, bullets], i) => {
    const x = M + i * (cw + 0.25);
    card(s, { x, y: 3.22, w: cw, h: 2.9, fill: PAL.card });
    s.addShape(pres.shapes.RECTANGLE, {
      x, y: 3.22, w: cw, h: 0.08, fill: { color: barCol }, line: NONE, objectName: nm("pb-bar"),
    });
    label(s, head, x + 0.18, 3.42, cw - 0.36, PAL.ink);
    s.addText(
      bullets.map((b, idx) => ({
        text: b,
        options: { bullet: { indent: 12 }, breakLine: idx < bullets.length - 1 },
      })),
      {
        x: x + 0.18, y: 3.76, w: cw - 0.36, h: 2.25,
        fontSize: 11.5, fontFace: FONT.body, color: PAL.ink, margin: 0,
        valign: "top", paraSpaceAfter: 6, isTextBox: true, objectName: nm("pb-txt"),
      }
    );
  });

  // Closing bottom banner
  s.addText(
    "Bottom line: AI reads the manual, checks the data, and drafts the Silver rules—humans govern the judgment calls.",
    {
      shape: pres.shapes.RECTANGLE, x: M, y: 6.3, w: CW, h: 0.48,
      fill: { color: PAL.ink }, line: NONE, fontSize: 13.5, bold: true, fontFace: FONT.body,
      color: PAL.amber, align: "center", valign: "middle", margin: 8,
      isTextBox: true, objectName: "closing-banner",
    }
  );

  s.addNotes(
    "Speaker: Jack (about 0:50). " + "To close for enterprise leaders: First, economics work because the model never reads raw tables—"
    + "SQL computes inside DuckDB or your warehouse, so mapping all "
    + `${MIMIC.columns} MIMIC columns projects to ~${loProj}-${hiProj} `
    + `whether you have ${MIMIC.patients} patients or 100 million. `
    + "Second, Model Ops requires versioned prompts, manifest hashes, "
    + "dev canary tests, and VPC/local LLM deployment for sensitive data. Third, our three takeaways: verify RAG "
    + "against live data, favor simple single-agent tool loops before multi-agent orchestration, and keep humans "
    + "signing off on Decision Cards."
  );
}

// ================================================================ 8-MINUTE EXEC SLIDES (--exec)
// Light versions for an 8-minute talk: one message per slide, few numbers, body text >= 14 pt.
// Every number is read from the same files as the slides above; exact values stay in the notes
// and in the appendix (the full deck's slides, placed after slide 8 by make_8min.py).
const pct = (v) => `${Math.round(v * 100)}%`;
const f2 = (v) => v.toFixed(2);
const P1C = ADD.p1.conditions;
const TOKEN_SHARE = P1C.c4_rag_verify.mean_input_tokens / P1C.c2_long_context.mean_input_tokens;
const CALL_SHARE = p2dS.model_calls / p2dM.model_calls;
if (CALL_SHARE >= 0.5) throw new Error(`single/team model calls ${f2(CALL_SHARE)}: not < half`);
const P1_SRC = "results/2026-12-01_p1_test_summary/summary.json";
const P2_SRC = "results/2026-12-05_p2_test_summary/summary.json";

function execSummary() {
  const s = contentSlide(
    "Overview",
    "Overview",
    "AI can read, check and draft the cleanup rules; people sign off",
    `Sources: ${P1_SRC} (${N_ANS} answerable test questions, mean of ${N_REP} runs); ${P2_SRC}`
  );
  const half = (CW - 0.3) / 2;
  [
    ["The problem",
      "Every growing enterprise has a messy system of record: overloaded tables, scattered "
      + "manuals, and documentation that drifts from the data. Turning it into clean Bronze, "
      + "Silver and Gold layers is slow expert work."],
    ["What we did",
      "We tested whether AI can do that work on real hospital records: find the manual page "
      + "(RAG), check it against the data with read-only SQL, and draft each column's mapping "
      + "to a shared standard, with a person signing off."],
  ].forEach(([head, body], i) => {
    const x = M + i * (half + 0.3);
    card(s, { x, y: 1.98, w: half, h: 1.62, fill: PAL.card, name: "ex-card" });
    label(s, head, x + 0.22, 2.12, half - 0.44, PAL.ink);
    txt(s, body, x + 0.22, 2.44, half - 0.44, 1.08, { fontSize: 14.5, name: "ex-body" });
  });
  label(s, "What we found", M, 3.86, CW);
  const tw = (CW - 0.5) / 3;
  [
    [`${pct(acc1("c3"))} → ${pct(acc1("c4"))}`, "The data check beat the manual",
      "Accuracy rose once the model could also query the data. Reading the manual alone did "
      + "not clearly beat memory.", true],
    ["1 agent > 3", "Simpler won",
      "One tool-using agent mapped columns better than a team of three specialists, with less "
      + "than half the model calls.", false],
    ["People sign off", "AI drafts, people decide",
      "Judgment calls go to a person on a decision card. The source data is never edited.",
      false],
  ].forEach(([big, head, body, hero], i) => {
    const x = M + i * (tw + 0.25);
    card(s, { x, y: 4.18, w: tw, h: 2.5, fill: hero ? PAL.amberSoft : PAL.card,
      lineColor: hero ? PAL.amber : null, name: "ex-find" });
    txt(s, big, x + 0.22, 4.3, tw - 0.44, 0.7, { fontSize: 30, bold: true,
      fontFace: FONT.head, valign: "middle", name: "ex-big" });
    txt(s, head, x + 0.22, 5.02, tw - 0.44, 0.34, { fontSize: 15, bold: true,
      name: "ex-head" });
    txt(s, body, x + 0.22, 5.4, tw - 0.44, 1.2, { fontSize: 14, color: PAL.muted,
      name: "ex-desc" });
  });
  s.addNotes(
    "Speaker: Nikhil (about 1:00). What we present and what we found, in one slide. Problem: "
    + "messy systems of record, whose manuals drift from the data. What we did: tested RAG, "
    + "read-only SQL checks and tool-using agents on a hospital test bed, with a person signing "
    + "off. Findings: (1) on the test split, accuracy on the "
    + `${N_ANS} answerable questions was ${f3(acc1("c1"))} from memory only, ${f3(acc1("c3"))} `
    + `with RAG and ${f3(acc1("c4"))} when the model could also query the data (mean of `
    + `${N_REP} runs). Paired bootstrap, data check vs RAG: +${f3(paired("c4", "c3").mean_diff)}; `
    + "RAG vs memory is not separable. (2) Single agent strict F1 "
    + `${f3(p2s.overall.f1.mean)} vs ${f3(p2m.overall.f1.mean)} for the team of three, with `
    + `${f1(p2dS.model_calls)} vs ${f1(p2dM.model_calls)} model calls per run (D29 win rule). `
    + "(3) Judgment calls go to a decision card; slide 6 shows a real one. P3 (conflict "
    + "classifier) is scoped out (D28). If asked: appendix E has the numbers slide."
  );
}

function execProblemPlaybook() {
  const s = contentSlide(
    "The Problem and Our Proposal",
    "The problem and our proposal",
    "Any messy system of record can follow the same five steps to clean layers",
    "Sources: docs/PROJECT_CONTEXT.md; src/medrag/tools.py; report draft 4.1"
  );
  const wL = 4.05;
  label(s, "Why it is hard", M, 1.98, wL, PAL.ink);
  [
    ["Overloaded tables", "One table holds many kinds of records, told apart only by codes."],
    ["Scattered knowledge", "Meaning lives in manuals, codebooks and wikis, not in the data."],
    ["Drift", "Manuals describe the latest release; stored data keeps old formats and codes."],
  ].forEach(([head, body], i) => {
    const y = 2.34 + i * 1.22;
    card(s, { x: M, y, w: wL, h: 1.08, fill: PAL.card, name: "pp-trait" });
    badge(s, i + 1, M + 0.18, y + 0.18, PAL.alert);
    txt(s, head, M + 0.64, y + 0.14, wL - 0.8, 0.36, { fontSize: 15, bold: true,
      name: "pp-head" });
    txt(s, body, M + 0.64, y + 0.5, wL - 0.8, 0.56, { fontSize: 13.5, color: PAL.muted,
      name: "pp-body" });
  });
  const xR = M + wL + 0.35;
  const wR = W - M - xR;
  label(s, "Our proposal: five steps, Bronze to Gold", xR, 1.98, wR, PAL.ink);
  const steps = [
    ["Bronze", PAL.bronze, PAL.bronzeSoft, "Freeze and index", "Pipeline",
      "Copy the data read-only; index its manuals."],
    ["Bronze", PAL.bronze, PAL.bronzeSoft, "Ask and check", "AI",
      "Find the manual page, then check it against the data."],
    ["Silver", PAL.silver, PAL.silverSoft, "Draft the mapping", "AI agent",
      "Map each column to the target model, with evidence."],
    ["Silver", PAL.silver, PAL.silverSoft, "Apply and preview", "SQL",
      "Run approved rules on every row; never edit the source."],
    ["Gold", PAL.gold, PAL.goldSoft, "Sign off", "A person",
      "Decide the judgment calls; every decision is logged."],
  ];
  steps.forEach(([layer, accent, fill, head, who, desc], i) => {
    const y = 2.34 + i * 0.73;
    const isAi = who.startsWith("AI");
    card(s, { x: xR, y, w: wR, h: 0.63, fill, lineColor: isAi ? PAL.amber : accent,
      lineW: isAi ? 2 : 1, name: "pp-step" });
    txt(s, layer.toUpperCase(), xR + 0.14, y, 0.85, 0.63, { fontSize: 11, bold: true,
      charSpacing: 1, valign: "middle", color: layer === "Gold" ? "8A6D12" : PAL.ink,
      name: "pp-layer" });
    badge(s, i + 1, xR + 1.02, y + 0.15, PAL.ink);
    txt(s, head, xR + 1.48, y, 2.15, 0.63, { fontSize: 15, bold: true, valign: "middle",
      name: "pp-shead" });
    txt(s, who, xR + 3.62, y, 1.05, 0.63, { fontSize: 13, bold: true, valign: "middle",
      color: isAi ? "B9741A" : PAL.muted, name: "pp-who" });
    txt(s, desc, xR + 4.68, y, wR - 4.8, 0.63, { fontSize: 13.5, valign: "middle",
      name: "pp-desc" });
  });
  s.addText(
    "Per enterprise, only two inputs change: the documents and the target data model.",
    {
      shape: pres.shapes.RECTANGLE, x: xR, y: 6.06, w: wR, h: 0.58,
      fill: { color: PAL.amber }, line: NONE, fontSize: 15, bold: true, fontFace: FONT.body,
      color: PAL.ink, margin: 12, valign: "middle", isTextBox: true, objectName: "pp-band",
    }
  );
  s.addNotes(
    "Speaker: Nikhil (about 1:15). Left: why this is hard in any growing company (ERP, CRM, "
    + "billing or hospital records): overloaded tables, knowledge scattered outside the data, "
    + "and manuals that drift from what is stored. Right: our proposal. Bronze = the original "
    + "records, kept unchanged; Silver = the shared standard; Gold = one team's rules. Fixes live "
    + "in code between layers, never in the source. Steps 2 and 3 are where AI helps: retrieval "
    + "plus read-only SQL checks (Problem 1) and an agent drafting each column's mapping "
    + "(Problem 2). Step 5 keeps a person on the judgment calls. The tools (search_docs, "
    + "profile_column, run_sql) and the guardrails (one SELECT per query, "
    + `${CFG.maxRows}-row cap, ${CFG.sqlTimeout} s timeout) carry over; only the documents and `
    + "the target model change. Honest status: steps 1-3, the Silver preview and the decision "
    + "card are built and tested; building the full Silver and Gold tables is the next step "
    + "(report 4.1). If asked: appendix A (scaling trap, playbook detail, three layers)."
  );
}

function execTestbed() {
  const s = contentSlide(
    "What We Tested",
    "What we tested",
    "We tested it on hospital records whose manuals and data disagree",
    "Sources: docs/PROJECT_CONTEXT.md; NHANES 2017-2018 codebooks; DECISIONS D10; MIMIC-IV v1.0 "
    + "vs v2.x docs"
  );
  const tw = (CW - 0.5) / 3;
  [
    ["The messy source", "Hospital ICU records", `MIMIC-IV demo: ${MIMIC.patients} real, de-identified patients`],
    ["The answer key", "The same patients in a shared standard",
      "OMOP, built by another team; shows where each column should go"],
    ["The thick manual", "A national health survey", "NHANES: codebooks for every question"],
  ].forEach(([tag, head, body], i) => {
    const x = M + i * (tw + 0.25);
    card(s, { x, y: 1.98, w: tw, h: 1.36, fill: PAL.card, name: "tb-card" });
    label(s, tag, x + 0.2, 2.1, tw - 0.4);
    txt(s, head, x + 0.2, 2.38, tw - 0.4, 0.36, { fontSize: 15, bold: true, name: "tb-head" });
    txt(s, body, x + 0.2, 2.76, tw - 0.4, 0.52, { fontSize: 13.5, color: PAL.muted,
      name: "tb-body" });
  });
  const wSide = (CW - 0.5) / 2;
  const xData = M + wSide + 0.5;
  label(s, "The manual says", M, 3.62, wSide, PAL.ink);
  label(s, "The data shows", xData, 3.62, wSide, PAL.alert);
  [
    ["Answers 7 and 9 mean “refused” and “don’t know”.",
      "They sit in the same column as real answers, so an average counts them."],
    ["A value of 0 means none.",
      "Zero is stored as a tiny number, so asking for 0 finds nothing."],
    ["Patient tables are in the current release’s layout.",
      "Our records use an older release with a different layout."],
  ].forEach(([says, shows], i) => {
    const y = 3.94 + i * 0.74;
    box(s, { x: M, y, w: wSide, h: 0.64, head: says, headSize: 14, fill: PAL.card,
      name: "tb-says" });
    txt(s, "≠", M + wSide + 0.05, y, 0.4, 0.64, { fontSize: 22, bold: true,
      color: PAL.alert, align: "center", valign: "middle", name: "tb-neq" });
    box(s, { x: xData, y, w: wSide, h: 0.64, head: shows, headSize: 14, fill: PAL.alertSoft,
      line: PAL.alert, name: "tb-shows" });
  });
  txt(s, "A model that only reads the manual repeats it. Checking the data catches these.",
    M, 6.26, CW, 0.4, { fontSize: 15, bold: true, name: "tb-take" });
  s.addNotes(
    "Speaker: Jack (about 1:00). Our test bed: a hospital system of record stands in for any "
    + "enterprise one. MIMIC-IV is the messy source; OMOP is the same patients converted by "
    + "another team into a common data model, which is our answer key; NHANES is the "
    + "documentation-heavy survey. Three real places where the manual and the data disagree: "
    + "(1) NHANES codes 7/9 (and 77/99, 777/999) mean refused / don't know and must not be "
    + "treated as values; (2) zeros are stored as 5.4e-79, so DMDHHSZA = 0 returns no rows "
    + "instead of 6,183 (D10); (3) the OMOP demo was built from MIMIC-IV v1.0, while current "
    + "docs describe v2.x. Point: retrieval alone repeats the manual; only checking the data "
    + `catches these. Size if asked: ${N_PROF_TABLES} tables, ${fmt(N_PROF_COLS)} columns, `
    + `${fmt(CORPUS.records)} manual sections, ${N_QUESTIONS} evaluation questions. If asked: `
    + "appendix B."
  );
}

function execP1() {
  const s = contentSlide(
    "Problem 1",
    "Problem 1  ·  Answering questions about the data",
    "Checking the data beat reading the manual",
    `Source: ${P1_SRC}; results/2026-12-05_p1_paired_tests_bonferroni/summary.json`
  );
  const wL = 6.5;
  label(s, `Answered correctly (${N_ANS} answerable test questions, mean of ${N_REP} runs)`, M,
    1.98, wL + 0.4, PAL.ink);
  const bars = [
    ["c1", "Memory only"],
    ["c2", "Whole manual\npasted in*"],
    ["c3", "RAG:\nretrieved pages"],
    ["c4", "RAG +\ndata check"],
  ];
  const baseY = 5.62;
  const maxH = 2.85;
  const bw = 1.05;
  const pitch = 1.6;
  s.addShape(pres.shapes.LINE, {
    x: M, y: baseY, w: wL, h: 0, line: { color: PAL.grid, width: 1 }, objectName: "ex-axis",
  });
  bars.forEach(([c, name], i) => {
    const v = acc1(c);
    const x = M + 0.25 + i * pitch;
    const h = v * maxH;
    const isC4 = c === "c4";
    s.addShape(pres.shapes.RECTANGLE, {
      x, y: baseY - h, w: bw, h, fill: { color: isC4 ? PAL.amber : PAL.compBar }, line: NONE,
      objectName: `ex-bar-${c}`,
    });
    txt(s, pct(v), x - 0.2, baseY - h - 0.5, bw + 0.4, 0.44, { fontSize: 20, bold: true,
      align: "center", fontFace: FONT.head, name: "ex-val" });
    txt(s, name, x - 0.3, baseY + 0.08, bw + 0.6, 0.52, { fontSize: 12.5, align: "center",
      bold: isC4, color: isC4 ? PAL.ink : PAL.muted, name: "ex-cat" });
  });
  txt(s, "*The right document pasted in by hand: an upper bound for reading alone.", M, 6.3,
    wL, 0.3, { fontSize: 11.5, italic: true, color: PAL.muted, name: "ex-foot" });
  const xR = M + wL + 0.55;
  const wR = W - M - xR;
  label(s, "What it means", xR, 1.98, wR, PAL.ink);
  [
    ["The data check is what moved accuracy",
      "Clearly ahead of RAG and of memory alone. RAG did not clearly beat memory."],
    ["Biggest gains on the hard questions",
      "Where the manual and data conflict, and facts only the data holds."],
    ["Cheaper than pasting in the whole manual",
      `Reads ${pct(TOKEN_SHARE)} as much text, and no one has to pick the right document first.`],
  ].forEach(([head, body], i) => {
    const y = 2.34 + i * 1.42;
    card(s, { x: xR, y, w: wR, h: 1.28, fill: i === 0 ? PAL.amberSoft : PAL.card,
      lineColor: i === 0 ? PAL.amber : null, name: "ex-mean" });
    txt(s, head, xR + 0.2, y + 0.14, wR - 0.4, 0.36, { fontSize: 15, bold: true,
      name: "ex-mhead" });
    txt(s, body, xR + 0.2, y + 0.52, wR - 0.4, 0.7, { fontSize: 14, color: PAL.muted,
      name: "ex-mbody" });
  });
  s.addNotes(
    "Speaker: Jack (about 1:15). Problem 1 asks whether a model answers questions about the data "
    + "better when it reads the manual (RAG) and when it can also check the data with read-only "
    + `SQL. Accuracy on the ${N_ANS} answerable test questions, mean of ${N_REP} runs: memory `
    + `${f3(acc1("c1"))}, whole document pasted in ${f3(acc1("c2"))}, RAG ${f3(acc1("c3"))}, RAG `
    + `+ data check ${f3(acc1("c4"))}. Paired bootstrap: data check vs RAG `
    + `+${f3(paired("c4", "c3").mean_diff)}; RAG vs memory not separable; the data check is not `
    + "separable from pasting in the whole document, which is an upper bound you only get when "
    + "you already know the right document. Hard questions: conflict questions "
    + `${f3(qacc1("c3", "conflict"))} -> ${f3(qacc1("c4", "conflict"))}, needs-the-data `
    + `${f3(needAcc1("c3"))} -> ${f3(needAcc1("c4"))}. Reading: the data check reads `
    + `${fmt(P1C.c4_rag_verify.mean_input_tokens)} input tokens per question vs `
    + `${fmt(P1C.c2_long_context.mean_input_tokens)} for the whole document. Limits: the judge `
    + "is the same model family and was stricter than a human (D22). If asked: appendix C "
    + "(pipeline, four conditions, full results, cost, confidence intervals, other models)."
  );
}

function execP2() {
  const s = contentSlide(
    "Problem 2",
    "Problem 2  ·  Mapping columns to the standard",
    "One agent beat a team of three, and a person signs off the hard calls",
    `Sources: ${P2_SRC}; src/medrag_p2/decision_card.py; Drive 04_results/p2/`
    + "2026-12-05_p2_decision_card/decisions.jsonl"
  );
  const wL = 5.55;
  label(s, "Mapping each hospital column to the standard", M, 1.98, wL, PAL.ink);
  const tw = (wL - 0.25) / 2;
  [
    ["One agent", "with all three tools", p2s.overall.f1.mean, true],
    ["Team of three", "retriever, proposer, verifier", p2m.overall.f1.mean, false],
  ].forEach(([head, sub, v, hero], i) => {
    const x = M + i * (tw + 0.25);
    card(s, { x, y: 2.34, w: tw, h: 1.7, fill: hero ? PAL.amberSoft : PAL.card,
      lineColor: hero ? PAL.amber : null, name: "p2x-tile" });
    txt(s, head, x + 0.2, 2.46, tw - 0.4, 0.34, { fontSize: 15, bold: true, name: "p2x-head" });
    txt(s, sub, x + 0.2, 2.8, tw - 0.4, 0.3, { fontSize: 12.5, color: PAL.muted,
      name: "p2x-sub" });
    txt(s, f2(v), x + 0.2, 3.12, tw - 0.4, 0.8, { fontSize: 36, bold: true,
      fontFace: FONT.head, valign: "middle", name: "p2x-num" });
  });
  txt(s, `Mapping score (strict F1) on held-out columns, mean of ${P2_SUM.architectures.single.n_repeats} runs`,
    M, 4.12, wL, 0.3, { fontSize: 11.5, italic: true, color: PAL.muted, name: "p2x-cap" });
  card(s, { x: M, y: 4.58, w: wL, h: 2.06, fill: PAL.card, name: "p2x-why" });
  txt(s, "Simpler won", M + 0.22, 4.72, wL - 0.44, 0.36, { fontSize: 15, bold: true,
    name: "p2x-whead" });
  txt(s, "One agent with direct access to the tools beat three specialists passing notes, "
    + "with less than half the model calls. Add agents only when the data shows they help.",
  M + 0.22, 5.1, wL - 0.44, 1.45, { fontSize: 14, color: PAL.muted, name: "p2x-wbody" });

  const xR = M + wL + 0.5;
  const wR = W - M - xR;
  label(s, "A judgment call goes to a person: the decision card", xR, 1.98, wR, PAL.ink);
  const steps = [
    ["Manual", "Says only “start and stop time” of each prescription.", PAL.card, PAL.grid],
    ["Data check", `${fmt(ST.inverted)} prescriptions stop before they start.`, PAL.alertSoft,
      PAL.alert],
    ["Agent flags it", "No safe rule fits every row, so it asks a person.", PAL.card, PAL.grid],
    ["A person decides", "Approves a fix rule; a preview shows the change. The source data "
      + "stays untouched.", PAL.goldSoft, PAL.gold],
  ];
  steps.forEach(([head, body, fill, line], i) => {
    const y = 2.34 + i * 0.98;
    card(s, { x: xR, y, w: wR, h: 0.84, fill, lineColor: line, name: "p2x-step" });
    badge(s, i + 1, xR + 0.16, y + 0.25, PAL.ink);
    txt(s, head, xR + 0.62, y + 0.08, 1.75, 0.68, { fontSize: 15, bold: true,
      valign: "middle", name: "p2x-shead" });
    txt(s, body, xR + 2.4, y + 0.08, wR - 2.55, 0.68, { fontSize: 14, valign: "middle",
      name: "p2x-sbody" });
    if (i < steps.length - 1) {
      arrow(s, xR + 0.33, y + 0.6, xR + 0.33, y + 0.98 + 0.24, { color: PAL.muted });
    }
  });
  s.addText("AI drafts and flags; people decide.", {
    shape: pres.shapes.RECTANGLE, x: xR, y: 6.3, w: wR, h: 0.42, fill: { color: PAL.ink },
    line: NONE, fontSize: 14, bold: true, fontFace: FONT.body, color: PAL.amber,
    align: "center", valign: "middle", margin: 6, isTextBox: true, objectName: "p2x-band",
  });
  s.addNotes(
    "Speaker: Skylar (about 1:30). Problem 2: agents map each hospital column to the OMOP "
    + "standard and back each mapping with manual citations and SQL checks; the OMOP answer "
    + "key is blocked from their SQL. One agent with all three tools vs a team of three "
    + "(retriever, tool-less proposer, SQL verifier). Strict F1 "
    + `${f3(p2s.overall.f1.mean)} vs ${f3(p2m.overall.f1.mean)} (mean of `
    + `${P2_SUM.architectures.single.n_repeats} runs; the single agent wins under the rule set `
    + `beforehand, D29), with ${f1(p2dS.model_calls)} vs ${f1(p2dM.model_calls)} model calls `
    + "per run. Why: the team's proposer had no tools and drafted from summaries, so its "
    + `evidence was weaker (valid evidence ${f3(p2s.evidence.evidence_valid_share.mean)} vs `
    + `${f3(p2m.evidence.evidence_valid_share.mean)}). Right: a real case. `
    + `prescriptions.stoptime: ${fmt(ST.inverted)} of ${fmt(ST.rows)} rows stop before they `
    + "start. The agent flagged it, Jack Light reviewed the evidence on the decision card, "
    + `approved a rule that clamps inverted and null stop times to the start time (${fmt(ST.n_changed)} `
    + "rows changed in the preview), and the decision was logged; the source data was not "
    + "edited. If asked: appendix D (agent designs, full results, per-table results, the real "
    + "card)."
  );
}

function execTakeaways() {
  const s = contentSlide(
    "What It Means",
    "What it means",
    "What this means for any enterprise",
    "Sources: report draft sections 4.1, 4.2 and 7; docs/28_deck_build/additions_numbers.json"
  );
  const tw = (CW - 0.5) / 3;
  [
    ["Check RAG against the data",
      "Retrieval alone repeats the manual. Read-only data checks catch where it is wrong."],
    ["Start with one tool-using agent",
      "Add more agents only when the data shows they help."],
    ["Keep people signing off",
      "Decision cards put each judgment call, with its evidence, in front of a person."],
  ].forEach(([head, body], i) => {
    const x = M + i * (tw + 0.25);
    card(s, { x, y: 1.98, w: tw, h: 2.5, fill: PAL.card, name: "tk-card" });
    s.addShape(pres.shapes.RECTANGLE, {
      x, y: 1.98, w: tw, h: 0.08, fill: { color: PAL.amber }, line: NONE,
      objectName: nm("tk-bar"),
    });
    txt(s, String(i + 1), x + 0.22, 2.2, 0.6, 0.6, { fontSize: 32, bold: true,
      fontFace: FONT.head, color: PAL.amber, name: "tk-num" });
    txt(s, head, x + 0.22, 2.86, tw - 0.44, 0.4, { fontSize: 17, bold: true,
      name: "tk-head" });
    txt(s, body, x + 0.22, 3.32, tw - 0.44, 1.05, { fontSize: 14, color: PAL.muted,
      name: "tk-body" });
  });
  const half = (CW - 0.3) / 2;
  [
    ["In production",
      "Cost grows with the number of columns, not rows: the database does the counting and the "
      + "model sees only small summaries. Sensitive data can stay on approved or local models."],
    ["Next step",
      "Build the full Silver and Gold tables from the approved rules, and add triage for the "
      + "conflicts found while mapping."],
  ].forEach(([head, body], i) => {
    const x = M + i * (half + 0.3);
    card(s, { x, y: 4.7, w: half, h: 1.4, fill: PAL.card, name: "tk-prod" });
    label(s, head, x + 0.22, 4.84, half - 0.44, PAL.ink);
    txt(s, body, x + 0.22, 5.14, half - 0.44, 0.92, { fontSize: 14, name: "tk-pbody" });
  });
  s.addText("AI does the reading, checking and drafting; people sign off.", {
    shape: pres.shapes.RECTANGLE, x: M, y: 6.26, w: CW, h: 0.48, fill: { color: PAL.ink },
    line: NONE, fontSize: 15, bold: true, fontFace: FONT.body, color: PAL.amber,
    align: "center", valign: "middle", margin: 6, isTextBox: true, objectName: "tk-band",
  });
  s.addNotes(
    "Speaker: Skylar (about 1:00). Three takeaways for any team: check RAG against the data; "
    + "start with one tool-using agent; keep people signing off on decision cards. Production: "
    + `the model sees at most ${CFG.maxQueries} queries x ${CFG.maxRows} rows per question, so `
    + "cost grows with schema width, not row count; projected cost to map all "
    + `${MIMIC.columns} MIMIC columns at test rates: ${usd(p2dS.usd_per_column * MIMIC.columns, 0)}`
    + `-${usd(p2dM.usd_per_column * MIMIC.columns, 0)} (list-price estimate, one Claude seat, `
    + "D20). Model Ops: versioned prompts and manifests, canary runs, local or VPC models for "
    + "sensitive data. Next step: build the full Silver and Gold tables from the approved rules; "
    + "the conflict classifier (P3) is scoped out (D28). Then hand over to the 2-minute demo "
    + "(the talk is about 7:20, so talk plus demo stays inside the slot); questions follow "
    + "the demo. If asked: "
    + "appendix E (limits, production, scale, conflicts and Model Ops)."
  );
}

// Group letters, names and contents must match APPENDIX in make_8min.py.
const APPENDIX_MAP = [
  ["A", "Problem and proposal", "Scaling trap · five-step playbook · three layers "
    + "· special codes"],
  ["B", "Test bed and data", "Datasets · where the manual and the data disagree"],
  ["C", "Problem 1: answering questions", "Pipeline · four conditions · results "
    + "· cost · how sure we are · other models"],
  ["D", "Problem 2: mapping and sign-off", "Agent designs · results · per table "
    + "· decision card"],
  ["E", "Results, limits and production", "All numbers · limits · production "
    + "· scale · conflicts and Model Ops"],
];

function execQuestionsMap() {
  const s = addSlideInSection("TITLE_DARK", "Questions");
  s.addShape(pres.shapes.RECTANGLE, {
    x: M, y: 0.9, w: 0.65, h: 0.07, fill: { color: PAL.amber }, line: NONE,
    objectName: "map-bar",
  });
  s.addText("Questions", {
    x: M, y: 1.1, w: 5.2, h: 0.9, fontSize: 40, bold: true, fontFace: FONT.head,
    color: PAL.white, margin: 0, valign: "top", isTextBox: true, objectName: nm("title"),
  });
  s.addText("Appendix: click a topic to jump there. Each appendix slide links back here.", {
    x: M, y: 2.05, w: 5.0, h: 0.9, fontSize: 16, fontFace: FONT.body, color: "D5DCE4",
    margin: 0, valign: "top", isTextBox: true, objectName: "map-sub",
  });
  s.addText("Code, prompts and run folders live in one repo; every number traces to a results "
    + "folder.", {
    x: M, y: 6.3, w: 5.0, h: 0.6, fontSize: 12, fontFace: FONT.body, color: "9AA6B4",
    margin: 0, valign: "top", isTextBox: true, objectName: "map-foot",
  });
  const x = 6.25;
  const w = W - M - x;
  APPENDIX_MAP.forEach(([letter, head, body], i) => {
    const y = 0.9 + i * 1.2;
    s.addText([
      { text: `${letter}   ${head}`, options: { bold: true, fontSize: 16, color: PAL.white,
        breakLine: true } },
      { text: body, options: { fontSize: 12.5, color: "C9D2DC" } },
    ], {
      shape: pres.shapes.RECTANGLE, x, y, w, h: 1.02, fill: { color: "24364A" },
      line: { color: PAL.amber, width: 1 }, fontFace: FONT.body, margin: 14,
      valign: "middle", isTextBox: true, paraSpaceAfter: 2, objectName: `map-${letter}`,
    });
  });
  s.addNotes(
    "Show this slide after the 2-minute demo. All three presenters take questions. Click a "
    + "topic card to jump to that part of the "
    + "appendix; the link at the top right of every appendix slide comes back here. A: problem "
    + "and proposal; B: test bed; C: Problem 1; D: Problem 2 and the decision card; E: all "
    + "numbers, limits and production."
  );
}

// ================================================================ Build
async function main() {
  if (EXEC) {
    execSummary();
    execProblemPlaybook();
    execTestbed();
    execP1();
    execP2();
    execTakeaways();
    execQuestionsMap();
    fs.mkdirSync(path.dirname(OUT), { recursive: true });
    await pres.writeFile({ fileName: OUT });
    console.log(`wrote ${OUT}`);
    return;
  }
  slide1Title();
  slide2ScalingProblem();
  slidePlaybook();
  slide3MedallionAndTestbed();
  slide4VerifiedRag();
  slide5P1Results();
  slide6AgentArchitectures();
  slide7P2Results();
  slide8DecisionCards();
  slide9EnterprisePlaybook();

  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  await pres.writeFile({ fileName: OUT });
  console.log(`wrote ${OUT}`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
