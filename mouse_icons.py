"""
Little mouse pictures for the Mouse page keys, drawn with code.

mouse_icon(kind, size) returns a PIL image. Kinds:
  up, down, left, right       mouse with a motion arrow (move)
  dup, ddown, dleft, dright   same, left button held dark (drag)
  spin, dspin                 pointer with a red circling arrow (dspin adds a dot = drag)
  click, double, hold, letgo  mouse with a check, zigzag, down arrow, up arrow
"""
from PIL import Image, ImageDraw

INK = (20, 20, 20)
RED = (215, 30, 30)


def _arrow(d, x0, y0, x1, y1, w, color=INK):
    import math
    d.line((x0, y0, x1, y1), fill=color, width=w)
    a = math.atan2(y1 - y0, x1 - x0)
    L = w * 3.2
    for s in (2.5, -2.5):
        d.line((x1, y1, x1 - L * math.cos(a + s * 0.25), y1 - L * math.sin(a + s * 0.25)), fill=color, width=w)


def _mouse(d, cx, cy, W, H, held=False, w=3):
    """Mouse body with two buttons on top; held=True darkens the left button."""
    box = (cx - W / 2, cy - H / 2, cx + W / 2, cy + H / 2)
    d.rounded_rectangle(box, radius=W / 2, fill="white", outline=INK, width=w)
    top = cy - H / 2
    split = top + H * 0.38
    if held:
        d.pieslice((cx - W / 2, top, cx + W / 2, top + W), 180, 270, fill=INK)
        d.rectangle((cx - W / 2 + w / 2, top + W / 2, cx, split), fill=INK)
    d.line((cx - W / 2 + w, split, cx + W / 2 - w, split), fill=INK, width=w)
    d.line((cx, top + w, cx, split), fill=INK, width=w)


def app_icon(size=64):
    """The Switch Keyboard icon: a blue keyboard with one red-boxed key (same as the exe icon)."""
    S = 256
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((8, 48, 248, 208), radius=28, fill=(79, 99, 210, 255))
    for row in range(3):
        for col in range(6):
            x = 28 + col * 35
            y = 68 + row * 38
            d.rounded_rectangle((x, y, x + 27, y + 28), radius=5, fill=(255, 255, 255, 255))
    d.rounded_rectangle((63, 182, 193, 196), radius=5, fill=(255, 255, 255, 255))
    d.rounded_rectangle((28, 68, 55, 96), radius=5, outline=(224, 0, 0, 255), width=6)
    return im.resize((size, size), Image.LANCZOS)


def gear_icon(size=64):
    """A black gear, for the Settings keys."""
    import math
    S = size * 3
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx = cy = S / 2
    R, body, hole, tw = S * 0.44, S * 0.33, S * 0.13, S * 0.13
    for i in range(8):  # teeth
        a = 2 * math.pi * i / 8
        ux, uy, px, py = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
        pts = [(cx + ux * body * 0.9 + px * tw / 2 * s, cy + uy * body * 0.9 + py * tw / 2 * s) for s in (1, -1)]
        pts += [(cx + ux * R + px * tw * 0.4 * s, cy + uy * R + py * tw * 0.4 * s) for s in (-1, 1)]
        d.polygon(pts, fill=INK)
    d.ellipse((cx - body, cy - body, cx + body, cy + body), fill=INK)
    d.ellipse((cx - hole, cy - hole, cx + hole, cy + hole), fill=(0, 0, 0, 0))
    return im.resize((size, size), Image.LANCZOS)


def power_icon(size=64):
    """The usual power picture (circle with a line at the top), for the Power key."""
    S = size * 3
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c, r, w = S / 2, S * 0.36, max(3, int(S * 0.11))
    d.arc((c - r, c - r + S * .04, c + r, c + r + S * .04), -60, 240, fill=INK, width=w)
    d.line((c, S * 0.08, c, S * 0.48), fill=INK, width=w)
    return im.resize((size, size), Image.LANCZOS)


def close_icon(size=64):
    """A window's close button: a red square with a white X, for the Close key."""
    S = size * 3
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    m, w = S * 0.08, max(3, int(S * 0.11))
    d.rounded_rectangle((m, m, S - m, S - m), radius=S * 0.12, fill=(220, 40, 40, 255))
    a, b = S * 0.3, S * 0.7
    d.line((a, a, b, b), fill="white", width=w)
    d.line((a, b, b, a), fill="white", width=w)
    return im.resize((size, size), Image.LANCZOS)


def small_icon(name, size=64):
    return {"gear": gear_icon, "power": power_icon, "close": close_icon}[name](size)


def mouse_icon(kind, size=64):
    S = size * 3  # draw big, shrink for smooth edges
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    w = max(3, S // 28)
    held = kind in ("dup", "ddown", "dleft", "dright", "dspin")
    base = kind[1:] if held else kind
    cx, cy = S / 2, S / 2

    if base in ("spin",):
        # pointer arrow with a red circling arrow around it
        r = S * 0.36
        d.arc((cx - r, cy - r, cx + r, cy + r), 200, 520, fill=RED, width=w)
        _arrow(d, cx + r * 0.94, cy - r * 0.34, cx + r * 0.75, cy - r * 0.7, w, RED)
        p = [(cx - S * .12, cy - S * .2), (cx - S * .12, cy + S * .16), (cx - S * .03, cy + S * .07),
             (cx + S * .04, cy + S * .21), (cx + S * .09, cy + S * .18), (cx + S * .02, cy + S * .05),
             (cx + S * .13, cy + S * .04)]
        d.polygon(p, fill=INK)
        if held:  # the old drag spin had a dot
            d.ellipse((cx + S * .2, cy + S * .17, cx + S * .3, cy + S * .27), fill=INK)
    elif base in ("up", "down", "left", "right"):
        W, H = S * 0.36, S * 0.56
        off = {"up": (0, S * .12), "down": (0, -S * .12), "left": (S * .12, 0), "right": (-S * .12, 0)}[base]
        mx, my = cx + off[0], cy + off[1]
        _mouse(d, mx, my, W, H, held, w)
        if base in ("left", "right"):
            sgn = -1 if base == "left" else 1
            x0 = mx + sgn * (W / 2 + S * .04)
            _arrow(d, x0, my + H * .12, x0 + sgn * S * .2, my + H * .12, w)
            for k in (-1, 1):  # motion lines
                d.line((x0, my + H * .12 + k * S * .07, x0 + sgn * S * .1, my + H * .12 + k * S * .07), fill=INK, width=w // 2 + 1)
        else:
            sgn = -1 if base == "up" else 1
            y0 = my + sgn * (H / 2 + S * .03)
            _arrow(d, mx, y0, mx, y0 + sgn * S * .17, w)
            for k in (-1, 1):
                d.line((mx + k * S * .08, y0, mx + k * S * .08, y0 + sgn * S * .09), fill=INK, width=w // 2 + 1)
    else:
        W, H = S * 0.46, S * 0.74
        _mouse(d, cx, cy, W, H, held=base in ("hold", "letgo"), w=w)
        by = cy + H * 0.16
        if base == "click":
            d.line((cx - W * .24, by, cx - W * .05, by + W * .2, cx + W * .26, by - W * .2), fill=INK, width=w + 2, joint="curve")
        elif base == "double":
            pts = [(cx - W * .3, by - W * .15), (cx - W * .15, by + W * .18), (cx, by - W * .15),
                   (cx + W * .15, by + W * .18), (cx + W * .3, by - W * .15)]
            d.line(pts, fill=INK, width=w + 1, joint="curve")
        elif base == "hold":
            _arrow(d, cx, by - W * .25, cx, by + W * .22, w + 1)
        elif base == "letgo":
            _arrow(d, cx, by + W * .22, cx, by - W * .25, w + 1)
    return img.resize((size, size), Image.LANCZOS)
