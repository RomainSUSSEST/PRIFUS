import tkinter as tk
from functools import lru_cache
from math import exp
from tkinter import font, ttk

from .motion import animate, finish_dialog, reveal_from
from .assets import corner_coverages, rgba_image, rounded_image
from .palette import colors, blend, channels, scale


def banner_font(parent):
    return font.Font(root=parent, family="Montserrat ExtraBold", size=-22)


def banner_title(canvas, x, y, title, typeface, anchor="center"):
    layers = []
    for dx, dy, color in ((1, 1, "#301c20"), (0, 1, "#301c20"), (0, 0, "#ffffff")):
        item = canvas.create_text(x + dx, y + dy, text=title, font=typeface, fill=color, anchor=anchor)
        layers.append((item, dx, dy))
    return layers


@lru_cache(maxsize=24)
def header_ramp(stops):
    # Sample each theme once. The second half mirrors the first.
    ramp = []
    index = 0
    for step in range(1025):
        position = step / 2048
        while position > stops[index + 1][0]:
            index += 1
        left, start = stops[index]
        right, end = stops[index + 1]
        ramp.append(channels(blend(start, end, (position - left) / (right - left))))
    return ramp


def header_gradient(master, width, height):
    half = (width + 1) // 2
    indices = [round(x * 2048 / (width - 1)) for x in range(half)]

    def row(stops):
        ramp = header_ramp(stops)
        pixels = [ramp[i] for i in indices]
        return b"".join(pixels + pixels[:width // 2][::-1])

    data = f"P6 {width} {height} 255\n".encode()
    data += row(colors.HEADER_TOP) + row(colors.HEADER_STOPS) * (height - 2) + row(colors.HEADER_BOTTOM)
    return tk.PhotoImage(master=master, data=data, format="PPM")


def rounded_box(canvas, left, top, right, bottom, radius=3, **options):
    options.setdefault("outline", "")
    return canvas.create_polygon(*box_points(left, top, right, bottom, radius),
                                 smooth=True, splinesteps=8, **options)


def box_points(left, top, right, bottom, radius):
    radius = max(0, min(radius, (right - left) / 2, (bottom - top) / 2))
    return (
        left, top + radius, left, top + radius, left, top, left + radius, top,
        left + radius, top, right - radius, top, right - radius, top, right, top,
        right, top + radius, right, top + radius, right, bottom - radius, right, bottom - radius,
        right, bottom, right - radius, bottom, right - radius, bottom,
        left + radius, bottom, left + radius, bottom, left, bottom, left, bottom - radius,
        left, bottom - radius,
    )


def tracked_width(typeface, text, spacing):
    return sum(typeface.measure(letter) for letter in text) + max(0, len(text) - 1) * spacing


def tracked_text(canvas, x, y, text, typeface, spacing, color):
    for letter in text:
        canvas.create_text(x, y, text=letter, font=typeface, anchor="w", fill=color)
        x += typeface.measure(letter) + spacing


def button_face(master, width, height, state, palette, *, highlight, inset):
    top, middle, bottom, _ = palette
    radius = min(3, width // 2, height // 2)
    corners = corner_coverages(radius)
    rows = bytearray()
    for y in range(height):
        position = 2 * y / max(1, height - 1)
        color = blend(top, middle, position) if position <= 1 else blend(middle, bottom, position - 1)
        if y < 3 and state == "pressed":
            color = blend(color, inset, (.18, .09, .04)[y])
        elif y < 2 and state in ("normal", "hover"):
            color = blend(color, highlight, (.12, .05)[y])
        rgb = bytes.fromhex(color[1:])
        shades = [bytes(max(0, min(255, channel + variation)) for channel in rgb) for variation in (-1, 0, 1)]
        distance = min(y, height - 1 - y)
        corner = corners[distance] if distance < radius else ()
        opacity = bytes(corner) + b"\xff" * (width - 2 * len(corner)) + bytes(corner[::-1])
        rows.append(0)
        for x, alpha in enumerate(opacity):
            # Fixed one-level grain keeps the matte texture stable across states and repaints.
            grain = ((x * 37 + y * 17) ^ (x * y * 11)) % 3
            rows.extend(shades[grain])
            rows.append(alpha)
    return rgba_image(master, width, height, rows)


class GameButton(tk.Canvas):
    def __init__(self, parent, text, command, *, primary=False, image=None, background=None,
                 width=None, flat=False, icon_offset=0, padding=16):
        if width is None:
            width = image.width() + 13 if image else 32
        super().__init__(parent, width=width, height=35 if flat else 32, background=background or colors.SURFACE,
                         borderwidth=0, highlightthickness=0, takefocus=True)
        self.command = command
        self.primary = primary
        self.image = image
        self.flat = flat
        self.icon_offset = icon_offset
        self.padding = padding
        self.font = font.Font(root=parent, family="Montserrat ExtraBold" if flat else "Montserrat Bold",
                              size=-11 if flat else -12)
        self.enabled = True
        self.hover = False
        self.pressed = False
        self.surface_key = None
        self.backdrop = None
        self.set_label(text)
        self.drawn_size = None
        self.bind("<Configure>", self.draw)
        self.bind("<FocusIn>", self.draw)
        self.bind("<FocusOut>", self.draw)
        self.bind("<Enter>", self.enter)
        self.bind("<Leave>", self.leave)
        self.bind("<ButtonPress-1>", self.press)
        self.bind("<ButtonRelease-1>", self.release)
        self.bind("<Return>", self.keyboard)
        self.bind("<space>", self.keyboard)

    def refresh_colors(self, background=None):
        self.configure(background=background or colors.SURFACE)
        self.surface_key = None
        self.draw()

    def set_label(self, text, *, primary=None):
        self.text = text.upper()
        if primary is not None:
            self.primary = primary
        if not self.flat:
            self.icon_space = self.image.width() + (8 if self.text else 0) if self.image else 0
            self.configure(width=max(155, self.icon_space + self.font.measure(self.text) + 2 * self.padding),
                           height=37)
        self.draw()

    def set_enabled(self, enabled):
        self.enabled = enabled
        if not enabled:
            self.pressed = False
        self.configure(cursor="hand2" if enabled else "", takefocus=enabled)
        self.draw()

    def enter(self, _event):
        self.hover = True
        self.configure(cursor="hand2" if self.enabled else "")
        self.draw()

    def leave(self, _event):
        self.hover = False
        self.draw()

    def press(self, _event):
        if self.enabled:
            self.pressed = True
            self.focus_set()
            self.draw()

    def release(self, event):
        pressed = self.pressed
        self.pressed = False
        self.draw()
        if pressed and 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            return self.invoke()

    def keyboard(self, _event):
        self.invoke()
        return "break"

    def invoke(self):
        if self.enabled:
            return self.command()

    def draw_button(self, width, height):
        if not self.enabled:
            state = "disabled"
        elif self.pressed and self.hover:
            state = "pressed"
        else:
            state = "hover" if self.hover else "normal"
        focused = self.enabled and state == "normal" and self.focus_get() == self
        background = self.cget("background")
        surface_key = width, height, self.primary, state, focused, background
        palette = (colors.PRIMARY_BUTTON_COLORS if self.primary else colors.GRAY_BUTTON_COLORS)[state]
        _, mid, bottom, edge = palette
        if self.surface_key != surface_key:
            inset = scale(bottom, .7)
            highlight = edge
            shadow = blend(background, scale(colors.SUNKEN, .5),
                           .38 if state == "pressed" else .56)
            self.shadow = rounded_image(self, width, height - 2, 5, shadow)
            edge_bottom = scale(bottom, .80 if self.primary else .91)
            self.edge = rounded_image(self, width - 2, height - 3, 4, edge, bottom=edge_bottom)
            self.face = button_face(self, width - 4, height - 5, state, palette, highlight=highlight, inset=inset)
            self.halo = None
            if state == "hover" or focused:
                light = blend(background, colors.PRIMARY if self.primary else colors.TEXT,
                              .16 if state == "hover" else .10)
                self.halo = rounded_image(self, width, height - 1, 5, light)
            self.surface_key = surface_key
        top = 2 if state == "pressed" else 1
        if self.halo is not None:
            self.create_image(0, 0, image=self.halo, anchor="nw")
        self.create_image(0, 2, image=self.shadow, anchor="nw")
        self.create_image(1, top, image=self.edge, anchor="nw")
        self.create_image(2, top + 1, image=self.face, anchor="nw")

        x, y = (width + self.icon_space) // 2, top + (height - 3) // 2
        if self.image:
            icon_left = (width - self.font.measure(self.text) - self.icon_space) // 2
            self.create_image(icon_left, y + self.icon_offset, image=self.image, anchor="w")
        outline = scale(mid, .60)
        shadow = scale(mid, .4)
        text_options = {"text": self.text, "font": self.font}
        self.create_text(x, y + 2, fill=shadow, **text_options)
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            self.create_text(x + dx, y + dy, fill=outline, **text_options)
        self.create_text(x, y, fill=colors.TEXT if self.enabled else colors.DIM, **text_options)

    def draw(self, _event=None):
        width, height = self.winfo_width(), self.winfo_height()
        if (_event and _event.type == tk.EventType.Configure
                and self.drawn_size == (width, height)):
            return
        self.drawn_size = width, height
        self.delete("all")
        if width < 7 or height < 7:
            return
        if self.backdrop is not None:
            image, x, y = self.backdrop
            self.create_image(-x, -y, anchor="nw", image=image)
        if not self.flat:
            self.draw_button(width, height)
            return
        down = self.enabled and self.pressed and self.hover
        offset = 2 if down else 0
        if self.enabled and (self.hover or self.focus_get() == self):
            background = self.cget("background")
            if self.backdrop is not None:
                rgb = image.get(x + width // 2, y + height // 2)
                background = "#%02x%02x%02x" % rgb
            fill = scale(background, 1.4 if down else 1.2)
            surface_key = width, height, fill
            if self.surface_key != surface_key:
                self.face = rounded_image(self, width - 4, height - 6, 5, fill)
                self.surface_key = surface_key
            self.create_image(2, 3, anchor="nw", image=self.face)
        middle = height // 2 + offset
        label_width = tracked_width(self.font, self.text, 0)
        x = (width - label_width) / 2
        if self.image:
            image_width = self.image.width()
            gap = 7 if self.text else 0
            x -= (image_width + gap) / 2
            self.create_image(x, middle + self.icon_offset, anchor="w", image=self.image)
            x += image_width + gap
        tracked_text(self, x, middle + 1, self.text, self.font, 0, colors.SUNKEN)
        tracked_text(self, x, middle, self.text, self.font, 0, colors.TEXT if self.enabled else colors.DIM)


class TableCheckbutton(ttk.Checkbutton):
    def __init__(self, parent, *, surface=False, style=None, **options):
        self.base_style = style or ("Surface.TCheckbutton" if surface else "TableRow.TCheckbutton")
        super().__init__(parent, style=self.base_style, cursor="hand2", **options)
        self.bind("<ButtonPress-1>", lambda _: self.configure(style="Pointer." + self.base_style))
        self.bind("<FocusOut>", self.show_keyboard_focus)
        self.bind("<KeyPress>", self.show_keyboard_focus)

    def show_keyboard_focus(self, _event):
        self.configure(style=self.base_style)


TAB_SPACING = 1.65


@lru_cache(maxsize=32)
def tab_glow(line, fraction, broad, narrow, tint):
    # Four standard deviations cover all visible contributions.
    gains = [(broad * exp(-.5 * ((x - fraction) / 23) ** 2),
              narrow * exp(-.5 * ((x - fraction) / 10) ** 2)) for x in range(-92, 93)]
    rows = []
    for y in range(line):
        wide = exp(-(line - 1 - y) / 11)
        tight = exp(-(line - 1 - y) / 4)
        rows.append(bytes(round((a * wide + b * tight) * channel)
                          for a, b in gains for channel in tint))
    return rows


def tab_strip(master, width, height, slots):
    line = height - 3  # The underline overlaps the bottom separator.
    glow_rows = [
        bytearray(bytes.fromhex(blend(colors.TAB_BACKGROUND, colors.TAB_BOTTOM, y / (line - 1))[1:]) * width)
        for y in range(line)
    ]
    rows = glow_rows + [bytearray(channels(colors.TAB_BOTTOM) * width) for _ in range(2)]
    rows.append(bytearray(channels(colors.BORDER) * width))

    for state, left, right in slots:
        start, stop = round(left), round(right) - 1
        center = (start + stop - 1) / 2
        if state in colors.TAB_GLOWS:
            # Reuse the same gradient when switching tabs or hovering.
            origin = round(center) - 92
            first, last = max(0, -origin), min(185, width - origin)
            if first < last:
                region = slice((origin + first) * 3, (origin + last) * 3)
                for row, glow in zip(glow_rows, tab_glow(line, center - round(center), *colors.TAB_GLOWS[state])):
                    # Channel sums fit in one byte, so adding packed rows
                    # produces the same RGB values without per-pixel Tk work.
                    base = int.from_bytes(row[region], "little")
                    gain = int.from_bytes(glow[first * 3:last * 3], "little")
                    row[region] = (base + gain).to_bytes((last - first) * 3, "little")

        middle, ends = colors.TAB_UNDERLINES[state]
        half_width = max(1, (stop - start - 1) // 2)
        for x in range(max(0, start), min(width, stop)):
            ratio = 1 - min(x - start, stop - 1 - x) / half_width
            rgb = bytes.fromhex(blend(middle, ends, ratio)[1:])
            pixel = slice(x * 3, x * 3 + 3)
            rows[line + 1][pixel] = rgb
            rows[line + 2][pixel] = channels(colors.TAB_INACTIVE_EDGE) if state == "inactive" else rgb

    header = f"P6\n{width} {height}\n255\n".encode("ascii")
    return tk.PhotoImage(master=master, data=header + b"".join(rows), format="ppm")


class Tabs(tk.Canvas):
    def __init__(self, parent, labels, select):
        super().__init__(parent, height=44, background=colors.TAB_BACKGROUND, borderwidth=0, highlightthickness=0, takefocus=True)
        self.labels = tuple(labels)
        self.select = select
        self.active = self.labels[0]
        self.hover = None
        self.font = font.Font(root=parent, family="Montserrat Medium", size=-14)
        self.widths = [tracked_width(self.font, label.upper(), TAB_SPACING) + 52 for label in self.labels]
        self.strips = {}
        self.strip_width = 0
        self.surface_key = None
        self.bind("<Configure>", self.draw)
        self.bind("<Motion>", self.move)
        self.bind("<Leave>", self.leave)
        self.bind("<Button-1>", self.click)
        self.bind("<Left>", lambda _: self.step(-1))
        self.bind("<Right>", lambda _: self.step(1))

    def refresh_colors(self):
        self.configure(background=colors.TAB_BACKGROUND)
        self.strips.clear()
        self.surface_key = None
        self.draw()

    def set_active(self, label):
        self.active = label
        self.draw()

    def slots(self):
        left = self.winfo_width() // 2 - sum(self.widths) / 2
        for label, width in zip(self.labels, self.widths):
            yield label, left, left + width
            left += width

    def at(self, x):
        return next((label for label, left, right in self.slots() if left <= x < right), None)

    def move(self, event):
        hover = self.at(event.x)
        if hover == self.hover:
            return
        self.hover = hover
        self.draw()

    def leave(self, _event):
        self.hover = None
        self.draw()

    def click(self, event):
        label = self.at(event.x)
        if label:
            self.focus_set()
            self.select(label)

    def step(self, delta):
        self.select(self.labels[(self.labels.index(self.active) + delta) % len(self.labels)])
        return "break"

    def draw(self, _event=None):
        width, height = self.winfo_width(), self.winfo_height()
        if width < 5 or height < 5:
            return
        hover = self.hover if self.hover != self.active else None
        key = width, height, self.active, hover
        if key == self.surface_key:
            return
        self.configure(cursor="hand2" if hover else "")
        # Tab widths are fixed. Move the entire group and clip the background
        # at the canvas edges instead of rebuilding each glyph during sizing.
        if (self.surface_key and self.surface_key[1:] == key[1:]
                and width <= self.strip_width):
            tk.Canvas.move(self, "all", width // 2 - self.surface_key[0] // 2, 0)
            self.surface_key = key
            return
        if width > self.strip_width:
            self.strip_width = width + 512
            self.strips.clear()
        offset = self.strip_width // 2 - width // 2
        slots = []
        for label, left, right in self.slots():
            state = "active" if label == self.active else "hover" if label == hover else "inactive"
            slots.append((state, left, right))
        strip_key = height, self.active, hover
        if strip_key not in self.strips:
            centered = [(state, left + offset, right + offset) for state, left, right in slots]
            self.strips[strip_key] = tab_strip(self, self.strip_width, height, centered)
        self.strip = self.strips[strip_key]
        self.surface_key = key
        self.delete("all")
        self.create_image(-offset, 0, anchor="nw", image=self.strip)
        for label, (state, left, _) in zip(self.labels, slots):
            tracked_text(self, left + 26, (height - 2) // 2, label.upper(), self.font, TAB_SPACING, colors.TAB_TEXT[state])


class SearchBox(tk.Canvas):
    def __init__(self, parent, variable, icon, *, width=282):
        super().__init__(parent, width=width, height=34, background=colors.SURFACE, borderwidth=0, highlightthickness=0)
        self.variable = variable
        self.icon = icon
        self.hover = False
        self.entry = tk.Entry(
            self, textvariable=variable, background=colors.SUNKEN, foreground=colors.TEXT, insertbackground=colors.TEXT,
            relief="flat", borderwidth=0, highlightthickness=0,
            font="TkDefaultFont",
        )
        self.entry.place(x=31, y=4, relwidth=1, width=-60, height=26)
        self.placeholder = tk.Label(
            self, text="Rechercher...", background=colors.SUNKEN, foreground=colors.MUTED, borderwidth=0, anchor="w",
        )
        self.placeholder.bind("<Button-1>", lambda _: self.entry.focus_set())
        self.entry.bind("<FocusIn>", self.draw)
        self.entry.bind("<FocusOut>", self.draw)
        self.entry.bind("<Escape>", lambda _: self.clear())
        self.bind("<Configure>", self.draw)
        self.bind("<Button-1>", self.click)
        self.bind("<Motion>", self.update_cursor)
        self.bind("<Enter>", lambda _: self.set_hover(True))
        self.bind("<Leave>", lambda _: self.set_hover(False))
        trace = self.variable.trace_add("write", self.draw)
        self.bind("<Destroy>", lambda _: self.variable.trace_remove("write", trace))

    def refresh_colors(self):
        self.configure(background=colors.SURFACE)
        self.entry.configure(background=colors.SUNKEN)
        self.placeholder.configure(background=colors.SUNKEN, foreground=colors.MUTED)
        self.draw()

    def set_hover(self, hover):
        self.hover = hover
        self.draw()

    def clear(self):
        self.variable.set("")
        self.entry.focus_set()
        return "break"

    def update_cursor(self, event):
        clear = self.variable.get() and event.x >= self.winfo_width() - 28
        self.configure(cursor="hand2" if clear else "")

    def click(self, event):
        if self.variable.get() and event.x >= self.winfo_width() - 28:
            return self.clear()
        self.entry.focus_set()

    def draw(self, *_):
        self.delete("all")
        width, height = self.winfo_width(), self.winfo_height()
        if width < 5 or height < 5:
            return
        focused = self.focus_get() == self.entry
        edge = colors.FOCUS if focused else scale(colors.BORDER, 1.2) if self.hover else colors.BORDER
        if not self.variable.get():
            self.configure(cursor="")
        self.rim = rounded_image(self, width - 2, height - 2, 4, edge)
        self.field = rounded_image(self, width - 4, height - 4, 3, colors.SUNKEN)
        self.create_image(1, 1, anchor="nw", image=self.rim)
        self.create_image(2, 2, anchor="nw", image=self.field)
        self.create_image(18, height // 2, image=self.icon)
        if self.variable.get():
            x = width - 16
            self.create_line(x - 4, 13, x + 4, 21, fill=colors.MUTED, width=1.5)
            self.create_line(x + 4, 13, x - 4, 21, fill=colors.MUTED, width=1.5)
        if not focused and not self.variable.get():
            self.placeholder.place(x=31, y=4, height=26)
        else:
            self.placeholder.place_forget()


class DialogHeader(tk.Canvas):
    def __init__(self, parent, title, *, radius=0, item_header=False):
        self.item_header = item_header
        self.radius = radius
        self.title = title
        self.typeface = banner_font(parent)
        super().__init__(parent, width=self.typeface.measure(title) + 32, height=46,
                         background=colors.WINE, borderwidth=0, highlightthickness=0)
        self.bind("<Configure>", self.draw)

    def draw(self, _event=None):
        width, height = self.winfo_width(), self.winfo_height()
        if width < 2 or height < 3:
            return
        self.delete("all")
        if self.item_header:
            self.gradient = tk.PhotoImage(master=self, width=width, height=height)
            self.gradient.put(colors.ITEM_HEADER, to=(0, 0, width, height))
        else:
            self.gradient = header_gradient(self, width, height)
        self.create_image(0, 0, image=self.gradient, anchor="nw")
        banner_title(self, width / 2, height / 2, self.title, self.typeface)
        if self.radius:
            # Clip only the top corners, keeping the gradient visible beneath the mask.
            mask = rounded_image(self, width, height, self.radius, colors.SUNKEN, cutout=True)
            self.mask = tk.PhotoImage(master=self)
            self.tk.call(self.mask, "copy", mask, "-from", 0, 0, width, self.radius)
            self.create_image(0, 0, image=self.mask, anchor="nw")


class InlineDialog(tk.Frame):
    def __init__(self, root, title, *, on_dismiss=None, item_header=False):
        super().__init__(root, background=colors.SUNKEN, borderwidth=0, highlightthickness=0)
        self.root = root
        self.on_dismiss = on_dismiss
        self.before_close = None
        self.foreground_motion = False
        self.panel = ttk.Frame(self, style="Surface.TFrame")
        self.panel.place(relx=.5, rely=.5, anchor="center")
        self.header = DialogHeader(self.panel, title, radius=10, item_header=item_header)
        self.header.pack(fill="x")
        self.body = ttk.Frame(self.panel, style="Surface.TFrame", padding=(14, 12))
        self.body.pack(fill="both")
        ttk.Separator(self.panel).pack(fill="x")
        self.actions = ttk.Frame(self.panel, style="Surface.TFrame", padding=(14, 9))
        self.actions.pack(fill="x")
        self.corners = []
        radius = self.header.radius
        for anchor in ("sw", "se"):
            corner = tk.Canvas(self.panel, width=radius, height=radius, highlightthickness=0)
            corner.place(relx=int(anchor == "se"), rely=1, anchor=anchor)
            self.corners.append(corner)
        self.refresh_colors()

    def refresh_colors(self):
        self.configure(background=colors.SUNKEN)
        self.header.draw()
        radius = self.header.radius
        self.corner_mask = rounded_image(self, 2 * radius, 2 * radius, radius, colors.SUNKEN, cutout=True)
        for x, corner in enumerate(self.corners):
            corner.configure(background=colors.SURFACE)
            corner.delete("all")
            corner.create_image(-x * radius, -radius, anchor="nw", image=self.corner_mask)

    def render_motion(self, progress):
        self.progress = progress
        self.motion(progress)

    def open(self, focus, *, motion=None, origin=None):
        self.closing = False
        if origin is not None:
            motion = reveal_from(self, origin)
        self.motion = motion
        if motion:
            self.render_motion(0)
        self.previous_grab = self.root.grab_current()
        self.previous_focus = self.root.focus_get()
        self.focus_target = focus
        self.tag = "InlineModal" + str(self).replace(".", "_")
        self.bindings = {
            "<Escape>": self.dismiss,
            "<Tab>": lambda event: self.cycle(event, True),
            "<Shift-Tab>": lambda event: self.cycle(event, False),
            "<ISO_Left_Tab>": lambda event: self.cycle(event, False),
        }
        for sequence, callback in self.bindings.items():
            self.bindings[sequence] = self.bind_class(self.tag, sequence, callback)
        self.add_bindtag(self, self.tag)
        self.place(x=0, y=0, width=0, height=0, relwidth=1, relheight=1)
        self.lift()
        if not self.winfo_viewable():
            self.update_idletasks()
        self.grab_set()
        focus.focus_set()
        if motion:
            animate(self, self.render_motion)

    def add_bindtag(self, widget, tag):
        widget.bindtags((tag, *widget.bindtags()))
        for child in widget.winfo_children():
            self.add_bindtag(child, tag)

    def cycle(self, event, forward):
        target = event.widget
        while True:
            current = target.tk_focusNext() if forward else target.tk_focusPrev()
            if not current:
                break
            if current == event.widget or str(current).startswith(str(self) + "."):
                current.focus_set()
                break
            target = current
        return "break"

    def dismiss(self, _event=None):
        self.close(self.on_dismiss)
        return "break"

    def close(self, callback=None):
        if self.closing:
            return
        self.closing = True
        if self.before_close:
            self.before_close()
        if self.motion:
            if self.foreground_motion:
                # Allow Win32 expose events and Tk paint callbacks to finish
                # beneath the opaque snapshot before starting the timer.
                self.after_idle(lambda: self.after(16, lambda: self.after_idle(self.animate_close, callback)))
                return
            self.animate_close(callback)
        else:
            self.finish_close(callback)

    def animate_close(self, callback):
        start = self.progress
        duration = .14 if self.foreground_motion else .21
        animate(self, lambda t: self.render_motion(start * (1 - t)),
                lambda: finish_dialog(self, lambda: self.finish_close(callback)),
                duration=max(.04, duration * start))

    def finish_close(self, callback):
        for sequence, command in self.bindings.items():
            self.unbind_class(self.tag, sequence)
            self._root().deletecommand(command)
        self.destroy()
        if self.previous_grab and self.previous_grab.winfo_exists():
            self.previous_grab.grab_set()
        if self.previous_focus and self.previous_focus.winfo_exists():
            self.previous_focus.focus_set()
        if callback:
            callback()
