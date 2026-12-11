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
from core.experiment import curve_matrix, log_floor, make_algorithm
from core.stats import determine_winners, summary_table
from viz.plots import landscape_grid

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


def fmt(x, sig=3):
    """Pretty number: 0, 12.3, 4.56 × 10⁻⁷."""
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "–"
    if isinstance(x, (bool, np.bool_)):
        return "Yes" if x else "No"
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

    def __init__(self, tmp):
        self.tmp, self.story = tmp, []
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
        path = os.path.join(self.tmp, f"{name}.png")
        fig.savefig(path, dpi=220, bbox_inches="tight", pad_inches=0.04, transparent=True)
        w, h = fig.get_size_inches()
        plt.close(fig)
        return path

    def figure(self, fig, caption, width=TEXT_W):
        self.fig += 1
        path = self._png(fig, f"fig{self.fig}")
        from PIL import Image as PILImage
        with PILImage.open(path) as im:
            pw, ph = im.size
        img = Image(path, width=width, height=width * ph / pw)
        self.add(KeepTogether([img, Paragraph(f"<b>Figure {self.fig}.</b> {caption}", S["caption"])]))

    def eq_image(self, tex, size=13):
        self.img += 1
        path = os.path.join(self.tmp, f"eq{self.img}.png")
        if (tex, size) not in _EQ_PNG:       # equations never change between builds: render once per process
            fig = plt.figure(figsize=(0.01, 0.01))
            fig.text(0, 0, f"${tex}$", fontsize=size, color="#0f172a")
            with open(self._png(fig, "eq_render"), "rb") as f:
                _EQ_PNG[(tex, size)] = f.read()
        with open(path, "wb") as f:
            f.write(_EQ_PNG[(tex, size)])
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
            items.append(Paragraph(f"<b>Table {self.tab}.</b> {caption}", S["caption"]))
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


def chip(winner):
    """Coloured verdict cell for a winner string."""
    key = winner if winner in ("SSA", "HHO") else None
    bg, fg = TINT[key]
    para = Paragraph(f"<font color='{fg.hexval().replace('0x', '#')}'><b>{winner}</b></font>", S["cell"])
    return para, bg


# ---------------------------------------------------------------- document template
class ReportDoc(BaseDocTemplate):
    def __init__(self, path, cover_painter, footer, **kw):
        super().__init__(path, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=2.3 * cm,
                         bottomMargin=2.0 * cm, **kw)
        self.footer = footer
        full = Frame(0, 0, PAGE_W, PAGE_H, id="cover", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        body = Frame(MARGIN, 2.0 * cm, TEXT_W, PAGE_H - 4.3 * cm, id="body")
        self.addPageTemplates([PageTemplate("cover", [full], onPage=cover_painter),
                               PageTemplate("body", [body], onPage=self._decorate)])

    def _decorate(self, c, doc):
        c.saveState()
        c.setStrokeColor(RULE); c.setLineWidth(0.5)
        c.line(MARGIN, PAGE_H - 1.45 * cm, PAGE_W - MARGIN, PAGE_H - 1.45 * cm)
        c.setFont("Sans", 7.5); c.setFillColor(SLATE)
        c.drawString(MARGIN, PAGE_H - 1.25 * cm, "SSA vs HHO  ·  Comparative Performance Analysis")
        c.setFillColor(SSA_C); c.rect(PAGE_W - MARGIN - 34, PAGE_H - 1.3 * cm, 15, 4, stroke=0, fill=1)
        c.setFillColor(HHO_C); c.rect(PAGE_W - MARGIN - 15, PAGE_H - 1.3 * cm, 15, 4, stroke=0, fill=1)
        c.line(MARGIN, 1.4 * cm, PAGE_W - MARGIN, 1.4 * cm)
        c.setFillColor(SLATE)
        c.drawString(MARGIN, 1.0 * cm, self.footer or "Nature-Inspired Computing · AAT")
        c.drawRightString(PAGE_W - MARGIN, 1.0 * cm, f"{doc.page}")
        c.restoreState()

    def afterFlowable(self, f):
        if isinstance(f, Paragraph) and f.style.name == "h1":
            text = f.getPlainText()
            key = "s" + "".join(ch for ch in text if ch.isalnum())  # stable across multiBuild passes
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(text.replace("\xa0", " "), key, level=0)
            self.notify("TOCEntry", (0, text, self.page, key))


def make_cover_painter(title, subtitle, author, institution, facts, art_path):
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
        c.drawString(x, PAGE_H - 2.6 * cm, "NATURE-INSPIRED COMPUTING  ·  ACADEMIC ASSESSMENT TASK")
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
        for label, col in (("Salp Swarm Algorithm", SSA_C), ("Harris Hawks Optimization", HHO_C)):
            tw = pdfmetrics.stringWidth(label, "Sans-Bold", 9.5) + 22
            c.setFillColor(col); c.roundRect(x, y - 16, tw, 20, 10, stroke=0, fill=1)
            c.setFillColor(colors.white); c.setFont("Sans-Bold", 9.5); c.drawString(x + 11, y - 9.5, label)
            x += tw + 8
        if art_path:
            c.setFont("Sans-Oblique", 6.5); c.setFillColor(colors.HexColor("#94a3b8"))
            c.drawRightString(PAGE_W - MARGIN, PAGE_H - band + 0.4 * cm,
                              "Background: actual SSA (cyan) and HHO (orange) populations on the Rastrigin landscape")

        # lower half
        y = PAGE_H - band - 2.4 * cm
        c.setFillColor(NAVY); c.setFont("Sans-Bold", 15)
        c.drawString(MARGIN, y, author or "")
        c.setFont("Serif", 11); c.setFillColor(SLATE)
        if institution:
            c.drawString(MARGIN, y - 0.65 * cm, institution)
        c.drawString(MARGIN, y - 1.3 * cm, date.today().strftime("%d %B %Y"))

        y -= 3.4 * cm
        bw = (TEXT_W - 3 * 0.4 * cm) / 4
        for i, (big, small) in enumerate(facts):
            bx = MARGIN + i * (bw + 0.4 * cm)
            c.setFillColor(LIGHT); c.roundRect(bx, y - 2.2 * cm, bw, 2.2 * cm, 6, stroke=0, fill=1)
            c.setFillColor(NAVY); c.setFont("Sans-Bold", 17); c.drawCentredString(bx + bw / 2, y - 1.05 * cm, big)
            c.setFillColor(SLATE); c.setFont("Sans", 7.5); c.drawCentredString(bx + bw / 2, y - 1.65 * cm, small)
        c.setFont("Sans", 7.5); c.setFillColor(SLATE)
        c.drawString(MARGIN, 1.5 * cm, "All results in this report were measured by the accompanying dashboard; "
                                       "no value is hard-coded.")
        c.restoreState()
    return paint


# ---------------------------------------------------------------- figures
def cover_art(tmp, cfg):
    """Rastrigin landscape with the real populations of both algorithms after 15 iterations."""
    b = BENCHMARKS["rastrigin"]
    c2 = cfg.with_(func_key="rastrigin", dim=2, pop_size=30, max_iter=60, lb=None, ub=None, budget_mode="iter")
    s, h = make_algorithm("SSA", c2, 0), make_algorithm("HHO", c2, 0)
    for _ in range(15):
        s.step(); h.step()
    key = repr(c2.as_dict())
    if key not in _COVER_PNG:                # the cover only depends on the config: render it once per process
        _COVER_PNG[key] = _cover_png(b, s, h)
    path = os.path.join(tmp, "cover.png")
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
    fig.savefig(buf, dpi=160); plt.close(fig)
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


def fig_convergence_box(df, curves, runs):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(8.6, 3.0), gridspec_kw={"width_ratios": [1.9, 1]})
    data = {n: curve_matrix(curves[n]) for n in ("SSA", "HHO")}
    fl = log_floor(*(d[1].ravel() for d in data.values()), df.final_best.to_numpy())
    for n, (g, arr) in data.items():
        q1, med, q3 = np.percentile(arr, [25, 50, 75], axis=0)
        a1.fill_between(g, np.maximum(q1, fl), np.maximum(q3, fl), color=MPL[n], alpha=0.18, lw=0)
        a1.plot(g, np.maximum(med, fl), color=MPL[n], lw=2, label=n)
    a1.set_yscale("log"); _plain_log_ticks(a1); a1.set_xlabel("Objective-function evaluations (axis ends at the shortest run)")
    a1.set_ylabel("Best fitness so far (log; 0 at floor)")
    a1.set_title(f"Convergence: median of {runs} runs (band = 25–75 %)"); a1.grid(True, which="major"); a1.legend()
    vals = [np.maximum(df[df.algorithm == n].final_best.to_numpy(), fl) for n in ("SSA", "HHO")]
    bp = a2.boxplot(vals, patch_artist=True, widths=0.55, medianprops=dict(color="#0f172a", lw=1.5),
                    flierprops=dict(marker="o", markersize=3, markerfacecolor="#94a3b8", markeredgewidth=0))
    for patch, n in zip(bp["boxes"], ("SSA", "HHO")):
        patch.set_facecolor(MPL[n]); patch.set_alpha(0.75); patch.set_edgecolor(MPL[n])
    for k, (v, n) in enumerate(zip(vals, ("SSA", "HHO")), 1):
        a2.scatter(np.random.default_rng(k).normal(k, 0.06, len(v)), v, s=6, color="#0f172a", alpha=0.45, zorder=3)
    a2.set_xticks([1, 2], ["SSA", "HHO"]); a2.set_yscale("log"); _plain_log_ticks(a2); a2.set_title("Final fitness per run (log; 0 at floor)")
    a2.grid(True, axis="y")
    fig.tight_layout()
    return fig


def fig_cross(summaries):
    keys = list(summaries)
    fig, axes = plt.subplots(1, 3, figsize=(8.6, 2.9))
    for ax, (col, title, log) in zip(axes, [("Mean", "Mean final fitness", True),
                                            ("Std", "Std of final fitness", True),
                                            ("Mean time (s)", "Mean CPU time per run (s)", False)]):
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


def fig_scal(scal_df):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(8.6, 2.9))
    fl = log_floor(scal_df.final_best.to_numpy())
    for n, g in scal_df.groupby("algorithm"):           # median + 25–75 % band, as in the dashboard
        for ax, col, floor in ((a1, "final_best", fl), (a2, "time_s", None)):
            q = g.groupby("dim")[col].quantile([0.25, 0.5, 0.75]).unstack()
            lo, med, hi = (q[c].to_numpy() if floor is None else np.maximum(q[c].to_numpy(), floor)
                           for c in (0.25, 0.5, 0.75))
            ax.fill_between(q.index, lo, hi, color=MPL[n], alpha=0.18, lw=0)
            ax.plot(q.index, med, "o-", color=MPL[n], label=n, lw=2)
    a1.set_yscale("log"); _plain_log_ticks(a1); a1.set_title("Median final fitness vs dimensions (band = 25–75 %)")
    a1.set_xlabel("Dimensions"); a1.set_ylabel("log; 0 at floor")
    a2.set_title("Median CPU time vs dimensions (band = 25–75 %)"); a2.set_xlabel("Dimensions"); a2.set_ylabel("s")
    for a in (a1, a2):
        a.grid(True); a.legend()
    fig.tight_layout()
    return fig


def fig_sens(sens_df):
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
        ax.set_xlabel("Iterations"); ax.set_ylabel("Population size"); ax.set_title(f"{n}: log₁₀ mean final fitness")
    fig.tight_layout()
    fig.colorbar(im, ax=list(axes), shrink=0.85)
    return fig


# ---------------------------------------------------------------- text generators
def narrative(bench, s, w, tol):
    a, b = s.loc["SSA"], s.loc["HHO"]
    lead = "HHO" if a["Mean"] > b["Mean"] else "SSA"
    other = "SSA" if lead == "HHO" else "HHO"
    L, O = s.loc[lead], s.loc[other]
    sig = (f"The paired Wilcoxon test was not run: {w['interpretation']}" if np.isnan(w["p_value"]) else
           f"The paired Wilcoxon signed-rank test gives p = {fmt(w['p_value'])}, so the difference is "
           f"<b>statistically significant</b> at α = 0.05." if w["significant"] else
           f"The paired Wilcoxon signed-rank test gives p = {fmt(w['p_value'])}, so the difference is "
           f"<b>not statistically significant</b> at α = 0.05.")
    fast = "SSA" if a["Median FEs to 99% of improvement"] < b["Median FEs to 99% of improvement"] else "HHO"
    cpu = "SSA" if a["Mean time (s)"] < b["Mean time (s)"] else "HHO"
    return (f"On <b>{bench.name}</b>, {lead} achieved the lower mean final fitness "
            f"({fmt(L['Mean'])}, median {fmt(L['Median'])}) compared with {other} "
            f"({fmt(O['Mean'])}, median {fmt(O['Median'])}). {sig} "
            f"{fast} reached 99 % of its total improvement sooner (median "
            f"{fmt(s.loc[fast, 'Median FEs to 99% of improvement'])} vs "
            f"{fmt(s.loc['SSA' if fast == 'HHO' else 'HHO', 'Median FEs to 99% of improvement'])} evaluations). "
            f"Success rates (error ≤ {fmt(tol)}) were {fmt(a['Success rate (%)'])} % for SSA and "
            f"{fmt(b['Success rate (%)'])} % for HHO. {cpu} used less CPU time per run "
            f"({fmt(s.loc[cpu, 'Mean time (s)'])} s vs {fmt(s.loc['SSA' if cpu == 'HHO' else 'HHO', 'Mean time (s)'])} s).")


LANDSCAPE_NOTE = {
    "sphere": "A single smooth basin rewards aggressive exploitation: the algorithm that contracts fastest "
              "around the best point wins, and there is no penalty for losing diversity.",
    "rastrigin": "A regular grid of local minima punishes early contraction. An algorithm needs either "
                 "sustained exploration or long jumps (e.g. Lévy flights) to hop between basins.",
    "rosenbrock": "The minimum lies at (1, …, 1), not at the centre, inside a narrow curved valley with "
                  "strongly coupled variables, so steady progress along the valley floor matters more than "
                  "large jumps. This also makes it a useful check on any centre bias.",
    "ackley": "A nearly flat, rippled plateau surrounds a deep central funnel. Success depends on escaping "
              "the plateau quickly and then exploiting the narrow funnel precisely.",
}


# ---------------------------------------------------------------- main entry
def build_report(cfg, results, author="", scal_df=None, sens_df=None, institution=""):
    """results: {func_key: (df, curves)} measured by run_experiment. Returns PDF bytes."""
    _register_fonts()                      # here, not at import: a missing font must not break the dashboard
    with tempfile.TemporaryDirectory() as tmp, plt.rc_context(RC):   # report styling never leaks into the app
        return _build(tmp, cfg, results, author, scal_df, sens_df, institution)


def _build(tmp, cfg, results, author, scal_df, sens_df, institution):
    B = Builder(tmp)
    summaries = {k: summary_table(df) for k, (df, _) in results.items()}
    verdicts = {k: determine_winners(df) for k, (df, _) in results.items()}
    names = [BENCHMARKS[k].name for k in results]
    budget_txt = (f"{cfg.fe_budget:,} objective-function evaluations" if cfg.budget_mode == "fe"
                  else f"{cfg.max_iter} iterations")
    budget_note = ("both algorithms use exactly this many evaluations per run; "
                   "actual counts are in the run tables") if cfg.budget_mode == "fe" else \
                  "actual evaluation counts are in the run tables"
    overall = {k: v[0]["Overall (weighted: fitness ×2)"] for k, v in verdicts.items()}

    def _overall_txt(v):
        # P1-6: a benchmark whose fitness difference is not significant must
        # not appear as a winner in the abstract.
        return f"<b>{v}</b>" if v in ("SSA", "HHO", "Tie") else "<b>no overall winner</b> (fitness difference not significant)"

    def _overall_short(v):
        return v if v in ("SSA", "HHO", "Tie") else "no winner declared"

    # ---- cover + contents
    facts = [(str(len(results)), "benchmark functions"), (str(cfg.runs), "paired runs each"),
             (f"d = {cfg.dim}", "dimensions"), (f"{cfg.fe_budget:,}" if cfg.budget_mode == "fe" else str(cfg.max_iter),
                                                 "FE budget" if cfg.budget_mode == "fe" else "iterations")]
    painter = make_cover_painter(
        "Comparative Performance Analysis of Salp Swarm Algorithm and Harris Hawks Optimization",
        "for Numerical Optimization Problems", author, institution, facts, cover_art(tmp, cfg))
    B.add(Spacer(1, 1), NextPageTemplate("body"), PageBreak())
    toc = TableOfContents()
    toc.levelStyles = [S["toc1"]]
    toc.dotsMinLevel = 0
    B.add(Paragraph("Contents", S["h1x"]), _Rule(), toc, PageBreak())

    # ---- abstract + at a glance
    B.h1("Abstract", numbered=False)
    win_txt = "; ".join(f"{BENCHMARKS[k].name}: {_overall_txt(v)}" for k, v in overall.items())
    B.box(f"This report compares the Salp Swarm Algorithm (SSA) and Harris Hawks Optimization (HHO) on "
          f"{len(results)} benchmark function{'s' if len(results) > 1 else ''} ({', '.join(names)}) in "
          f"{cfg.dim} dimensions. Both algorithms used a population of {cfg.pop_size} and were given the same "
          f"budget rule ({budget_txt} per run; {budget_note}), and were run {cfg.runs} times from paired, seeded initial populations. Final fitness, "
          f"convergence speed, consistency, CPU time and success rate were measured, and final-fitness "
          f"differences were tested with the two-sided Wilcoxon signed-rank test (α = 0.05). Overall winners, "
          f"determined automatically from the measured data: {win_txt}. The rankings are specific to these "
          f"settings, as the No-Free-Lunch theorem makes clear.")
    B.h2("Results at a glance")
    rows = [["Benchmark", "Mean SSA", "Mean HHO", "Wilcoxon p", "Fitness", "Speed", "Std", "Time",
             "Overall"]]
    extra = []
    for r, (k, (v, _, w)) in enumerate(verdicts.items(), 1):
        s = summaries[k]
        row = [BENCHMARKS[k].name, fmt(s.loc["SSA", "Mean"]), fmt(s.loc["HHO", "Mean"]), fmt(w["p_value"])]
        for c_i, crit in enumerate(["Better fitness", "Fewer FEs to 99% of improvement", "More consistent (lower std)",
                                    "Less execution time", "Overall (weighted: fitness ×2)"]):
            txt = v[crit] if v[crit] != "No significant difference" else "n.s."
            para, bg = chip(txt)
            row.append(para)
            extra.append(("BACKGROUND", (4 + c_i, r), (4 + c_i, r), bg))
        rows.append(row)
    B.table(rows, [2.4 * cm, 2.2 * cm, 2.2 * cm, 2.2 * cm] + [1.56 * cm] * 5,
            "Automatically determined verdicts (n.s. = no significant difference). Colours: "
            "<font color='#0e7490'><b>SSA</b></font>, <font color='#c2410c'><b>HHO</b></font>.", extra)

    # ---- 1-4
    B.h1("Introduction")
    B.p("Nature-Inspired Computing (NIC) designs problem-solving methods by imitating mechanisms found in nature, "
        "such as evolution, swarm behaviour and foraging. Population-based <i>metaheuristics</i> keep a set of "
        "candidate solutions and move them through the search space using simple stochastic rules. They need no "
        "gradient information, so they suit non-smooth, multimodal and black-box problems.")
    B.p("Every such algorithm must balance two forces. <b>Exploration</b> visits new regions so that the global "
        "optimum is not missed. <b>Exploitation</b> searches intensively around the best solutions found so far. "
        "The Salp Swarm Algorithm (Mirjalili et al., 2017) and Harris Hawks Optimization (Heidari et al., 2019) "
        "are two widely cited swarm-intelligence algorithms that strike this balance in very different ways, "
        "which makes them a natural pair to compare.")
    B.h1("Problem Statement")
    B.p("Given an objective function f and box constraints, find the point that minimises f:")
    B.equation(r"\mathbf{x}^{*} = \arg\min_{\mathbf{x}\in\Omega} f(\mathbf{x}),\qquad "
               r"\Omega = \{\mathbf{x}\in\mathbb{R}^{d} : lb \leq x_j \leq ub\}", " ")
    B.p("The research question is: <i>under identical experimental conditions, which of SSA and HHO finds better "
        "solutions, converges faster and behaves more consistently, and how does the answer depend on the "
        "shape of the fitness landscape?</i>")
    B.h1("Objectives")
    B.bullets(["Implement SSA and HHO faithfully from their original mathematical formulations.",
               "Validate both implementations on benchmark functions with known global minima.",
               "Compare them under a shared budget rule with repeated, paired, independent runs.",
               "Test the differences statistically with the Wilcoxon signed-rank test.",
               "Explain the observed differences in terms of algorithm behaviour and landscape properties."])
    B.h1("Background and Related Work")
    B.p("Swarm intelligence became a major branch of NIC with Particle Swarm Optimization (Kennedy and Eberhart, "
        "1995), which showed that simple social rules can solve hard continuous problems. Many later algorithms "
        "model a specific animal behaviour. The Grey Wolf Optimizer (Mirjalili et al., 2014) uses a hunting "
        "hierarchy, SSA models the chains formed by salps, and HHO models the cooperative <i>surprise pounce</i> "
        "of Harris' hawks.")
    B.p("The No-Free-Lunch theorem (Wolpert and Macready, 1997) proves that, averaged over all problems, no "
        "optimiser outperforms any other. Claims of superiority are therefore only meaningful for specific "
        "problem classes and must rest on repeated runs and non-parametric statistical tests "
        "(Derrac et al., 2011). This report follows that methodology.")

    # ---- 5 SSA
    B.h1("Salp Swarm Algorithm (SSA)")
    B.h2("Biological inspiration")
    B.p("Salps are transparent, barrel-shaped marine animals that move by jet propulsion. They often link "
        "together into long <b>salp chains</b>, which is believed to help locomotion and foraging. SSA turns "
        "the chain into a search strategy. The salps at the front are <b>leaders</b> and the rest are "
        "<b>followers</b>, and the best position found so far is the <b>food source F</b> the swarm chases.")
    B.h2("Position update")
    B.p("The leaders explore around the food source with a step governed by the coefficient c₁, which decays "
        "over time from about 2 (large, exploratory steps) towards 0 (small, exploitative steps):")
    B.equation(r"c_1 = 2\,\exp\!\left[-\left(\frac{4\,l}{L}\right)^{2}\right]")
    B.equation(r"x^{1}_{j} = F_j + c_1\left((ub_j - lb_j)\,c_2 + lb_j\right),\qquad c_3 < 0.5", "(2a)")
    B.equation(r"x^{1}_{j} = F_j - c_1\left((ub_j - lb_j)\,c_2 + lb_j\right),\qquad c_3 \geq 0.5", "(2b)")
    B.p("Here l is the current iteration, L the maximum number of iterations, and c₂, c₃ ~ U(0, 1) are drawn "
        "independently for every dimension j. Followers obey Newton's law of motion with zero initial "
        "velocity, which reduces to moving to the midpoint between themselves and the salp ahead:")
    B.equation(r"x^{i}_{j} = \frac{1}{2}\left(x^{i}_{j} + x^{i-1}_{j}\right),\qquad i \geq 2")
    B.h2("Algorithm")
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
    B.box("The paper's text describes a single leader; the authors' code uses the first N/2 salps. This study "
          "uses N/2. It reaches about 10⁻⁷ on 30-D Sphere at 500 iterations (FE budget 15,030); "
          "at 300 iterations about 10⁻¹.",
          SSA_C, colors.HexColor("#ecfeff"), "Implementation note")

    # ---- 6 HHO
    B.h1("Harris Hawks Optimization (HHO)")
    B.h2("Biological inspiration")
    B.p("Harris' hawks are among the few raptors that hunt in cooperative groups. Several hawks perch and scan "
        "the area, then converge on a rabbit from different directions in a <i>surprise pounce</i>. As the "
        "prey tires, the hawks switch tactics in real time. In HHO the best solution is the <b>rabbit</b> and "
        "every other candidate is a hawk.")
    B.h2("Escape energy and exploration")
    B.p("The rabbit's escape energy decreases over the run, where E₀ ~ U(−1, 1) is redrawn for every hawk and "
        "iteration. When |E| ≥ 1 the hawks explore, otherwise they exploit:")
    B.equation(r"E = 2E_0\left(1 - \frac{t}{T}\right)")
    B.equation(r"\mathbf{X}(t+1) = \mathbf{X}_{rand} - r_1\left|\mathbf{X}_{rand} - 2r_2\mathbf{X}\right|,"
               r"\qquad q \geq 0.5", "(5a)")
    B.equation(r"\mathbf{X}(t+1) = (\mathbf{X}_{rabbit} - \mathbf{X}_m) - r_3\left(lb + r_4(ub - lb)\right),"
               r"\qquad q < 0.5", "(5b)")
    B.h2("Exploitation: four hunting strategies")
    B.p("Two random quantities choose the strategy: r, the chance that the rabbit escapes before the pounce, and "
        "|E|. The jump strength of the rabbit is J = 2(1 − r₅), and ΔX = X<sub>rabbit</sub> − X.")
    B.equation(r"\mathrm{Soft\ besiege}:\quad \mathbf{X}(t+1) = \Delta\mathbf{X} - E\left|J\mathbf{X}_{rabbit}"
               r" - \mathbf{X}\right|")
    B.equation(r"\mathrm{Hard\ besiege}:\quad \mathbf{X}(t+1) = \mathbf{X}_{rabbit} - E\left|\Delta\mathbf{X}\right|")
    B.equation(r"\mathrm{Soft\ dive}:\quad \mathbf{Y} = \mathbf{X}_{rabbit} - E\left|J\mathbf{X}_{rabbit}"
               r" - \mathbf{X}\right|", "(8a)")
    B.equation(r"\mathrm{Hard\ dive}:\quad \mathbf{Y} = \mathbf{X}_{rabbit} - E\left|J\mathbf{X}_{rabbit}"
               r" - \mathbf{X}_m\right|", "(8b)")
    B.equation(r"\mathbf{Z} = \mathbf{Y} + \mathbf{S}\times LF(d)")
    rows = [["Condition", "Strategy", "Update", "Idea"],
            ["r ≥ 0.5, |E| ≥ 0.5", "Soft besiege", "Eq. (6)", "Prey still energetic; hawks encircle gently"],
            ["r ≥ 0.5, |E| &lt; 0.5", "Hard besiege", "Eq. (7)", "Prey exhausted; hawks close in directly"],
            ["r &lt; 0.5, |E| ≥ 0.5", "Soft besiege + rapid dives", "Eqs. (8)–(9)", "Zig-zag Lévy dives, kept only if better"],
            ["r &lt; 0.5, |E| &lt; 0.5", "Hard besiege + rapid dives", "Eqs. (8)–(9)", "Dives towards the mean of the team"]]
    B.table(rows, [3.3 * cm, 4.2 * cm, 2.4 * cm, TEXT_W - 9.9 * cm], "Selection of HHO's exploitation strategies.")
    B.p("In the two dive strategies a hawk moves to Y if Y improves its fitness, otherwise to Z if Z improves it, "
        "otherwise it stays where it is. Each trial costs one objective-function evaluation.")

    # ---- 7 maths
    B.h1("Mathematical Formulation")
    B.p("The Lévy flight used in Eq. (9) takes mostly small steps with occasional long jumps (β = 1.5; "
        "u, v ~ N(0, 1)):")
    B.equation(r"LF(x) = 0.01\,\frac{u\,\sigma}{|v|^{1/\beta}},\qquad \sigma = \left(\frac{\Gamma(1+\beta)\,"
               r"\sin(\pi\beta/2)}{\Gamma\left(\frac{1+\beta}{2}\right)\beta\,2^{(\beta-1)/2}}\right)^{1/\beta}")
    B.p("Both algorithms treat the problem in the same way. Positions outside the bounds are clipped to the "
        "nearest bound, and the best-so-far solution (food source or rabbit) is updated greedily after every "
        "batch of evaluations, so the best-so-far curve can never get worse. When the budget is counted in "
        "evaluations, the ratios l/L and t/T are taken as the fraction of the evaluation budget used:")
    B.equation(r"\frac{l}{L},\ \frac{t}{T}\ \longrightarrow\ \frac{\mathrm{FEs\ used}}{\mathrm{FE\ budget}}", " ")
    B.p("HHO's dive candidates Y and Z are clipped before evaluation, and every evaluation is counted towards "
        "the budget.")

    # ---- 8 methodology
    B.h1("Methodology")
    B.bullets([
        f"<b>Paired design.</b> Run r uses seed {cfg.seed} + r to generate one initial population, which is "
        "given to <i>both</i> algorithms. Run r of SSA and run r of HHO are therefore a matched pair.",
        "<b>Independent internal randomness.</b> Each algorithm has its own reproducible random stream for its "
        "stochastic operators.",
        f"<b>Budget rule.</b> {'Both algorithms are given the same FE budget, N × (iterations + 1). HHO spends extra evaluations on dives, so it completes fewer iterations; the budget is enforced inside each step, so neither algorithm can exceed it.' if cfg.budget_mode == 'fe' else 'Both algorithms run the same number of iterations; evaluations used are reported.'}",
        "<b>Recorded data.</b> Final best fitness, error, CPU time, evaluations, iterations and the full "
        "best-so-far curve of every run.",
        "<b>Convergence speed.</b> The number of evaluations needed to reach 99 % of a run's total improvement.",
        "<b>Statistics.</b> Descriptive statistics and a two-sided Wilcoxon signed-rank test on paired final "
        "values (α = 0.05).",
        "<b>Verdicts.</b> Fitness is decided by the Wilcoxon test; convergence by the median evaluations to "
        "99 %; consistency by the standard deviation; time by mean CPU time. The overall score counts fitness "
        "twice and each other criterion once. No overall winner is declared when the fitness difference is not statistically significant."])

    # ---- 9-10 setup & params
    B.h1("Experimental Setup")
    lb, ub = cfg.bounds
    B.table([["Setting", "Value (identical for both algorithms)"],
             ["Benchmarks", ", ".join(names)], ["Dimensions d", str(cfg.dim)],
             ["Population size N", str(cfg.pop_size)],
             ["Budget", ("FE budget: " if cfg.budget_mode == "fe" else "Equal iterations: ") + budget_txt + " per run"],
             ["Independent paired runs", str(cfg.runs)], ["Base random seed", str(cfg.seed)],
             ["Search bounds", "Standard bounds of each benchmark (Table 5)" if cfg.lb is None else f"[{lb}, {ub}]"],
             ["Success criterion", f"final error ≤ {fmt(cfg.success_tol)}"],
             ["Software", "Python, NumPy, SciPy, Pandas, Matplotlib, FastAPI, HTML/CSS/JavaScript"]],
            [5 * cm, TEXT_W - 5 * cm], "Experimental setup.")
    B.h1("Parameter Configuration")
    sp, hp = cfg.ssa_params, cfg.hho_params

    ALG = {"SSA": "<font color='#0e7490'><b>SSA</b></font>", "HHO": "<font color='#c2410c'><b>HHO</b></font>"}

    def orig(ok):
        return "original" if ok else "<font color='#c2410c'><b>modified</b></font>"
    B.table([["Algorithm", "Parameter", "Value", "Status"],
             [ALG["SSA"], "Leaders", "N/2" if sp["n_leaders"] is None else str(sp["n_leaders"]),
              orig(sp["n_leaders"] is None) + " (authors' code)" if sp["n_leaders"] is None else orig(True) + " (paper text)"],
             [ALG["SSA"], "c₁ constants (a, b)", f"({sp['c1_a']}, {sp['c1_b']})", orig((sp["c1_a"], sp["c1_b"]) == (2.0, 4.0))],
             [ALG["SSA"], "Initial food source", sp["food_init"], orig(sp["food_init"] == "best")],
             [ALG["HHO"], "Escape-energy amplitude", str(hp["e1_max"]), orig(hp["e1_max"] == 2.0)],
             [ALG["HHO"], "Energy decay", hp["decay"], orig(hp["decay"] == "linear")],
             [ALG["HHO"], "Lévy β", str(hp["levy_beta"]), orig(hp["levy_beta"] == 1.5)],
             [ALG["HHO"], "Hunting strategies", "all four" if hp["rapid_dives"] else "besieges only",
              orig(hp["rapid_dives"])]],
            [2.2 * cm, 4.6 * cm, 3.5 * cm, TEXT_W - 10.3 * cm], "Algorithm-specific parameters.")

    # ---- 11 benchmarks
    B.h1("Benchmark Functions")
    B.p("All four functions have a known global minimum f(x*) = 0, which allows the implementations to be "
        "validated. Together they cover smooth, rugged, coupled and plateau-like landscapes.")
    tex = {"sphere": r"\sum_{i=1}^{d} x_i^2",
           "rastrigin": r"10d + \sum_{i=1}^{d}\left[x_i^2 - 10\cos(2\pi x_i)\right]",
           "rosenbrock": r"\sum_{i=1}^{d-1}\left[100(x_{i+1}-x_i^2)^2 + (x_i-1)^2\right]",
           "ackley": r"-20e^{-0.2\sqrt{\frac{1}{d}\sum x_i^2}} - e^{\frac{1}{d}\sum\cos 2\pi x_i} + 20 + e"}
    rows = [["Function", "Definition f(x)", "Bounds", "x*", "Character"]]
    for k, b in BENCHMARKS.items():
        img = B.eq_image(tex[k], size=10)
        if img.drawWidth > 6.0 * cm:
            r_ = 6.0 * cm / img.drawWidth
            img.drawWidth *= r_; img.drawHeight *= r_
        rows.append([f"<b>{b.name}</b>", img, f"[{b.lb:g}, {b.ub:g}]", f"({b.optimum_value:g}, …)", b.modality])
    B.table(rows, [2.6 * cm, 6.3 * cm, 2.0 * cm, 1.6 * cm, TEXT_W - 12.5 * cm],
            "Benchmark functions (global minimum value 0 in every case).")
    for k, b in BENCHMARKS.items():
        B.p(f"<b>{b.name}.</b> {b.description}")

    # ---- 12 results
    B.h1("Simulation Results")
    B.p("This section reports the descriptive results measured on each benchmark. In every table the better "
        "value of each lower-is-better or higher-is-better metric is highlighted.")
    lower = ["Best", "Mean", "Worst", "Median", "Std", "Mean time (s)", "Median FEs to 99% of improvement"]
    labels = {"Median FEs to 99% of improvement": "Median FEs to 99 % improvement",
              "Success rate (%)": "Success rate (%)", "Mean time (s)": "Mean CPU time (s)",
              "Mean iterations": "Mean iterations completed", "Mean FEs": "Mean FEs used"}
    for k, (df, curves) in results.items():
        s, (v, _, w) = summaries[k], verdicts[k]
        b = BENCHMARKS[k]
        B.h2(b.name, need=11 * cm)            # keep heading with its table
        rows, extra = [["Metric", "SSA", "HHO"]], []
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
                f"{b.name}: descriptive results over {len(df) // 2} paired runs (better value shaded).", extra)
        B.p(narrative(b, s, w, cfg.success_tol))

    # ---- 13 graphs
    B.h1("Graphs and Visualisations")
    B.p("For each benchmark, the left panel shows the median best-so-far fitness against objective-function "
        "evaluations; the shaded band covers the middle 50 % of runs (25th–75th percentile). The right panel shows the distribution of final fitness across runs. "
        "Logarithmic axes are used; exact zeros are drawn at a floor of 10⁻¹⁶ or lower.")
    for k, (df, curves) in results.items():
        B.figure(fig_convergence_box(df, curves, len(df) // 2),
                 f"{BENCHMARKS[k].name} (d = {cfg.dim}): convergence and final-fitness distribution.")
    if len(results) > 1:
        B.figure(fig_cross(summaries), "Cross-benchmark comparison of mean final fitness, consistency and "
                                       "CPU time.")
    if scal_df is not None and len(scal_df):
        B.figure(fig_scal(scal_df), "Scalability: final fitness and CPU time as the dimension grows.")
    if sens_df is not None and len(sens_df):
        B.figure(fig_sens(sens_df), "Parameter sensitivity: log₁₀ of mean final fitness for each population "
                                    "size and iteration count.")

    # ---- 14 statistics
    B.h1("Statistical Analysis")
    B.p("Final fitness values of metaheuristics are rarely normally distributed, and the runs are paired by "
        "construction. The non-parametric Wilcoxon signed-rank test is therefore used (two-sided, α = 0.05). "
        "Its null hypothesis is that the median of the paired differences (SSA − HHO) is zero. Each benchmark "
        "is tested separately at α = 0.05 with no multiple-comparison correction, so p-values near 0.05 should "
        "be read with caution.")
    rows, extra = [["Benchmark", "Pairs", "W", "p-value", "Median diff. (SSA − HHO)", "Significant", "Better"]], []
    for r, k in enumerate(results, 1):
        w = verdicts[k][2]
        better = w.get("better") or "–"
        para, bg = chip(better)
        rows.append([BENCHMARKS[k].name, str(w["n_pairs"]), fmt(w["statistic"]), fmt(w["p_value"]),
                     fmt(w["median_diff (SSA-HHO)"]), "Yes" if w["significant"] else "No", para])
        extra.append(("BACKGROUND", (6, r), (6, r), bg))
    B.table(rows, [2.6 * cm, 1.4 * cm, 1.2 * cm, 2.4 * cm, 3.6 * cm, 2.2 * cm, TEXT_W - 13.4 * cm],
            "Wilcoxon signed-rank test on paired final fitness values.", extra)
    for k in results:
        w = verdicts[k][2]
        if np.isnan(w["p_value"]) or w["p_value"] == 1.0 and np.isnan(w["statistic"]):
            txt = w["interpretation"]
        elif w["significant"]:
            txt = (f"p = {fmt(w['p_value'])} &lt; α = {w['alpha']}: the difference is statistically significant; "
                   f"<b>{w['better']}</b> reached lower (better) final fitness in the paired runs.")
        else:
            txt = (f"p = {fmt(w['p_value'])} ≥ α = {w['alpha']}: no statistically significant difference was "
                   "detected, so the gap in means may be due to chance.")
        B.p(f"<b>{BENCHMARKS[k].name}.</b> {txt}")
    n = cfg.runs
    B.p(f"Note: with {n} pairs, the smallest two-sided p-value the exact test can produce is "
        f"2/2{str(n).translate(SUP)} ≈ {fmt(2 / 2 ** n)}. A p-value at this floor means the better algorithm "
        "won <i>every</i> paired run; the p-value cannot become smaller however large the gap is.")

    # ---- 15 discussion
    B.h1("Comparative Discussion")
    for k in results:
        b = BENCHMARKS[k]
        _fit = verdicts[k][0]['Better fitness']
        _fit_txt = _fit.lower() if _fit.startswith('No') else _fit
        # P1-6: never present a winner when fitness is not significant.
        if overall[k] in ("SSA", "HHO", "Tie"):
            _ov_txt = f"the overall verdict was <b>{overall[k]}</b>"
        else:
            _ov_txt = "no overall winner was declared"
        B.p(f"<b>{b.name}.</b> {LANDSCAPE_NOTE[k]} In these experiments {_ov_txt}, with the fitness criterion decided as "
            f"<i>{_fit_txt}</i>.")
    B.h2("Why the algorithms behave differently")
    B.p("HHO moves from global exploration to very aggressive exploitation. Its besieges pull hawks directly "
        "towards the rabbit, and its Lévy-flight dives are greedy: they are accepted only when they improve. "
        "This tends to pay off on landscapes with one dominant basin. SSA's followers average neighbouring "
        "positions, and its leaders sample around the food source with a step that shrinks as c₁ decays. The "
        "result is smooth, gradual contraction, which is cheaper per iteration but slower to reach very high "
        "precision.")
    B.p("Two caveats apply. First, HHO uses extra evaluations for dives, so given the same FE budget it "
        "completes fewer iterations; comparisons by iteration count would favour it unfairly. Second, the "
        "literature reports that HHO has a bias towards the centre of the search space. Three of the four "
        "benchmarks here have their optimum at the origin, so the Rosenbrock result, whose optimum lies at "
        "(1, …, 1), deserves particular weight.")

    # ---- 16 advantages
    B.h1("Advantages and Limitations")
    adv = [["", "<font color='#0e7490'>SSA</font>", "<font color='#c2410c'>HHO</font>"],
           ["<b>Advantages</b>",
            "• Only one adaptive coefficient (c₁)<br/>• Simple and cheap: exactly N evaluations per iteration"
            "<br/>• Smooth exploration-to-exploitation transition",
            "• No algorithm-specific parameter to tune<br/>• Rich, adaptive set of strategies<br/>"
            "• Lévy dives help escape local optima; greedy acceptance gives strong exploitation"],
           ["<b>Limitations</b>",
            "• Followers only average neighbours, so diversity can collapse<br/>• Slow final convergence on simple "
            "problems<br/>• Sensitive to the leader/follower split",
            "• More complex to implement and analyse<br/>• Dives cost extra evaluations<br/>• Reported centre "
            "bias can flatter results when the optimum is at the origin"]]
    B.table(adv, [2.6 * cm, (TEXT_W - 2.6 * cm) / 2, (TEXT_W - 2.6 * cm) / 2],
            "Qualitative strengths and weaknesses.",
            [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("VALIGN", (0, 0), (-1, -1), "TOP")])

    # ---- 17 conclusion
    B.h1("Conclusion")
    nb = len(results)
    B.p(f"SSA and HHO were implemented from their original formulations, validated on "
        f"{'four benchmarks' if nb == 4 else f'{nb} of the four benchmarks'} with known minima, and compared "
        f"under identical, paired conditions with the same budget rule and {cfg.runs}-run statistics.")
    B.box("<br/>".join(f"• <b>{BENCHMARKS[k].name}</b>: overall {_overall_short(overall[k])} (fitness: "
                       f"{verdicts[k][0]['Better fitness']}; fewer FEs to 99% of improvement: {verdicts[k][0]['Fewer FEs to 99% of improvement']}; "
                       f"more consistent: {verdicts[k][0]['More consistent (lower std)']}; "
                       f"less CPU time: {verdicts[k][0]['Less execution time']})" for k in results),
          NAVY, LIGHT, "Measured outcome")
    B.p("These conclusions hold for the stated functions, dimension, population, budget and parameter values. "
        "Changing them can change the ranking, as the No-Free-Lunch theorem predicts. Natural extensions are rotated and shifted benchmarks "
        "(e.g. the CEC suites), constrained engineering problems, and hybrid variants that combine SSA's cheap "
        "chain update with HHO's greedy dives.")

    # ---- references
    B.h1("References", numbered=False)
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
    doc = ReportDoc(path, painter, author, title="SSA vs HHO – NIC AAT Report", author=author or "")
    doc.multiBuild(B.story)
    with open(path, "rb") as f:
        return f.read()
