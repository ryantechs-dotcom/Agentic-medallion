"""Finish the final deck: fill the placeholders of Jack's Slides export and fix stale text.

Works on a pptx export of 07_report/28_deck_v2_draft, through PowerPoint COM:
1. replaces the 4 "to insert" slides with the slides of out/28_deck_v4_additions.pptx
   (copy and paste, so speaker notes come along);
2. puts each figures/*.png into its "Figure to add" box and removes the box;
3. applies the text fixes below; every fix must match its old text exactly once;
4. restructures the story: new title, the context and three-layer slides (cut to the appendix
   in v4) move up to slides 2 and 3, the bridge slide (additions slide 5) follows tokenomics,
   the close (additions slide 6) replaces "What we can claim", and "The data check pays off on
   hard questions" moves to the appendix. Slides are found by title, not number;
5. merges in the enterprise story (out/sor_rag_agents_story.pptx, built by
   build_enterprise_deck.js): its scaling-trap, playbook, P1, P2, decision-card and production
   slides replace or join ours, then every slide is put in the order of MAIN and BACKUP, with
   part kickers and speaker cues for the new running order.

    python docs/28_deck_build/finish_deck.py <export.pptx>
"""
import shutil
import sys
from pathlib import Path

import pywintypes
import win32com.client

HERE = Path(__file__).resolve().parent
ADDITIONS = HERE / "out" / "28_deck_v4_additions.pptx"
ENTERPRISE = HERE / "out" / "sor_rag_agents_story.pptx"
OUT = HERE / "out" / "28_deck_final.pptx"
FIG = HERE / "figures"
MSO_LINE_SOLID = 1

# (placeholder slide number, slide number in the additions deck)
INSERTS = [(23, 4), (22, 3), (21, 2), (10, 1)]
# (slide number, figure file); slide numbers are unchanged by the inserts above.
FIGURES = [(13, "p2_single_vs_team.png"), (14, "stoptime_conflict_evidence.png"),
           (24, "p1_paired_differences.png"), (25, "p2_f1_by_table.png"),
           (26, "decision_card_real.png")]
# (slide number, where, old text, new text); where = "slide" or "notes".
FIXES = [
    (2, "slide", "Conflict candidates collected while mapping; classification pending (#20)",
     "Scoped out (D28): conflicts found while mapping are reported; a trained classifier is "
     "future work"),
    (2, "notes", "P3 is still pending (#20): update this slide when it lands.",
     "P3 is scoped out (D28): conflicts found while mapping are reported, and a trained "
     "classifier is future work."),
    (11, "notes", "NEW in v2: a worked example", "A worked example"),
    (11, "notes", " TODO Skylar: check wording.", ""),
    (12, "notes", " TODO Skylar: check wording; update if the step-budget handling changes "
     "(forced finish proposed on Ryan's fixes PR).", ""),
    (14, "notes", "; record a backup video for the rehearsal (#30)", ""),
    (15, "slide", "PROBLEM 3", "PROBLEM 3 (SCOPED OUT, D28)"),
    (15, "notes", "P3: no P3 result exists yet (src/medrag_p3 has only the profiler, no "
     "eval/p3), so the slide says", "P3 is scoped out (D28), so the slide says"),
    (15, "notes", " TODO Jack: confirm with Ryan.", ""),
    (16, "slide", "What we can claim so far, and what limits it",
     "What we can claim, and what limits it"),
    (17, "notes", "Total talk about 15:00 in v1; v2 adds slides 2, 3, 5, 7, 9 and 12, so owners "
     "should trim to hold the time.", "Slides after this one are backups for Q&A."),
    (19, "slide", "Conflicts are classified and sent to a human reviewer",
     "A person decides judgment calls on a decision card"),
    (19, "slide", "Answers questions about the raw tables and codes",
     "Checked answers about columns and codes: cleaning rules"),
    (19, "slide", "Agents propose the mapping, with evidence",
     "Agents draft column mappings with evidence: Silver specs"),
    (19, "notes", "Speaker: Nikhil (about 1:15).", "Speaker: Nikhil (about 0:35)."),
    (19, "notes", "P1 also covers OMOP and NHANES docs.",
     "P1 also covers OMOP and NHANES docs. Say what each problem produces for its layer: P1's "
     "checked answers become cleaning rules, P2's agents draft the Silver mapping specs, and "
     "judgment calls are approved by a person on a decision card (the Gold choices). P3's "
     "conflict classifier is scoped out (D28). Slide 12 shows this end to end."),
    (1, "slide", "Can AI read the manual, and check it against the data?",
     "Can RAG and agents turn messy data into medallion layers?"),
    (1, "slide", "Retrieval and agents for building clean Bronze, Silver and Gold data layers "
     "on messy hospital records",
     "Raw hospital records only become usable once someone works out what each column means "
     "and writes the rules for clean Bronze, Silver and Gold layers. We tested whether "
     "retrieval and agents can read the docs, check them against the data, and draft those "
     "rules, with a person signing off."),
    (1, "notes", "Speaker: Nikhil (about 0:45).", "Speaker: Nikhil (about 0:25)."),
    (1, "notes", "The title is the research question in plain words: can retrieval (RAG) and "
     "agents read the documentation AND verify it against the data, to help build "
     "Bronze/Silver/Gold layers?",
     "The title is why the project exists: take a messy system of record and use RAG and "
     "agents to build a medallion architecture on it (Bronze = the original records, Silver = "
     "the shared standard, Gold = one team's rules). The work in between is reading the "
     "documentation, checking it against the data, and writing the rules; we tested whether "
     "AI can do that, with a person signing off."),
    (18, "slide", "Can an AI read the manual and check it against the data, before anyone "
     "builds reports on top of it?",
     "Before anyone can build clean layers, someone has to read the manual and check it "
     "against the data. Can RAG and agents do that work?"),
    (18, "notes", "Speaker: Nikhil (about 1:00).", "Speaker: Nikhil (about 0:40)."),
    (18, "notes", "Example of an overloaded table: MIMIC chartevents, where every charted "
     "measurement shares one table and is told apart by an item code.",
     "Examples from our data, one per trait: MIMIC chartevents, where every charted "
     "measurement shares one table and is told apart by an item code (itemid); the "
     "documentation of MIMIC, OMOP and NHANES lives in separate pages, which we index as a "
     "search corpus; the MIMIC demo data is v1.0 while the current docs describe v2.x (core "
     "merged into hosp), and NHANES codes refused / don't know as 7/9, 77/99 or 777/999 "
     "depending on the question (CLAUDE.md pitfalls)."),
    (9, "slide", "RESULTS  ·  RYAN  ·  PROBLEM 1",
     "BACKUP  ·  RYAN  ·  PROBLEM 1"),
    (9, "notes", "Speaker: Ryan (about 1:30).", "Backup for Q&A (moved out of the main talk; "
     "the close slide repeats the conflict and needs-the-data gains)."),
    (24, "slide", "Blue = 95% interval excludes 0.",
     "Amber = 95% interval excludes 0; thin line = Bonferroni interval."),
    (24, "notes", " Figure still to be added by hand.",
     " Figure: docs/28_deck_build/figures/p1_paired_differences.png, from "
     "results/2026-12-05_p1_paired_tests_bonferroni/summary.json."),
    (25, "notes", " Figure still to be added by hand.",
     " Figure: docs/28_deck_build/figures/p2_f1_by_table.png, from "
     "results/2026-12-05_p2_test_summary/summary.json."),
    (26, "notes", " Figure still to be added by hand.",
     " Figure: docs/28_deck_build/figures/decision_card_real.png, the card as "
     "medrag_p2.decision_card prints it for run 2026-12-05_p2_multi_test_r1, plus the "
     "logged decision (Drive 04_results/p2/2026-12-05_p2_decision_card/decisions.jsonl)."),
]
# (slide number, exact shape text, new text): whole-shape replacements.
SHAPE_TEXT = [(2, "Pending", "Scoped out")]
# (slide number, start of the shape text, example line added as a new, smaller paragraph)
EXAMPLES = [
    (18, "Overloaded tables", "In our data: MIMIC chartevents, keyed by itemid"),
    (18, "Scattered documentation", "In our data: separate MIMIC, OMOP and NHANES docs"),
    (18, "Codes that change meaning", "In our data: v1.0 data vs v2.x docs; NHANES "
     "\u2018refused\u2019 is 7, 77 or 777"),
]
EXAMPLE_SIZE = 13
TITLE_SIZE = 40  # slide 1: two lines at 40 pt
SUBTITLE_TOP = 275  # points; moved down to fit the four-line subtitle
# Slide titles (prefixes) used by restructure(); found by title, so numbers can shift.
T_TOKENOMICS = "Checking the data scores higher than pasting in the whole document"
T_CLAIMS = "What we can claim, and what limits it"
T_CONTEXT = "Every messy database comes with a manual"
T_LAYERS = "We clean data in three layers"
T_HELPS = "The data check pays off on hard questions"
T_QUESTIONS = "Questions"
ADD_BRIDGE, ADD_CLOSE = 5, 6
# Enterprise deck slides: (our slide it replaces, or None to add it, enterprise slide number)
ENT_REPLACE = [
    (T_CONTEXT, 2),
    ("Retrieval finds the right page", 5),
    ("Checking the data raised accuracy", 6),
    ("We compare one agent working alone", 7),
    ("The single agent mapped columns", 8),
    ("When the agents cannot settle", 9),
]
ENT_ADD = [3, 10]  # the playbook and the production slide; placed by MAIN below
T_DROP = "Condition 4 fact-checks"  # C4 diagram; the enterprise pipeline slide covers it
# Final order, by title prefix: the main talk, then the backups after Questions.
MAIN = [
    "Can RAG and agents turn messy data", "Reading the manual alone did not clearly help",
    "As enterprises scale", "Our proposal: five steps", "Our test bed",
    "The manual and the data often disagree", "Hybrid RAG finds the right manual page",
    "We compared four ways to answer", "Verifying manuals against live data", T_TOKENOMICS,
    "We tested whether a three-specialist", "Simplicity won", "When AI spots silent data",
    "Back to the problem", "In production, token costs", T_QUESTIONS,
]
BACKUP = [
    T_LAYERS, "Only 31% of refused", T_HELPS, "How sure are we", "Cost grows with questions",
    "The model writes the rules", "Swapping the model", "An agent", "Per-table P2",
    "How a checked answer becomes", "Real decision card", "Conflicts surfaced while mapping",
]
SEP = "  \u00b7  "
# (title prefix, where, old text, new text), applied after the merge.
MERGE_FIXES = [
    ("Reading the manual alone", "slide", f"EXECUTIVE SUMMARY{SEP}NIKHIL", "OVERVIEW"),
    ("Reading the manual alone", "notes", "Speaker: Nikhil (about 0:45). Answer first.",
     "Speaker: Nikhil (about 0:50). Overview first: what we present and what we found."),
    ("Our test bed", "slide", f"THE PROBLEM{SEP}NIKHIL, WITH JACK",
     f"PART 2{SEP}WHAT WE DID{SEP}THE TEST BED"),
    ("Our test bed", "notes", "Speaker: Nikhil, with Jack for the tabular EDA (about 1:30).",
     "Speaker: Jack (about 0:45). Our proof point: a hospital system of record stands in for "
     "any enterprise one."),
    ("The manual and the data often disagree", "slide", f"THE PROBLEM{SEP}NIKHIL",
     f"PART 2{SEP}WHAT WE DID{SEP}WHY READING THE MANUAL IS NOT ENOUGH"),
    ("The manual and the data often disagree", "notes", "Speaker: Nikhil (about 1:15).",
     "Speaker: Jack (about 0:50). This slide gives the details behind slide 3's traits."),
    ("We compared four ways", "slide", f"THE RAG SYSTEM{SEP}RYAN{SEP}PROBLEM 1",
     f"PART 2{SEP}PROBLEM 1{SEP}THE EXPERIMENT"),
    ("We compared four ways", "notes", "Speaker: Ryan (about 1:30).",
     "Speaker: Ryan (about 0:40)."),
    (T_TOKENOMICS, "slide", f"TOKENOMICS{SEP}RYAN{SEP}PROBLEM 1",
     f"PART 2{SEP}PROBLEM 1{SEP}COST"),
    (T_TOKENOMICS, "notes", "Speaker: Ryan (about 0:45).", "Speaker: Ryan (about 0:30)."),
    ("Back to the problem", "slide", f"BACK TO THE PROBLEM{SEP}NIKHIL",
     f"PART 3{SEP}BACK TO THE PROBLEM"),
    (T_LAYERS, "slide", f"THE APPROACH{SEP}NIKHIL", f"BACKUP{SEP}THE APPROACH"),
    (T_LAYERS, "notes", "Speaker: Nikhil (about 0:35).",
     "Backup: the playbook (slide 4) replaces this slide in the talk."),
    (T_LAYERS, "notes", "Slide 12 shows this end to end.",
     "The bridge backup slide shows this end to end."),
    ("Only 31% of refused", "slide", f"THE PROBLEM{SEP}JACK", f"BACKUP{SEP}THE PROBLEM"),
    ("Only 31% of refused", "notes", "Speaker: Jack (about 0:30).", "Backup."),
    (T_HELPS, "slide", f"BACKUP{SEP}RYAN{SEP}PROBLEM 1", f"BACKUP{SEP}PROBLEM 1"),
    ("How sure are we", "slide", f"APPENDIX{SEP}BACKUP", f"BACKUP{SEP}PROBLEM 1"),
    ("An agent", "slide", f"AGENTIC WORKFLOWS{SEP}SKYLAR{SEP}PROBLEM 2", f"BACKUP{SEP}PROBLEM 2"),
    ("An agent", "notes", "Speaker: Skylar (about 1:00).", "Backup."),
    ("Per-table P2", "slide", f"APPENDIX{SEP}BACKUP", f"BACKUP{SEP}PROBLEM 2"),
    ("How a checked answer becomes", "slide", f"FROM ANSWERS TO LAYERS{SEP}RYAN \u2192 SKYLAR",
     f"BACKUP{SEP}FROM ANSWERS TO LAYERS"),
    ("How a checked answer becomes", "notes", "Speaker: Ryan (about 0:45), then hand to Skylar.",
     "Backup: in the talk, the playbook (slide 4) and the decision card (slide 13) cover this."),
    ("Real decision card", "slide", f"APPENDIX{SEP}BACKUP", f"BACKUP{SEP}HUMAN IN THE LOOP"),
    ("Conflicts surfaced while mapping", "slide", f"CONFLICTS AND MODEL OPS{SEP}JACK{SEP}",
     f"BACKUP{SEP}MODEL OPS{SEP}"),
    ("Conflicts surfaced while mapping", "notes", "Speaker: Jack (about 2:00).", "Backup."),
]
# (slide number, line to delete from its text box, with its line break)
DELETE_LINES = [(14, "Record a backup video for the rehearsal (#30)")]


def text_shapes(slide):
    for shape in slide.Shapes:
        if shape.HasTextFrame and shape.TextFrame.HasText:
            yield shape


def notes_range(slide):
    """The notes body (placeholder type 2); Google's export numbers placeholders differently."""
    for shape in slide.NotesPage.Shapes:
        if shape.Type == 14 and shape.PlaceholderFormat.Type == 2:
            return shape.TextFrame.TextRange
    raise RuntimeError(f"slide {slide.SlideIndex}: no notes body")


def replace_once(ranges, old: str, new: str, where: str) -> None:
    hits = [r for r in ranges if old in r.Text]
    if len(hits) != 1 or hits[0].Text.count(old) != 1:
        raise RuntimeError(f"{where}: {old[:60]!r} found {len(hits)} times")
    found = hits[0].Find(old)
    found.Text = new


def set_fonts(slide) -> None:
    """Pasted slides fall back to the export's theme fonts (Arial); the Google-made slides set
    Cambria for titles and Calibri for body text explicitly, so do the same here."""
    def fix(rng, title=False):
        for i in range(rng.Runs().Count, 0, -1):  # backwards: renaming can merge runs
            run = rng.Runs(i)
            if title:
                run.Font.Name = "Cambria"
            elif run.Font.Name not in ("Cambria", "Consolas"):
                run.Font.Name = "Calibri"

    for shape in slide.Shapes:
        if shape.HasTable:
            table = shape.Table
            for r in range(1, table.Rows.Count + 1):
                for c in range(1, table.Columns.Count + 1):
                    fix(table.Cell(r, c).Shape.TextFrame.TextRange)
        elif shape.HasTextFrame and shape.TextFrame.HasText:
            is_title = shape.Type == 14 and shape.PlaceholderFormat.Type in (1, 3)
            if shape.Type == 14:  # our layouts have no inset; the export's placeholders do
                shape.TextFrame.MarginLeft = shape.TextFrame.MarginRight = 0
            fix(shape.TextFrame.TextRange, is_title)


def freeze_colors(slide) -> None:
    """Write every theme color on a source slide as explicit RGB before copying it: the
    export's theme maps the same slots to other colors (its background2 is dark navy)."""
    def text(rng):
        for i in range(1, rng.Runs().Count + 1):
            color = rng.Runs(i).Font.Color
            color.RGB = color.RGB

    def frame(shape):
        for part in ("Fill", "Line"):
            try:  # lines have no fill, some placeholders refuse either
                fmt = getattr(shape, part)
                if fmt.Visible and (part == "Line" or fmt.Type == 1):
                    fmt.ForeColor.RGB = fmt.ForeColor.RGB
            except pywintypes.com_error:
                pass
        if shape.HasTextFrame and shape.TextFrame.HasText:
            text(shape.TextFrame.TextRange)

    for shape in slide.Shapes:
        if shape.HasTable:
            table = shape.Table
            for r in range(1, table.Rows.Count + 1):
                for c in range(1, table.Columns.Count + 1):
                    frame(table.Cell(r, c).Shape)
        else:
            frame(shape)


def insert_slides(pres, add) -> None:
    for pos, k in INSERTS:
        title = pres.Slides(pos).Shapes.Title.TextFrame.TextRange.Text
        if "(to insert)" not in title:
            raise RuntimeError(f"slide {pos} is not a placeholder: {title!r}")
        freeze_colors(add.Slides(k))
        add.Slides(k).Copy()
        pres.Slides.Paste(pos + 1)
        pres.Slides(pos).Delete()
        set_fonts(pres.Slides(pos))
        print(f"slide {pos}: replaced {title!r} with additions slide {k}")


def add_figures(pres) -> None:
    for num, name in FIGURES:
        slide = pres.Slides(num)
        boxes = [s for s in text_shapes(slide)
                 if s.TextFrame.TextRange.Text.startswith("Figure to add:")]
        if len(boxes) != 1:
            raise RuntimeError(f"slide {num}: {len(boxes)} 'Figure to add' boxes")
        box = boxes[0]
        left, top, width, height = box.Left, box.Top, box.Width, box.Height
        pic = slide.Shapes.AddPicture(str(FIG / name), 0, -1, left, top)
        scale = min(width / pic.Width, height / pic.Height)
        pic.LockAspectRatio = -1
        pic.Width = pic.Width * scale
        pic.Left = left + (width - pic.Width) / 2
        pic.Top = top + (height - pic.Height) / 2
        pic.AlternativeText = f"Figure: {name}"
        box.Delete()
        print(f"slide {num}: added {name}")


def fix_text(pres) -> None:
    for num, where, old, new in FIXES:
        slide = pres.Slides(num)
        ranges = ([notes_range(slide)] if where == "notes"
                  else [s.TextFrame.TextRange for s in text_shapes(slide)])
        replace_once(ranges, old, new, f"slide {num} {where}")
    for num, old, new in SHAPE_TEXT:
        hits = [s for s in text_shapes(pres.Slides(num))
                if s.TextFrame.TextRange.Text.strip() == old]
        if len(hits) != 1:
            raise RuntimeError(f"slide {num}: shape {old!r} found {len(hits)} times")
        hits[0].TextFrame.TextRange.Text = new
    for num, line in DELETE_LINES:
        rng = [s.TextFrame.TextRange for s in text_shapes(pres.Slides(num))
               if line in s.TextFrame.TextRange.Text]
        if len(rng) != 1:
            raise RuntimeError(f"slide {num}: line {line!r} found {len(rng)} times")
        start = rng[0].Text.index(line)  # 0-based; the line break before it goes too
        rng[0].Characters(start, len(line) + 1).Delete()
    # Slide 14: the right-hand panel is no longer pending, so draw it solid.
    for shape in pres.Slides(14).Shapes:
        if shape.Line.Visible and shape.Line.DashStyle != MSO_LINE_SOLID:
            shape.Line.DashStyle = MSO_LINE_SOLID
    for num, start, line in EXAMPLES:
        hits = [s for s in text_shapes(pres.Slides(num))
                if s.TextFrame.TextRange.Text.startswith(start)]
        if len(hits) != 1:
            raise RuntimeError(f"slide {num}: shape {start!r} found {len(hits)} times")
        rng = hits[0].TextFrame.TextRange
        added = rng.InsertAfter("\r" + line)
        added.Font.Size = EXAMPLE_SIZE
    title = pres.Slides(1).Shapes.Title
    title.TextFrame.TextRange.Font.Size = TITLE_SIZE
    subtitles = [s for s in text_shapes(pres.Slides(1))
                 if s.Type == 14 and s.PlaceholderFormat.Type == 2]
    if len(subtitles) != 1:
        raise RuntimeError(f"slide 1: {len(subtitles)} subtitle placeholders")
    subtitles[0].Top = SUBTITLE_TOP
    print(f"applied {len(FIXES) + len(SHAPE_TEXT) + len(DELETE_LINES) + len(EXAMPLES)} "
          "text fixes")


def title_of(slide) -> str:
    """Title placeholder text, or the pptxgenjs title text box ("title-N") of a pasted slide."""
    if slide.Shapes.HasTitle:
        return slide.Shapes.Title.TextFrame.TextRange.Text
    for shape in slide.Shapes:
        if shape.Name.startswith("title-") and shape.HasTextFrame:
            return shape.TextFrame.TextRange.Text
    return ""


def slide_titled(pres, prefix: str):
    hits = [s for s in pres.Slides if title_of(s).startswith(prefix)]
    if len(hits) != 1:
        raise RuntimeError(f"title {prefix!r} found on {len(hits)} slides")
    return hits[0]


def paste_additions(pres, add, k: int, pos: int) -> None:
    """Paste additions slide k so it becomes slide pos, with frozen colors and deck fonts."""
    freeze_colors(add.Slides(k))
    add.Slides(k).Copy()
    pres.Slides.Paste(pos)
    set_fonts(pres.Slides(pos))


def restructure(pres, add) -> None:
    claims = slide_titled(pres, T_CLAIMS).SlideIndex
    paste_additions(pres, add, ADD_CLOSE, claims)
    pres.Slides(claims + 1).Delete()
    print(f"slide {claims}: close replaces {T_CLAIMS!r}")
    tokenomics = slide_titled(pres, T_TOKENOMICS).SlideIndex
    paste_additions(pres, add, ADD_BRIDGE, tokenomics + 1)
    print(f"slide {tokenomics + 1}: bridge added after tokenomics")
    slide_titled(pres, T_CONTEXT).MoveTo(2)
    slide_titled(pres, T_LAYERS).MoveTo(3)
    questions = slide_titled(pres, T_QUESTIONS).SlideIndex
    slide_titled(pres, T_HELPS).MoveTo(questions)  # lands right after Questions


def merge_enterprise(pres, ent) -> None:
    for prefix, k in ENT_REPLACE:
        pos = slide_titled(pres, prefix).SlideIndex
        paste_additions(pres, ent, k, pos)
        pres.Slides(pos + 1).Delete()
        print(f"slide {pos}: enterprise slide {k} replaces {prefix!r}")
    for k in ENT_ADD:
        paste_additions(pres, ent, k, pres.Slides.Count + 1)
        print(f"added enterprise slide {k}")
    slide_titled(pres, T_DROP).Delete()
    order = MAIN + BACKUP
    if len(order) != pres.Slides.Count:
        raise RuntimeError(f"order lists {len(order)} slides, deck has {pres.Slides.Count}")
    for pos, prefix in enumerate(order, start=1):
        slide_titled(pres, prefix).MoveTo(pos)
    for prefix, where, old, new in MERGE_FIXES:
        slide = slide_titled(pres, prefix)
        ranges = ([notes_range(slide)] if where == "notes"
                  else [s.TextFrame.TextRange for s in text_shapes(slide)])
        replace_once(ranges, old, new, f"{prefix!r} {where}")
    print(f"applied {len(MERGE_FIXES)} merge fixes")
    for s in pres.Slides:
        print(f"  {s.SlideIndex:2d}  {title_of(s)[:80]}")


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    export = Path(sys.argv[1]).resolve()
    OUT.parent.mkdir(exist_ok=True)
    shutil.copyfile(export, OUT)
    app = win32com.client.Dispatch("PowerPoint.Application")
    pres = app.Presentations.Open(str(OUT), 0, 0, 0)
    add = app.Presentations.Open(str(ADDITIONS), 0, 0, 0)  # edited in memory, not saved
    ent = app.Presentations.Open(str(ENTERPRISE), 0, 0, 0)  # same
    try:
        insert_slides(pres, add)
        add_figures(pres)
        fix_text(pres)
        restructure(pres, add)
        merge_enterprise(pres, ent)
        pres.Save()
        print(f"wrote {OUT} ({pres.Slides.Count} slides)")
    finally:
        for src in (add, ent):
            src.Saved = True
            src.Close()
        pres.Close()


if __name__ == "__main__":
    main()
