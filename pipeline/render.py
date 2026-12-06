"""Render karruseller (JPEG 1080x1440) og stumme tekst-reels (MP4 1080x1920).

Stil efter brand/KARRUSEL.md: Playfair Display + Inter, lys varm baggrund, én grøn
accent, tynd bjælke øverst, intet andet pynt. Skriftstørrelserne er større end i
specifikationen, fordi 24 px brødtekst er ulæseligt på en telefon.

Reels er tekstkort uden lyd. Teksten holdes inden for Instagrams sikre zone:
ikke over y=230 og ikke under y=1440, og de højre 230 px holdes fri.
"""
import hashlib
import html
import json
import re
import subprocess
import tempfile
from pathlib import Path

import common
import music

BG, INK, BROWN, GREEN = "#F5F0EA", "#1A1A1A", "#8B5E3C", "#4A7C59"
# Temaer giver variation i feedet. "lys" er det oprindelige udseende. "foto" lægger teksten
# over et af Christians egne billeder i brand/baggrunde/ (feltet "bg" i opslaget).
THEMES = {
    "lys": {"bg": BG, "ink": INK, "acc": BROWN, "hi": GREEN},
    "mørk": {"bg": "#1A1A1A", "ink": "#F5F0EA", "acc": "#C9A27E", "hi": "#8CC49F"},
    "grøn": {"bg": "#4A7C59", "ink": "#FFFFFF", "acc": "#F0E8E0", "hi": "#F3D9B1"},
    "brun": {"bg": "#8B5E3C", "ink": "#FFFFFF", "acc": "#F5F0EA", "hi": "#F3D9B1"},
    "foto": {"bg": "#1A1A1A", "ink": "#FFFFFF", "acc": "#F3D9B1", "hi": "#A8D5B5"},
}


def theme_of(item):
    t = dict(THEMES[item.get("tema", "lys")])
    if item.get("tema") == "foto":
        t["photo"] = str((common.ROOT / item["bg"]).resolve())
    return t


def theme_css(t, transparent=False):
    css = f":root{{--bg:{t['bg']};--ink:{t['ink']};--acc:{t['acc']};--hi:{t['hi']}}}"
    if transparent:
        css += "html,body,.slide{background:transparent !important}"
    return css


def photo_frame(t, size):
    """Christians eget billede, beskåret til formatet og dæmpet, så hvid tekst kan læses."""
    from PIL import Image, ImageEnhance, ImageOps
    im = ImageOps.fit(Image.open(t["photo"]).convert("RGB"), size)
    return ImageEnhance.Brightness(im).enhance(0.45)


CAROUSEL_SIZES = {"hook": (108, 54), "text": (84, 54), "cta": (96, 58), "liste": (84, 52), "produkt": (80, 44)}


def fmt(text):
    esc = html.escape(text)
    esc = re.sub(r"\[\[(.+?)\]\]", r'<span class="g">\1</span>', esc)
    return esc.replace("mini-test", '<span class="nw">mini-test</span>')


def font_css():
    base = common.ensure_fonts()

    def face(pkg, name, weight):
        f = base / pkg / "files" / f"{pkg}-latin-{weight}-normal.woff2"
        return (f"@font-face{{font-family:'{name}';font-weight:{weight};"
                f"src:url('file://{f}') format('woff2');}}")

    return "".join([face("playfair-display", "Playfair Display", 800),
                    face("inter", "Inter", 400), face("inter", "Inter", 600)])


BASE_CSS = f"""
html,body{{margin:0;padding:0;background:var(--bg)}}
.slide{{position:relative;overflow:hidden;background:var(--bg);color:var(--ink);font-family:'Inter',sans-serif}}
.bar{{position:absolute;top:0;left:0;right:0;height:14px;background:var(--acc)}}
.h,.s{{text-wrap:balance}}
.h{{font-family:'Playfair Display',serif;font-weight:800;line-height:1.16;margin:0 0 18px;letter-spacing:-0.4px}}
.s{{line-height:1.38;margin:30px 0 0;font-weight:400}}
.s + .s{{margin-top:14px}}
.nw{{white-space:nowrap}}
.g{{color:var(--hi)}}
.cta .h{{color:var(--acc)}}
"""


# Produktslide: en telefon med testens første spørgsmål, ordret fra ikigaiguide.dk.
PHONE = f"""<div class="phone"><div class="screen">
<div class="pcat">Det du elsker</div>
<div class="pq">Hvilke aktiviteter får dig til at glemme tid og sted?</div>
<div class="chips"><span>Skrive</span><span>Undervise</span><span>Analysere</span><span>Tale med mennesker</span><span>Skabe noget</span><span>Lære nyt</span></div>
<div class="pbtn">Næste</div></div></div>"""
PHONE_CSS = f"""
.phone{{margin:44px 0 0;width:520px;height:640px;border:14px solid var(--ink);border-bottom:none;border-radius:64px 64px 0 0;background:#FFFDF9;overflow:hidden;align-self:flex-start}}
.screen{{padding:58px 44px;color:{INK}}}
.pcat{{font-size:22px;font-weight:600;letter-spacing:2px;text-transform:uppercase;color:{GREEN}}}
.pq{{font-family:'Playfair Display',serif;font-weight:800;font-size:40px;line-height:1.18;margin:18px 0 30px}}
.chips span{{display:inline-block;font-size:22px;padding:10px 18px;margin:0 10px 12px 0;border:2px solid #D9CFC3;border-radius:999px}}
.pbtn{{margin-top:22px;background:{INK};color:#fff;font-weight:600;font-size:24px;text-align:center;padding:18px;border-radius:14px}}
"""


def carousel_html(slide, n, total, fonts, theme=None, transparent=False):
    theme = theme or THEMES["lys"]
    kind = slide.get("kind", "text")
    hs, ss = CAROUSEL_SIZES[kind]
    heads = "".join(f'<div class="h">{fmt(t)}</div>' for t in slide["h"])
    subs = "".join(f'<div class="s">{fmt(t)}</div>' for t in slide.get("sub", []))
    cta = " cta" if kind == "cta" else ""
    num = f'<div class="num">{int(slide["num"])}</div>' if kind == "liste" and slide.get("num") else ""
    phone = PHONE if kind == "produkt" else ""
    top = "150px" if kind == "produkt" else "170px"
    return f"""<!doctype html><html lang="da"><head><meta charset="utf-8"><style>{fonts}{theme_css(theme, transparent)}{BASE_CSS}{PHONE_CSS}
.num{{font-family:'Playfair Display',serif;font-weight:800;font-size:220px;line-height:1;color:var(--hi);margin:0 0 20px}}
.slide{{width:1080px;height:1440px}}
.content{{position:absolute;left:96px;right:96px;top:{top};bottom:210px;display:flex;flex-direction:column;justify-content:center}}
.h{{font-size:{hs}px}} .s{{font-size:{ss}px}}
.foot{{position:absolute;left:96px;right:96px;bottom:84px;display:flex;justify-content:space-between;align-items:baseline;font-size:28px;color:var(--acc);font-weight:600;letter-spacing:1.5px}}
.foot .n{{font-weight:400;color:var(--ink);opacity:.55;letter-spacing:1px}}
</style></head><body><div class="slide{cta}"><div class="bar"></div>
<div class="content">{num}{heads}{subs}{phone}</div>
<div class="foot"><span>Ikiguiden</span><span class="n">{n}/{total}</span></div></div></body></html>"""


def reel_html(text, fonts, theme=None):
    theme = theme or THEMES["lys"]
    photo = (f".slide{{background:linear-gradient(rgba(0,0,0,.55),rgba(0,0,0,.55)),url('file://{theme['photo']}') center/cover}}"
             if theme.get("photo") else "")
    plain = common.strip_marks(text)
    size = 116 if len(plain) <= 32 else 100 if len(plain) <= 62 else 88
    cta = " cta" if re.search(r"link i bio", plain, re.I) else ""
    return f"""<!doctype html><html lang="da"><head><meta charset="utf-8"><style>{fonts}{theme_css(theme)}{BASE_CSS}
.slide{{width:1080px;height:1920px}}{photo}
.content{{position:absolute;left:96px;top:260px;width:754px;height:1120px;display:flex;flex-direction:column;justify-content:center}}
.h{{font-size:{size}px;margin:0}}
.tag{{position:absolute;left:96px;top:1340px;font-size:28px;font-weight:600;letter-spacing:1.5px;color:var(--acc)}}
</style></head><body><div class="slide{cta}"><div class="bar"></div>
<div class="content"><div class="h">{fmt(text)}</div></div>
<div class="tag">Ikiguiden</div></div></body></html>"""


def shot(page, html_text, workdir, name, path, kind="jpeg", transparent=False):
    hp = Path(workdir) / f"{name}.html"
    hp.write_text(html_text, encoding="utf-8")
    page.goto(f"file://{hp}")
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(200)
    if kind == "jpeg":
        page.screenshot(path=str(path), type="jpeg", quality=92)
    else:
        page.screenshot(path=str(path), type="png", omit_background=transparent)


def save_slide(img, theme, path):
    """Gemmer en slide som JPEG. Ved tema foto lægges den gennemsigtige slide oven på Christians billede."""
    from PIL import Image
    img = img.convert("RGBA")
    if theme.get("photo"):
        bg = photo_frame(theme, (1080, 1440)).convert("RGBA")
        bg.alpha_composite(img)
        img = bg
    img.convert("RGB").save(path, quality=92)


def render_carousel(page, item, out):
    from PIL import Image
    fonts = font_css()
    slides = item["slides"]
    theme = theme_of(item)
    photo = bool(theme.get("photo"))
    page.set_viewport_size({"width": 1080, "height": 1440})
    with tempfile.TemporaryDirectory() as tmp:
        for i, s in enumerate(slides, 1):
            fp = Path(tmp) / f"s{i}.png"
            shot(page, carousel_html(s, i, len(slides), fonts, theme, photo), tmp, f"s{i}", fp, kind="png", transparent=photo)
            save_slide(Image.open(fp), theme, out / f"slide-{i:02d}.jpg")


def render_reel(page, item, out):
    fonts = font_css()
    cards = item["cards"]
    page.set_viewport_size({"width": 1080, "height": 1920})
    with tempfile.TemporaryDirectory() as tmp:
        frames = []
        for i, c in enumerate(cards, 1):
            fp = Path(tmp) / f"f{i:02d}.png"
            shot(page, reel_html(c, fonts, theme_of(item)), tmp, f"c{i}", fp, kind="png")
            frames.append(fp)
        listing = Path(tmp) / "list.txt"
        lines = []
        for fp, c in zip(frames, cards):
            lines += [f"file '{fp}'", f"duration {common.card_seconds(c)}"]
        lines.append(f"file '{frames[-1]}'")
        listing.write_text("\n".join(lines) + "\n", encoding="utf-8")
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
             "-i", str(music.beat(sum(common.card_seconds(c) for c in cards), item["id"], Path(tmp) / "beat.wav")),
             "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
             "-af", "volume=0.8,alimiter=limit=0.9", "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(out / "reel.mp4")],
            check=True,
        )
        page.set_viewport_size({"width": 1080, "height": 1920})
        page.goto(f"file://{frames[0]}")
        page.screenshot(path=str(out / "cover.jpg"), type="jpeg", quality=92)


def music_expr(durations):
    """Eget, rettighedsfrit lydbed: varm akkord, langsom svævning og et blødt klik hver gang kortet skifter."""
    total = sum(durations)
    notes = [(110.0, 0.20), (164.81, 0.14), (220.0, 0.12), (261.63, 0.09), (329.63, 0.06)]
    pad = "+".join(f"{a}*sin(2*PI*{f}*t)" for f, a in notes)
    swell = f"(0.75+0.25*sin(2*PI*0.11*t))*min(1,t/1.5)*min(1,({total}-t)/1.5)"
    ticks, t0 = [], 0.0
    for d in durations[:-1]:
        t0 += d
        ticks.append(f"0.35*exp(-30*max(0,t-{t0:.2f}))*sin(2*PI*880*t)*gte(t,{t0:.2f})")
    expr = f"0.55*({pad})*{swell}" + ("+" + "+".join(ticks) if ticks else "")
    return expr.replace(",", "\\,")


def item_hash(item):
    payload = {k: item.get(k) for k in ("type", "format", "slides", "cards")}
    # Tema og baggrund tæller kun med, når de er sat, så ældre opslag ikke gengives forfra.
    for k in ("tema", "bg", "lines", "stil"):
        if item.get(k):
            payload[k] = item[k]
    return hashlib.sha1(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def render_item(page, item, force=False):
    out = common.media_dir(item)
    out.mkdir(parents=True, exist_ok=True)
    stamp = out / ".hash"
    h = item_hash(item)
    if not force and stamp.exists() and stamp.read_text() == h:
        return False
    for f in out.iterdir():
        if f.is_file():
            f.unlink()
    if item["type"] == "reel" and item.get("format") == "klip":
        render_klip(page, item, out)
    elif item["type"] == "reel" and item.get("slides"):
        render_swipe_reel(page, item, out)
    elif item["type"] == "carousel" and item.get("format") == "linje":
        render_panorama(page, item, out)
    else:
        (render_carousel if item["type"] == "carousel" else render_reel)(page, item, out)
    stamp.write_text(h)
    return True


# ---------------- Sammenhængende "følg linjen"-karrusel ----------------
# Én bred tegning (1080 x antal slides) med en linje, der løber hen over alle slides.
# Linjen er lige i reklamen, filtret i virkeligheden og retter sig ud mod testen.
import math  # noqa: E402

LINE_Y = 1060


def _segment(style, x0, w=1080):
    pts = []
    if style == "lige":
        pts = [(x0 + x, LINE_Y) for x in range(0, w + 1, 20)]
    elif style in ("løkker", "kaos"):
        k = 2 if style == "løkker" else 3
        a = w / (2 * math.pi * k)
        b = 150 if style == "løkker" else 120
        n = 400
        for i in range(n + 1):
            t = 2 * math.pi * k * i / n
            drift = 0 if style == "løkker" else 70 * math.sin(t / k * 1.5)
            pts.append((x0 + a * t - b * math.sin(t), LINE_Y + b * (math.cos(t) - 1) + drift * math.sin(t / 2) ** 2))
    elif style == "bølge":
        for x in range(0, w + 1, 8):
            amp = 110 * (1 - x / w) ** 1.4
            pts.append((x0 + x, LINE_Y - amp * math.sin(x / w * 2 * math.pi * 2.5)))
    elif style == "mål":
        pts = [(x0 + x, LINE_Y) for x in range(0, w - 180 + 1, 20)]
    return pts


def panorama_html(item, fonts, transparent=False):
    theme = theme_of(item)
    slides = item["slides"]
    n = len(slides)
    pts = []
    for i, s in enumerate(slides):
        seg = _segment(s.get("linje", "lige"), i * 1080)
        if i == 0:
            seg = [p for p in seg if p[0] >= 150]
        pts += seg
    d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    ex, ey = pts[-1]
    blocks = []
    for i, s in enumerate(slides):
        kind = s.get("kind", "text")
        hs, ss = {"hook": (104, 50), "cta": (92, 50)}.get(kind, (84, 50))
        heads = "".join(f'<div class="h" style="font-size:{hs}px">{fmt(t)}</div>' for t in s["h"])
        subs = "".join(f'<div class="s" style="font-size:{ss}px">{fmt(t)}</div>' for t in s.get("sub", []))
        cls = " cta" if kind == "cta" else ""
        blocks.append(f'<div class="blk{cls}" style="left:{i*1080+96}px">{heads}{subs}</div>'
                      f'<div class="foot" style="left:{i*1080+96}px"><span>Ikiguiden</span><span class="n">{i+1}/{n}</span></div>')
    return f"""<!doctype html><html lang="da"><head><meta charset="utf-8"><style>{fonts}{theme_css(theme, transparent)}{BASE_CSS}
body{{width:{n*1080}px;height:1440px;position:relative;overflow:hidden;background:var(--bg)}}
.bar{{position:absolute;top:0;left:0;width:{n*1080}px;height:14px;background:var(--acc)}}
.blk{{position:absolute;top:170px;width:888px;height:600px;display:flex;flex-direction:column;justify-content:flex-start;color:var(--ink);font-family:'Inter',sans-serif}}
.blk.cta .h{{color:var(--acc)}}
.foot{{position:absolute;bottom:84px;width:888px;display:flex;justify-content:space-between;font-size:28px;color:var(--acc);font-weight:600;letter-spacing:1.5px;font-family:'Inter',sans-serif}}
.foot .n{{font-weight:400;color:var(--ink);opacity:.55}}
.dig{{position:absolute;left:96px;top:{LINE_Y+40}px;font-family:'Inter';font-weight:600;font-size:30px;color:var(--hi);letter-spacing:1px}}
</style></head><body><div class="bar"></div>
<svg width="{n*1080}" height="1440" style="position:absolute;left:0;top:0">
<path d="{d}" fill="none" style="stroke:var(--ink)" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/>
<circle cx="150" cy="{LINE_Y}" r="26" style="fill:var(--hi)"/>
<path d="M{ex-10},{ey-44} L{ex+46},{ey} L{ex-10},{ey+44} Z" style="fill:var(--hi)"/>
</svg><div class="dig">DIG</div>{''.join(blocks)}</body></html>"""


def render_panorama(page, item, out):
    from PIL import Image
    n = len(item["slides"])
    theme = theme_of(item)
    photo = bool(theme.get("photo"))
    page.set_viewport_size({"width": 1080 * n, "height": 1440})
    with tempfile.TemporaryDirectory() as tmp:
        full = Path(tmp) / "pano.png"
        shot(page, panorama_html(item, font_css(), photo), tmp, "pano", full, kind="png", transparent=photo)
        im = Image.open(full).convert("RGBA")
        for i in range(n):
            save_slide(im.crop((i * 1080, 0, (i + 1) * 1080, 1440)), theme, out / f"slide-{i+1:02d}.jpg")


# ---------------- Swipe-reel: en karrusel som video, med beat ----------------
# Slides glider til siden som et swipe. Instagram viser reels for mange flere end
# karruseller, og en reel kan have lyd, hvad en automatisk udgivet karrusel ikke kan.
def render_swipe_reel(page, item, out):
    from PIL import Image
    slides = item["slides"]
    n = len(slides)
    theme = theme_of(item)
    photo = bool(theme.get("photo"))
    with tempfile.TemporaryDirectory() as tmp:
        if item.get("format") == "linje":
            page.set_viewport_size({"width": 1080 * n, "height": 1440})
            full = Path(tmp) / "pano.png"
            shot(page, panorama_html(item, font_css(), photo), tmp, "pano", full, kind="png", transparent=photo)
            strip = Image.open(full).convert("RGBA")
        else:
            fonts = font_css()
            page.set_viewport_size({"width": 1080, "height": 1440})
            strip = Image.new("RGBA", (1080 * n, 1440))
            for i, s in enumerate(slides, 1):
                fp = Path(tmp) / f"s{i}.png"
                shot(page, carousel_html(s, i, n, fonts, theme, photo), tmp, f"s{i}", fp, kind="png", transparent=photo)
                strip.paste(Image.open(fp).convert("RGBA"), ((i - 1) * 1080, 0))
        holds = [common.slide_seconds(s) for s in slides]
        sw = common.SWIPE_SECONDS
        total = sum(holds) + sw * (n - 1)
        fps = 30
        # Ved foto står billedet stille i hele rammen, og kun teksten glider.
        bg = photo_frame(theme, (1080, 1920)) if photo else Image.new("RGB", (1080, 1920), theme["bg"])
        # Tidslinje: (start, slut, fra-slide) for hvert swipe.
        events, t = [], 0.0
        for i in range(n - 1):
            t += holds[i]
            events.append((t, t + sw, i))
            t += sw

        def offset_at(t):
            pos = 0.0
            for a, b, i in events:
                if t >= b:
                    pos = i + 1
                elif t >= a:
                    u = (t - a) / sw
                    u = 1 - (1 - u) ** 3  # bremser blødt op som et rigtigt swipe
                    return (i + u) * 1080
            return pos * 1080

        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1080x1920",
               "-r", str(fps), "-i", "-",
               "-i", str(music.beat(total, item["id"], Path(tmp) / "beat.wav")),
               "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-af", "volume=0.8,alimiter=limit=0.9", "-c:a", "aac", "-b:a", "128k", "-shortest",
               "-movflags", "+faststart", str(out / "reel.mp4")]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        first = None
        for f in range(int(total * fps)):
            x = int(round(offset_at(f / fps)))
            frame = bg.copy()
            tile = strip.crop((x, 0, x + 1080, 1440))
            frame.paste(tile, (0, 240), tile)
            if first is None:
                first = frame
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg fejlede under swipe-reel")
        first.save(out / "cover.jpg", quality=92)


# ---------------- Klip-reel: eget billede eller klip med få linjer tekst ----------------
# Efterligner de reels, Christian selv har lavet, og som får flest visninger på profilen:
# et rigtigt billede eller klip i fuld skærm, korte linjer i Instagrams egen etiket-stil,
# få sekunder langt, så det bliver set til ende og kører i ring. Ingen beige flade, ingen bjælke.
KLIP_FADE = 0.3
KLIP_LOOK = {
    "hvid": "background:#fff;color:#111;",
    "sort": "background:#111;color:#fff;",
    "ren": "color:#fff;text-shadow:0 2px 6px rgba(0,0,0,.9),0 0 26px rgba(0,0,0,.75);",
}


def klip_html(item, fonts, show):
    """Alle linjer ligger i samme layout, men kun linje `show` er synlig. Så står hver linje fast."""
    stil = item.get("stil", "hvid")
    lines = item["lines"]
    size = 64 if max(len(common.strip_marks(t)) for t in lines) <= 44 else 56
    hi = "#2F7D4F" if stil == "hvid" else "#A8D5B5"
    rows = "".join(f'<div class="ln" style="visibility:{"visible" if i == show else "hidden"}"><span>{fmt(t)}</span></div>'
                   for i, t in enumerate(lines))
    base = common.ensure_fonts()
    bold = base / "inter" / "files" / "inter-latin-700-normal.woff2"
    # "tekst": "top" lægger linjerne i et bånd øverst, fx over en skærmoptagelse, der fylder resten af billedet.
    top, bottom = (150, 1320) if item.get("tekst") == "top" else (400, 640)
    return f"""<!doctype html><html lang="da"><head><meta charset="utf-8"><style>{fonts}
@font-face{{font-family:'Inter';font-weight:700;src:url('file://{bold}') format('woff2');}}
html,body{{margin:0;padding:0;background:transparent}}
body{{width:1080px;height:1920px;position:relative;overflow:hidden}}
.wrap{{position:absolute;left:120px;right:120px;top:{top}px;bottom:{bottom}px;display:flex;flex-direction:column;justify-content:space-evenly;align-items:center}}
.ln{{text-align:center;font-family:'Inter',sans-serif;font-weight:700;font-size:{size}px;line-height:1.62;letter-spacing:-0.5px;text-wrap:balance}}
.ln span{{{KLIP_LOOK[stil]}padding:8px 22px;border-radius:16px;-webkit-box-decoration-break:clone;box-decoration-break:clone}}
.ln .g{{color:{hi};background:none;padding:0}} .ln .nw{{background:none;padding:0;white-space:nowrap}}
</style></head><body><div class="wrap">{rows}</div></body></html>"""


def _klip_frames(item, total, fps):
    """Baggrunden som en strøm af 1080x1920-billeder: et klip i ring eller et stillbillede med langsom zoom."""
    from PIL import Image, ImageEnhance, ImageOps
    src = common.ROOT / item["bg"]
    n = int(round(total * fps))
    if src.suffix.lower() in common.KLIP_VIDEO_EXT:
        cmd = ["ffmpeg", "-loglevel", "error", "-stream_loop", "-1", "-i", str(src), "-t", f"{total + 1:.2f}", "-an",
               "-vf", f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps={fps}",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
        size = 1080 * 1920 * 3
        last = None
        for _ in range(n):
            buf = proc.stdout.read(size)
            if len(buf) == size:
                last = Image.frombytes("RGB", (1080, 1920), buf)
            if last is None:
                proc.kill()
                raise RuntimeError(f"Kunne ikke læse klippet {item['bg']}")
            yield last.copy()
        proc.kill()
        proc.wait()
        return
    im = ImageOps.fit(Image.open(src).convert("RGB"), (1080, 1920), Image.LANCZOS)
    im = ImageEnhance.Brightness(im).enhance(0.9)
    seed = int(hashlib.sha1(item["id"].encode()).hexdigest()[:8], 16)
    z0, z1 = (1.0, 1.14) if seed % 2 == 0 else (1.14, 1.0)      # zoom ind eller ud
    dx = (-1, 0, 1)[seed // 2 % 3] * 0.25                         # let drift til siden
    for f in range(n):
        u = f / max(1, n - 1)
        z = z0 + (z1 - z0) * u
        w, h = 1080 / z, 1920 / z
        cx = 540 + dx * (1080 - w) * (u - 0.5) * 2
        cy = 960 - 0.15 * (1920 - h)
        yield im.resize((1080, 1920), Image.BICUBIC, box=(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))


def render_klip(page, item, out):
    from PIL import Image
    fonts = font_css()
    lines = item["lines"]
    starts, total = common.klip_times(item)
    fps = 30
    page.set_viewport_size({"width": 1080, "height": 1920})
    with tempfile.TemporaryDirectory() as tmp:
        layers = []
        for i in range(len(lines)):
            fp = Path(tmp) / f"l{i}.png"
            shot(page, klip_html(item, fonts, i), tmp, f"l{i}", fp, kind="png", transparent=True)
            layers.append(Image.open(fp).convert("RGBA"))
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1080x1920",
               "-r", str(fps), "-i", "-",
               "-i", str(music.beat(total, item["id"], Path(tmp) / "beat.wav")),
               "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-maxrate", "6M", "-bufsize", "12M",
               "-af", "volume=0.8,alimiter=limit=0.9", "-c:a", "aac", "-b:a", "128k", "-shortest",
               "-movflags", "+faststart", str(out / "reel.mp4")]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        first = None
        for f, frame in enumerate(_klip_frames(item, total, fps)):
            t = f / fps
            for i, layer in enumerate(layers):
                # Første linje står der fra første billede, så forsiden og de første sekunder har et hook.
                a = 1.0 if i == 0 else (t - starts[i]) / KLIP_FADE
                if a <= 0:
                    continue
                if a >= 1:
                    frame.paste(layer, (0, 0), layer)
                else:
                    e = 1 - (1 - a) ** 3
                    mask = layer.getchannel("A").point(lambda v, e=e: int(v * e))
                    frame.paste(layer, (0, int(round((1 - e) * 28))), mask)
            if first is None:
                first = frame.copy()
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg fejlede under klip-reel")
        first.save(out / "cover.jpg", quality=92)
