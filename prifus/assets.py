import ctypes
import struct
import sys
import tkinter as tk
import zlib
from functools import cache, lru_cache
from math import exp
from pathlib import Path

from .palette import colors, blend, channels, hsl, scale


ASSETS = Path(__file__).with_name("assets")
APP_ICON = ASSETS / "icons" / "prifus.ico"

# Pixel sizes keep Canvas and ttk text aligned at the same Windows scaling.
# PrifusTable scales Montserrat SemiBold by 15/16 on both axes (tools/build_table_font.py).
TABLE_FONT = ("PrifusTable", -16)
ITEM_FONT = ("Montserrat SemiBold", -16)
PRICE_FONT = ("Montserrat SemiBold", -16)
CAPTION_FONT = ("Montserrat Medium", -15)
NOTE_FONT = ("Montserrat Medium", -13)


@cache
def register_fonts():
    if sys.platform != "win32":
        return
    add_font = ctypes.windll.gdi32.AddFontResourceExW
    add_font.argtypes = (ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p)
    for path in sorted((ASSETS / "fonts").glob("*.ttf")):
        add_font(str(path.resolve()), 0x10, None)  # FR_PRIVATE


def tinted_icon(root, source, color, *, interior=None, outline=None):
    # Recover alpha from two composites so the original antialiasing is preserved.
    width, height = source.width(), source.height()
    layers = []
    for background in (colors.TEXT, scale(colors.SUNKEN, 0)):
        layer = tk.PhotoImage(master=root, width=width, height=height)
        layer.put(background, to=(0, 0, width, height))
        root.tk.call(layer, "copy", source, "-compositingrule", "overlay")
        layers.append(layer)
    light, dark = layers
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            pixel = channels(color)
            if interior:
                # Remap only the light fill, including its blend with the dark outline.
                edge, fill = interior
                original = source.get(x, y)
                weight = max(0, min(1, (original[0] - edge) / (fill[0] - edge)))
                if outline:
                    pixel = bytes(round(a + weight * (b - a)) for a, b in zip(channels(outline), pixel))
                else:
                    pixel = bytes(max(0, min(255, round(c + weight * (new - old))))
                                  for c, new, old in zip(original, pixel, fill))
            rows.extend(pixel)
            rows.append(255 - light.get(x, y)[0] + dark.get(x, y)[0])
    return rgba_image(root, width, height, rows)


def clipboard_icon(master):
    size = 14
    rows = bytearray()
    back = channels(blend(colors.SUNKEN, colors.MUTED, 0.68))
    front = channels(blend(colors.SUNKEN, colors.TEXT, 0.82))
    for y in range(size):
        rows.append(0)
        for x in range(size):
            front_sheet = 2 <= x <= 8 and 5 <= y <= 12
            back_sheet = 5 <= x <= 12 and 2 <= y <= 11 and not front_sheet
            if front_sheet:
                rows.extend(front)
                rows.append(255)
            elif back_sheet:
                rows.extend(back)
                rows.append(255)
            else:
                rows.extend((0, 0, 0, 0))
    return rgba_image(master, size, size, rows)


def load_icons(root):
    icons = {
        name: tk.PhotoImage(master=root, file=ASSETS / "icons" / f"{name}.png")
        for name in (
            "recette", "craft", "kamas", "kamas-compact", "parametres", "lecture",
            "epingle", "reduire", "agrandir", "restaurer", "fermer", "recherche", "prifus", "epingle-active",
        )
    }
    icons["copier"] = clipboard_icon(root)
    # Original PNG outline red level and interior RGB.
    for name, interior in (
        ("recette", (61, (158, 152, 152))),
        ("craft", (40, (157, 150, 151))),
    ):
        icons[name] = tinted_icon(root, icons[name], colors.DIM, interior=interior)
    icons["parametres"] = tinted_icon(
        root, icons["parametres"], colors.GEAR, interior=(44, (188, 188, 188)), outline=colors.GEAR_SHADOW,
    )
    icons["recherche"] = tinted_icon(root, icons["recherche"], colors.MUTED)
    for name in ("epingle", "reduire", "agrandir", "restaurer", "fermer"):
        icons[name] = tinted_icon(root, icons[name], colors.WINDOW_ICON)
    icons["epingle-active"] = tinted_icon(root, icons["epingle-active"], colors.GOLD)
    return icons


@cache
def corner_coverages(radius):
    # Sample sixteen points per pixel to preserve partial coverage along the arc.
    offsets = (.125, .375, .625, .875)
    return tuple(
        tuple(
            round(255 * sum(
                (radius - x - dx) ** 2 + (radius - y - dy) ** 2 <= radius ** 2
                for dy in offsets for dx in offsets
            ) / 16)
            for x in range(radius)
        )
        for y in range(radius)
    )


def rgba_image(master, width, height, rows):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
    return tk.PhotoImage(master=master, data=data, format="png")


def rounded_image(master, width, height, radius, fill, *, bottom=None, cutout=False):
    radius = min(radius, width // 2, height // 2)
    corners = corner_coverages(radius)
    rows = bytearray()
    for y in range(height):
        color = blend(fill, bottom, y / max(1, height - 1)) if bottom else fill
        rgb = bytes.fromhex(color[1:])
        distance = min(y, height - 1 - y)
        side = corners[distance] if distance < radius else ()
        if cutout:
            side = tuple(255 - opacity for opacity in side)
        rows.append(0)  # PNG filter: none
        rows.extend(b"".join(rgb + bytes((opacity,)) for opacity in side))
        rows.extend((rgb + (b"\x00" if cutout else b"\xff")) * (width - 2 * len(side)))
        rows.extend(b"".join(rgb + bytes((opacity,)) for opacity in reversed(side)))

    return rgba_image(master, width, height, rows)


def round_icon(image, radius=4):
    width, height = image.width(), image.height()
    radius = min(radius, width // 2, height // 2)
    for y in range(radius):
        for x in range(radius):
            if (radius - x - .5) ** 2 + (radius - y - .5) ** 2 > radius ** 2:
                for column, row in ((x, y), (width - 1 - x, y), (x, height - 1 - y), (width - 1 - x, height - 1 - y)):
                    image.transparency_set(column, row, True)
    return image


@lru_cache(maxsize=256)
def intensity_scale(level):
    return bytes(round(level * x / 255) for x in range(256))


@lru_cache(maxsize=6)
def item_intensities(width, height):
    # Elliptical glow anchored at the bottom left, fading to zero at both far edges.
    def falloff(distance, decay):
        edge = exp(-decay)
        return (exp(-decay * distance ** 2) - edge) / (1 - edge)

    horizontal = bytes(round(255 * falloff(x / (width - 1), 3.2)) for x in range(width))
    data = bytearray()
    for y in range(height):
        intensity = 255 * falloff(1 - y / (height - 1), 6)
        data.extend(horizontal.translate(intensity_scale(round(intensity))))
    return bytes(data)


@lru_cache(maxsize=16)
def item_palette(base, light):
    shades = (channels(blend(base, light, i / 255)) for i in range(256))
    return tuple(map(bytes, zip(*shades)))


def item_gradient(master, width, height):
    intensity = item_intensities(width, height)
    palette = item_palette(colors.ITEM_BASE, colors.ITEM_LIGHT)
    pixels = bytearray(3 * len(intensity))
    for channel, values in enumerate(palette):
        pixels[channel::3] = intensity.translate(values)
    data = f"P6 {width} {height} 255\n".encode() + pixels
    return tk.PhotoImage(master=master, data=data, format="PPM")


@cache
def star_coverage(size):
    # Round the five tips by expanding the inset polygon with a circular brush.
    # Work in the same coordinates for both the catalogue and the item heading.
    points = [(11, 3), (13.3, 8), (18.5, 8), (14.6, 12), (15.5, 17),
              (11, 14.6), (6.5, 17), (7.4, 12), (3.5, 8), (8.7, 8)]
    edges = list(zip(points, points[1:] + points[:1]))
    zoom = size * 4 / 22

    def coverage(x, y):
        inside = False
        distance = 1000
        for (a, b), (c, d) in edges:
            if (b > y) != (d > y) and x < a + (y - b) * (c - a) / (d - b):
                inside = not inside
            dx, dy = c - a, d - b
            t = max(0, min(1, ((x - a) * dx + (y - b) * dy) / (dx * dx + dy * dy)))
            distance = min(distance, (x - a - t * dx)**2 + (y - b - t * dy)**2)
        return 2 if inside or distance <= 1.65**2 else 1 if distance <= 2.5**2 else 0

    # Mirror the left half and extend only the outline downwards for the shadow.
    width = size * 4
    mask = []
    for y in range(width):
        half = [coverage((x + .5) / zoom, (y + .5) / zoom) for x in range(width // 2)]
        mask.append(half + half[::-1])

    pixels = []
    for y in range(0, width, 4):
        for x in range(0, width, 4):
            face = shadow = 0
            for j in range(y, y + 4):
                for i in range(x, x + 4):
                    if mask[j][i] == 2:
                        face += 1
                    elif mask[j][i] or mask[max(0, j - round(2 * zoom))][i]:
                        shadow += 1
            pixels.append((face, shadow))

    return tuple(pixels)


def favorite_stars(master, size=22):
    pixels = star_coverage(size)

    def render(color, opacity):
        rows = bytearray()
        for index, (face, shadow) in enumerate(pixels):
            if index % size == 0:
                rows.append(0)
            alpha = face + shadow * opacity
            rows.extend(round(channel * face / alpha) if alpha else 0 for channel in color)
            rows.append(round(255 * alpha / 16))
        return rgba_image(master, size, size, rows)

    return (render(channels(colors.STAR), .12), render(channels(scale(colors.STAR, 1.2)), .18),
            render(channels(colors.GOLD), .35))


def checkbox_images(master):
    # Recover the tick coverage from the original artwork, independently of its tint.
    source = tk.PhotoImage(master=master, file=ASSETS / "icons" / "case-cochee.png")
    low, high = source.get(2, 9)[0], source.get(4, 9)[0]
    mask = [(source.get(x, y)[0] - low) / (high - low)
            for y in range(3, 15) for x in range(3, 15)]

    def render(edge, tick, checked):
        image = rounded_image(master, 18, 18, 4, edge)
        image.put(colors.SUNKEN, to=(2, 2, 16, 16))
        if checked:
            pixels = [blend(colors.SUNKEN, tick, max(0, min(1, alpha))) for alpha in mask]
            image.put([pixels[i:i + 12] for i in range(0, len(pixels), 12)], to=(3, 3))
        return image

    return tuple(render(edge, tick, checked)
                 for edge, tick in ((colors.DIM, colors.GOLD), (scale(colors.DIM, .7), hsl(colors.GOLD, .7, .7)), (colors.CHECK_FOCUS, colors.GOLD))
                 for checked in (False, True))


@cache
def swatch_coverage():
    """Count 6×6 subpixels per region once for all theme circles."""
    result = []
    for y in range(42):
        for x in range(42):
            counts = [0] * 6  # header, dark, base, accent, outline, selection ring
            for j in range(6):
                dy = y - 21 + (j + .5) / 6
                for i in range(6):
                    dx = x - 21 + (i + .5) / 6
                    radius = (dx * dx + dy * dy) ** .5
                    if 19 <= radius < 21:
                        counts[5] += 1
                    elif radius < 7.5:
                        counts[3] += 1
                    elif radius < 17.5:
                        diagonal = .8660254 * dx + .5 * abs(dy)
                        if radius < 8.5 or radius >= 16.5 or abs(diagonal) < .5 or (dx > 0 and abs(dy) < .5):
                            counts[4] += 1
                        elif diagonal < 0:
                            counts[1] += 1
                        else:
                            counts[0 if dy < 0 else 2] += 1
            result.append(tuple(counts))
    return result


@cache
def swatch_pixels(palette, selected):
    fills = [channels(color) for color in palette[:4]]
    fills.extend((bytes(3), fills[3]))
    rows = bytearray()
    for index, counts in enumerate(swatch_coverage()):
        if index % 42 == 0:
            rows.append(0)
        if not selected:
            counts = counts[:5]
        total = sum(counts)
        if not total:
            rows.extend(bytes(4))
            continue
        for channel in range(3):
            rows.append(round(sum(n * rgb[channel] for n, rgb in zip(counts, fills)) / total))
        rows.append(round(total * 255 / 36))
    return bytes(rows)
