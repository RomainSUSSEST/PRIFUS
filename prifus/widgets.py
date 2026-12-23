import tkinter as tk
from dataclasses import dataclass
from tkinter import font, ttk

from .assets import CAPTION_FONT, NOTE_FONT, PRICE_FONT, TABLE_FONT, favorite_stars, item_gradient, rgba_image, swatch_pixels
from .controls import box_points, rounded_box
from .model import UNKNOWN, format_amount, relative_date
from .palette import THEMES, blend, colors

TABLE_NAME_HEADING_X = 54
NAME_COLUMN_HEADINGS = frozenset({"Nom", "Objet", "Ingrédient"})


COPY_TOAST_MS = 900
COPY_NAME_GAP = 10
COPY_BUTTON_PAD = 3


def copy_button_outer(icon):
    return icon.width() + 2 * COPY_BUTTON_PAD + 4


def paint_copy_button(canvas, center_x, center_y, icon, *, row_fill, hovered=False, pressed=False):
    width = icon.width() + 2 * COPY_BUTTON_PAD + 2
    height = icon.height() + 2 * COPY_BUTTON_PAD + 2
    left = center_x - width // 2
    top = center_y - height // 2
    fill = blend(row_fill, colors.TEXT, 0.14 if pressed else 0.1 if hovered else 0.05)
    outline = colors.MUTED if hovered or pressed else colors.BORDER
    rounded_box(canvas, left, top, left + width, top + height, radius=4, fill=fill, outline=outline,
                width=1, tags="copy")
    canvas.create_image(center_x, center_y, image=icon, tags="copy")
    return left, left + width, top, top + height


def show_copy_toast(widget, x=None, y=None):
    root = widget.winfo_toplevel()
    popup = getattr(root, "_copy_toast_popup", None)
    if popup is not None and popup.winfo_exists():
        popup.destroy()
    popup = tk.Toplevel(root)
    root._copy_toast_popup = popup
    popup.overrideredirect(True)
    popup.configure(background=colors.SUNKEN)
    tk.Label(
        popup, text="Copié", background=colors.SUNKEN, foreground=colors.GOLD,
        font=("Montserrat Medium", -11), padx=8, pady=3,
    ).pack()
    popup.update_idletasks()
    if x is None:
        x = widget.winfo_width() // 2
    if y is None:
        y = 0
    left = widget.winfo_rootx() + x - popup.winfo_width() // 2
    top = widget.winfo_rooty() + y - popup.winfo_height() - 6
    popup.geometry(f"+{max(0, left)}+{max(0, top)}")
    job = getattr(root, "_copy_toast_job", None)
    if job is not None:
        root.after_cancel(job)
    root._copy_toast_job = root.after(COPY_TOAST_MS, popup.destroy)


def copy_item_name(widget, text, *, toast_x=None, toast_y=None):
    if not text:
        return False
    widget.clipboard_clear()
    widget.clipboard_append(text)
    widget.update_idletasks()
    show_copy_toast(widget, toast_x, toast_y)
    return True


class CopyNameButton(tk.Canvas):
    def __init__(self, parent, icon, get_text, *, background=colors.TABLE_ROW):
        outer = copy_button_outer(icon)
        super().__init__(parent, width=outer, height=outer, background=background,
                         highlightthickness=0, cursor="hand2", takefocus=False)
        self.icon = icon
        self.get_text = get_text
        self._background = background
        self.hover = False
        self.pressed = False
        self.bind("<Configure>", self.paint)
        self.bind("<Enter>", self.enter)
        self.bind("<Leave>", self.leave)
        self.bind("<ButtonPress-1>", self.press)
        self.bind("<ButtonRelease-1>", self.release)

    def enter(self, _event):
        self.hover = True
        self.paint()

    def leave(self, _event):
        self.hover = False
        self.pressed = False
        self.paint()

    def press(self, _event):
        self.pressed = True
        self.paint()

    def release(self, event):
        pressed = self.pressed
        self.pressed = False
        self.paint()
        if pressed and 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.copy(event)
        return "break"

    def paint(self, _event=None):
        self.delete("all")
        width, height = self.winfo_width(), self.winfo_height()
        if width < 4 or height < 4:
            return
        paint_copy_button(self, width // 2, height // 2, self.icon, row_fill=self._background,
                          hovered=self.hover, pressed=self.pressed)

    def copy(self, event):
        copy_item_name(self, self.get_text(), toast_x=event.x, toast_y=event.y)
        return "break"

    def set_background(self, color):
        if color != self._background:
            self._background = color
            self.configure(background=color)
            self.paint()


class ReadingProgress(tk.Canvas):
    """Indeterminate footer bar while a capture is confirming item identification."""

    def __init__(self, parent, *, width=104, height=8):
        super().__init__(parent, width=width, height=height, highlightthickness=0, background=colors.BACKGROUND)
        self.bar_width = width
        self.bar_height = height
        self.phase = 0
        self.job = None

    def refresh_colors(self):
        self.configure(background=colors.BACKGROUND)
        if self.job is not None:
            self.draw()

    def show(self):
        if self.job is not None:
            return
        self.pack(side="right", padx=(10, 12))
        self.animate()

    def hide(self):
        if self.job is not None:
            self.after_cancel(self.job)
            self.job = None
        self.pack_forget()

    def animate(self):
        self.draw()
        self.phase = (self.phase + 1) % 48
        self.job = self.after(45, self.animate)

    def draw(self):
        self.delete("all")
        width, height = self.bar_width, self.bar_height
        rounded_box(self, 1, 1, width - 1, height - 1, radius=3, fill=colors.SUNKEN, outline=colors.BORDER)
        span = max(20, width // 3)
        travel = width - span - 4
        left = 2 + round(travel * self.phase / 47)
        rounded_box(self, left, 2, left + span, height - 2, radius=2, fill=colors.GOLD, outline="")


class ReadingHint:
    def __init__(self, widget, caption="", *, show_date=True):
        self.widget = widget
        self.date = None
        self.popup = None
        self.caption = caption
        self.text = None
        self.show_date = show_date
        widget.bind("<Enter>", self.show, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<Unmap>", self.hide, add="+")
        widget.bind("<Destroy>", self.hide, add="+")

    def show(self, event=None):
        self.hide()
        if not self.text and not self.show_date:
            return
        widget = self.widget
        self.popup = tk.Toplevel(widget)
        self.popup.overrideredirect(True)
        self.popup.geometry(f"+{widget.winfo_rootx()}+{widget.winfo_rooty() + widget.winfo_height() + 4}")
        date = relative_date(self.date)
        text = self.text or (f"{self.caption}\n{date}" if self.caption else date)
        tk.Label(self.popup, text=text, background=colors.SUNKEN,
                 foreground=colors.TEXT, padx=8, pady=4).pack()

    def hide(self, _event=None):
        if self.popup:
            self.popup.destroy()
            self.popup = None


class ThemePicker(ttk.Frame):
    """One keyboard stop, with arrows to browse the swatches."""
    def __init__(self, parent, preview):
        super().__init__(parent, style="Surface.TFrame")
        self.preview = preview
        self.names = list(THEMES)
        self.value = colors.name
        self.swatches = {}
        for name, palette in THEMES.items():
            circle = tk.Canvas(self, width=44, height=48, background=colors.SURFACE,
                               highlightthickness=0, cursor="hand2", takefocus=False)
            circle.pack(side="left", expand=True)
            circle.images = [rgba_image(circle, 42, 42, swatch_pixels(palette, active))
                             for active in (False, True)]
            circle.create_image(22, 24, image=circle.images[0], tags="swatch")
            circle.hint = ReadingHint(circle, show_date=False)
            circle.hint.text = name
            circle.bind("<Button-1>", lambda _, n=name: self.choose(n))
            for key, step in (("Left", -1), ("Right", 1)):
                circle.bind("<" + key + ">", lambda _, d=step: self.move(d))
            circle.bind("<FocusIn>", lambda _, c=circle: c.hint.show())
            circle.bind("<FocusOut>", lambda _, c=circle: c.hint.hide())
            self.swatches[name] = circle
        self.choose(self.value, focus=False)

    def choose(self, name, focus=True):
        if name != self.value:
            self.preview(name)
            self.value = name
        for label, circle in self.swatches.items():
            circle.configure(takefocus=label == name, background=colors.SURFACE)
            circle.itemconfigure("swatch", image=circle.images[label == name])
        if focus:
            self.swatches[name].focus_set()

    def move(self, step):
        self.choose(self.names[(self.names.index(self.value) + step) % len(self.names)])
        return "break"


def favorite_hint(active):
    return "Retirer des favoris" if active else "Ajouter aux favoris"


def craft_list_hint(on_list):
    return "Retirer de la liste" if on_list else "Ajouter à fabriquer"


class CraftListButton(tk.Canvas):
    def __init__(self, parent, command):
        super().__init__(parent, width=108, height=26, background=colors.SURFACE, highlightthickness=0)
        self.backdrop = self.create_image(0, 0, anchor="nw")
        self.caption = self.create_text(54, 13, text="", font=("Montserrat Medium", -12), fill=colors.TEXT)
        self.invoke_command = command
        self.bind("<ButtonRelease-1>", self.release)
        self.bind("<space>", lambda _: self.invoke())
        self.bind("<Return>", lambda _: self.invoke())
        self.bind("<FocusIn>", lambda _: self.paint())
        self.bind("<FocusOut>", lambda _: self.paint())
        self.hovered = False
        self.hint = ReadingHint(self, show_date=False)
        self.bind("<Enter>", self.hover, add="+")
        self.bind("<Leave>", self.hover, add="+")
        self.update_state(False, False)

    def release(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.invoke()

    def invoke(self):
        if self.enabled:
            self.invoke_command()

    def hover(self, event):
        self.hovered = event.type == tk.EventType.Enter
        self.paint()

    def paint(self):
        on_list = self.active
        label = "Retirer" if on_list else "Fabriquer"
        self.itemconfigure(self.caption, text=label, fill=colors.TEXT if self.enabled else colors.MUTED)
        self.delete("focus")
        if self.focus_get() == self and self.enabled:
            self.create_rectangle(1, 1, self.winfo_width() - 2, self.winfo_height() - 2,
                                  outline=colors.TEXT, tags="focus")

    def update_state(self, active, enabled):
        self.active, self.enabled = active, enabled
        self.configure(takefocus=enabled, cursor="hand2" if enabled else "")
        self.paint()
        self.hint.text = craft_list_hint(active) if enabled else ""
        if self.hint.popup:
            self.hint.show()


class ItemHeading(tk.Canvas):
    def __init__(self, parent, command):
        super().__init__(parent, width=1, height=90, highlightthickness=0, background=colors.SURFACE)
        style = ttk.Style(self)
        heading = font.Font(root=self, font=style.lookup("Heading.TLabel", "font"))
        self.backdrop = self.create_image(0, 0, anchor="nw")
        self.art = self.create_image(48, 45)
        self.title = self.create_text(96, 9, anchor="nw", font=heading, fill=colors.TEXT)
        self.metadata = self.create_text(96, 0, anchor="nw", font=("Montserrat Medium", -15), fill=colors.TEXT)
        self.recipe = self.create_text(96, 0, anchor="nw", font=("Montserrat Medium", -14),
                                       fill=colors.TEXT)
        self.title_font = heading
        self.craft_list = CraftListButton(self, command)
        self.prices = []
        self.note = ""
        self.lot = self.create_text(0, 0, anchor="e", font=NOTE_FONT, fill=colors.MUTED)
        self.gradient = None
        self.bind("<Configure>", lambda _: self.layout())

    def refresh_colors(self):
        self.configure(background=colors.SURFACE)
        self.itemconfigure(self.lot, fill=colors.MUTED)
        self.craft_list.configure(background=colors.SURFACE)
        self.craft_list.paint()
        self.gradient = None
        self.layout()

    def show(self, title, metadata, recipe):
        for slot, text in zip((self.title, self.metadata, self.recipe), (title, metadata, recipe)):
            self.itemconfigure(slot, text=text)
        self.layout()

    def layout(self):
        width = self.winfo_width()
        if width < 2:
            return
        size = self.craft_list.winfo_reqwidth()
        self.itemconfigure(self.lot, text=self.note)
        note_width = self.bbox(self.lot)[2] - self.bbox(self.lot)[0] if self.note else 0
        reserved = max([note_width, *(line.winfo_reqwidth() for line in self.prices)]) + 12
        available = max(1, width - 108 - reserved)
        self.itemconfigure(self.title, width=max(1, available - size - 8))
        _, top, right, bottom = self.bbox(self.title)
        x, y = right + 6, (top + bottom - size) // 2
        for slot in (self.metadata, self.recipe):
            if self.itemcget(slot, "text"):
                self.coords(slot, 96, bottom + 2)
                self.itemconfigure(slot, width=available)
                bottom = self.bbox(slot)[3]
        block = sum(line.winfo_reqheight() for line in self.prices) + (19 if self.note else 0)
        height = max(90, bottom + 9, block + 12)
        if not self.gradient or (width, height) != (self.gradient.width(), self.gradient.height()):
            self.configure(height=height)
            self.gradient = item_gradient(self, width, height)
            self.itemconfigure(self.backdrop, image=self.gradient)
            self.coords(self.art, 48, height // 2)
        offset = (height - block) // 2
        for index, line in enumerate(self.prices):
            left = width - 12 - line.winfo_reqwidth()
            line.place(x=left, y=offset)
            line.coords(line.backdrop, -left, -offset)
            line.itemconfigure(line.backdrop, image=self.gradient)
            offset += line.winfo_reqheight()
            if index == 0 and self.note:
                self.coords(self.lot, width - 12, offset + 9)
                offset += 19
        self.craft_list.place(x=x, y=y)
        self.craft_list.coords(self.craft_list.backdrop, -x, -y)
        self.craft_list.itemconfigure(self.craft_list.backdrop, image=self.gradient)


class FavoriteButton(tk.Canvas):
    def __init__(self, parent, stars, command):
        super().__init__(parent, width=stars[0].width(), height=stars[0].height(),
                         background=colors.SURFACE, highlightthickness=0)
        self.backdrop = self.create_image(0, 0, anchor="nw")
        self.icon = self.create_image(0, 0, anchor="nw", image=stars[0])
        self.invoke_command = command
        self.bind("<ButtonRelease-1>", self.release)
        self.bind("<space>", lambda _: self.invoke())
        self.bind("<Return>", lambda _: self.invoke())
        self.bind("<FocusIn>", lambda _: self.paint())
        self.bind("<FocusOut>", lambda _: self.paint())
        self.stars = stars
        self.hovered = False
        self.hint = ReadingHint(self, show_date=False)
        self.bind("<Enter>", self.hover, add="+")
        self.bind("<Leave>", self.hover, add="+")
        self.update_state(False, False)

    def release(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.invoke()

    def invoke(self):
        if self.enabled:
            self.invoke_command()

    def hover(self, event):
        self.hovered = event.type == tk.EventType.Enter
        self.paint()

    def paint(self):
        focused = self.focus_get() == self and self.enabled
        self.itemconfigure(self.icon, image=self.stars[2 if self.active else int(self.hovered and self.enabled)])
        self.delete("focus")
        if focused:
            self.create_rectangle(0, 0, self.winfo_reqwidth() - 1, self.winfo_reqheight() - 1,
                                  outline=colors.TEXT, tags="focus")

    def update_state(self, active, enabled):
        self.active, self.enabled = active, enabled
        self.configure(takefocus=enabled, cursor="hand2" if enabled else "")
        self.paint()
        self.hint.text = favorite_hint(active) if enabled else ""
        if self.hint.popup:
            self.hint.show()


class SheetPrice(tk.Canvas):
    """Align the background with the heading while keeping a separate price tooltip."""
    def __init__(self, parent, symbol, title):
        self.face = font.Font(root=parent, font=PRICE_FONT)
        height = max(25, self.face.metrics("linespace") + 4, symbol.height() + 4)
        center = height // 2
        super().__init__(parent, width=1, height=height, highlightthickness=0)
        self.hint = ReadingHint(self)
        self.symbol = symbol
        self.backdrop = self.create_image(0, 0, anchor="nw")
        self.caption = self.create_text(1, center, text=title, anchor="w", fill=colors.MUTED,
                                        font=CAPTION_FONT)
        self.value = self.create_text(self.bbox(self.caption)[2] + 9, center, anchor="w", font=self.face)
        self.icon = self.create_image(0, center, anchor="w")
        self.displayed_amount = None

    def refresh_colors(self):
        self.itemconfigure(self.caption, fill=colors.MUTED)
        if self.displayed_amount:
            style = self.displayed_amount[-1] or "ItemMarket.TLabel"
            self.itemconfigure(self.value, fill=ttk.Style(self).lookup(style, "foreground"))

    def show(self, amount, *, prefix="", empty=UNKNOWN, signed=False, date=None, style=None):
        if date != self.hint.date:
            self.hint.hide()
            self.hint.date = date
        self.displayed_amount = amount, prefix, empty, signed, style
        text = empty if amount is None else prefix + ("+" if signed and amount > 0 else "") + format_amount(amount)
        color = ttk.Style(self).lookup(style or "ItemMarket.TLabel", "foreground")
        self.itemconfigure(self.value, text=text, fill=color)
        right = self.bbox(self.value)[2] + 2
        self.coords(self.icon, right, self.winfo_reqheight() // 2)
        self.itemconfigure(self.icon, image=self.symbol if amount is not None else "")
        self.configure(width=right + (self.symbol.width() if amount is not None else 0))


class MoneyLabel(ttk.Label):
    def __init__(self, parent, symbol, *, hint_caption="", **options):
        super().__init__(parent, compound="right", **options)
        self.symbol = symbol
        self.hint = ReadingHint(self, hint_caption)
        self.displayed_amount = None

    def show(self, amount, *, prefix="", empty=UNKNOWN, signed=False, date=None, style=None):
        if self.hint.date != date:
            self.hint.hide()
            self.hint.date = date
        display = amount, prefix, empty, signed, style
        if self.displayed_amount == display:
            return
        if amount is None:
            text, image = empty, ""
        else:
            sign = "+" if signed and amount > 0 else ""
            text, image = f"{prefix}{sign}{format_amount(amount)}\u2009", self.symbol
        if style is None:
            self.configure(text=text, image=image)
        else:
            self.configure(text=text, image=image, style=style)
        self.displayed_amount = display


@dataclass(frozen=True)
class Amount:
    value: object = None
    note: str = ""
    empty: str = UNKNOWN
    market: bool = False
    date: str | None = None
    tint: str | None = None


@dataclass(frozen=True)
class RowCheck:
    checked: bool


@dataclass(frozen=True)
class RowQuantity:
    value: int


class RowTitle(tk.Canvas):
    def __init__(self, parent, typeface, wrap_limit=None, *, copy_icon=None):
        super().__init__(parent, background=colors.TABLE_ROW, highlightthickness=0, width=1, height=1)
        self.typeface = typeface
        self.metrics_font = typeface if isinstance(typeface, font.Font) else font.Font(root=parent, font=typeface)
        self.wrap_limit = wrap_limit
        self.copy_icon = copy_icon
        self.caption = ""
        self.copy_text = ""
        self.displayed_title = None
        self.text = self.create_text(0, 0, font=typeface, anchor="w", fill=colors.TEXT)
        self.hint = ReadingHint(self, show_date=False)
        self.bind("<Configure>", self.draw)
        if copy_icon is not None:
            self.tag_bind("copy", "<Button-1>", self.copy_from_icon)

    def copy_from_icon(self, event):
        copy_item_name(self, self.copy_text or self.caption, toast_x=event.x, toast_y=event.y)
        return "break"

    def hit_copy(self, x, y):
        if not self.copy_icon:
            return False
        for item in self.find_withtag("copy"):
            box = self.bbox(item)
            if box and box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                return True
        return False

    def clip_line(self, text, pixels):
        if self.metrics_font.measure(text) <= pixels:
            return text, False
        value = text
        while value and self.metrics_font.measure(value + "…") > pixels:
            value = value[:-1]
        return value.rstrip() + "…", True

    def show(self, title, *, copy=None):
        self.copy_text = copy if copy is not None else title
        if self.caption != title:
            self.caption = title
            self.draw()

    def set_row_background(self, color):
        if self.cget("background") == color:
            return
        self.configure(background=color)
        self.displayed_title = None
        self.draw()

    def draw(self, event=None):
        height = event.height if event is not None else self.winfo_height()
        width = self.winfo_width() - 3
        if self.wrap_limit is not None:
            width = min(self.wrap_limit, width)
        button_room = copy_button_outer(self.copy_icon) + COPY_NAME_GAP if self.copy_icon else 0
        text_width = max(1, width - button_room)
        if width <= 0 or self.displayed_title == (self.caption, text_width):
            return
        self.displayed_title = self.caption, text_width
        self.coords(self.text, 0, height / 2)
        self.delete("copy")
        if self.wrap_limit is None:
            display, clipped = self.clip_line(self.caption, text_width)
            lines = [display]
        else:
            lines = []
            line = ""
            for word in self.caption.split():
                candidate = f"{line} {word}" if line else word
                if line and self.metrics_font.measure(candidate) > text_width:
                    lines.append(line)
                    line = word
                else:
                    line = candidate
            lines.append(line)
            clipped = len(lines) > 2
            lines = lines[:2]
            for index, value in enumerate(lines):
                if self.metrics_font.measure(value) > text_width or (index == len(lines) - 1 and clipped):
                    clipped = True
                    while value and self.metrics_font.measure(value + "…") > text_width:
                        value = value[:-1]
                    lines[index] = value.rstrip() + "…"
            display = "\n".join(lines)
        self.itemconfigure(self.text, text=display)
        if self.copy_icon:
            outer = copy_button_outer(self.copy_icon)
            text_end = max(self.metrics_font.measure(line) for line in lines) if lines else 0
            center_x = text_end + COPY_NAME_GAP + outer // 2
            center_x = min(center_x, max(outer // 2 + 1, width - outer // 2 - 1))
            paint_copy_button(self, center_x, height / 2, self.copy_icon, row_fill=self["background"])
        self.hint.hide()
        self.hint.text = self.caption if clipped else None


class RowPrices(tk.Canvas):
    """Paint the regular price and the alternative together in one cell."""

    def __init__(self, parent, symbol, typeface, small_font):
        super().__init__(parent, background=colors.TABLE_ROW, highlightthickness=0, width=1, height=1)
        self.symbol = symbol
        self.symbol_width = symbol.width() + 3
        self.fonts = typeface, small_font
        self.line_gap = max(typeface.metrics("linespace"), small_font.metrics("linespace")) + 2
        self.amounts = ()
        self.tint = None
        self.content_width = 1
        self.lines = tuple(
            (self.create_text(0, 0, font=face, anchor="e", state="hidden"),
             self.create_image(0, 0, image=symbol, anchor="e", state="hidden"))
            for face in self.fonts
        )
        self.hint = ReadingHint(self)
        self.bind("<Enter>", self.hover)
        self.bind("<Motion>", self.hover)
        self.bind("<Configure>", self.position_amounts)

    def refresh_colors(self):
        for index, amount in enumerate(self.amounts):
            if index or amount.value is None or (not self.tint and not amount.market):
                self.itemconfigure(self.lines[index][0], fill=colors.MUTED)

    def show(self, primary, alternative=None, *, tint=None):
        amounts = (primary, alternative) if alternative is not None else (primary,)
        if amounts == self.amounts and self.tint == tint:
            return
        self.amounts, self.tint = amounts, tint
        self.hint.hide()
        needed_width = 1
        for index, (text_id, image_id) in enumerate(self.lines):
            if index >= len(amounts):
                self.itemconfigure(text_id, state="hidden")
                self.itemconfigure(image_id, state="hidden")
                continue
            amount = amounts[index]
            has_value = amount.value is not None
            text = format_amount(amount.value) if has_value else amount.empty
            color = colors.MUTED if index else colors.TEXT if amount.market and has_value else colors.MUTED
            if not index and has_value and tint:
                color = tint
            face = self.fonts[index]
            self.itemconfigure(text_id, text=text, fill=color, state="normal", font=face)
            self.itemconfigure(image_id, state="normal" if has_value else "hidden")
            symbol_width = self.symbol_width if has_value else 0
            # Reserve room for wider digits when scrolling through proportional figures.
            span = face.measure(text)
            if has_value:
                span = max(span, face.measure("".join("8" if c.isdigit() else c for c in text)))
            needed_width = max(needed_width, span + symbol_width + 3)
        self.content_width = needed_width
        self.position_amounts()

    def position_amounts(self, _event=None):
        right = self.winfo_width()
        center = self.winfo_height() / 2
        first = center - self.line_gap / 2 if len(self.amounts) == 2 else center
        for index, amount in enumerate(self.amounts):
            text_id, image_id = self.lines[index]
            y = first + index * self.line_gap
            symbol_width = self.symbol_width if amount.value is not None else 0
            self.coords(text_id, right - symbol_width, y)
            self.coords(image_id, right, y + 1)

    def hover(self, event):
        if not self.amounts:
            return
        index = int(len(self.amounts) == 2 and event.y >= self.winfo_height() / 2)
        caption = "Prix moyen" if not self.amounts[index].market and self.amounts[index].date else ""
        date = self.amounts[index].date
        if not self.hint.popup or (self.hint.date, self.hint.caption) != (date, caption):
            self.hint.date, self.hint.caption = date, caption
            self.hint.show(event)


TABLE_ROW_RADIUS = 10


def raise_row_cell(widget):
    tk.Widget.tkraise(widget)


def paint_viewport_row_backdrop(backdrop, *, fill, outline=""):
    backdrop.update_idletasks()
    width, height = backdrop.winfo_width(), backdrop.winfo_height()
    if width < 2 or height < 2:
        return
    backdrop.configure(background=fill)
    backdrop.row_color = fill
    backdrop.row_outline = outline
    size = width, height
    points = box_points(1, 1, width - 1, height - 1, TABLE_ROW_RADIUS)
    if backdrop.find_all():
        if getattr(backdrop, "drawn_size", None) != size:
            backdrop.coords("all", *points)
            backdrop.drawn_size = size
        backdrop.itemconfigure("all", fill=fill, outline=outline)
        return
    backdrop.drawn_size = size
    rounded_box(backdrop, 1, 1, width - 1, height - 1, radius=TABLE_ROW_RADIUS,
                fill=fill, width=2, outline=outline)


class TableScrollbar(tk.Canvas):
    def __init__(self, parent, move, *, top=0):
        super().__init__(parent, background=colors.SURFACE, highlightthickness=0, width=13, takefocus=False)
        self.move = move
        self.top = top
        self.first, self.last = 0.0, 1.0
        self.drag_origin = 0
        self.bind("<Configure>", self.draw)
        self.bind("<Button-1>", self.grab_thumb)
        self.bind("<B1-Motion>", self.drag_thumb)

    def set(self, first, last):
        limits = float(first), float(last)
        if (self.first, self.last) != limits:
            self.first, self.last = limits
            self.draw()

    def thumb(self):
        space = max(0, self.winfo_height() - self.top - 3)
        visible = self.last - self.first
        size = min(space, max(19, round(space * visible)))
        travel = space - size
        position = self.top + round(travel * self.first / max(1e-9, 1 - visible))
        return position, size, travel

    def grab_thumb(self, event):
        y, size, _ = self.thumb()
        self.drag_origin = event.y - y if y <= event.y <= y + size else size // 2
        self.drag_thumb(event)

    def drag_thumb(self, event):
        _, _, travel = self.thumb()
        if travel > 0:
            fraction = (event.y - self.top - self.drag_origin) / travel
            self.move(max(0, min(1, fraction)) * (1 - (self.last - self.first)))

    def refresh_colors(self):
        self.configure(background=colors.SURFACE)
        self.draw()

    def draw(self, _event=None):
        self.delete("all")
        bottom = self.winfo_height() - 3
        if bottom <= self.top:
            return
        self.create_rectangle(5, self.top, 11, bottom, fill=colors.BACKGROUND, outline="")
        if self.last - self.first >= 1:
            return
        top, size, travel = self.thumb()
        if travel > 0 and size > 6:
            self.create_line(8, top + 3, 8, top + size - 3, fill=colors.MUTED, width=5, capstyle="round")


class Selector(tk.Canvas):
    line = 31

    def __init__(self, parent, dialog, values, variable=None, width=240):
        super().__init__(parent, height=32, width=width, cursor="hand2", highlightthickness=0, takefocus=True)
        self.dialog = dialog
        self.values = values
        self.value = variable or tk.StringVar(self, values[0])
        self.popup = None
        self.face = font.Font(root=self, font=("Montserrat Medium", -14))
        self.value.trace_add("write", self.draw)
        for event in ("<Map>", "<Configure>", "<FocusIn>", "<FocusOut>"):
            self.bind(event, self.draw)
        for event in ("<Button-1>", "<space>", "<Return>", "<Down>", "<Up>"):
            self.bind(event, self.open)

    def current(self):
        return self.values.index(self.value.get()) if self.value.get() in self.values else -1

    def draw(self, *_):
        self.delete("all")
        self.configure(background=colors.SURFACE)
        width = self.winfo_width()
        active = self.popup is not None
        fill = blend(colors.SUNKEN, colors.TABLE_ROW, .32) if active else blend(colors.TABLE_ROW, colors.TEXT, .08)
        edge = colors.MUTED if active or self.focus_get() == self else blend(fill, colors.TEXT, .13)
        rounded_box(self, 1, 1, width - 1, 31, radius=4, fill=fill, outline=edge)
        self.create_text(9, 16, anchor="w", text=self.value.get(), font=self.face, fill=colors.TEXT)
        self.create_rectangle(width-30, 2, width-3, 30, fill=fill, outline="")
        d = -3 if active else 3
        self.create_line(width-24, 16-d, width-18, 16+d, width-12, 16-d, fill=colors.MUTED, width=2)

    def open(self, event=None):
        if not self.values or self.popup:
            return "break"
        self.focus_set()
        x = self.winfo_rootx() - self.dialog.winfo_rootx()
        y = self.winfo_rooty() - self.dialog.winfo_rooty()
        below = self.dialog.winfo_height() - y - 32
        self.count = min(8, len(self.values), max(1, (max(y, below)-2)//self.line))
        height = self.count * self.line + 2
        popup = self.popup = tk.Frame(self.dialog, background=colors.MUTED, padx=1, pady=1)
        popup.place(x=x, y=y+31 if height <= below else y-height+1, width=self.winfo_width(), height=height)
        self.track = TableScrollbar(popup, lambda f: self.scroll(round(f * len(self.values))))
        if len(self.values) > self.count:
            self.track.pack(side="right", fill="y")
        self.listing = tk.Canvas(popup, highlightthickness=0, cursor="hand2",
                                 background=blend(colors.SUNKEN, colors.TABLE_ROW, .32))
        self.listing.pack(fill="both", expand=True)
        self.active = max(0, self.current())
        self.first = 0
        self.move(0)
        self.listing.bind("<Configure>", self.paint)
        self.listing.bind("<Motion>", self.hover)
        self.listing.bind("<Button-1>", self.choose)
        popup.bind("<Button-1>", self.close)
        for widget in (popup, self.listing, self.track):
            widget.bind("<MouseWheel>", lambda e: self.scroll(self.first - round(e.delta / 120)))
        popup.bind("<Up>", lambda _: self.move(-1))
        popup.bind("<Down>", lambda _: self.move(1))
        popup.bind("<Return>", self.choose)
        popup.bind("<Escape>", self.close)
        popup.bind("<Tab>", self.close)
        popup.grab_set()
        popup.focus_set()
        self.draw()
        return "break"

    def move(self, delta):
        self.active = min(len(self.values)-1, max(0, self.active + delta))
        self.scroll(max(self.active-self.count+1, min(self.first, self.active)))

    def scroll(self, first):
        size = len(self.values)
        self.first = min(size-self.count, max(0, first))
        self.track.set(self.first/size, (self.first+self.count)/size)
        self.paint()

    def paint(self, event=None):
        canvas = self.listing
        canvas.delete("all")
        for row in range(self.count):
            index = self.first + row
            top = row * self.line
            if index == self.active:
                canvas.create_rectangle(0, top, canvas.winfo_width(), top+self.line,
                                        fill=blend(colors.TABLE_ROW, colors.TEXT, .24), outline="")
            canvas.create_text(8, top+15, anchor="w", font=self.face, text=self.values[index],
                               fill=colors.TEXT if index == self.active else colors.MUTED)

    def hover(self, event):
        self.active = self.first + min(self.count-1, max(0, event.y // self.line))
        self.paint()

    def choose(self, event):
        if event.widget == self.listing:
            self.hover(event)
        self.value.set(self.values[self.active])
        return self.close()

    def close(self, event=None):
        self.popup.destroy()
        self.popup = None
        self.dialog.grab_set()
        self.focus_set()
        self.draw()
        return "break"


class ScrollTable(ttk.Frame):
    def __init__(self, parent, headings, *, stretch=1, whole_rows=True):
        super().__init__(parent, style="Surface.TFrame")
        self.headings = headings
        body_font = font.nametofont("TkDefaultFont", root=parent)
        self.text_font = font.Font(root=parent, family="Montserrat Medium", size=-14)
        self.header_height = body_font.metrics("linespace") + 16
        self.canvas = tk.Canvas(self, background=colors.SURFACE, highlightthickness=0, height=48, yscrollincrement=1)
        self.track = TableScrollbar(self, self.canvas.yview_moveto, top=self.header_height)
        self.canvas.configure(yscrollcommand=self.track.set)
        self.track.pack(side="right", fill="y")
        self.header = tk.Canvas(self, background=colors.SURFACE, highlightthickness=0, height=self.header_height)
        self.header.pack(fill="x")
        self.canvas.pack(side="left", fill="both", expand=True)
        if whole_rows:
            self.canvas.pack_forget()
            self.bind("<Configure>", self.fit_rows)
        self.body = ttk.Frame(self.canvas, style="Surface.TFrame")
        self.content = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.canvas.bind("<Configure>", self.resize)
        self.body.bind("<Configure>", self.layout)
        for column, heading in enumerate(headings):
            self.body.columnconfigure(column, minsize=self.text_font.measure(heading) + 18)
        self.body.columnconfigure(0, minsize=42)
        self.body.columnconfigure(stretch, weight=1)
        self.rows = []
        self.backdrops = {}
        self.heading_job = None
        self.heading_geometry = None
        for widget in (self.canvas, self.track, self.header):
            widget.bind("<MouseWheel>", self.wheel)

    def resize(self, event):
        self.canvas.itemconfigure(self.content, width=event.width)
        self.queue_headings()

    def fit_rows(self, _event=None):
        box = self.body.grid_bbox(0, 0)
        row_height = box[3] if box else 0
        if not row_height or row_height > 100:
            row_height = max(56, self.text_font.metrics("linespace") + 24)
        available = max(0, self.winfo_height() - self.header_height)
        visible = max(1, available // row_height) if available else 1
        canvas_height = min(available, visible * row_height) if available else row_height
        self.canvas.configure(yscrollincrement=row_height)
        self.canvas.place(x=0, y=self.header_height, relwidth=1, width=-self.track.winfo_reqwidth(),
                          height=canvas_height)

    def layout(self, _event=None):
        self.fit_rows()
        self.canvas.configure(scrollregion=self.canvas.bbox(self.content))
        self.queue_headings()

    def queue_headings(self):
        if self.heading_job is None:
            self.heading_job = self.after_idle(self.draw_headings)

    def draw_headings(self):
        self.heading_job = None
        columns = tuple(self.body.grid_bbox(column, 0)[:3:2] for column in range(len(self.headings)))
        self.paint_headings(columns)

    def refresh_colors(self):
        self.canvas.configure(background=colors.SURFACE)
        self.track.refresh_colors()
        self.header.configure(background=colors.SURFACE)
        self.header.itemconfigure("all", fill=colors.MUTED)
        for backdrop in self.backdrops.values():
            self.refresh_backdrop(backdrop)

    @staticmethod
    def refresh_backdrop(backdrop):
        hovered = getattr(backdrop, "hovered", False)
        backdrop.configure(background=colors.SURFACE)
        backdrop.row_color = colors.ROW_HOVER if hovered else colors.TABLE_ROW
        backdrop.row_outline = colors.GOLD if getattr(backdrop, "row_outline", "") else ""
        backdrop.itemconfigure("all", fill=backdrop.row_color, outline=backdrop.row_outline)

    def paint_headings(self, columns):
        geometry = columns, self.header.winfo_width()
        if self.heading_geometry == geometry:
            return
        self.heading_geometry = geometry
        if not self.header.find_all():
            for heading in self.headings:
                self.header.create_text(0, 0, text=heading, fill=colors.MUTED, font=self.text_font)
        y = self.header_height // 2
        for item, heading, (x, width) in zip(self.header.find_all(), self.headings, columns):
            if heading in NAME_COLUMN_HEADINGS:
                self.header.coords(item, TABLE_NAME_HEADING_X, y)
                self.header.itemconfigure(item, anchor="w")
            else:
                self.header.coords(item, x + width // 2, y)
                self.header.itemconfigure(item, anchor="center")

    @staticmethod
    def column_anchor(x, width, anchor):
        if anchor == "w":
            return x + 7
        if anchor == "e":
            return x + width - 7
        return x + width / 2

    def add(self, widget, row, column, sticky="w"):
        if row not in self.backdrops:
            backdrop = tk.Canvas(self.body, background=colors.SURFACE, highlightthickness=0, width=1, height=1)
            backdrop.grid(row=row, column=0, columnspan=len(self.headings), sticky="nsew", padx=(1, 2), pady=(1, 7))
            backdrop.tk.call("lower", backdrop._w)
            backdrop.bind("<Configure>", self.draw_backdrop)
            backdrop.bind("<MouseWheel>", self.wheel)
            self.backdrops[row] = backdrop
            self.body.rowconfigure(row, minsize=56)
        widget.grid(row=row, column=column, sticky=sticky, padx=7, pady=(5, 11))
        widget.bind("<Configure>", lambda _: self.queue_headings(), add="+")
        widget.bind("<MouseWheel>", self.wheel, add="+")
        self.rows.append(widget)
        return widget

    def draw_backdrop(self, event):
        size = event.width, event.height
        if getattr(event.widget, "drawn_size", None) == size:
            return
        event.widget.drawn_size = size
        if event.widget.find_all():
            event.widget.coords("all", *box_points(1, 1, event.width - 1, event.height - 1, TABLE_ROW_RADIUS))
            return
        rounded_box(event.widget, 1, 1, event.width - 1, event.height - 1, radius=TABLE_ROW_RADIUS,
                    fill=getattr(event.widget, "row_color", colors.TABLE_ROW),
                    width=2, outline=getattr(event.widget, "row_outline", ""))
        self.queue_headings()

    def clear(self):
        for widget in self.rows:
            widget.destroy()
        for row, backdrop in self.backdrops.items():
            backdrop.destroy()
            self.body.rowconfigure(row, minsize=0)
        self.rows.clear()
        self.backdrops.clear()
        self.canvas.yview_moveto(0)

    def wheel(self, event):
        self.canvas.yview_scroll(-round(event.delta / 120 * 2), "units")
        return "break"


@dataclass(frozen=True)
class TableSlot:
    controls: object
    window: int
    cells: list[tk.Widget]


class ViewportTable(ScrollTable):
    """Keep row windows fixed and update their contents when scrolling."""

    def __init__(self, parent, headings, make_row, render_row):
        super().__init__(parent, headings, whole_rows=False)
        self.canvas.delete(self.content)
        self.body.destroy()
        self.make_row = make_row
        self.render_row = render_row
        self.cell_anchors = {}
        self.data = ()
        self.slots = []
        self.indices = {}
        self.offset = 0.0
        self.draw_job = None
        self.dirty = True
        self.title_font = font.Font(root=parent, font=TABLE_FONT)
        self.price_font = font.Font(root=parent, font=TABLE_FONT)
        self.row_height = max(54, 2 * self.title_font.metrics("linespace") + 22)
        self.column_widths = [max(42, self.text_font.measure(heading) + 18) for heading in headings]
        self.applied_widths = None
        self.fixed_columns = None
        self.track.move = self.scroll_to
        self.canvas.bind("<Map>", self.refresh)
        self.canvas.configure(yscrollcommand="")

    def set_rows(self, rows, *, reset=False):
        self.data = rows
        if reset:
            self.offset = 0.0
        self.refresh()

    def resize(self, _event):
        self.queue_draw()

    def page_size(self):
        return max(1, self.canvas.winfo_height() // self.row_height)

    def scroll_to(self, fraction):
        self.set_offset(fraction * len(self.data))

    def wheel(self, event):
        self.set_offset(self.offset - event.delta / 120 * 2)
        return "break"

    def set_offset(self, offset):
        previous = round(self.offset)
        self.offset = max(0, min(offset, len(self.data) - self.page_size()))
        if round(self.offset) != previous:
            self.queue_draw()

    def refresh(self, _event=None):
        self.dirty = True
        self.queue_draw()

    def queue_draw(self):
        if self.draw_job is None:
            self.draw_job = self.after_idle(self.draw)

    def add(self, widget, _row, column, sticky="w"):
        self.cell_anchors[column] = sticky or "center"
        widget.bind("<MouseWheel>", self.wheel, add="+")
        self.rows.append(widget)
        return widget

    def add_price(self, symbol, row, column):
        cell = RowPrices(self.body, symbol, self.price_font, self.text_font)
        return self.add(cell, row, column, "e")

    def refresh_colors(self):
        super().refresh_colors()
        for slot in self.slots:
            entry = slot.controls
            self.refresh_backdrop(entry.backdrop)
            for cell in slot.cells:
                if isinstance(cell, tk.Canvas):
                    cell.configure(background=entry.backdrop.row_color)
                if isinstance(cell, RowPrices):
                    cell.refresh_colors()

    def add_slot(self):
        self.body = ttk.Frame(self.canvas, style="TableRow.TFrame")
        backdrop = tk.Canvas(self.body, background=colors.SURFACE, highlightthickness=0, width=1, height=1)
        self.backdrop = backdrop
        backdrop.place(x=1, y=1, relwidth=1, width=-3, relheight=1, height=-8)
        backdrop.tk.call("lower", backdrop._w)
        backdrop.bind("<Configure>", self.draw_backdrop)
        for widget in (self.body, backdrop):
            widget.bind("<MouseWheel>", self.wheel)
        start = len(self.rows)
        controls = self.make_row(self, 0)
        window = self.canvas.create_window(
            0, len(self.slots) * self.row_height, window=self.body,
            anchor="nw", height=self.row_height, state="hidden",
        )
        self.slots.append(TableSlot(controls, window, self.rows[start:]))

    def widths(self):
        widths = self.column_widths.copy()
        widths[1] = max(widths[1], self.canvas.winfo_width() - sum(widths) + widths[1])
        return widths

    def draw_headings(self):
        self.heading_job = None
        columns = []
        edge = 0
        for width in self.widths():
            columns.append((edge, width))
            edge += width
        self.paint_headings(tuple(columns))

    def position_columns(self, widths):
        table_width = sum(widths)
        # Only the name column stretches. Anchor all following cells to
        # the right edge so Tk can position them in a single layout pass.
        fixed = widths[0], tuple(widths[2:]), len(self.slots)
        reposition = self.fixed_columns != fixed
        self.fixed_columns = fixed
        for slot in self.slots:
            self.canvas.itemconfigure(slot.window, width=table_width)
            if reposition:
                edge = 0
                for column, (cell, width) in enumerate(zip(slot.cells, widths)):
                    anchor = self.cell_anchors[column]
                    x = self.column_anchor(edge, width, anchor)
                    options = {}
                    if isinstance(cell, tk.Canvas):
                        options = {"width": width - 14, "relheight": 1, "height": -13}
                        if column == 1:
                            options.update(relwidth=1, width=width - table_width - 14)
                    if column > 1:
                        options["relx"] = 1
                        x -= table_width
                    cell.place(x=x, rely=0.5, y=-3, anchor=anchor, **options)
                    edge += width
            backdrop = getattr(slot.controls, "backdrop", None)
            if backdrop is not None:
                backdrop.tk.call("lower", backdrop._w)
                for cell in slot.cells:
                    raise_row_cell(cell)
        self.queue_headings()

    def draw(self):
        self.draw_job = None
        if not self.canvas.winfo_ismapped():
            return
        page = self.page_size()
        self.offset = max(0, min(self.offset, len(self.data) - page))
        first = round(self.offset)
        needed = min(len(self.data), page)
        visible = dict(enumerate(range(first, first + needed)))
        old_size = len(self.slots)
        for _ in range(old_size, needed):
            self.add_slot()
        restore_focus = self.save_row_focus(visible) if not self.dirty and visible != self.indices else None
        for position in self.indices.keys() - visible.keys():
            slot = self.slots[position]
            if self.focus_get() in slot.cells:
                self.canvas.focus_set()
            self.canvas.itemconfigure(slot.window, state="hidden")
        for position, index in visible.items():
            slot = self.slots[position]
            previous = self.indices.get(position)
            if self.dirty or previous != index:
                self.render_row(self, slot.controls, self.data[index])
                for column, cell in enumerate(slot.cells):
                    if column != 1:
                        content = cell.content_width if isinstance(cell, RowPrices) else cell.winfo_reqwidth()
                        self.column_widths[column] = max(self.column_widths[column], content + 14)
            if previous is None:
                self.canvas.itemconfigure(slot.window, state="normal")
        self.indices = visible
        widths = self.widths()
        if widths != self.applied_widths or len(self.slots) != old_size:
            self.applied_widths = widths
            self.position_columns(widths)
        if restore_focus:
            target, caret, selection = restore_focus
            target.focus_set()
            if caret is not None:
                target.icursor(caret)
                if selection:
                    target.selection_range(*selection)
        total = max(1, len(self.data))
        self.track.set(first / total, min(1, (first + page) / total))
        self.dirty = False

    def save_row_focus(self, visible):
        focus = self.focus_get()
        for position, index in self.indices.items():
            cells = self.slots[position].cells
            if focus not in cells or visible.get(position) == index:
                continue
            caret = focus.index("insert") if isinstance(focus, ttk.Entry) else None
            selection = None
            if caret is not None and focus.selection_present():
                selection = focus.index("sel.first"), focus.index("sel.last")
            self.canvas.focus_set()
            for dest, next_index in visible.items():
                if next_index == index:
                    return self.slots[dest].cells[cells.index(focus)], caret, selection
            break
        return None

@dataclass(frozen=True)
class Row:
    name: str
    icon: object
    cells: tuple
    copy_name: str | None = None


class RowList(ttk.Frame):
    """Draw the visible rows only, including when the catalogue has thousands of objects."""

    def __init__(self, parent, columns, render, symbol, *, name_heading="Nom", open_item=None, select_item=None,
                 stars=None, toggle=None, check_images=None, toggle_check=None, toggle_quantity=None, reach_end=None,
                 copy_icon=None):
        super().__init__(parent, style="Surface.TFrame")
        self.render = render
        self.symbol = symbol
        self.name_heading = name_heading
        self.reach_end = reach_end
        self.copy_icon = copy_icon
        self.copy_hover = None
        self.open_item = open_item
        self.star_radius = stars[0].width() // 2 if stars else 0
        self.star_centers = {}
        self.stars = stars
        self.toggle = toggle
        self.check_images = check_images
        self.toggle_check = toggle_check
        self.toggle_quantity = toggle_quantity
        self.check_radius = check_images[0].width() // 2 if check_images else 0
        self.check_centers = {}
        self.quantity_regions = []
        self._qty_entry = None
        self._qty_window = None
        self._qty_key = None
        self.select_item = select_item
        self.rows = []
        self.selected = None
        self.hover = None
        self.pointer = None
        self.badge_regions = []
        self.price_regions = []
        self.name_right = 0
        self.copy_regions = []
        self.offset = 0
        self.pending = False
        self.canvas = tk.Canvas(self, background=colors.SURFACE, highlightthickness=0, takefocus=True)
        self.body_font = font.Font(root=parent, font=TABLE_FONT)
        self.price_font = font.Font(root=parent, font=TABLE_FONT)
        self.small_font = font.Font(root=parent, font=NOTE_FONT)
        self.heading_font = font.Font(root=parent, family="Montserrat Medium", size=-14)
        self.columns = [(label, max(width, self.heading_font.measure(label) + 14)) for label, width in columns]
        self.row_height = max(56, self.body_font.metrics("linespace") * 2 + 12)
        self.header_height = self.body_font.metrics("linespace") + 16
        self.track = TableScrollbar(self, self.scroll_to, top=self.header_height)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.track.pack(side="right", fill="y")
        self.layout_key = None
        self.names = []
        self.canvas.bind("<Configure>", self.resize)
        self.canvas.bind("<Map>", self.refresh)
        self.canvas.bind("<Motion>", self.move)
        self.canvas.bind("<Leave>", self.leave)
        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind("<Double-Button-1>", self.activate)
        self.canvas.bind("<Return>", self.activate)
        self.canvas.bind("<Up>", lambda _: self.step(-1))
        self.canvas.bind("<Down>", lambda _: self.step(1))
        self.canvas.bind("<Prior>", lambda _: self.step(-self.visible_count()))
        self.canvas.bind("<Next>", lambda _: self.step(self.visible_count()))
        self.canvas.bind("<Home>", lambda _: self.keyboard_select(0))
        self.canvas.bind("<End>", lambda _: self.keyboard_select(len(self.rows) - 1))
        self.canvas.bind("<FocusIn>", self.refresh)
        self.canvas.bind("<FocusOut>", self.refresh)
        for widget in (self.canvas, self.track):
            widget.bind("<MouseWheel>", self.wheel)

    def set_rows(self, rows, *, reset=False):
        self.rows = [tuple(row) if isinstance(row, list) else row for row in rows]
        if reset:
            self.selected = None
            self.offset = 0
        elif self.selected not in rows:
            self.selected = None
        self.hover = None
        self.refresh()

    def select(self, row, *, reveal=False, notify=False):
        self.selected = row
        if reveal and row is not None:
            pixel = self.rows.index(row) * self.row_height
            if pixel < self.offset:
                self.offset = pixel
            elif pixel + self.row_height > self.offset + self.viewport():
                self.offset = pixel + self.row_height - self.viewport()
        if notify and self.select_item:
            self.select_item(row)
        self.refresh()

    def viewport(self):
        return max(0, self.canvas.winfo_height() - self.header_height) // self.row_height * self.row_height

    def visible_count(self):
        return self.viewport() // self.row_height

    def max_offset(self):
        return max(0, len(self.rows) * self.row_height - self.viewport())

    def maybe_reach_end(self, previous_offset, *, toward_end=False):
        if not self.reach_end or self.offset < self.max_offset():
            return
        if toward_end or self.offset > previous_offset:
            self.reach_end()

    def wheel(self, event):
        previous = self.offset
        self.offset = max(
            0, min(self.offset - round(event.delta / 120 * self.row_height * 2), self.max_offset()),
        )
        self.hover = None
        self.copy_hover = None
        self.refresh()
        self.maybe_reach_end(previous, toward_end=event.delta < 0)
        return "break"

    def row_at(self, y):
        if self.header_height <= y < self.header_height + self.viewport():
            index = (y - self.header_height + self.offset) // self.row_height
            if 0 <= index < len(self.rows):
                return self.rows[index]
        return None

    def on_star(self, x, y):
        center = self.star_centers.get(self.row_at(y))
        return bool(center and max(abs(x - center[0]), abs(y - center[1])) <= self.star_radius)

    def on_check(self, x, y):
        center = self.check_centers.get(self.row_at(y))
        return bool(center and max(abs(x - center[0]), abs(y - center[1])) <= self.check_radius)

    def copy_key_at(self, x, y):
        for left, right, top, bottom, key, _ in self.copy_regions:
            if left <= x <= right and top <= y <= bottom:
                return key
        return None

    def quantity_at(self, x, y):
        for left, right, top, bottom, key, _ in self.quantity_regions:
            if left <= x <= right and top <= y <= bottom:
                return key
        return None

    def finish_quantity_edit(self):
        entry = self._qty_entry
        if entry is None:
            return
        key = self._qty_key
        raw = entry.get().strip()
        if self._qty_window is not None:
            self.canvas.delete(self._qty_window)
        entry.destroy()
        self._qty_entry = self._qty_window = self._qty_key = None
        if not raw.isdigit() or int(raw) < 1:
            self.refresh()
            return
        value = int(raw)
        if self.toggle_quantity and key is not None:
            self.toggle_quantity(key, value)
        self.refresh()

    def begin_quantity_edit(self, key, center_x, center_y, current):
        self.finish_quantity_edit()
        entry = tk.Entry(self.canvas, width=5, justify="center", font=self.body_font)
        entry.insert(0, str(current))
        entry.select_range(0, tk.END)
        self._qty_entry = entry
        self._qty_key = key
        self._qty_window = self.canvas.create_window(center_x, center_y, window=entry, anchor="center")
        entry.focus_set()
        entry.bind("<Return>", lambda _: self.finish_quantity_edit())
        entry.bind("<Escape>", lambda _: (setattr(self, "_qty_entry", None), entry.destroy(), self.refresh()))
        entry.bind("<FocusOut>", lambda _: self.after_idle(self.finish_quantity_edit))

    def on_copy(self, x, y):
        for left, right, top, bottom, _key, name in self.copy_regions:
            if left <= x <= right and top <= y <= bottom:
                return name
        return None

    def move(self, event):
        if self.toggle and (not self.pointer or self.on_star(*self.pointer) != self.on_star(event.x, event.y)):
            self.refresh()
        self.pointer = event.x, event.y
        row = self.row_at(event.y)
        copy_key = self.copy_key_at(event.x, event.y)
        if row != self.hover or copy_key != self.copy_hover:
            self.hover = row
            self.copy_hover = copy_key
            hit = row is not None or copy_key is not None
            self.canvas.configure(cursor="hand2" if hit else "")
            self.refresh()
        self.draw_tooltip()

    def leave(self, _event):
        self.hover = None
        self.copy_hover = None
        self.pointer = None
        self.canvas.delete("tooltip")
        self.refresh()

    def click(self, event):
        self.canvas.focus_set()
        row = self.row_at(event.y)
        copied = self.on_copy(event.x, event.y)
        if copied:
            copy_item_name(self.canvas, copied, toast_x=event.x, toast_y=event.y)
            return
        qty_key = self.quantity_at(event.x, event.y)
        if qty_key is not None and self.toggle_quantity:
            for left, right, top, bottom, key, value in self.quantity_regions:
                if key == qty_key:
                    self.begin_quantity_edit(key, (left + right) // 2, (top + bottom) // 2, value)
                    return
        if row is not None:
            if self.on_star(event.x, event.y):
                self.toggle(row)
                self.refresh()
                return
            if self.on_check(event.x, event.y):
                if self.toggle_check:
                    self.toggle_check(row)
                    self.refresh()
                return
            self.select(row, notify=True)

    def activate(self, event):
        if event.type != tk.EventType.KeyPress and (self.on_star(event.x, event.y) or self.on_check(event.x, event.y)):
            return
        row = self.selected if event.type == tk.EventType.KeyPress else self.row_at(event.y)
        if row is not None and self.open_item:
            self.open_item(row)

    def step(self, delta):
        previous = self.offset
        start = self.rows.index(self.selected) if self.selected in self.rows else -1
        self.keyboard_select(start + delta)
        self.maybe_reach_end(previous, toward_end=delta > 0)
        return "break"

    def keyboard_select(self, index):
        if self.rows:
            self.select(self.rows[max(0, min(len(self.rows) - 1, index))], reveal=True, notify=True)
        return "break"

    def scroll_to(self, fraction):
        previous = self.offset
        self.offset = min(round(len(self.rows) * fraction) * self.row_height, self.max_offset())
        self.hover = None
        self.copy_hover = None
        self.refresh()
        self.maybe_reach_end(previous, toward_end=self.offset >= previous)

    def resize(self, event):
        # Keep the actual canvas items and hit targets in sync. A data change,
        # scrolling, or revealing another row still goes through draw().
        if self.pending:
            return
        if self.layout_key != (self.visible_count(), min(self.offset, self.max_offset())):
            self.refresh()
            return
        dx = event.width - self.drawn_width
        if dx:
            self.drawn_width = event.width
            self.canvas.move("right", dx, 0)
            limit = event.width - 11 - sum(span for _, span in self.columns)
            if self.copy_icon:
                self.refresh()
                return
            for box, label, name, y in self.names:
                points = box_points(1, y + 1, event.width - 2, y + self.row_height - 7, TABLE_ROW_RADIUS)
                self.canvas.coords(box, *points)
                self.canvas.itemconfigure(label, text=self.fit(name, limit - 56, self.body_font))
            self.canvas.coords(self.header_box, 0, 0, event.width, self.header_height)
            self.canvas.coords(self.header_name, self.name_heading_x(limit), self.header_height // 2)
            for regions in (self.badge_regions, self.price_regions, self.copy_regions):
                regions[:] = [(left + dx, right + dx, *rest) for left, right, *rest in regions]
            self.star_centers = {key: (x + dx, y) for key, (x, y) in self.star_centers.items()}
            self.draw_tooltip()
        self.update_track()

    def update_track(self):
        total = max(1, len(self.rows) * self.row_height)
        self.track.set(self.offset / total, min(1, (self.offset + self.viewport()) / total))

    def refresh(self, _event=None):
        if not self.pending:
            self.pending = True
            self.after_idle(self.draw)

    def refresh_colors(self):
        self.canvas.configure(background=colors.SURFACE)
        self.track.refresh_colors()
        self.refresh()

    def name_heading_x(self, _name_limit):
        return TABLE_NAME_HEADING_X

    def fit(self, text, pixels, typeface):
        if typeface.measure(text) <= pixels:
            return text
        low, high = 0, len(text)
        while high - low > 1:
            mid = (low + high) // 2
            if typeface.measure(text[:mid] + "…") <= pixels:
                low = mid
            else:
                high = mid
        return text[:low] + "…"

    def draw(self):
        self.pending = False
        if not self.canvas.winfo_ismapped():
            return
        if self._qty_entry is not None:
            return
        canvas = self.canvas
        canvas.delete("all")
        self.star_centers.clear()
        self.check_centers.clear()
        self.quantity_regions.clear()
        self.badge_regions.clear()
        self.price_regions.clear()
        self.offset = max(0, min(round(self.offset / self.row_height) * self.row_height, self.max_offset()))
        self.names.clear()
        self.copy_regions.clear()
        self.layout_key = self.visible_count(), self.offset
        width = self.drawn_width = canvas.winfo_width()
        y = self.header_height
        start = self.offset // self.row_height
        edges = [width - 11]
        for _, column_width in reversed(self.columns):
            edges.append(edges[-1] - column_width)
        name_limit = edges[-1]
        self.name_right = name_limit
        for key in self.rows[start:start + self.visible_count()]:
            row = self.render(key)
            center = y + (self.row_height - 7) // 2
            active = key == self.selected
            fill = colors.ROW_HOVER if key == self.hover else colors.TABLE_ROW
            box = rounded_box(canvas, 1, y + 1, width - 2, y + self.row_height - 7,
                              radius=TABLE_ROW_RADIUS, fill=fill, width=2, outline=colors.GOLD if active else "")
            if row.icon:
                canvas.create_image(24, center, image=row.icon)
            button_room = (copy_button_outer(self.copy_icon) + COPY_NAME_GAP) if self.copy_icon else 0
            text_room = max(1, name_limit - 47 - button_room)
            fitted_name = self.fit(row.name, text_room, self.body_font)
            label = canvas.create_text(47, center, text=fitted_name, anchor="w", fill=colors.TEXT, font=self.body_font)
            self.names.append((box, label, row.name, y))
            if self.copy_icon:
                copy_x = 47 + self.body_font.measure(fitted_name) + COPY_NAME_GAP + copy_button_outer(self.copy_icon) // 2
                hovered = self.copy_hover == key
                left, right, top, bottom = paint_copy_button(
                    canvas, copy_x, center, self.copy_icon, row_fill=fill, hovered=hovered,
                )
                copy_name = row.copy_name or row.name
                self.copy_regions.append((left, right, top, bottom, key, copy_name))
            for value, edge, left in zip(row.cells, reversed(edges[:-1]), reversed(edges[1:])):
                if isinstance(value, Amount):
                    self.draw_amount(value, edge, center)
                    self.price_regions.append((left, edge, y, y + self.row_height - 7, value, True))
                elif isinstance(value, RowQuantity):
                    text = str(value.value)
                    w = self.body_font.measure(text) + 12
                    x = edge - w // 2
                    box = canvas.create_rectangle(x, center - 12, x + w, center + 12,
                                                  fill=fill, outline=colors.BORDER, tags="right")
                    canvas.create_text(edge, center, tags="right", text=text, fill=colors.TEXT, font=self.body_font)
                    self.quantity_regions.append((x, x + w, center - 12, center + 12, key, value.value))
                elif isinstance(value, RowCheck):
                    if not self.check_images:
                        continue
                    x = edge - 17
                    self.check_centers[key] = (x, center)
                    canvas.create_image(
                        x, center, tags="right",
                        image=self.check_images[1 if value.checked else 0],
                    )
                    radius = self.check_radius
                    caption = "Exclu des totaux" if value.checked else "Inclus dans les totaux"
                    self.badge_regions.append((x - radius, x + radius, center - radius, center + radius, caption, False))
                elif isinstance(value, bool):
                    x = edge - 17
                    self.star_centers[key] = (x, center)
                    hovered = self.pointer and self.row_at(self.pointer[1]) == key and self.on_star(*self.pointer)
                    canvas.create_image(x, center, tags="right", image=self.stars[2 if value else 1 if hovered else 0])
                    r = self.star_radius
                    self.badge_regions.append((x - r, x + r, center - r, center + r, favorite_hint(value), False))
                elif isinstance(value, tuple):
                    for index, (caption, badge) in enumerate(reversed(value)):
                        x = edge - 11 - 25 * index
                        canvas.create_image(x, center, tags="right", image=badge)
                        self.badge_regions.append((x - 11, x + 11, center - 11, center + 11, caption, False))
                else:
                    canvas.create_text(edge, center, tags="right", text=value, anchor="e", fill=colors.MUTED, font=self.small_font)
            y += self.row_height

        self.header_box = canvas.create_rectangle(0, 0, width, self.header_height, fill=colors.SURFACE, outline="")
        self.header_name = canvas.create_text(self.name_heading_x(name_limit), self.header_height // 2,
                                              text=self.name_heading, anchor="w", fill=colors.MUTED,
                                              font=self.heading_font)
        for (label, span), edge in zip(self.columns, reversed(edges[:-1])):
            if not label:
                continue
            canvas.create_text(edge - span // 2, self.header_height // 2, tags="right", text=label,
                               fill=colors.MUTED, font=self.heading_font)
        self.update_track()
        self.draw_tooltip()

    def draw_tooltip(self):
        canvas = self.canvas
        canvas.delete("tooltip")
        if not self.pointer:
            return
        x, y = self.pointer
        if y < self.header_height:
            return
        for left, right, top, bottom, value, is_price in (*self.badge_regions, *self.price_regions):
            if left <= x <= right and top <= y <= bottom:
                caption = relative_date(value.date) if is_price else value
                if is_price and not value.market and value.date and value.value is not None:
                    caption = "Prix moyen\n" + caption
                width = max(map(self.body_font.measure, caption.splitlines())) + 18
                anchor = min(max((left + right - width) / 2, 1), canvas.winfo_width() - width - 1)
                height = self.body_font.metrics("linespace") * len(caption.splitlines()) + 12
                y = max(1, top - height - 4)
                rounded_box(canvas, anchor, y, anchor + width, y + height, radius=5, fill=colors.SUNKEN, tags="tooltip")
                canvas.create_text(anchor + 9, y + height / 2, text=caption, font=self.body_font,
                                   anchor="w", fill=colors.TEXT, tags="tooltip")
                return

    def draw_amount(self, amount, edge, y):
        canvas = self.canvas
        if amount.value is None:
            canvas.create_text(edge, y, tags="right", text=amount.empty, anchor="e", fill=colors.DIM, font=self.small_font)
            return
        baseline = y - 10 if amount.note else y
        width = self.symbol.width()
        canvas.create_image(edge - width / 2, baseline + 1, tags="right", image=self.symbol)
        if amount.tint:
            fill = amount.tint
        else:
            fill = colors.TEXT if amount.market else colors.MUTED
        canvas.create_text(edge - width - 3, baseline, tags="right", text=format_amount(amount.value), anchor="e",
                           fill=fill, font=self.price_font)
        if amount.note:
            canvas.create_text(edge, y + 11, tags="right", text=amount.note, anchor="e", fill=colors.MUTED, font=self.small_font)
