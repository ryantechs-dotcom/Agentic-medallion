"""Build the 8-minute deck: 7 light slides up front, the full deck as a clickable appendix.

Works through PowerPoint COM on a copy of out/28_deck_final.pptx (built by finish_deck.py),
which is left untouched:
1. deletes the old Questions slide and pastes the 7 slides of out/28_deck_8min_slides.pptx
   (build_enterprise_deck.js --exec) after the title, so slides 2-8 are the new talk;
2. moves every other slide into the appendix groups A-E below, found by title prefix;
3. links each topic card on the Questions slide to its group's first slide, and puts an
   "Appendix X - back to map" link on every appendix slide;
4. updates the title slide's speaker cue; appendix notes lose the 15-minute talk's speaker cue
   and start with "Appendix X (Q&A)".

    python docs/28_deck_build/make_8min.py
"""
import re
import shutil
from pathlib import Path

import win32com.client

from finish_deck import (T_HELPS, T_LAYERS, T_QUESTIONS, T_TOKENOMICS, notes_range,
                         paste_additions, replace_once, slide_titled, text_shapes, title_of)

HERE = Path(__file__).resolve().parent
FINAL = HERE / "out" / "28_deck_final.pptx"
EXEC = HERE / "out" / "28_deck_8min_slides.pptx"
OUT = HERE / "out" / "28_deck_8min.pptx"
N_EXEC = 7  # slides in EXEC; they become slides 2-8, the last one is the Questions map
MAP_POS = N_EXEC + 1
# Appendix groups, in order; letters and topics match APPENDIX_MAP in build_enterprise_deck.js.
APPENDIX = [
    ("A", ["As enterprises scale", "Our proposal: five steps", T_LAYERS,
           "Only 31% of refused"]),
    ("B", ["Our test bed", "The manual and the data often disagree"]),
    ("C", ["Hybrid RAG finds the right manual page", "We compared four ways to answer",
           "Verifying manuals against live data", T_TOKENOMICS, T_HELPS, "How sure are we",
           "Cost grows with questions", "Swapping the model"]),
    ("D", ["We tested whether a three-specialist", "Simplicity won", "An agent",
           "Per-table P2", "When AI spots silent data", "Real decision card"]),
    ("E", ["Reading the manual alone did not clearly help", "Back to the problem",
           "In production, token costs", "The model writes the rules",
           "How a checked answer becomes", "Conflicts surfaced while mapping"]),
]
SPEAKER_CUE = re.compile(r"Speaker: [^().]*\(about [^)]*\)[.,]? ?")
# Titles of the main-talk slides that appendix notes point to (build_enterprise_deck.js --exec).
EXEC_PLAYBOOK = "Any messy system of record"
EXEC_P2 = "One agent beat a team of three"
TITLE_CUE = ("Speaker: Nikhil (about 0:25).", "Speaker: Nikhil (about 0:20).")
LINK_RGB = 0x7A6B5F  # PAL.muted 5F6B7A, as BGR for COM
PT = 72  # points per inch


def fix_slide_refs(pres, ids) -> None:
    """Point the appendix's references to 15-minute slide numbers at the new positions."""
    def at(prefix):
        return pres.Slides.FindBySlideID(ids[prefix]).SlideIndex

    first, second = at("Our test bed"), at("The manual and the data often disagree")
    card = at("When AI spots silent data")
    main_titles = {k: title_of(pres.Slides(k)) for k in range(2, MAP_POS)}

    def main_at(prefix):
        hits = [k for k, title in main_titles.items() if title.startswith(prefix)]
        if len(hits) != 1:
            raise RuntimeError(f"main-talk title {prefix!r} found {len(hits)} times")
        return hits[0]

    playbook, p2_card = main_at(EXEC_PLAYBOOK), main_at(EXEC_P2)
    fixes = [  # (title prefix, where, old, new)
        ("As enterprises scale", "slide", "slides 5–6", f"slides {first}–{second}"),
        ("As enterprises scale", "notes", "slides 5-6", f"slides {first}-{second}"),
        ("Our proposal: five steps", "slide", "(slide 13)", f"(slide {card})"),
        (T_LAYERS, "notes", "the playbook (slide 4) replaces",
         f"the playbook (slide {playbook}; detail on slide {at('Our proposal: five steps')}) "
         "replaces"),
        ("The manual and the data often disagree", "notes", "slide 3's traits",
         f"slide {at('As enterprises scale')}'s traits"),
        ("How a checked answer becomes", "notes",
         "the playbook (slide 4) and the decision card (slide 13)",
         f"the playbook (slide {playbook}) and the decision card (slide {p2_card})"),
    ]
    for prefix, where, old, new in fixes:
        slide = pres.Slides.FindBySlideID(ids[prefix])
        ranges = ([notes_range(slide)] if where == "notes"
                  else [s.TextFrame.TextRange for s in text_shapes(slide)])
        replace_once(ranges, old, new, f"{prefix!r} {where}")
    print(f"fixed {len(fixes)} slide references", flush=True)


def link_to(action_target, slide) -> None:
    """Make a shape or text range jump to slide in slideshow mode."""
    action_target.ActionSettings(1).Hyperlink.SubAddress = (
        f"{slide.SlideID},{slide.SlideIndex},{title_of(slide)[:40]}")


def add_back_link(pres, slide, letter: str) -> None:
    width = 2.6 * PT
    left = pres.PageSetup.SlideWidth - 0.6 * PT - width
    box = slide.Shapes.AddTextbox(1, left, 0.06 * PT, width, 0.26 * PT)
    box.Name = f"back-to-map-{letter}"
    frame = box.TextFrame
    frame.MarginLeft = frame.MarginRight = frame.MarginTop = frame.MarginBottom = 0
    rng = frame.TextRange
    rng.Text = f"Appendix {letter}  ·  back to map ↩"
    rng.ParagraphFormat.Alignment = 3  # right
    rng.Font.Name = "Calibri"
    rng.Font.Size = 10
    link_to(rng, pres.Slides(MAP_POS))
    rng.Font.Color.RGB = LINK_RGB  # after the link, which recolors the text
    rng.Font.Underline = 0


def find_slides(pres, prefixes) -> dict:
    """Slide ID for each title prefix, from one pass over the deck (title_of is slow over COM).
    Each prefix must match exactly one slide; IDs stay valid when slides move."""
    titles = {s.SlideID: title_of(s) for s in pres.Slides}
    found = {}
    for prefix in prefixes:
        hits = [sid for sid, title in titles.items() if title.startswith(prefix)]
        if len(hits) != 1:
            raise RuntimeError(f"title {prefix!r} found on {len(hits)} slides")
        found[prefix] = hits[0]
    return found


def build(pres, ex) -> None:
    slide_titled(pres, T_QUESTIONS).Delete()
    for k in range(1, N_EXEC + 1):
        paste_additions(pres, ex, k, k + 1)
        print(f"pasted exec slide {k} as slide {k + 1}", flush=True)
    for k in range(1, N_EXEC + 1):
        if title_of(pres.Slides(k + 1)) != title_of(ex.Slides(k)):
            raise RuntimeError(f"slide {k + 1} is not exec slide {k}")
    order = [prefix for _, group in APPENDIX for prefix in group]
    if MAP_POS + len(order) != pres.Slides.Count:
        raise RuntimeError(f"appendix lists {len(order)} slides, deck has "
                           f"{pres.Slides.Count - MAP_POS} after the map")
    ids = find_slides(pres, order)
    for pos, prefix in enumerate(order, start=MAP_POS + 1):
        pres.Slides.FindBySlideID(ids[prefix]).MoveTo(pos)
    print("appendix ordered", flush=True)
    fix_slide_refs(pres, ids)
    replace_once([notes_range(pres.Slides(1))], *TITLE_CUE, "title notes")
    map_slide = pres.Slides(MAP_POS)
    for letter, group in APPENDIX:
        link_to(map_slide.Shapes(f"map-{letter}"), pres.Slides.FindBySlideID(ids[group[0]]))
        for prefix in group:
            slide = pres.Slides.FindBySlideID(ids[prefix])
            add_back_link(pres, slide, letter)
            notes = notes_range(slide)
            cue = SPEAKER_CUE.search(notes.Text)
            if cue:  # the 15-minute talk's cue; appendix slides are shown only in Q&A
                replace_once([notes], cue.group(0), "", f"{prefix!r} notes")
            notes.InsertBefore(f"Appendix {letter} (Q&A). ")
        print(f"linked appendix {letter}", flush=True)
    for s in pres.Slides:
        where = "main" if s.SlideIndex <= MAP_POS else "appendix"
        print(f"  {s.SlideIndex:2d}  {where:8s}  {title_of(s)[:80]}")


def main() -> None:
    OUT.parent.mkdir(exist_ok=True)
    shutil.copyfile(FINAL, OUT)
    app = win32com.client.Dispatch("PowerPoint.Application")
    pres = app.Presentations.Open(str(OUT), 0, 0, 0)
    ex = app.Presentations.Open(str(EXEC), 0, 0, 0)  # colors frozen in memory, not saved
    try:
        build(pres, ex)
        pres.Save()
        print(f"wrote {OUT} ({pres.Slides.Count} slides)")
    finally:
        ex.Saved = True
        ex.Close()
        pres.Close()


if __name__ == "__main__":
    main()
