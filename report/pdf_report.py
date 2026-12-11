"""
PDF report generation (module 9) — ReportLab layout + Matplotlib figures/equations.

Design: cover page, contents, abstract with results-at-a-glance, typeset equations
(Matplotlib mathtext, Computer-Modern look, no LaTeX install needed), one page per
benchmark, colour-coded verdicts, numbered figures/tables, running header/footer and
PDF bookmarks. Fonts: DejaVu (bundled with Matplotlib) so Greek letters and maths glyphs
render correctly. Every number and graph comes from the measured results passed in.
"""
import io
import os
import tempfile
from datetime import date

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
import numpy as np
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Frame, Image, KeepTogether,
                                ListFlowable, ListItem, NextPageTemplate, PageBreak, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

from core.benchmarks import BENCHMARKS
from core.experiment import ExperimentConfig, curve_matrix, log_floor, make_algorithm
from core.stats import determine_winners, summary_table
from report import _figcache
from viz.plots import landscape_grid

# ---------------------------------------------------------------- i18n
# PDF strings live in the same static packs the website serves
# (frontend/i18n/<lang>.json, pdf.* keys). The server reads the same files;
# a missing pack or key falls back to English and never crashes a build.
import json as _json
import re as _re
from functools import partial as _partial
from pathlib import Path as _Path

_I18N_DIR = _Path(__file__).resolve().parent.parent / "frontend" / "i18n"
_PACK_CACHE = {}


def _load_pack(lang):
    if lang not in _PACK_CACHE:
        try:
            with open(_I18N_DIR / f"{lang}.json", encoding="utf-8") as f:
                _PACK_CACHE[lang] = _json.load(f)
        except Exception:
            _PACK_CACHE[lang] = {}
    return _PACK_CACHE[lang]


def _translate(lang, key, **params):
    template = _load_pack(lang).get(key) or _load_pack("en").get(key) or key
    if params:
        template = _re.sub(r"\{(\w+)\}",
                           lambda m: str(params[m.group(1)]) if m.group(1) in params else m.group(0),
                           template)
    return template


def _translator(lang):
    return _partial(_translate, lang)


_VERDICT_KEYS = {"SSA": "pdf.verdict.ssa", "HHO": "pdf.verdict.hho", "Tie": "pdf.verdict.tie",
                 "No significant difference": "pdf.verdict.noSignificantDifference",
                 "Not determined": "pdf.verdict.notDetermined",
                 "n.s.": "pdf.common.notSignificantShort"}


def _verdict_label(value, t):
    """Display-map a verdict value; lookup keys themselves never change."""
    key = _VERDICT_KEYS.get(value)
    return t(key) if key else value

# ---------------------------------------------------------------- look & feel
NAVY = colors.HexColor("#0f172a")
SLATE = colors.HexColor("#475569")
LIGHT = colors.HexColor("#f1f5f9")
RULE = colors.HexColor("#cbd5e1")
SSA_HEX, HHO_HEX = "#0891b2", "#ea580c"
SSA_C, HHO_C = colors.HexColor(SSA_HEX), colors.HexColor(HHO_HEX)
TINT = {"SSA": (colors.HexColor("#cffafe"), colors.HexColor("#0e7490")),
        "HHO": (colors.HexColor("#ffedd5"), colors.HexColor("#c2410c")),
        None: (colors.HexColor("#e2e8f0"), colors.HexColor("#334155"))}
MPL = {"SSA": SSA_HEX, "HHO": HHO_HEX}
PAGE_W, PAGE_H = A4
MARGIN = 2.1 * cm
TEXT_W = PAGE_W - 2 * MARGIN
_EQ_PNG, _COVER_PNG = {}, {}       # rendered once per process, reused by every build
# Figures are drawn 8.6 in wide and printed at TEXT_W (6.6 in), so 165 dpi
# still lands at ~195 dpi on paper — print-sharp, ~55 % fewer pixels than
# the old 220 dpi to render, encode and embed on a 0.1-CPU host.
FIG_DPI = 150


def _register_fonts():
    d = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")
    for name, file in [("Serif", "DejaVuSerif"), ("Serif-Bold", "DejaVuSerif-Bold"),
                       ("Serif-Italic", "DejaVuSerif-Italic"), ("Serif-BoldItalic", "DejaVuSerif-BoldItalic"),
                       ("Sans", "DejaVuSans"), ("Sans-Bold", "DejaVuSans-Bold"),
                       ("Sans-Oblique", "DejaVuSans-Oblique"), ("Sans-BoldOblique", "DejaVuSans-BoldOblique"),
                       ("Mono", "DejaVuSansMono")]:
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, os.path.join(d, file + ".ttf")))
    pdfmetrics.registerFontFamily("Serif", normal="Serif", bold="Serif-Bold", italic="Serif-Italic",
                                  boldItalic="Serif-BoldItalic")
    pdfmetrics.registerFontFamily("Sans", normal="Sans", bold="Sans-Bold", italic="Sans-Oblique",
                                  boldItalic="Sans-BoldOblique")


RC = {"font.family": "DejaVu Sans", "font.size": 8.5, "axes.titlesize": 9.5,
                     "axes.titleweight": "bold", "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": "#94a3b8", "axes.labelcolor": "#334155", "xtick.color": "#475569",
                     "ytick.color": "#475569", "grid.color": "#e2e8f0", "legend.frameon": False,
                     "mathtext.fontset": "cm"}

S = {
    "body": ParagraphStyle("body", fontName="Serif", fontSize=10, leading=15, alignment=TA_JUSTIFY,
                           spaceAfter=7, textColor=colors.HexColor("#1e293b")),
    "h1": ParagraphStyle("h1", fontName="Sans-Bold", fontSize=17, leading=21, textColor=NAVY,
                         spaceBefore=6, spaceAfter=10),
    "h2": ParagraphStyle("h2", fontName="Sans-Bold", fontSize=12, leading=16, textColor=NAVY,
                         spaceBefore=10, spaceAfter=5),
    "h3": ParagraphStyle("h3", fontName="Sans-Bold", fontSize=10, leading=14, textColor=SLATE,
                         spaceBefore=6, spaceAfter=3),
    "caption": ParagraphStyle("caption", fontName="Sans-Oblique", fontSize=8, leading=11,
                              textColor=SLATE, alignment=TA_CENTER, spaceBefore=3, spaceAfter=12),
    "cell": ParagraphStyle("cell", fontName="Sans", fontSize=8, leading=10.5, textColor=colors.HexColor("#1e293b")),
    "cellb": ParagraphStyle("cellb", fontName="Sans-Bold", fontSize=8, leading=10.5),
    "head": ParagraphStyle("head", fontName="Sans-Bold", fontSize=7.5, leading=10, textColor=colors.white),
    "box": ParagraphStyle("box", fontName="Serif", fontSize=9.5, leading=14, alignment=TA_JUSTIFY),
    "code": ParagraphStyle("code", fontName="Mono", fontSize=7.8, leading=10.6, textColor=colors.HexColor("#0f172a")),
    "ref": ParagraphStyle("ref", fontName="Serif", fontSize=9, leading=13, leftIndent=18, firstLineIndent=-18,
                          spaceAfter=5),
    "h1x": ParagraphStyle("h1x", fontName="Sans-Bold", fontSize=17, leading=21, textColor=NAVY, spaceAfter=10),
    "toc1": ParagraphStyle("toc1", fontName="Sans", fontSize=10.5, leading=19, textColor=NAVY),
}


# ---------------------------------------------------------------- helpers
SUP = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


def fmt(x, sig=3, t=None):
    """Pretty number: 0, 12.3, 4.56 × 10⁻⁷."""
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "–"
    if isinstance(x, (bool, np.bool_)):
        return (t("pdf.common.yes") if x else t("pdf.common.no")) if t else ("Yes" if x else "No")
    if not isinstance(x, (int, float, np.integer, np.floating)):
        return str(x)
    x = float(x)
    if x == 0:
        return "0"
    if 1e-3 <= abs(x) < 1e5:
        return f"{x:.{sig}g}" if abs(x) < 1000 else f"{x:,.0f}"
    m, e = f"{x:.{sig - 1}e}".split("e")
    return f"{m} × 10{str(int(e)).translate(SUP)}"


class Builder:
    """Collects flowables, numbers sections/figures/tables/equations, owns the temp image dir."""

    def __init__(self, tmp, lang="en"):
        self.tmp, self.story, self.lang = tmp, [], lang
        self.t = _translator(lang)
        self.sec = self.fig = self.tab = self.img = self.eqn = 0

    def add(self, *f):
        self.story.extend(f)

    def p(self, text, style="body"):
        self.add(Paragraph(text, S[style]))

    def h1(self, text, numbered=True):
        if numbered:
            self.sec += 1
            text = f"{self.sec}&nbsp;&nbsp;{text}"
        self.add(CondPageBreak(5 * cm), Paragraph(text, S["h1"]), _Rule())

    def h2(self, text, need=3.5 * cm):
        self.add(CondPageBreak(need), Paragraph(text, S["h2"]))

    def _png(self, fig, name):
        # Opaque white (the page colour): transparent PNGs force ReportLab
        # down its slow alpha-mask embedding path for zero visual gain.
        path = os.path.join(self.tmp, f"{name}.png")
        fig.savefig(path, dpi=FIG_DPI, bbox_inches="tight", pad_inches=0.04,
                    facecolor="white")
        plt.close(fig)
        return path

    def figure(self, fig, caption, width=TEXT_W):
        """fig is a Matplotlib figure, or cached PNG bytes (see _figcache)."""
        self.fig += 1
        if isinstance(fig, (bytes, bytearray)):
            path = os.path.join(self.tmp, f"fig{self.fig}.png")
            with open(path, "wb") as f:
                f.write(fig)
        else:
            path = self._png(fig, f"fig{self.fig}")
        from PIL import Image as PILImage
        with PILImage.open(path) as im:
            pw, ph = im.size
        img = Image(path, width=width, height=width * ph / pw)
        self.add(KeepTogether([img, Paragraph(self.t("pdf.common.figureCaption", n=self.fig, caption=caption), S["caption"])]))

    def eq_image(self, tex, size=13):
        self.img += 1
        path = os.path.join(self.tmp, f"eq{self.img}.png")
        with open(path, "wb") as f:
            f.write(equation_png(tex, size))
        from PIL import Image as PILImage
        with PILImage.open(path) as im:
            pw, ph = im.size
        scale = 72 / 220
        return Image(path, width=pw * scale, height=ph * scale)

    def equation(self, tex, label=None):
        img = self.eq_image(tex)
        if label is None:
            self.eqn += 1
            label = f"({self.eqn})"
        elif label.strip("()").rstrip("ab").isdigit():
            self.eqn = int(label.strip("()").rstrip("ab"))
        num = label
        t = Table([["", img, Paragraph(num, ParagraphStyle("n", fontName="Serif", fontSize=9.5,
                                                            alignment=2))]],
                  colWidths=[1.2 * cm, TEXT_W - 2.4 * cm, 1.2 * cm])
        t.setStyle(TableStyle([("ALIGN", (1, 0), (1, 0), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
        self.add(t)

    def table(self, rows, widths, caption=None, extra=None, header=True):
        data = [[c if not isinstance(c, str) else Paragraph(c, S["head" if (header and i == 0) else "cell"])
                 for c in r] for i, r in enumerate(rows)]
        t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
        st = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4),
              ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
              ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
              ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")])]
        if header:
            st += [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("LINEBELOW", (0, 0), (-1, 0), 0, NAVY)]
        t.setStyle(TableStyle(st + (extra or [])))
        items = [t]
        if caption:
            self.tab += 1
            items.append(Paragraph(self.t("pdf.common.tableCaption", n=self.tab, caption=caption), S["caption"]))
        self.add(KeepTogether(items))

    def box(self, text, accent=NAVY, bg=LIGHT, title=None):
        inner = [Paragraph(f"<font name='Sans-Bold' color='#{accent.hexval()[2:]}'>{title}</font>",
                           S["box"])] if title else []
        inner.append(Paragraph(text, S["box"]) if isinstance(text, str) else text)
        t = Table([[inner]], colWidths=[TEXT_W])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), bg), ("LINEBEFORE", (0, 0), (0, -1), 3, accent),
                               ("LEFTPADDING", (0, 0), (-1, -1), 12), ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                               ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
        self.add(t, Spacer(1, 8))

    def code(self, text, accent):
        lines = [Paragraph(l.replace(" ", "&nbsp;") or "&nbsp;", S["code"]) for l in text.strip("\n").split("\n")]
        t = Table([[lines]], colWidths=[TEXT_W])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
                               ("BOX", (0, 0), (-1, -1), 0.5, RULE), ("LINEBEFORE", (0, 0), (0, -1), 3, accent),
                               ("LEFTPADDING", (0, 0), (-1, -1), 12), ("TOPPADDING", (0, 0), (-1, -1), 7),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
        self.add(KeepTogether([t]), Spacer(1, 8))

    def bullets(self, items, style="body"):
        self.add(ListFlowable([ListItem(Paragraph(i, S[style]), leftIndent=14, value="•") for i in items],
                              bulletType="bullet", start="•", leftIndent=14, bulletFontName="Sans",
                              bulletColor=SLATE))


class _Rule(Table):
    def __init__(self):
        super().__init__([[""]], colWidths=[TEXT_W], rowHeights=[2])
        self.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, -1), 1.4, NAVY),
                                  ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
        self.spaceAfter = 8


def chip(winner, t=None):
    """Coloured verdict cell for a winner string (display label mapped via t)."""
    key = winner if winner in ("SSA", "HHO") else None
    bg, fg = TINT[key]
    label = _verdict_label(winner, t) if t else winner
    para = Paragraph(f"<font color='{fg.hexval().replace('0x', '#')}'><b>{label}</b></font>", S["cell"])
    return para, bg


# ---------------------------------------------------------------- document template
class ReportDoc(BaseDocTemplate):
    def __init__(self, path, cover_painter, footer, header="SSA vs HHO  ·  Comparative Performance Analysis", **kw):
        super().__init__(path, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=2.3 * cm,
                         bottomMargin=2.0 * cm, **kw)
        self.footer = footer
        self.header = header
        full = Frame(0, 0, PAGE_W, PAGE_H, id="cover", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        body = Frame(MARGIN, 2.0 * cm, TEXT_W, PAGE_H - 4.3 * cm, id="body")
        self.addPageTemplates([PageTemplate("cover", [full], onPage=cover_painter),
                               PageTemplate("body", [body], onPage=self._decorate)])

    def _decorate(self, c, doc):
        c.saveState()
        c.setStrokeColor(RULE); c.setLineWidth(0.5)
        c.line(MARGIN, PAGE_H - 1.45 * cm, PAGE_W - MARGIN, PAGE_H - 1.45 * cm)
        c.setFont("Sans", 7.5); c.setFillColor(SLATE)
        c.drawString(MARGIN, PAGE_H - 1.25 * cm, self.header)
        c.setFillColor(SSA_C); c.rect(PAGE_W - MARGIN - 34, PAGE_H - 1.3 * cm, 15, 4, stroke=0, fill=1)
        c.setFillColor(HHO_C); c.rect(PAGE_W - MARGIN - 15, PAGE_H - 1.3 * cm, 15, 4, stroke=0, fill=1)
        c.line(MARGIN, 1.4 * cm, PAGE_W - MARGIN, 1.4 * cm)
        c.setFillColor(SLATE)
        c.drawString(MARGIN, 1.0 * cm, self.footer)
        c.drawRightString(PAGE_W - MARGIN, 1.0 * cm, f"{doc.page}")
        c.restoreState()

    def afterFlowable(self, f):
        if isinstance(f, Paragraph) and f.style.name == "h1":
            text = f.getPlainText()
            key = "s" + "".join(ch for ch in text if ch.isalnum())  # stable across multiBuild passes
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(text.replace("\xa0", " "), key, level=0)
            self.notify("TOCEntry", (0, text, self.page, key))


def make_cover_painter(title, subtitle, author, institution, facts, art_path, t=None):
    t = t or _translator("en")
    def paint(c, doc):
        c.saveState()
        band = PAGE_H * 0.58
        c.setFillColor(NAVY); c.rect(0, PAGE_H - band, PAGE_W, band, stroke=0, fill=1)
        if art_path:
            c.drawImage(art_path, 0, PAGE_H - band, PAGE_W, band, mask="auto")
            c.setFillColor(NAVY); c.setFillAlpha(0.55)
            c.rect(0, PAGE_H - band, PAGE_W, band, stroke=0, fill=1)
            c.setFillAlpha(1)
        c.setFillColor(SSA_C); c.rect(0, PAGE_H - band - 6, PAGE_W / 2, 6, stroke=0, fill=1)
        c.setFillColor(HHO_C); c.rect(PAGE_W / 2, PAGE_H - band - 6, PAGE_W / 2, 6, stroke=0, fill=1)

        x = MARGIN
        c.setFillColor(colors.HexColor("#94a3b8")); c.setFont("Sans-Bold", 9)
        c.drawString(x, PAGE_H - 2.6 * cm, t("pdf.cover.eyebrow"))
        y = PAGE_H - 6.2 * cm
        tp = Paragraph(title, ParagraphStyle("ct", fontName="Sans-Bold", fontSize=27, leading=33,
                                             textColor=colors.white))
        w, h = tp.wrap(TEXT_W - 1 * cm, 10 * cm)
        tp.drawOn(c, x, y - h)
        y -= h + 0.6 * cm
        sp = Paragraph(subtitle, ParagraphStyle("cs", fontName="Serif-Italic", fontSize=13, leading=17,
                                                textColor=colors.HexColor("#cbd5e1")))
        w, h = sp.wrap(TEXT_W, 4 * cm)
        sp.drawOn(c, x, y - h)
        y -= h + 0.9 * cm
        for label, col in ((t("pdf.cover.chipSsa"), SSA_C), (t("pdf.cover.chipHho"), HHO_C)):
            tw = pdfmetrics.stringWidth(label, "Sans-Bold", 9.5) + 22
            c.setFillColor(col); c.roundRect(x, y - 16, tw, 20, 10, stroke=0, fill=1)
            c.setFillColor(colors.white); c.setFont("Sans-Bold", 9.5); c.drawString(x + 11, y - 9.5, label)
            x += tw + 8
        if art_path:
            c.setFont("Sans-Oblique", 6.5); c.setFillColor(colors.HexColor("#94a3b8"))
            c.drawRightString(PAGE_W - MARGIN, PAGE_H - band + 0.4 * cm,
                              t("pdf.cover.artCaption"))

        # lower half
        y = PAGE_H - band - 2.4 * cm
        c.setFillColor(NAVY); c.setFont("Sans-Bold", 15)
        c.drawString(MARGIN, y, author or "")
        c.setFont("Serif", 11); c.setFillColor(SLATE)
        if institution:
            c.drawString(MARGIN, y - 0.65 * cm, institution)
        _today = date.today()
        c.drawString(MARGIN, y - 1.3 * cm, t("pdf.cover.date", day=f"{_today.day:02d}",
                                             month=t(f"pdf.cover.month{_today.month}"), year=_today.year))

        y -= 3.4 * cm
        bw = (TEXT_W - 3 * 0.4 * cm) / 4
        for i, (big, small) in enumerate(facts):
            bx = MARGIN + i * (bw + 0.4 * cm)
            c.setFillColor(LIGHT); c.roundRect(bx, y - 2.2 * cm, bw, 2.2 * cm, 6, stroke=0, fill=1)
            c.setFillColor(NAVY); c.setFont("Sans-Bold", 17); c.drawCentredString(bx + bw / 2, y - 1.05 * cm, big)
            c.setFillColor(SLATE); c.setFont("Sans", 7.5); c.drawCentredString(bx + bw / 2, y - 1.65 * cm, small)
        c.setFont("Sans", 7.5); c.setFillColor(SLATE)
        c.drawString(MARGIN, 1.5 * cm, t("pdf.cover.note"))
        c.restoreState()
    return paint


# ---------------------------------------------------------------- figures
def fig_png_bytes(fig):
    """Render a figure to opaque PNG bytes at FIG_DPI (cacheable form)."""
    buf = io.BytesIO()
    fig.savefig(buf, dpi=FIG_DPI, bbox_inches="tight", pad_inches=0.04,
                facecolor="white", format="png")
    plt.close(fig)
    return buf.getvalue()


def equation_png(tex, size=13):
    """Equation PNG bytes, cached process-wide and SHARED by the English
    ReportLab path and the Hindi/Kannada HTML path (pdf_html imports this),
    so whichever language builds first pays the mathtext render once."""
    if (tex, size) not in _EQ_PNG:
        fig = plt.figure(figsize=(0.01, 0.01))
        fig.text(0, 0, f"${tex}$", fontsize=size, color="#0f172a")
        buf = io.BytesIO()                   # equations stay 220 dpi: they are text
        fig.savefig(buf, dpi=220, bbox_inches="tight", pad_inches=0.04,
                    facecolor="white", format="png")
        plt.close(fig)
        _EQ_PNG[(tex, size)] = buf.getvalue()
    return _EQ_PNG[(tex, size)]


# Every equation either builder typesets (identical TeX in both paths).
EQUATION_TEX = [
    r"\mathbf{x}^{*} = \arg\min_{\mathbf{x}\in\Omega} f(\mathbf{x}),\qquad \Omega = \{\mathbf{x}\in\mathbb{R}^{d} : lb \leq x_j \leq ub\}",
    r"c_1 = 2\,\exp\!\left[-\left(\frac{4\,l}{L}\right)^{2}\right]",
    r"x^{1}_{j} = F_j + c_1\left((ub_j - lb_j)\,c_2 + lb_j\right),\qquad c_3 < 0.5",
    r"x^{1}_{j} = F_j - c_1\left((ub_j - lb_j)\,c_2 + lb_j\right),\qquad c_3 \geq 0.5",
    r"x^{i}_{j} = \frac{1}{2}\left(x^{i}_{j} + x^{i-1}_{j}\right),\qquad i \geq 2",
    r"E = 2E_0\left(1 - \frac{t}{T}\right)",
    r"\mathbf{X}(t+1) = \mathbf{X}_{rand} - r_1\left|\mathbf{X}_{rand} - 2r_2\mathbf{X}\right|,\qquad q \geq 0.5",
    r"\mathbf{X}(t+1) = (\mathbf{X}_{rabbit} - \mathbf{X}_m) - r_3\left(lb + r_4(ub - lb)\right),\qquad q < 0.5",
    r"\mathrm{Soft\ besiege}:\quad \mathbf{X}(t+1) = \Delta\mathbf{X} - E\left|J\mathbf{X}_{rabbit} - \mathbf{X}\right|",
    r"\mathrm{Hard\ besiege}:\quad \mathbf{X}(t+1) = \mathbf{X}_{rabbit} - E\left|\Delta\mathbf{X}\right|",
    r"\mathrm{Soft\ dive}:\quad \mathbf{Y} = \mathbf{X}_{rabbit} - E\left|J\mathbf{X}_{rabbit} - \mathbf{X}\right|",
    r"\mathrm{Hard\ dive}:\quad \mathbf{Y} = \mathbf{X}_{rabbit} - E\left|J\mathbf{X}_{rabbit} - \mathbf{X}_m\right|",
    r"\mathbf{Z} = \mathbf{Y} + \mathbf{S}\times LF(d)",
    r"LF(x) = 0.01\,\frac{u\,\sigma}{|v|^{1/\beta}},\qquad \sigma = \left(\frac{\Gamma(1+\beta)\,\sin(\pi\beta/2)}{\Gamma\left(\frac{1+\beta}{2}\right)\beta\,2^{(\beta-1)/2}}\right)^{1/\beta}",
    r"\frac{l}{L},\ \frac{t}{T}\ \longrightarrow\ \frac{\mathrm{FEs\ used}}{\mathrm{FE\ budget}}",
]


def warm_caches(cfg=None):
    """Pre-render equations + cover art so the first PDF download of a fresh
    process does not pay for them (~2 s local, ~12 s on 0.1 CPU). Call once
    at app startup, ideally in a background thread after the server is up.
    Safe to call repeatedly; already-warm entries are skipped."""
    cfg = cfg or ExperimentConfig()
    with plt.rc_context(RC), tempfile.TemporaryDirectory() as tmp:
        for tex in EQUATION_TEX:
            equation_png(tex)
        cover_art(tmp, cfg)


def cover_art(tmp, cfg):
    """Rastrigin landscape with the real populations of both algorithms after 15 iterations."""
    b = BENCHMARKS["rastrigin"]
    c2 = cfg.with_(func_key="rastrigin", dim=2, pop_size=30, max_iter=60, lb=None, ub=None, budget_mode="iter")
    key = repr(c2.as_dict())
    if key not in _COVER_PNG:                # the cover only depends on the config: render it once per process
        s, h = make_algorithm("SSA", c2, 0), make_algorithm("HHO", c2, 0)
        for _ in range(15):
            s.step(); h.step()
        _COVER_PNG[key] = _cover_png(b, s, h)
    path = os.path.join(tmp, "cover.jpg")
    with open(path, "wb") as f:
        f.write(_COVER_PNG[key])
    return path


def _cover_png(b, s, h):
    xs, Z = landscape_grid(b, b.lb, b.ub, 2, 300)
    fig = plt.figure(figsize=(8.27, 8.27 * 0.58 * PAGE_H / PAGE_W))
    ax = fig.add_axes([0, 0, 1, 1]); ax.axis("off")
    ax.contourf(xs, xs, Z, 40, cmap="viridis")
    ax.scatter(s.X[:, 0], s.X[:, 1], s=26, c=SSA_HEX, edgecolors="white", linewidths=0.6)
    ax.plot(s.X[:, 0], s.X[:, 1], color=SSA_HEX, lw=0.6, alpha=0.6)
    ax.scatter(h.X[:, 0], h.X[:, 1], s=26, c=HHO_HEX, edgecolors="white", linewidths=0.6, marker="^")
    r = fig.get_figheight() / fig.get_figwidth()
    ax.set_xlim(b.lb, b.ub); ax.set_ylim(b.lb * r, b.ub * r)
    buf = io.BytesIO()
    # JPEG under a 55 % navy overlay: a smooth contour field compresses to a
    # fraction of the PNG and embeds in the PDF without re-encoding.
    fig.savefig(buf, dpi=130, format="jpg", pil_kwargs={"quality": 80})
    plt.close(fig)
    return buf.getvalue()


def _plain_log_ticks(ax):
    """Plain-text log tick labels (e.g. 10^-1) instead of mathtext.

    C1 defence in depth: Matplotlib's default log formatter renders ticks
    as mathtext ($\\mathdefault{10^{...}}$), whose global parse cache is
    not thread-safe — concurrent builds raced in it and all returned 500.
    Plain text never touches the mathtext parser. (Builds are also
    serialized on PDF_BUILD_LOCK in app.py; this removes the dependency.)
    """
    def _fmt(value, _pos):
        if value <= 0:
            return "0"
        exponent = float(np.log10(value))
        if abs(exponent - round(exponent)) < 1e-9:
            return f"10^{int(round(exponent))}"
        return f"{value:g}"
    ax.yaxis.set_major_formatter(FuncFormatter(_fmt))


def fig_convergence_box(df, curves, runs, t=None):
    t = t or _translator("en")
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(8.6, 3.0), gridspec_kw={"width_ratios": [1.9, 1]})
    data = {n: curve_matrix(curves[n]) for n in ("SSA", "HHO")}
    fl = log_floor(*(d[1].ravel() for d in data.values()), df.final_best.to_numpy())
    for n, (g, arr) in data.items():
        q1, med, q3 = np.percentile(arr, [25, 50, 75], axis=0)
        a1.fill_between(g, np.maximum(q1, fl), np.maximum(q3, fl), color=MPL[n], alpha=0.18, lw=0)
        a1.plot(g, np.maximum(med, fl), color=MPL[n], lw=2, label=n)
    a1.set_yscale("log"); _plain_log_ticks(a1); a1.set_xlabel(t("pdf.fig.convXlabel"))
    a1.set_ylabel(t("pdf.fig.convYlabel"))
    a1.set_title(t("pdf.fig.convTitle", runs=runs)); a1.grid(True, which="major"); a1.legend()
    vals = [np.maximum(df[df.algorithm == n].final_best.to_numpy(), fl) for n in ("SSA", "HHO")]
    bp = a2.boxplot(vals, patch_artist=True, widths=0.55, medianprops=dict(color="#0f172a", lw=1.5),
                    flierprops=dict(marker="o", markersize=3, markerfacecolor="#94a3b8", markeredgewidth=0))
    for patch, n in zip(bp["boxes"], ("SSA", "HHO")):
        patch.set_facecolor(MPL[n]); patch.set_alpha(0.75); patch.set_edgecolor(MPL[n])
    for k, (v, n) in enumerate(zip(vals, ("SSA", "HHO")), 1):
        a2.scatter(np.random.default_rng(k).normal(k, 0.06, len(v)), v, s=6, color="#0f172a", alpha=0.45, zorder=3)
    a2.set_xticks([1, 2], ["SSA", "HHO"]); a2.set_yscale("log"); _plain_log_ticks(a2); a2.set_title(t("pdf.fig.boxTitle"))
    a2.grid(True, axis="y")
    fig.tight_layout()
    return fig


def fig_cross(summaries, t=None):
    t = t or _translator("en")
    keys = list(summaries)
    fig, axes = plt.subplots(1, 3, figsize=(8.6, 2.9))
    for ax, (col, title, log) in zip(axes, [("Mean", t("pdf.fig.crossMeanTitle"), True),
                                            ("Std", t("pdf.fig.crossStdTitle"), True),
                                            ("Mean time (s)", t("pdf.fig.crossTimeTitle"), False)]):
        allv = np.concatenate([summaries[k][col].to_numpy() for k in keys])
        fl = log_floor(allv)
        x = np.arange(len(keys))
        for i, n in enumerate(("SSA", "HHO")):
            v = np.array([summaries[k].loc[n, col] for k in keys])
            ax.bar(x + (i - 0.5) * 0.38, np.maximum(v, fl) if log else v, 0.38, color=MPL[n], label=n)
        ax.set_xticks(x, [BENCHMARKS[k].name for k in keys], rotation=20)
        if log:
            ax.set_yscale("log"); _plain_log_ticks(ax)
        ax.set_title(title); ax.grid(True, axis="y")
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.07))
    fig.tight_layout()
    return fig


def fig_scal(scal_df, t=None):
    t = t or _translator("en")
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(8.6, 2.9))
    fl = log_floor(scal_df.final_best.to_numpy())
    for n, g in scal_df.groupby("algorithm"):           # median + 25–75 % band, as in the dashboard
        for ax, col, floor in ((a1, "final_best", fl), (a2, "time_s", None)):
            q = g.groupby("dim")[col].quantile([0.25, 0.5, 0.75]).unstack()
            lo, med, hi = (q[c].to_numpy() if floor is None else np.maximum(q[c].to_numpy(), floor)
                           for c in (0.25, 0.5, 0.75))
            ax.fill_between(q.index, lo, hi, color=MPL[n], alpha=0.18, lw=0)
            ax.plot(q.index, med, "o-", color=MPL[n], label=n, lw=2)
    a1.set_yscale("log"); _plain_log_ticks(a1); a1.set_title(t("pdf.fig.scalFitnessTitle"))
    a1.set_xlabel(t("pdf.fig.scalXlabel")); a1.set_ylabel(t("pdf.fig.scalYlabelLog"))
    a2.set_title(t("pdf.fig.scalTimeTitle")); a2.set_xlabel(t("pdf.fig.scalXlabel")); a2.set_ylabel("s")
    for a in (a1, a2):
        a.grid(True); a.legend()
    fig.tight_layout()
    return fig


def fig_sens(sens_df, t=None):
    t = t or _translator("en")
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 3.1))
    fl = log_floor(sens_df.mean_fitness.to_numpy())
    piv = {n: sens_df[sens_df.algorithm == n].pivot(index="pop_size", columns="max_iter", values="mean_fitness")
           for n in ("SSA", "HHO")}
    zs = {n: np.log10(np.maximum(pv.values, fl)) for n, pv in piv.items()}
    vmin, vmax = min(np.nanmin(z) for z in zs.values()), max(np.nanmax(z) for z in zs.values())
    for ax, n in zip(axes, ("SSA", "HHO")):                # one shared colour scale: same colour = same value
        pv, z = piv[n], zs[n]
        im = ax.imshow(z, cmap="viridis", aspect="auto", origin="lower", vmin=vmin, vmax=vmax)
        for (i, j), v in np.ndenumerate(z):
            ax.text(j, i, f"{v:.1f}", ha="center", va="center", fontsize=7,
                    color="white" if v < (vmin + vmax) / 2 else "#0f172a")
        ax.set_xticks(range(len(pv.columns)), pv.columns); ax.set_yticks(range(len(pv.index)), pv.index)
        ax.set_xlabel(t("pdf.fig.sensXlabel")); ax.set_ylabel(t("pdf.fig.sensYlabel")); ax.set_title(t("pdf.fig.sensTitle", algorithm=n))
    fig.tight_layout()
    fig.colorbar(im, ax=list(axes), shrink=0.85)
    return fig


# ---------------------------------------------------------------- text generators
def narrative(bench, s, w, tol, t=None):
    t = t or _translator("en")
    a, b = s.loc["SSA"], s.loc["HHO"]
    lead = "HHO" if a["Mean"] > b["Mean"] else "SSA"
    other = "SSA" if lead == "HHO" else "HHO"
    L, O = s.loc[lead], s.loc[other]
    sig = (t("pdf.results.sigNotRun", interpretation=w["interpretation"]) if np.isnan(w["p_value"]) else
           t("pdf.results.sigSignificant", p=fmt(w["p_value"])) if w["significant"] else
           t("pdf.results.sigNotSignificant", p=fmt(w["p_value"])))
    fast = "SSA" if a["Median FEs to 99% of improvement"] < b["Median FEs to 99% of improvement"] else "HHO"
    cpu = "SSA" if a["Mean time (s)"] < b["Mean time (s)"] else "HHO"
    slow = "SSA" if fast == "HHO" else "HHO"
    cpu_other = "SSA" if cpu == "HHO" else "HHO"
    return t("pdf.results.narrative", benchmark=bench.name, lead=lead, leadMean=fmt(L["Mean"]),
             leadMedian=fmt(L["Median"]), other=other, otherMean=fmt(O["Mean"]),
             otherMedian=fmt(O["Median"]), significance=sig, fast=fast,
             fastFes=fmt(s.loc[fast, "Median FEs to 99% of improvement"]),
             slowFes=fmt(s.loc[slow, "Median FEs to 99% of improvement"]), tol=fmt(tol),
             ssaSuccess=fmt(a["Success rate (%)"]), hhoSuccess=fmt(b["Success rate (%)"]), cpu=cpu,
             cpuTime=fmt(s.loc[cpu, "Mean time (s)"]), otherTime=fmt(s.loc[cpu_other, "Mean time (s)"]))


LANDSCAPE_NOTE_KEYS = {"sphere": "pdf.discussion.noteSphere", "rastrigin": "pdf.discussion.noteRastrigin",
                       "rosenbrock": "pdf.discussion.noteRosenbrock", "ackley": "pdf.discussion.noteAckley"}


# ---------------------------------------------------------------- main entry
def build_report(cfg, results, author="", scal_df=None, sens_df=None, institution="", lang="en"):
    """results: {func_key: (df, curves)} measured by run_experiment. Returns PDF bytes.

    English (and any unknown lang) renders here via ReportLab, unchanged.
    Hindi/Kannada render via report.pdf_html (HTML + WeasyPrint): ReportLab
    does no Indic complex-text shaping and mangles every matra, while Pango
    shapes Devanagari/Kannada correctly. Strings come from the same static
    packs the website serves; a pack without pdf.* keys (Kannada, until its
    translation lands) falls back to English text with correct fonts/shaping
    for author/institution names — never broken glyphs, never a crash.
    """
    if lang in ("hi", "kn"):
        from report.pdf_html import build_report_html  # lazy: avoids import cycle + WeasyPrint cost
        return build_report_html(cfg, results, author=author, institution=institution,
                                 lang=lang, t=_translator(lang),
                                 scal_df=scal_df, sens_df=sens_df)
    _register_fonts()                      # here, not at import: a missing font must not break the dashboard
    with tempfile.TemporaryDirectory() as tmp, plt.rc_context(RC):   # report styling never leaks into the app
        return _build(tmp, cfg, results, author, scal_df, sens_df, institution, "en")


def _build(tmp, cfg, results, author, scal_df, sens_df, institution, lang="en"):
    B = Builder(tmp, lang)
    t = B.t
    summaries = {k: summary_table(df) for k, (df, _) in results.items()}
    verdicts = {k: determine_winners(df) for k, (df, _) in results.items()}
    names = [BENCHMARKS[k].name for k in results]
    budget_txt = (t("pdf.abstract.budgetFe", count=f"{cfg.fe_budget:,}") if cfg.budget_mode == "fe"
                  else t("pdf.abstract.budgetIter", count=cfg.max_iter))
    budget_note = t("pdf.abstract.budgetNoteFe") if cfg.budget_mode == "fe" else t("pdf.abstract.budgetNoteIter")
    overall = {k: v[0]["Overall (weighted: fitness ×2)"] for k, v in verdicts.items()}

    def _overall_txt(v):
        # P1-6: a benchmark whose fitness difference is not significant must
        # not appear as a winner in the abstract.
        return (t("pdf.abstract.overallWinner", winner=_verdict_label(v, t)) if v in ("SSA", "HHO", "Tie")
                else t("pdf.abstract.overallNoWinner"))

    def _overall_short(v):
        return _verdict_label(v, t) if v in ("SSA", "HHO", "Tie") else t("pdf.conclusion.overallNoWinner")

    # ---- cover + contents
    facts = [(str(len(results)), t("pdf.cover.factsBenchmarks")), (str(cfg.runs), t("pdf.cover.factsRuns")),
             (f"d = {cfg.dim}", t("pdf.cover.factsDimensions")),
             (f"{cfg.fe_budget:,}" if cfg.budget_mode == "fe" else str(cfg.max_iter),
              t("pdf.cover.factsFeBudget") if cfg.budget_mode == "fe" else t("pdf.cover.factsIterations"))]
    painter = make_cover_painter(t("pdf.cover.title"), t("pdf.cover.subtitle"), author, institution,
                                 facts, cover_art(tmp, cfg), t)
    B.add(Spacer(1, 1), NextPageTemplate("body"), PageBreak())
    toc = TableOfContents()
    toc.levelStyles = [S["toc1"]]
    toc.dotsMinLevel = 0
    B.add(Paragraph(t("pdf.chrome.contents"), S["h1x"]), _Rule(), toc, PageBreak())

    # ---- abstract + at a glance
    B.h1(t("pdf.abstract.heading"), numbered=False)
    win_txt = "; ".join(t("pdf.abstract.winnerLine", benchmark=BENCHMARKS[k].name, overall=_overall_txt(v))
                        for k, v in overall.items())
    B.box(t("pdf.abstract.body", count=len(results),
            functions=t("pdf.abstract.functionPlural" if len(results) > 1 else "pdf.abstract.functionSingular"),
            names=", ".join(names), dim=cfg.dim, pop=cfg.pop_size, budget=budget_txt,
            budgetNote=budget_note, runs=cfg.runs, winners=win_txt))
    B.h2(t("pdf.abstract.resultsAtGlance"))
    rows = [[t("pdf.abstract.colBenchmark"), t("pdf.abstract.colMeanSsa"), t("pdf.abstract.colMeanHho"),
             t("pdf.abstract.colWilcoxonP"), t("pdf.abstract.colFitness"), t("pdf.abstract.colSpeed"),
             t("pdf.abstract.colStd"), t("pdf.abstract.colTime"), t("pdf.abstract.colOverall")]]
    extra = []
    for r, (k, (v, _, w)) in enumerate(verdicts.items(), 1):
        s = summaries[k]
        row = [BENCHMARKS[k].name, fmt(s.loc["SSA", "Mean"]), fmt(s.loc["HHO", "Mean"]), fmt(w["p_value"])]
        for c_i, crit in enumerate(["Better fitness", "Fewer FEs to 99% of improvement", "More consistent (lower std)",
                                    "Less execution time", "Overall (weighted: fitness ×2)"]):
            txt = v[crit] if v[crit] != "No significant difference" else "n.s."
            para, bg = chip(txt, t)
            row.append(para)
            extra.append(("BACKGROUND", (4 + c_i, r), (4 + c_i, r), bg))
        rows.append(row)
    B.table(rows, [2.4 * cm, 2.2 * cm, 2.2 * cm, 2.2 * cm] + [1.56 * cm] * 5,
            t("pdf.abstract.tableCaption"), extra)

    # ---- 1-4
    B.h1(t("pdf.intro.heading"))
    B.p(t("pdf.intro.p1"))
    B.p(t("pdf.intro.p2"))
    B.h1(t("pdf.problem.heading"))
    B.p(t("pdf.problem.p1"))
    B.equation(r"\mathbf{x}^{*} = \arg\min_{\mathbf{x}\in\Omega} f(\mathbf{x}),\qquad "
               r"\Omega = \{\mathbf{x}\in\mathbb{R}^{d} : lb \leq x_j \leq ub\}", " ")
    B.p(t("pdf.problem.p2"))
    B.h1(t("pdf.objectives.heading"))
    B.bullets([t(f"pdf.objectives.b{i}") for i in range(1, 6)])
    B.h1(t("pdf.background.heading"))
    B.p(t("pdf.background.p1"))
    B.p(t("pdf.background.p2"))

    # ---- 5 SSA
    B.h1(t("pdf.ssa.heading"))
    B.h2(t("pdf.ssa.bioHeading"))
    B.p(t("pdf.ssa.bio"))
    B.h2(t("pdf.ssa.updateHeading"))
    B.p(t("pdf.ssa.updateIntro"))
    B.equation(r"c_1 = 2\,\exp\!\left[-\left(\frac{4\,l}{L}\right)^{2}\right]")
    B.equation(r"x^{1}_{j} = F_j + c_1\left((ub_j - lb_j)\,c_2 + lb_j\right),\qquad c_3 < 0.5", "(2a)")
    B.equation(r"x^{1}_{j} = F_j - c_1\left((ub_j - lb_j)\,c_2 + lb_j\right),\qquad c_3 \geq 0.5", "(2b)")
    B.p(t("pdf.ssa.updateNote"))
    B.equation(r"x^{i}_{j} = \frac{1}{2}\left(x^{i}_{j} + x^{i-1}_{j}\right),\qquad i \geq 2")
    B.h2(t("pdf.ssa.algorithmHeading"))
    B.code("""
Initialise N salps uniformly in [lb, ub];  evaluate;  F <- best salp
while budget not exhausted:
    c1 <- 2 * exp(-(4 l / L)^2)                                  # Eq. (1)
    for each salp i:
        if i is a leader:   move around F with Eq. (2a)/(2b)
        else:               x_i <- (x_i + x_(i-1)) / 2           # Eq. (3)
    clip to bounds;  evaluate all salps (N evaluations)
    if a salp is better than F:  F <- that salp
return F
""", SSA_C)
    B.box(t("pdf.ssa.note"), SSA_C, colors.HexColor("#ecfeff"), t("pdf.ssa.noteTitle"))

    # ---- 6 HHO
    B.h1(t("pdf.hho.heading"))
    B.h2(t("pdf.hho.bioHeading"))
    B.p(t("pdf.hho.bio"))
    B.h2(t("pdf.hho.energyHeading"))
    B.p(t("pdf.hho.energyIntro"))
    B.equation(r"E = 2E_0\left(1 - \frac{t}{T}\right)")
    B.equation(r"\mathbf{X}(t+1) = \mathbf{X}_{rand} - r_1\left|\mathbf{X}_{rand} - 2r_2\mathbf{X}\right|,"
               r"\qquad q \geq 0.5", "(5a)")
    B.equation(r"\mathbf{X}(t+1) = (\mathbf{X}_{rabbit} - \mathbf{X}_m) - r_3\left(lb + r_4(ub - lb)\right),"
               r"\qquad q < 0.5", "(5b)")
    B.h2(t("pdf.hho.exploitHeading"))
    B.p(t("pdf.hho.exploitIntro"))
    B.equation(r"\mathrm{Soft\ besiege}:\quad \mathbf{X}(t+1) = \Delta\mathbf{X} - E\left|J\mathbf{X}_{rabbit}"
               r" - \mathbf{X}\right|")
    B.equation(r"\mathrm{Hard\ besiege}:\quad \mathbf{X}(t+1) = \mathbf{X}_{rabbit} - E\left|\Delta\mathbf{X}\right|")
    B.equation(r"\mathrm{Soft\ dive}:\quad \mathbf{Y} = \mathbf{X}_{rabbit} - E\left|J\mathbf{X}_{rabbit}"
               r" - \mathbf{X}\right|", "(8a)")
    B.equation(r"\mathrm{Hard\ dive}:\quad \mathbf{Y} = \mathbf{X}_{rabbit} - E\left|J\mathbf{X}_{rabbit}"
               r" - \mathbf{X}_m\right|", "(8b)")
    B.equation(r"\mathbf{Z} = \mathbf{Y} + \mathbf{S}\times LF(d)")
    rows = [[t("pdf.hho.colCondition"), t("pdf.hho.colStrategy"), t("pdf.hho.colUpdate"), t("pdf.hho.colIdea")],
            ["r ≥ 0.5, |E| ≥ 0.5", t("pdf.hho.rowSoftBesiege"), "Eq. (6)", t("pdf.hho.ideaSoft")],
            ["r ≥ 0.5, |E| &lt; 0.5", t("pdf.hho.rowHardBesiege"), "Eq. (7)", t("pdf.hho.ideaHard")],
            ["r &lt; 0.5, |E| ≥ 0.5", t("pdf.hho.rowSoftDive"), "Eqs. (8)–(9)", t("pdf.hho.ideaSoftDive")],
            ["r &lt; 0.5, |E| &lt; 0.5", t("pdf.hho.rowHardDive"), "Eqs. (8)–(9)", t("pdf.hho.ideaHardDive")]]
    B.table(rows, [3.3 * cm, 4.2 * cm, 2.4 * cm, TEXT_W - 9.9 * cm], t("pdf.hho.strategyTableCaption"))
    B.p(t("pdf.hho.diveNote"))

    # ---- 7 maths
    B.h1(t("pdf.math.heading"))
    B.p(t("pdf.math.levyIntro"))
    B.equation(r"LF(x) = 0.01\,\frac{u\,\sigma}{|v|^{1/\beta}},\qquad \sigma = \left(\frac{\Gamma(1+\beta)\,"
               r"\sin(\pi\beta/2)}{\Gamma\left(\frac{1+\beta}{2}\right)\beta\,2^{(\beta-1)/2}}\right)^{1/\beta}")
    B.p(t("pdf.math.boundsNote"))
    B.equation(r"\frac{l}{L},\ \frac{t}{T}\ \longrightarrow\ \frac{\mathrm{FEs\ used}}{\mathrm{FE\ budget}}", " ")
    B.p(t("pdf.math.diveClipNote"))

    # ---- 8 methodology
    B.h1(t("pdf.method.heading"))
    B.bullets([t("pdf.method.paired", seed=cfg.seed), t("pdf.method.independent"),
               t("pdf.method.budgetFe" if cfg.budget_mode == "fe" else "pdf.method.budgetIter"),
               t("pdf.method.recorded"), t("pdf.method.convergence"), t("pdf.method.statistics"),
               t("pdf.method.verdicts")])

    # ---- 9-10 setup & params
    B.h1(t("pdf.setup.heading"))
    lb, ub = cfg.bounds
    B.table([[t("pdf.setup.colSetting"), t("pdf.setup.colValue")],
             [t("pdf.setup.rowBenchmarks"), ", ".join(names)], [t("pdf.setup.rowDimensions"), str(cfg.dim)],
             [t("pdf.setup.rowPopulation"), str(cfg.pop_size)],
             [t("pdf.setup.rowBudget"),
              t("pdf.setup.budgetFeValue" if cfg.budget_mode == "fe" else "pdf.setup.budgetIterValue",
                budget=budget_txt)],
             [t("pdf.setup.rowRuns"), str(cfg.runs)], [t("pdf.setup.rowSeed"), str(cfg.seed)],
             [t("pdf.setup.rowBounds"),
              t("pdf.setup.boundsStandard") if cfg.lb is None else t("pdf.setup.boundsCustom", lb=lb, ub=ub)],
             [t("pdf.setup.rowSuccess"), t("pdf.setup.successValue", tol=fmt(cfg.success_tol))],
             [t("pdf.setup.rowSoftware"), t("pdf.setup.softwareValue")]],
            [5 * cm, TEXT_W - 5 * cm], t("pdf.setup.tableCaption"))
    B.h1(t("pdf.params.heading"))
    sp, hp = cfg.ssa_params, cfg.hho_params

    ALG = {"SSA": "<font color='#0e7490'><b>SSA</b></font>", "HHO": "<font color='#c2410c'><b>HHO</b></font>"}

    def orig(ok):
        return t("pdf.params.original") if ok else t("pdf.params.modified")
    B.table([[t("pdf.params.colAlgorithm"), t("pdf.params.colParameter"), t("pdf.params.colValue"),
              t("pdf.params.colStatus")],
             [ALG["SSA"], t("pdf.params.leaders"), "N/2" if sp["n_leaders"] is None else str(sp["n_leaders"]),
              orig(sp["n_leaders"] is None) + t("pdf.params.leadersAuthorsCode")
              if sp["n_leaders"] is None else orig(True) + t("pdf.params.leadersPaperText")],
             [ALG["SSA"], t("pdf.params.c1Constants"), f"({sp['c1_a']}, {sp['c1_b']})",
              orig((sp["c1_a"], sp["c1_b"]) == (2.0, 4.0))],
             [ALG["SSA"], t("pdf.params.foodSource"),
              t("pdf.params.foodBest" if sp["food_init"] == "best" else "pdf.params.foodRandom"),
              orig(sp["food_init"] == "best")],
             [ALG["HHO"], t("pdf.params.escapeAmplitude"), str(hp["e1_max"]), orig(hp["e1_max"] == 2.0)],
             [ALG["HHO"], t("pdf.params.energyDecay"),
              t("pdf.params.decayLinear" if hp["decay"] == "linear" else "pdf.params.decayExponential"),
              orig(hp["decay"] == "linear")],
             [ALG["HHO"], t("pdf.params.levyBeta"), str(hp["levy_beta"]), orig(hp["levy_beta"] == 1.5)],
             [ALG["HHO"], t("pdf.params.strategies"),
              t("pdf.params.allFour") if hp["rapid_dives"] else t("pdf.params.besiegesOnly"),
              orig(hp["rapid_dives"])]],
            [2.2 * cm, 4.6 * cm, 3.5 * cm, TEXT_W - 10.3 * cm], t("pdf.params.tableCaption"))

    # ---- 11 benchmarks
    B.h1(t("pdf.bench.heading"))
    B.p(t("pdf.bench.intro"))
    tex = {"sphere": r"\sum_{i=1}^{d} x_i^2",
           "rastrigin": r"10d + \sum_{i=1}^{d}\left[x_i^2 - 10\cos(2\pi x_i)\right]",
           "rosenbrock": r"\sum_{i=1}^{d-1}\left[100(x_{i+1}-x_i^2)^2 + (x_i-1)^2\right]",
           "ackley": r"-20e^{-0.2\sqrt{\frac{1}{d}\sum x_i^2}} - e^{\frac{1}{d}\sum\cos 2\pi x_i} + 20 + e"}
    rows = [[t("pdf.bench.colFunction"), t("pdf.bench.colDefinition"), t("pdf.bench.colBounds"),
             t("pdf.bench.colOptimum"), t("pdf.bench.colCharacter")]]
    for k, b in BENCHMARKS.items():
        img = B.eq_image(tex[k], size=10)
        if img.drawWidth > 6.0 * cm:
            r_ = 6.0 * cm / img.drawWidth
            img.drawWidth *= r_; img.drawHeight *= r_
        rows.append([f"<b>{b.name}</b>", img, f"[{b.lb:g}, {b.ub:g}]", f"({b.optimum_value:g}, …)",
                     t(f"pdf.bench.modality{k.capitalize()}")])
    B.table(rows, [2.6 * cm, 6.3 * cm, 2.0 * cm, 1.6 * cm, TEXT_W - 12.5 * cm],
            t("pdf.bench.tableCaption"))
    for k, b in BENCHMARKS.items():
        B.p(t("pdf.bench.descLine", name=b.name, description=t(f"pdf.bench.desc{k.capitalize()}")))

    # ---- 12 results
    B.h1(t("pdf.results.heading"))
    B.p(t("pdf.results.intro"))
    lower = ["Best", "Mean", "Worst", "Median", "Std", "Mean time (s)", "Median FEs to 99% of improvement"]
    labels = {"Best": t("pdf.results.metricBest"), "Mean": t("pdf.results.metricMean"),
              "Worst": t("pdf.results.metricWorst"), "Median": t("pdf.results.metricMedian"),
              "Std": t("pdf.results.metricStd"),
              "Median FEs to 99% of improvement": t("pdf.results.metricMedianFes"),
              "Success rate (%)": t("pdf.results.metricSuccessRate"),
              "Mean time (s)": t("pdf.results.metricMeanTime"),
              "Mean iterations": t("pdf.results.metricMeanIterations"),
              "Mean FEs": t("pdf.results.metricMeanFes")}
    for k, (df, curves) in results.items():
        s, (v, _, w) = summaries[k], verdicts[k]
        b = BENCHMARKS[k]
        B.h2(b.name, need=11 * cm)            # keep heading with its table
        rows, extra = [[t("pdf.results.colMetric"), "SSA", "HHO"]], []
        for r, col in enumerate(lower + ["Success rate (%)", "Mean FEs", "Mean iterations"], 1):
            a_, h_ = s.loc["SSA", col], s.loc["HHO", col]
            rows.append([labels.get(col, col), fmt(a_), fmt(h_)])
            if col in lower and a_ != h_:
                c_ = 1 if a_ < h_ else 2
            elif col == "Success rate (%)" and a_ != h_:
                c_ = 1 if a_ > h_ else 2
            else:
                continue
            bg, fg = TINT["SSA" if c_ == 1 else "HHO"]
            extra += [("BACKGROUND", (c_, r), (c_, r), bg)]
            rows[r][c_] = Paragraph(f"<b>{rows[r][c_]}</b>", S["cell"])
        B.table(rows, [6.4 * cm, (TEXT_W - 6.4 * cm) / 2, (TEXT_W - 6.4 * cm) / 2],
                t("pdf.results.tableCaption", benchmark=b.name, runs=len(df) // 2), extra)
        B.p(narrative(b, s, w, cfg.success_tol, t))

    # ---- 13 graphs
    B.h1(t("pdf.graphs.heading"))
    B.p(t("pdf.graphs.intro"))
    fp = _figcache.fingerprint(cfg, results)
    for k, (df, curves) in results.items():
        B.figure(_figcache.cached_png(
                     (fp, lang, f"conv-{k}"),
                     lambda df=df, curves=curves: fig_png_bytes(
                         fig_convergence_box(df, curves, len(df) // 2, t))),
                 t("pdf.graphs.caption", benchmark=BENCHMARKS[k].name, dim=cfg.dim))
    if len(results) > 1:
        B.figure(_figcache.cached_png((fp, lang, "cross"),
                                       lambda: fig_png_bytes(fig_cross(summaries, t))),
                 t("pdf.graphs.crossCaption"))
    if scal_df is not None and len(scal_df):
        B.figure(_figcache.cached_png(
                     (_figcache.frame_fingerprint(scal_df), lang, "scal"),
                     lambda: fig_png_bytes(fig_scal(scal_df, t))),
                 t("pdf.graphs.scalCaption"))
    if sens_df is not None and len(sens_df):
        B.figure(_figcache.cached_png(
                     (_figcache.frame_fingerprint(sens_df), lang, "sens"),
                     lambda: fig_png_bytes(fig_sens(sens_df, t))),
                 t("pdf.graphs.sensCaption"))

    # ---- 14 statistics
    B.h1(t("pdf.stats.heading"))
    B.p(t("pdf.stats.intro"))
    rows, extra = [[t("pdf.stats.colBenchmark"), t("pdf.stats.colPairs"), t("pdf.stats.colW"),
                    t("pdf.stats.colPValue"), t("pdf.stats.colMedianDiff"), t("pdf.stats.colSignificant"),
                    t("pdf.stats.colBetter")], []]
    for r, k in enumerate(results, 1):
        w = verdicts[k][2]
        better = w.get("better") or "–"
        para, bg = chip(better, t)
        rows.append([BENCHMARKS[k].name, str(w["n_pairs"]), fmt(w["statistic"]), fmt(w["p_value"]),
                     fmt(w["median_diff (SSA-HHO)"]),
                     t("pdf.common.yes") if w["significant"] else t("pdf.common.no"), para])
        extra.append(("BACKGROUND", (6, r), (6, r), bg))
    B.table(rows, [2.6 * cm, 1.4 * cm, 1.2 * cm, 2.4 * cm, 3.6 * cm, 2.2 * cm, TEXT_W - 13.4 * cm],
            t("pdf.stats.tableCaption"), extra)
    for k in results:
        w = verdicts[k][2]
        if np.isnan(w["p_value"]) or w["p_value"] == 1.0 and np.isnan(w["statistic"]):
            txt = w["interpretation"]
        elif w["significant"]:
            txt = t("pdf.stats.interpSignificant", p=fmt(w["p_value"]), alpha=w["alpha"],
                    better=_verdict_label(w["better"], t))
        else:
            txt = t("pdf.stats.interpNotSignificant", p=fmt(w["p_value"]), alpha=w["alpha"])
        B.p(t("pdf.stats.line", benchmark=BENCHMARKS[k].name, text=txt))
    n = cfg.runs
    B.p(t("pdf.stats.pFloorNote", n=n, nSup=str(n).translate(SUP), minP=fmt(2 / 2 ** n)))

    # ---- 15 discussion
    B.h1(t("pdf.discussion.heading"))
    for k in results:
        b = BENCHMARKS[k]
        _fit = verdicts[k][0]['Better fitness']
        _fit_txt = t("pdf.discussion.fitnessNoSig") if _fit.startswith('No') else _verdict_label(_fit, t)
        # P1-6: never present a winner when fitness is not significant.
        if overall[k] in ("SSA", "HHO", "Tie"):
            _ov_txt = t("pdf.discussion.overallWinner", winner=_verdict_label(overall[k], t))
        else:
            _ov_txt = t("pdf.discussion.overallNone")
        B.p(t("pdf.discussion.line", benchmark=b.name, note=t(LANDSCAPE_NOTE_KEYS[k]),
              overall=_ov_txt, fitness=_fit_txt))
    B.h2(t("pdf.discussion.whyHeading"))
    B.p(t("pdf.discussion.whyP1"))
    B.p(t("pdf.discussion.whyP2"))

    # ---- 16 advantages
    B.h1(t("pdf.adv.heading"))
    adv = [["", t("pdf.adv.colSsa"), t("pdf.adv.colHho")],
           [t("pdf.adv.advantagesLabel"), t("pdf.adv.ssaAdvantages"), t("pdf.adv.hhoAdvantages")],
           [t("pdf.adv.limitationsLabel"), t("pdf.adv.ssaLimitations"), t("pdf.adv.hhoLimitations")]]
    B.table(adv, [2.6 * cm, (TEXT_W - 2.6 * cm) / 2, (TEXT_W - 2.6 * cm) / 2],
            t("pdf.adv.tableCaption"),
            [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("VALIGN", (0, 0), (-1, -1), "TOP")])

    # ---- 17 conclusion
    B.h1(t("pdf.conclusion.heading"))
    nb = len(results)
    B.p(t("pdf.conclusion.intro",
          benchmarks=t("pdf.conclusion.benchmarksFour") if nb == 4
          else t("pdf.conclusion.benchmarksSome", count=nb), runs=cfg.runs))
    B.box("<br/>".join(t("pdf.conclusion.outcomeLine", benchmark=BENCHMARKS[k].name,
                         overall=_overall_short(overall[k]),
                         fitness=_verdict_label(verdicts[k][0]['Better fitness'], t),
                         speed=_verdict_label(verdicts[k][0]['Fewer FEs to 99% of improvement'], t),
                         consistency=_verdict_label(verdicts[k][0]['More consistent (lower std)'], t),
                         time=_verdict_label(verdicts[k][0]['Less execution time'], t))
                       for k in results),
          NAVY, LIGHT, t("pdf.conclusion.outcomeTitle"))
    B.p(t("pdf.conclusion.closing"))

    # ---- references
    B.h1(t("pdf.references.heading"), numbered=False)
    refs = [
        "S. Mirjalili, A. H. Gandomi, S. Z. Mirjalili, S. Saremi, H. Faris and S. M. Mirjalili, “Salp Swarm "
        "Algorithm: A bio-inspired optimizer for engineering design problems,” <i>Advances in Engineering "
        "Software</i>, vol. 114, pp. 163–191, 2017.",
        "A. A. Heidari, S. Mirjalili, H. Faris, I. Aljarah, M. Mafarja and H. Chen, “Harris hawks optimization: "
        "Algorithm and applications,” <i>Future Generation Computer Systems</i>, vol. 97, pp. 849–872, 2019.",
        "D. H. Wolpert and W. G. Macready, “No free lunch theorems for optimization,” <i>IEEE Transactions on "
        "Evolutionary Computation</i>, vol. 1, no. 1, pp. 67–82, 1997.",
        "J. Kennedy and R. Eberhart, “Particle swarm optimization,” in <i>Proc. ICNN'95</i>, pp. 1942–1948, 1995.",
        "S. Mirjalili, S. M. Mirjalili and A. Lewis, “Grey Wolf Optimizer,” <i>Advances in Engineering Software</i>, "
        "vol. 69, pp. 46–61, 2014.",
        "F. Wilcoxon, “Individual comparisons by ranking methods,” <i>Biometrics Bulletin</i>, vol. 1, no. 6, "
        "pp. 80–83, 1945.",
        "J. Derrac, S. García, D. Molina and F. Herrera, “A practical tutorial on the use of nonparametric "
        "statistical tests as a methodology for comparing evolutionary and swarm intelligence algorithms,” "
        "<i>Swarm and Evolutionary Computation</i>, vol. 1, no. 1, pp. 3–18, 2011.",
    ]
    for i, r in enumerate(refs, 1):
        B.p(f"[{i}]&nbsp;&nbsp;{r}", "ref")

    path = os.path.join(tmp, "report.pdf")
    doc = ReportDoc(path, painter, author or t("pdf.chrome.footerDefault"),
                    header=t("pdf.chrome.header"), title=t("pdf.meta.title"), author=author or "")
    doc.multiBuild(B.story)
    with open(path, "rb") as f:
        return f.read()
