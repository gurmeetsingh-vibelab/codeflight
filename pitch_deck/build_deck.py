"""Generate the CodeFlight 3-slide executive pitch deck (16:9, light theme).

Run:  python pitch_deck/build_deck.py
Output: pitch_deck/CodeFlight_Pitch_Deck.pptx
All visuals are native, editable PowerPoint shapes (no external images).
"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.dml import MSO_LINE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

# ----------------------------------------------------------------------------
# Design tokens
# ----------------------------------------------------------------------------
FONT = "Segoe UI"
SYMBOL_FONT = "Segoe UI Symbol"

SLATE_900 = RGBColor(0x0F, 0x17, 0x2A)
SLATE_700 = RGBColor(0x33, 0x41, 0x55)
SLATE_500 = RGBColor(0x64, 0x74, 0x8B)
SLATE_400 = RGBColor(0x94, 0xA3, 0xB8)
SLATE_200 = RGBColor(0xE2, 0xE8, 0xF0)
SLATE_100 = RGBColor(0xF1, 0xF5, 0xF9)
SLATE_50 = RGBColor(0xF8, 0xFA, 0xFC)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

BLUE = RGBColor(0x1A, 0x73, 0xE8)
BLUE_TINT = RGBColor(0xE8, 0xF0, 0xFE)
BLUE_SOFT = RGBColor(0xC6, 0xDA, 0xFC)
EMERALD = RGBColor(0x10, 0xB9, 0x81)
EMERALD_DARK = RGBColor(0x04, 0x78, 0x57)
EMERALD_TINT = RGBColor(0xEC, 0xFD, 0xF5)
EMERALD_SOFT = RGBColor(0xA7, 0xF3, 0xD0)
RED = RGBColor(0xDC, 0x26, 0x26)
RED_TINT = RGBColor(0xFE, 0xF2, 0xF2)

SLIDE_W, SLIDE_H = 13.333, 7.5
MARGIN = 0.6
CONTENT_W = SLIDE_W - 2 * MARGIN

OUT = Path(__file__).with_name("CodeFlight_Pitch_Deck_v3.pptx")


# ----------------------------------------------------------------------------
# Primitive helpers
# ----------------------------------------------------------------------------
def shape(slide, kind, x, y, w, h, fill=None, line=None, line_w=1.0, dash=None, rot=0.0, radius=None):
    shp = slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    shp.shadow.inherit = False
    if fill is None:
        shp.fill.background()
    else:
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill
    if line is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line
        shp.line.width = Pt(line_w)
        if dash is not None:
            shp.line.dash_style = dash
    if rot:
        shp.rotation = rot
    if radius is not None and kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        # radius in inches -> adjustment relative to the shorter side
        shp.adjustments[0] = min(0.5, radius / min(w, h))
    if shp.has_text_frame:
        shp.text_frame.text = ""
    return shp


def rrect(slide, x, y, w, h, fill=None, line=None, line_w=1.0, radius=0.14, dash=None):
    return shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, fill, line, line_w, dash, radius=radius)


def text(slide, x, y, w, h, paragraphs, size=14, color=SLATE_900, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, font=FONT, spacing=None, line_spacing=None, space_after=0):
    """paragraphs: str | list[str | list[tuple[str, dict]]]."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    tf.margin_left = tf.margin_right = Inches(0)
    tf.margin_top = tf.margin_bottom = Inches(0)
    tf.vertical_anchor = anchor
    if isinstance(paragraphs, str):
        paragraphs = [paragraphs]
    for i, para in enumerate(paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        if line_spacing:
            p.line_spacing = line_spacing
        if space_after:
            p.space_after = Pt(space_after)
        runs = [(para, {})] if isinstance(para, str) else para
        for txt, opts in runs:
            r = p.add_run()
            r.text = txt
            f = r.font
            f.name = opts.get("font", font)
            f.size = Pt(opts.get("size", size))
            f.bold = opts.get("bold", bold)
            f.color.rgb = opts.get("color", color)
            sp = opts.get("spacing", spacing)
            if sp is not None:
                r._r.get_or_add_rPr().set("spc", str(int(sp)))
    return tb


def center_label(shp, txt, size, color, bold=True, font=FONT):
    tf = shp.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = Inches(0)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.word_wrap = False
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = txt
    r.font.name = font
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = color


# ----------------------------------------------------------------------------
# Icon library (pure vector autoshapes inside a tinted tile)
# ----------------------------------------------------------------------------
def tile(slide, x, y, s, tint):
    return rrect(slide, x, y, s, s, fill=tint, radius=s * 0.28)


def icon_users(slide, x, y, s, c):
    # back person (soft)
    shape(slide, MSO_SHAPE.OVAL, x + s * 0.55, y + s * 0.24, s * 0.2, s * 0.2, fill=BLUE_SOFT)
    back = shape(slide, MSO_SHAPE.ROUND_2_SAME_RECTANGLE, x + s * 0.5, y + s * 0.48, s * 0.32, s * 0.3,
                 fill=BLUE_SOFT)
    back.adjustments[0] = 0.5
    # front person (drawn last, on top)
    shape(slide, MSO_SHAPE.OVAL, x + s * 0.30, y + s * 0.20, s * 0.26, s * 0.26, fill=c)
    body = shape(slide, MSO_SHAPE.ROUND_2_SAME_RECTANGLE, x + s * 0.21, y + s * 0.50, s * 0.44, s * 0.28, fill=c)
    body.adjustments[0] = 0.5


def icon_bars(slide, x, y, s, c, soft):
    w = s * 0.14
    base = y + s * 0.78
    for i, (hgt, col) in enumerate(((0.28, soft), (0.44, c), (0.58, c))):
        shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, x + s * (0.22 + i * 0.2), base - s * hgt, w, s * hgt,
              fill=col, radius=w * 0.3)


def icon_tracks(slide, x, y, s, c, soft):
    q = s * 0.24
    for i, col in enumerate((c, soft, soft, c)):
        r, k = divmod(i, 2)
        rrect(slide, x + s * 0.22 + k * (q + s * 0.08), y + s * 0.22 + r * (q + s * 0.08), q, q, fill=col,
              radius=q * 0.25)


def icon_growth(slide, x, y, s, c):
    a = shape(slide, MSO_SHAPE.UP_ARROW, x + s * 0.33, y + s * 0.18, s * 0.34, s * 0.62, fill=c, rot=35)
    return a


def icon_gear(slide, x, y, s, c):
    shape(slide, MSO_SHAPE.GEAR_6, x + s * 0.18, y + s * 0.18, s * 0.64, s * 0.64, fill=c)
    shape(slide, MSO_SHAPE.OVAL, x + s * 0.40, y + s * 0.40, s * 0.20, s * 0.20, fill=WHITE)


def icon_sparkle(slide, x, y, s, c):
    st = shape(slide, MSO_SHAPE.STAR_4_POINT, x + s * 0.16, y + s * 0.16, s * 0.58, s * 0.58, fill=c)
    st.adjustments[0] = 0.12
    st2 = shape(slide, MSO_SHAPE.STAR_4_POINT, x + s * 0.62, y + s * 0.58, s * 0.24, s * 0.24, fill=c)
    st2.adjustments[0] = 0.12


def icon_glyph(slide, x, y, s, c, glyph, size, font=FONT):
    box = shape(slide, MSO_SHAPE.RECTANGLE, x, y, s, s)
    center_label(box, glyph, size, c, bold=True, font=font)


def icon_terminal(slide, x, y, s, c):
    rrect(slide, x + s * 0.16, y + s * 0.22, s * 0.68, s * 0.56, fill=c, radius=s * 0.08)
    box = shape(slide, MSO_SHAPE.RECTANGLE, x + s * 0.16, y + s * 0.22, s * 0.68, s * 0.56)
    center_label(box, ">_", s * 20, WHITE, font="Consolas")


def icon_doc_check(slide, x, y, s, c):
    shape(slide, MSO_SHAPE.FOLDED_CORNER, x + s * 0.24, y + s * 0.16, s * 0.52, s * 0.66, fill=c)
    box = shape(slide, MSO_SHAPE.RECTANGLE, x + s * 0.24, y + s * 0.16, s * 0.52, s * 0.6)
    center_label(box, "\u2713", s * 26, WHITE, font=SYMBOL_FONT)


def icon_chat(slide, x, y, s, c):
    b = shape(slide, MSO_SHAPE.ROUNDED_RECTANGULAR_CALLOUT, x + s * 0.16, y + s * 0.2, s * 0.68, s * 0.46, fill=c)
    b.adjustments[0] = -0.25
    b.adjustments[1] = 0.85
    for i in range(3):
        shape(slide, MSO_SHAPE.OVAL, x + s * (0.31 + i * 0.14), y + s * 0.39, s * 0.08, s * 0.08, fill=WHITE)


def icon_loop(slide, x, y, s, c):
    a = shape(slide, MSO_SHAPE.CIRCULAR_ARROW, x + s * 0.16, y + s * 0.16, s * 0.68, s * 0.68, fill=c)
    a.adjustments[0] = 0.16


def icon_eye(slide, x, y, s, c):
    shape(slide, MSO_SHAPE.OVAL, x + s * 0.14, y + s * 0.3, s * 0.72, s * 0.4, fill=None, line=c, line_w=2.25)
    shape(slide, MSO_SHAPE.OVAL, x + s * 0.39, y + s * 0.39, s * 0.22, s * 0.22, fill=c)


def icon_judges(slide, x, y, s, c, soft):
    for i, col in enumerate((soft, c, soft)):
        cx = x + s * (0.16 + i * 0.24)
        shape(slide, MSO_SHAPE.OVAL, cx + s * 0.03, y + s * 0.26, s * 0.16, s * 0.16, fill=col)
        b = shape(slide, MSO_SHAPE.ROUND_2_SAME_RECTANGLE, cx, y + s * 0.46, s * 0.22, s * 0.26, fill=col)
        b.adjustments[0] = 0.5


def icon_lock(slide, x, y, s, c):
    shape(slide, MSO_SHAPE.OVAL, x + s * 0.32, y + s * 0.12, s * 0.36, s * 0.5, fill=None, line=c, line_w=s * 6)
    rrect(slide, x + s * 0.22, y + s * 0.42, s * 0.56, s * 0.42, fill=c, radius=s * 0.07)
    shape(slide, MSO_SHAPE.OVAL, x + s * 0.45, y + s * 0.54, s * 0.1, s * 0.1, fill=WHITE)


# ----------------------------------------------------------------------------
# Shared slide chrome
# ----------------------------------------------------------------------------
def chrome(slide, idx, eyebrow, headline):
    # eyebrow pill
    pill = rrect(slide, MARGIN, 0.45, 1.75, 0.32, fill=BLUE_TINT, radius=0.16)
    center_label(pill, eyebrow, 10, BLUE)
    pill.text_frame.paragraphs[0].runs[0]._r.get_or_add_rPr().set("spc", "120")

    # brand mark (top-right)
    bx = SLIDE_W - MARGIN - 1.62
    shape(slide, MSO_SHAPE.OVAL, bx, 0.51, 0.2, 0.2, fill=BLUE)
    shape(slide, MSO_SHAPE.OVAL, bx + 0.12, 0.51, 0.2, 0.2, fill=EMERALD)
    text(slide, bx + 0.42, 0.43, 1.4, 0.36, [[("Code", {"bold": True}), ("Flight", {"bold": True, "color": BLUE})]],
         size=16, anchor=MSO_ANCHOR.MIDDLE)

    # headline
    text(slide, MARGIN, 0.95, CONTENT_W, 0.9, headline, size=28, bold=True, color=SLATE_900,
         anchor=MSO_ANCHOR.TOP, line_spacing=1.0)

    # footer
    shape(slide, MSO_SHAPE.RECTANGLE, MARGIN, 7.0, CONTENT_W, 0.012, fill=SLATE_200)
    text(slide, MARGIN, 7.08, 8, 0.25, "CodeFlight  \u00b7  Gemini 4 Sprints  \u00b7  Education & AI for India",
         size=9, color=SLATE_400)
    text(slide, SLIDE_W - MARGIN - 1, 7.08, 1, 0.25, f"{idx} / 3", size=9, color=SLATE_400, align=PP_ALIGN.RIGHT)


def check_row(slide, x, y, w, label, good: bool):
    s = 0.3
    dot = shape(slide, MSO_SHAPE.OVAL, x, y + 0.02, s, s, fill=EMERALD_TINT if good else RED_TINT)
    center_label(dot, "\u2713" if good else "\u2715", 11, EMERALD_DARK if good else RED, font=SYMBOL_FONT)
    text(slide, x + 0.45, y, w - 0.45, 0.36, label, size=15, color=SLATE_900 if good else SLATE_500,
         anchor=MSO_ANCHOR.MIDDLE)


# ----------------------------------------------------------------------------
# Slide 1 — Concept
# ----------------------------------------------------------------------------
def slide_concept(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    chrome(s, 1, "01 \u00b7 THE PROBLEM", "Test how engineers actually build, debug,\nand collaborate with AI.")

    top, h = 2.05, 2.2
    col_w = (CONTENT_W - 0.7) / 2
    lx, rx = MARGIN, MARGIN + col_w + 0.7

    # Left: broken model
    rrect(s, lx, top, col_w, h, fill=SLATE_50, line=SLATE_200)
    text(s, lx + 0.4, top + 0.28, col_w - 0.8, 0.3, "TODAY'S BROKEN MODEL", size=11, bold=True, color=SLATE_500,
         spacing=150)
    rows = ["Static question banks that leak fast", "Campus drives: MCQs, DSA puzzles, proctoring",
            "AI use logged \u2014 never judged on craft"]
    for i, r in enumerate(rows):
        check_row(s, lx + 0.4, top + 0.7 + i * 0.47, col_w - 0.8, r, good=False)

    # Right: CodeFlight model
    rrect(s, rx, top, col_w, h, fill=WHITE, line=BLUE, line_w=1.75)
    text(s, rx + 0.4, top + 0.28, col_w - 0.8, 0.3, "THE CODEFLIGHT MODEL", size=11, bold=True, color=BLUE,
         spacing=150)
    rows = ["Unique task per candidate, from any repo", "Real bugs, features & design \u2014 AI ON",
            "AI agents judge the craft, at campus scale"]
    for i, r in enumerate(rows):
        check_row(s, rx + 0.4, top + 0.7 + i * 0.47, col_w - 0.8, r, good=True)

    # transition arrow between columns
    cx = MARGIN + col_w + 0.35
    circ = shape(s, MSO_SHAPE.OVAL, cx - 0.27, top + h / 2 - 0.27, 0.54, 0.54, fill=BLUE)
    center_label(circ, "\u2192", 18, WHITE, font=SYMBOL_FONT)

    # USP band
    uy, uh = 4.45, 0.66
    rrect(s, MARGIN, uy, CONTENT_W, uh, fill=BLUE, radius=0.14)
    pill = rrect(s, MARGIN + 0.25, uy + 0.17, 1.2, 0.32, fill=WHITE, radius=0.16)
    center_label(pill, "OUR EDGE", 10, BLUE)
    pill.text_frame.paragraphs[0].runs[0]._r.get_or_add_rPr().set("spc", "120")
    text(s, MARGIN + 1.7, uy, 7.9, uh,
         "Any repo \u2192 a unique, AI-on engineering exam for every candidate.",
         size=16, bold=True, color=WHITE, anchor=MSO_ANCHOR.MIDDLE)
    text(s, MARGIN + 9.4, uy, CONTENT_W - 9.65, uh, "For hiring teams & universities", size=11.5,
         color=BLUE_SOFT, bold=True, align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)

    # bottom highlight cards
    cy, ch, gap = 5.3, 1.45, 0.3
    cw = (CONTENT_W - 2 * gap) / 3
    cards = [
        ("Beyond Just Code", "SDE + broken Docker/K8s, security flaws, weak tests", "tracks"),
        ("Real-World AI Signal", "Authorship split, debugging rigor, custom-agent skill", "bars"),
        ("Learn, Then Prove", "Same engine: coached student practice \u2192 exam", "growth"),
    ]
    for i, (title, desc, ic) in enumerate(cards):
        x = MARGIN + i * (cw + gap)
        rrect(s, x, cy, cw, ch, fill=WHITE, line=SLATE_200)
        isz = 0.62
        tint = EMERALD_TINT if ic == "bars" else BLUE_TINT
        tile(s, x + 0.3, cy + 0.3, isz, tint)
        if ic == "tracks":
            icon_tracks(s, x + 0.3, cy + 0.3, isz, BLUE, BLUE_SOFT)
        elif ic == "bars":
            icon_bars(s, x + 0.3, cy + 0.3, isz, EMERALD, EMERALD_SOFT)
        else:
            icon_growth(s, x + 0.3, cy + 0.3, isz, BLUE)
        text(s, x + 1.1, cy + 0.28, cw - 1.35, 0.35, title, size=15, bold=True)
        text(s, x + 1.1, cy + 0.68, cw - 1.35, 0.8, desc, size=12, color=SLATE_500, line_spacing=1.1)


# ----------------------------------------------------------------------------
# Slide 2 — User flow
# ----------------------------------------------------------------------------
def slide_flow(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    chrome(s, 2, "02 \u00b7 USER FLOW", "From repository setup to auditable scorecard\nin four steps.")

    top, h, gap = 2.15, 2.9, 0.32
    w = (CONTENT_W - 3 * gap) / 4
    steps = [
        ("Organizer Portal", "ORGANIZER", ["Pick role track, task & repo", "Set AI permissions, share invite"],
         "gear", BLUE),
        ("Scenario Agent", "GEMINI AGENT", ["Unique, realistic defect per candidate", "Validated solvable; hidden tests sealed"],
         "sparkle", BLUE),
        ("Candidate Workspace", "CANDIDATE", ["Cloud IDE + live Linux terminal", "AI chat, coding agent, Gemini API"],
         "terminal", EMERALD),
        ("Organizer Review", "3-JUDGE AI PANEL", ["Hidden tests + 3-Judge AI scorecard",
                                                  "Evidence-linked; human makes final call"], "doc", BLUE),
    ]
    for i, (title, actor, bullets, ic, accent) in enumerate(steps):
        x = MARGIN + i * (w + gap)
        tint = EMERALD_TINT if accent == EMERALD else BLUE_TINT
        rrect(s, x, top, w, h, fill=WHITE, line=SLATE_200)
        shape(s, MSO_SHAPE.RECTANGLE, x + 0.3, top, w - 0.6, 0.05, fill=accent)  # accent bar
        # number badge
        badge = shape(s, MSO_SHAPE.OVAL, x + 0.28, top + 0.32, 0.46, 0.46, fill=accent)
        center_label(badge, str(i + 1), 15, WHITE)
        # icon tile
        isz = 0.6
        ix, iy = x + w - isz - 0.28, top + 0.25
        tile(s, ix, iy, isz, tint)
        {"gear": lambda: icon_gear(s, ix, iy, isz, accent),
         "sparkle": lambda: icon_sparkle(s, ix, iy, isz, accent),
         "terminal": lambda: icon_terminal(s, ix, iy, isz, accent),
         "doc": lambda: icon_doc_check(s, ix, iy, isz, accent)}[ic]()
        text(s, x + 0.28, top + 1.02, w - 0.5, 0.25, actor, size=9, bold=True,
             color=EMERALD_DARK if accent == EMERALD else BLUE, spacing=120)
        text(s, x + 0.28, top + 1.27, w - 0.4, 0.4, title, size=15, bold=True)
        for j, b in enumerate(bullets):
            by = top + 1.78 + j * 0.52
            shape(s, MSO_SHAPE.OVAL, x + 0.3, by + 0.1, 0.08, 0.08, fill=SLATE_400)
            text(s, x + 0.48, by, w - 0.7, 0.4, b, size=11.5, color=SLATE_700, line_spacing=1.0)
        # connector chevron
        if i < 3:
            shape(s, MSO_SHAPE.CHEVRON, x + w + gap / 2 - 0.1, top + h / 2 - 0.15, 0.2, 0.3, fill=BLUE_SOFT)

    # Candidate AI access strip
    sy, sh = 5.35, 1.42
    rrect(s, MARGIN, sy, CONTENT_W, sh, fill=SLATE_50, line=SLATE_200)
    text(s, MARGIN + 0.4, sy + 0.32, 2.6, 0.3, "CANDIDATE AI ACCESS", size=10, bold=True, color=EMERALD_DARK,
         spacing=150)
    text(s, MARGIN + 0.4, sy + 0.62, 2.6, 0.6, "AI used the way real teams ship software", size=13, bold=True,
         line_spacing=1.05)
    modes = [
        ("AI Chat", "Ask, explain, review", "chat"),
        ("In-IDE Coding Agent", "Multi-file code edits", "code"),
        ("Custom Agent Loop", "Your own Gemini workflow", "loop"),
    ]
    mx0 = MARGIN + 3.25
    mw = (CONTENT_W - 3.25 - 0.3 - 2 * 0.2) / 3
    for i, (t, d, ic) in enumerate(modes):
        x = mx0 + i * (mw + 0.2)
        rrect(s, x, sy + 0.25, mw, sh - 0.5, fill=WHITE, line=SLATE_200)
        isz = 0.56
        ix, iy = x + 0.18, sy + 0.25 + (sh - 0.5 - isz) / 2
        tile(s, ix, iy, isz, EMERALD_TINT)
        if ic == "chat":
            icon_chat(s, ix, iy, isz, EMERALD)
        elif ic == "code":
            icon_glyph(s, ix, iy, isz, EMERALD, "</>", 12, font="Consolas")
        else:
            icon_loop(s, ix, iy, isz, EMERALD)
        text(s, x + 0.9, sy + 0.42, mw - 1.0, 0.3, t, size=12.5, bold=True)
        text(s, x + 0.9, sy + 0.72, mw - 1.0, 0.3, d, size=11, color=SLATE_500)


# ----------------------------------------------------------------------------
# Slide 3 — Architecture
# ----------------------------------------------------------------------------
def plane(s, x, y, w, h, title, sub, accent, tint, soft, items):
    rrect(s, x, y, w, h, fill=tint, line=soft, line_w=1.25, radius=0.18)
    text(s, x + 0.3, y + 0.22, w - 0.6, 0.3, title, size=11, bold=True,
         color=EMERALD_DARK if accent == EMERALD else BLUE, spacing=130)
    text(s, x + 0.3, y + 0.48, w - 0.6, 0.3, sub, size=11, color=SLATE_500)
    cy, ch, cg = y + 0.9, 0.8, 0.14
    for i, (t, d, ic) in enumerate(items):
        yy = cy + i * (ch + cg)
        rrect(s, x + 0.25, yy, w - 0.5, ch, fill=WHITE, line=SLATE_200, radius=0.12)
        isz = 0.54
        ix, iy = x + 0.42, yy + (ch - isz) / 2
        tile(s, ix, iy, isz, tint)
        ic(s, ix, iy, isz)
        text(s, x + 1.16, yy + 0.12, w - 1.5, 0.3, t, size=13, bold=True)
        text(s, x + 1.16, yy + 0.42, w - 1.5, 0.3, d, size=10.5, color=SLATE_500)


def slide_arch(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    chrome(s, 3, "03 \u00b7 ARCHITECTURE", "Strict isolation between candidate sandbox\nand multi-agent evaluation.")

    top, h = 2.05, 3.75
    wall_w = 1.25
    pw = (CONTENT_W - wall_w) / 2
    lx, rx = MARGIN, MARGIN + pw + wall_w

    plane(s, lx, top, pw, h, "CANDIDATE SANDBOX PLANE", "Isolated  \u00b7  Zero secrets", EMERALD, EMERALD_TINT,
          EMERALD_SOFT, [
              ("Cloud Web IDE", "Brief, files, Monaco editor, Git diff",
               lambda sl, x, y, z: icon_glyph(sl, x, y, z, EMERALD, "{ }", 12, font="Consolas")),
              ("Live Sandbox Terminal", "Per-candidate gVisor container, PTY + tmux",
               lambda sl, x, y, z: icon_terminal(sl, x, y, z, EMERALD)),
              ("Candidate AI Toolkit", "Chat, coding agent, Gemini proxy \u2014 all logged",
               lambda sl, x, y, z: icon_chat(sl, x, y, z, EMERALD)),
          ])
    plane(s, rx, top, pw, h, "ORGANIZER CONTROL & AGENT PLANE", "Hidden  \u00b7  Server-side", BLUE, BLUE_TINT,
          BLUE_SOFT, [
              ("Scenario Agent + Validator", "Unique defect per candidate, proven solvable",
               lambda sl, x, y, z: icon_sparkle(sl, x, y, z, BLUE)),
              ("Silent Observer Agents", "ADK agents track edits, terminal, prompts, authorship",
               lambda sl, x, y, z: icon_eye(sl, x, y, z, BLUE)),
              ("3-Judge Panel \u2192 Human Final Review", "Root-cause 35%  \u00b7  AI collab 30%  \u00b7  Safety 35%",
               lambda sl, x, y, z: icon_judges(sl, x, y, z, BLUE, BLUE_SOFT)),
          ])

    # Security wall
    wx = MARGIN + pw + wall_w / 2
    ln = s.shapes.add_connector(1, Inches(wx), Inches(top), Inches(wx), Inches(top + h))
    ln.line.color.rgb = RED
    ln.line.width = Pt(2)
    ln.line.dash_style = MSO_LINE.DASH
    # lock badge
    lsz = 0.62
    badge = shape(s, MSO_SHAPE.OVAL, wx - lsz / 2, top + 0.55, lsz, lsz, fill=WHITE, line=RED, line_w=1.75)
    icon_lock(s, wx - lsz / 2 + 0.06, top + 0.6, lsz - 0.12, RED)
    lbl = rrect(s, wx - 0.58, top + 1.28, 1.16, 0.5, fill=WHITE, line=SLATE_200, radius=0.1)
    text(s, wx - 0.58, top + 1.31, 1.16, 0.46, [[("403", {"bold": True, "color": RED, "size": 12})],
                                                 [("Security Wall", {"size": 9, "color": SLATE_700, "bold": True})]],
         align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, line_spacing=0.95)
    # one-way telemetry arrow
    ay = top + 2.1
    shape(s, MSO_SHAPE.RIGHT_ARROW, wx - 0.55, ay, 1.1, 0.3, fill=BLUE)
    rrect(s, wx - 0.55, ay + 0.38, 1.1, 0.42, fill=WHITE, line=SLATE_200, radius=0.08)
    text(s, wx - 0.55, ay + 0.4, 1.1, 0.38, ["One-way", "telemetry"], size=9, color=BLUE, bold=True,
         align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, line_spacing=0.9)
    # blocked return path
    rrect(s, wx - 0.55, top + 3.0, 1.1, 0.55, fill=WHITE, line=RED, line_w=1.0, radius=0.08)
    text(s, wx - 0.55, top + 3.02, 1.1, 0.5, [[("\u2715", {"font": SYMBOL_FONT, "size": 10, "bold": True})],
                                              [("No secrets back", {"size": 8.5, "bold": True})]],
         color=RED, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, line_spacing=0.9)

    # Foundation bar
    fy, fh = 6.0, 0.82
    rrect(s, MARGIN, fy, CONTENT_W, fh, fill=SLATE_900, radius=0.14)
    text(s, MARGIN + 0.35, fy + 0.14, 1.9, 0.6, [[("POWERED BY", {"size": 9, "color": SLATE_400, "bold": True})],
                                                [("Google AI & Cloud", {"size": 12.5, "color": WHITE, "bold": True})]],
         spacing=60, anchor=MSO_ANCHOR.MIDDLE)
    stack = [
        ("Gemini (latest)", "Flash observe \u00b7 Pro judge"),
        ("Google ADK", "Multi-agent orchestration"),
        ("Antigravity SDK", "Coding agents"),
        ("Cloud Run", "Sandboxes + WebSockets"),
        ("Firestore", "+ Secret Manager"),
    ]
    sx0 = MARGIN + 2.45
    sw = (CONTENT_W - 2.45 - 0.2) / len(stack)
    for i, (t, d) in enumerate(stack):
        x = sx0 + i * sw
        shape(s, MSO_SHAPE.RECTANGLE, x, fy + 0.2, 0.012, fh - 0.4, fill=SLATE_700)
        dot = BLUE if i % 2 == 0 else EMERALD
        shape(s, MSO_SHAPE.OVAL, x + 0.18, fy + 0.27, 0.1, 0.1, fill=dot)
        text(s, x + 0.36, fy + 0.17, sw - 0.4, 0.26, t, size=11.5, bold=True, color=WHITE)
        text(s, x + 0.36, fy + 0.45, sw - 0.4, 0.26, d, size=9, color=SLATE_400)


def main():
    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W)
    prs.slide_height = Inches(SLIDE_H)
    slide_concept(prs)
    slide_flow(prs)
    slide_arch(prs)
    prs.save(OUT)
    print(f"Saved {OUT}")


if __name__ == "__main__":
    main()
