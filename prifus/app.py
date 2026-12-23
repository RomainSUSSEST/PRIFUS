import json
import os
import sqlite3
import subprocess
import sys
import tkinter as tk
from collections import Counter, deque
from pathlib import Path
from queue import Empty, LifoQueue, Queue
from threading import Thread
from tkinter import ttk
from types import SimpleNamespace

from . import APP_NAME, VERSION
from .assets import APP_ICON, ITEM_FONT, item_gradient, favorite_stars, load_icons, round_icon
from .catalog import fetch_icon, load_catalog, normalize, refresh_catalog
from .chrome import (
    bind_window_drag, bind_window_rounding, clip_view, remove_native_caption, restore_window_placement, set_app_id,
    window_placement,
)
from .controls import GameButton, InlineDialog, SearchBox, TableCheckbutton, Tabs, banner_font, banner_title, header_gradient
from .model import (
    LOTS, UNKNOWN, Prices, Quote, Recipe, ServerHasPrices, Store, clean_name, format_amount, key, relative_date,
    total_quote,
)
from .motion import animate, cancel, reveal_from, slide
from .overlay import Overlay
from .scan import combine_readings, reading_parts, scan_frame
from .palette import colors
from .theme import configure_theme, dark_caption, dialog_shell, show_dialog
from .widgets import (
    COPY_NAME_GAP,
    Selector,
    ReadingHint,
    ReadingProgress,
    ThemePicker,
    Amount,
    CopyNameButton,
    copy_button_outer,
    ItemHeading,
    MoneyLabel,
    SheetPrice,
    Row,
    RowCheck,
    RowList,
    ScrollTable,
    TableScrollbar,
)
from .windows import game_windows, watch


def lot_note(quote, quantity):
    bought = sum(size * count for size, count in quote.lots)
    return f"Lot de {format_amount(bought)}" if bought > quantity else ""


class App:
    def __init__(self, root, store, data_path):
        root.withdraw()
        self.root = root
        self.store = store
        self.data_path = data_path
        self.catalog = None
        self._catalog_job_generation = 0
        self.reader = None
        self.starting = False
        self.previous_frames = deque(maxlen=2)
        self.confirmed_frame = set()
        self.market_session = {}
        self.icon_images = {}
        self.item_images = {}
        self.requested_icons = set()
        self.icon_jobs = LifoQueue()
        self.cached_jobs = LifoQueue()
        self.failed_icons = set()
        self.icon_results = Queue()
        self.name = None
        self.item_id = None
        self.stock = {}
        self.favorites = {}
        self.seen = {}
        self.legacy_history = {}
        self.ingredient_parts = None
        self.favorite_parts = ()
        self.favorite_list_payload = {}
        self.favorite_selection = None
        self.favorite_row_server = None
        self.favorite_recipe_server = None
        self.favorite_tab = None
        self.prepared = {}
        self.open_dialogs = set()
        self.prepare_job = None
        root.bind("<Destroy>", self.cancel_preparation, add="+")
        self.favorite_draw_job = None
        self.selected_part = None
        self.favorite_selected_part = None
        self.prices = {}
        self.catalog_costs = {}
        self._catalog_rows_all = ()
        self._catalog_row_limit = 0
        self._catalog_showing_more = False
        self.active_tab = None
        self.custom_header = False
        root.title(f"{APP_NAME} {VERSION}")
        root.geometry("1050x780")
        root.minsize(620, 640)
        root.protocol("WM_DELETE_WINDOW", self.close)
        colors.use(store.theme_name())
        configure_theme(root)
        self.ui_icons = load_icons(root)
        self.stars = favorite_stars(root)
        self.currency = self.ui_icons["kamas-compact"]
        self.large_currency = self.ui_icons["kamas"]

        self.server = tk.StringVar(root, store.active_server())
        self.server_caption = tk.StringVar(root)
        self.status = tk.StringVar(root)
        self.catalog_status = tk.StringVar(root, "Chargement du catalogue…")
        self.query = tk.StringVar(root)
        self.catalog_show_ingredients = tk.BooleanVar(root, False)
        self.catalog_show_craftable = tk.BooleanVar(root, True)
        self.item_lot = tk.StringVar(root)

        self.pending_sheet = None
        self.sheet_origin = None
        root.bind("<Tab>", self.page_focus, add="+")
        root.bind("<Shift-Tab>", lambda e: self.page_focus(e, True), add="+")
        root.bind("<Escape>", self.return_from_sheet, add="+")
        self.build_layout()
        self.show_page("Fiche")
        self.root.bind("<Map>", self.schedule_window_header, add="+")
        self.server.trace_add("write", self.server_changed)
        self.query.trace_add("write", lambda *_: self.refresh_catalog_view(reset=True))
        self.server_changed()
        Thread(target=self.load_icons, args=(self.cached_jobs,), daemon=True).start()
        for _ in range(3):
            Thread(target=self.load_icons, args=(self.icon_jobs,), daemon=True).start()
        self.root.after(120, self.apply_icons)
        self.root.after(30_000, self.refresh_relative_dates)
        self.run_job(lambda: load_catalog(self.data_path / "catalogue.json"), self.loaded_catalog,
                     lambda _: self.update_catalog())
        root.update_idletasks()
        self.configure_window_header()
        self.show_saved_window()
        self.queue_preparation()

    def show_saved_window(self):
        saved = self.store.window_placement()
        if saved is not None:
            *bounds, maximized = saved
            if restore_window_placement(self.root, bounds) and maximized:
                self.root.state("zoomed")
                return
        self.root.deiconify()

    def build_layout(self):
        self.header = tk.Canvas(self.root, width=1, height=46, background=colors.WINE, highlightthickness=0, borderwidth=0)
        self.header.pack(fill="x")
        self.header_image = None
        self.header_background = self.header.create_image(0, 0, anchor="nw")
        title_font = banner_font(self.root)
        logo = self.ui_icons["prifus"]
        self.brand_width = logo.width() + 6 + title_font.measure(APP_NAME)
        self.logo_item = self.header.create_image(0, 23, image=logo, anchor="w")
        self.title_items = banner_title(self.header, 0, 23, APP_NAME, title_font, anchor="w")
        self.header_title_font = title_font
        self.settings_button = GameButton(
            self.header, "", self.settings, image=self.ui_icons["parametres"], background=colors.WINE, flat=True,
        )
        window_button = {"background": colors.WINE, "flat": True, "width": 32}
        pinned = self.root.attributes("-topmost")
        self.pin_button = GameButton(
            self.header, "", self.toggle_pin, image=self.ui_icons["epingle-active" if pinned else "epingle"],
            **window_button,
        )
        minimize = GameButton(self.header, "", self.root.iconify, image=self.ui_icons["reduire"], **window_button)
        self.maximize_button = GameButton(
            self.header, "", self.toggle_maximized, image=self.ui_icons["agrandir"], **window_button,
        )
        close = GameButton(self.header, "", self.close, image=self.ui_icons["fermer"], **window_button)
        self.window_actions = (minimize, self.maximize_button, close)
        self.header.bind("<Configure>", self.draw_header)

        pages = ("Fiche", "Catalogue", "Favoris")
        self.tabs = Tabs(self.root, pages, self.show_page)
        self.tabs.pack(fill="x")

        footer = ttk.Frame(self.root, style="Footer.TFrame", padding=(10, 8))
        footer.pack(side="bottom", fill="x")
        self.capture_button = GameButton(
            footer, "Démarrer la lecture", self.toggle_reader, primary=True, image=self.ui_icons["lecture"],
            background=colors.BACKGROUND, icon_offset=2, padding=24,
        )
        self.capture_button.set_enabled(False)
        ttk.Label(footer, textvariable=self.server_caption, style="Footer.TLabel").pack(
            side="left", padx=(0, 12),
        )
        self.capture_button.pack(side="right")
        self.reading_progress = ReadingProgress(footer)
        status = ttk.Label(footer, textvariable=self.status, style="Footer.Small.TLabel", wraplength=430, justify="left")
        status.pack(side="left", fill="x", expand=True)
        status.bind("<Configure>", lambda event: status.configure(wraplength=max(100, event.width)))
        self.footer_border = tk.Frame(self.root, height=1, background=colors.BORDER)
        self.footer_border.pack(side="bottom", fill="x")

        self.page_frame = ttk.Frame(self.root, padding=(0, 0, 0, 6))
        self.page_frame.pack(fill="both", expand=True)
        self.pages = {
            label: ttk.Frame(self.page_frame, style="Surface.TFrame")
            for label in pages
        }
        self.build_comparison(self.pages["Fiche"])
        self.build_catalog(self.pages["Catalogue"])
        self.build_favorites(self.pages["Favoris"])

    def draw_header(self, _event=None):
        width, height = self.header.winfo_width(), self.header.winfo_height()
        if width < 2 or height < 3:
            return
        if self.header_image is None or (width, height) != (self.header_image.width(), self.header_image.height()):
            self.header_image = header_gradient(self.header, width, height)
            self.header.itemconfigure(self.header_background, image=self.header_image)
        brand_left = (width - self.brand_width) // 2
        self.header.coords(self.logo_item, brand_left, 23)
        title_x = brand_left + self.ui_icons["prifus"].width() + 6
        for item, dx, dy in self.title_items:
            self.header.coords(item, title_x + dx, 23 + dy)

        right = width - 14
        actions = (self.pin_button, *self.window_actions) if self.custom_header else (self.pin_button,)
        for button in reversed(actions):
            right -= button.winfo_reqwidth()
            button.backdrop = self.header_image, right, 5
            button.place(x=right, y=5)
            button.draw()
        self.settings_button.backdrop = self.header_image, 12, 5
        self.settings_button.place(x=12, y=5)
        self.settings_button.draw()

    def schedule_window_header(self, event):
        if event.widget == self.root:
            self.root.after_idle(self.configure_window_header)

    def configure_window_header(self):
        dark_caption(self.root)
        if not remove_native_caption(self.root):
            return
        if self.custom_header:
            return
        self.custom_header = True
        self.draw_header()
        bind_window_drag(self.root, self.header)
        bind_window_rounding(self.root, radius=12)
        self.root.bind("<Configure>", self.update_maximize_button, add="+")
        self.update_maximize_button()

    def toggle_pin(self):
        pinned = not self.root.attributes("-topmost")
        self.root.attributes("-topmost", pinned)
        self.pin_button.image = self.ui_icons["epingle-active" if pinned else "epingle"]
        self.pin_button.draw()

    def toggle_maximized(self):
        self.root.state("normal" if self.root.state() == "zoomed" else "zoomed")

    def update_maximize_button(self, event=None):
        if event is not None and event.widget != self.root:
            return
        maximized = self.root.state() == "zoomed"
        icon = self.ui_icons["restaurer" if maximized else "agrandir"]
        if event is None or self.maximize_button.image != icon:
            self.maximize_button.image = icon
            self.maximize_button.draw()

    def page_focus(self, event, reverse=False):
        # Tk considers covered siblings viewable when traversing with Tab.
        hidden = tuple(str(page) + "." for pages, current in (
            (self.pages, self.active_tab), (self.favorite_pages, self.favorite_tab)
        ) for label, page in pages.items() if label != current)
        hidden += tuple(str(window) + "." for window, _ in self.prepared.values())
        target = event.widget
        visited = set()
        while target and target not in visited:
            visited.add(target)
            target = target.tk_focusPrev() if reverse else target.tk_focusNext()
            if target and not str(target).startswith(hidden):
                target.focus_set()
                break
        return "break"

    def show_page(self, label):
        if self.active_tab == label:
            return
        if self.active_tab:
            self.sheet_origin = None
            self.root.focus_set()
        if label == "Fiche" and self.pending_sheet:
            self.display(self.name, self.item_id)
        slide(self.pages, self.active_tab, label)
        self.tabs.set_active(label)
        self.active_tab = label
        if label == "Catalogue":
            self.root.after_idle(self.sync_catalog_row_limit_to_viewport)
        elif label == "Favoris":
            self.root.after_idle(self.sync_favorite_tables)

    def build_catalog(self, parent):
        controls = ttk.Frame(parent, style="Surface.TFrame", padding=(12, 9))
        controls.pack(fill="x")
        self.catalog_search = SearchBox(controls, self.query, self.ui_icons["recherche"], width=213)
        self.catalog_search.pack(side="left")
        filters = ttk.Frame(controls, style="Surface.TFrame")
        filters.pack(side="left", padx=(10, 0))
        self.catalog_ingredient_filter = self.catalog_icon_filter(
            filters, self.catalog_show_ingredients, "recette", "Ingrédient de recette",
        )
        self.catalog_craft_filter = self.catalog_icon_filter(
            filters, self.catalog_show_craftable, "craft", "Fabricable",
        )
        self.refresh_button = GameButton(controls, "Actualiser", self.update_catalog)
        self.refresh_button.hint = ReadingHint(self.refresh_button, show_date=False)
        self.refresh_button.hint.text = "Mettre à jour le catalogue"
        self.refresh_button.pack(side="right")
        self.catalog_listing = ttk.Frame(parent, style="Surface.TFrame")
        self.catalog_listing.pack(fill="both", expand=True, padx=10)
        self.catalog_list = RowList(
            self.catalog_listing, (("Prix HDV", 122), ("Prix du craft", 122), ("", 52), ("", 58)),
            self.catalog_row, self.currency, open_item=self.open_catalog_item,
            select_item=self.prepare_catalog_item,
            stars=self.stars, toggle=self.toggle_catalog_favorite, reach_end=self.catalog_reach_end,
            copy_icon=self.ui_icons["copier"],
        )
        self.catalog_list.pack(fill="both", expand=True)
        self.catalog_more = GameButton(self.catalog_listing, "Afficher plus", self.show_more_catalog)
        self.catalog_listing.bind("<Configure>", self.position_catalog_more)
        self.catalog_list.canvas.bind("<Configure>", self.position_catalog_more, add="+")
        self.catalog_list.canvas.bind("<Motion>", self.queue_sheet, add="+")
        self.catalog_list.canvas.bind("<Leave>", self.queue_sheet, add="+")

    def build_favorites(self, parent):
        self.favorite_tabs = Tabs(parent, ("Liste", "Ingrédients"), self.show_favorite_tab)
        self.favorite_tabs.pack(fill="x")
        viewport = ttk.Frame(parent)
        viewport.pack(fill="both", expand=True)
        self.favorite_pages = {
            label: ttk.Frame(viewport, style="Surface.TFrame", padding=(10, 0))
            for label in ("Liste", "Ingrédients")
        }
        self.favorite_best = tk.BooleanVar(parent)
        self.favorite_checks = []
        listing = self.favorite_pages["Liste"]
        self.favorite_list = RowList(
            listing,
            (("Prix HDV", 122), ("Prix du craft", 122), ("Exclure", 58)),
            self.favorite_list_row, self.currency, name_heading="Nom",
            open_item=self.open_favorite_item, select_item=self.select_favorite_item,
            copy_icon=self.ui_icons["copier"],
            check_images=self.root.checkbox_images[:2], toggle_check=self.toggle_favorite_exclude,
        )
        self.favorite_list.pack(fill="both", expand=True)
        self.favorite_hdv_total, self.favorite_craft_total, self.favorite_craft_remaining = self.build_totals(
            listing, ("Total HDV", "Total craft", "Total restant"),
        )
        recipes = self.favorite_pages["Ingrédients"]
        self.favorite_recipe_list = self.build_ingredient_table(recipes, favorite=True)
        self.favorite_recipe_list.pack(fill="both", expand=True)
        self.favorite_recipe_total, self.favorite_recipe_remaining = self.build_totals(
            recipes, ("Total à acheter", "Total restant"),
        )
        self.favorite_empty = ttk.Label(listing, style="SurfaceMuted.TLabel")
        self.favorite_empty.pack(side="bottom", anchor="w", pady=6)
        self.favorite_recipe_empty = ttk.Label(recipes, style="SurfaceMuted.TLabel")
        self.favorite_recipe_empty.pack(side="bottom", anchor="w", pady=6)
        self.show_favorite_tab("Liste")

    def sync_favorite_tables(self):
        cancel(self.favorite_pages["Liste"].master)
        self.favorite_list.refresh()
        self.update_ingredient_table(self.favorite_recipe_list, self.favorite_parts)
        self.update_favorite_details()

    def show_favorite_tab(self, label):
        if label == self.favorite_tab:
            return
        slide(self.favorite_pages, self.favorite_tab, label)
        self.favorite_tab = label
        self.favorite_tabs.set_active(label)
        if label == "Ingrédients":
            self.root.after_idle(self.update_ingredient_table, self.favorite_recipe_list, self.favorite_parts)

    def build_totals(self, parent, headings):
        footer = ttk.Frame(parent, style="Surface.TFrame", padding=(0, 4))
        footer.pack(fill="x", side="bottom")
        switch = ttk.Frame(footer, style="Surface.TFrame")
        switch.pack(side="left", anchor="s")
        self.favorite_checks.append(self.price_switch(switch, self.favorite_best, self.refresh_favorites))
        totals = ttk.Frame(footer, style="Surface.TFrame")
        totals.pack(side="right")
        return [self.price_line(totals, heading) for heading in headings]

    def price_line(self, parent, title):
        line = ttk.Frame(parent, style="Surface.TFrame")
        line.pack(anchor="e")
        ttk.Label(line, text=title, style="PriceCaption.TLabel").pack(side="left", padx=(0, 7))
        value = MoneyLabel(line, self.currency)
        value.pack(side="left")
        return value

    def catalog_icon_filter(self, parent, variable, icon_key, hint):
        line = ttk.Frame(parent, style="Surface.TFrame")
        line.pack(side="left", padx=(0, 14))
        check = TableCheckbutton(line, surface=True, variable=variable)
        check.pack(side="left", padx=(0, 5))
        trace = variable.trace_add("write", lambda *_: self.refresh_catalog_view(reset=True))
        check.bind("<Destroy>", lambda _: variable.trace_remove("write", trace))
        icon = tk.Label(line, image=self.ui_icons[icon_key], background=colors.SURFACE, cursor="hand2")
        icon.pack(side="left")
        icon.bind("<Button-1>", lambda _: check.invoke())
        for widget in (icon, check):
            widget.hint = ReadingHint(widget, show_date=False)
            widget.hint.text = hint
        check.icon = icon
        return check

    @staticmethod
    def price_switch(parent, variable, command):
        check = TableCheckbutton(parent, surface=True, variable=variable, command=command)
        check.pack(side="left")
        caption = ttk.Label(parent, text="Afficher les meilleurs prix", style="SurfaceMuted.TLabel", cursor="hand2")
        caption.pack(side="left", padx=5)

        def sync_caption(*_):
            caption.configure(foreground=colors.GOLD if variable.get() else colors.MUTED)

        sync_caption()
        check.sync_caption = sync_caption
        trace = variable.trace_add("write", sync_caption)
        caption.bind("<Destroy>", lambda _: variable.trace_remove("write", trace))
        caption.bind("<Button-1>", lambda _: check.invoke())
        for widget in (caption, check):
            widget.hint = ReadingHint(widget, show_date=False)
            widget.hint.text = "Meilleur prix unitaire, avec revente du surplus hors taxe"
        return check

    def build_comparison(self, parent):
        self.empty = ttk.Frame(parent, style="Surface.TFrame", padding=20)
        ttk.Label(self.empty, text="Aucun objet sélectionné", style="EmptyHeading.TLabel").pack(pady=(0, 6))
        ttk.Label(
            self.empty, text="Affichez un objet en jeu ou ouvrez sa fiche dans le catalogue.",
            style="SurfaceMuted.TLabel", justify="center",
        ).pack()
        self.empty.place(relx=.5, rely=.43, anchor="center")

        self.comparison = ttk.Frame(parent, style="Surface.TFrame")
        self.comparison.columnconfigure(0, weight=1)
        self.heading = ItemHeading(self.comparison, self.toggle_favorite)
        self.heading.grid(row=0, column=0, sticky="ew")
        self.favorite_button = self.heading.favorite
        self.item_market = SheetPrice(self.heading, self.currency, "HDV")
        self.cost_labels = [SheetPrice(self.heading, self.currency, title) for title in ("Craft", "Restant", "Économie")]
        self.heading.prices = [self.item_market]
        actions = ttk.Frame(self.comparison, style="Surface.TFrame")
        actions.grid(row=1, column=0, sticky="ew", padx=12, pady=8)
        self.best = tk.BooleanVar(parent)
        self.best_check = self.price_switch(actions, self.best, lambda: self.display(self.name, self.item_id))
        self.prices_button = GameButton(actions, "Voir les prix", lambda: self.open_prices((self.name, self.item_id)))
        self.prices_button.pack(side="right")
        self.comparison.rowconfigure(2, weight=1)
        self.table = self.build_ingredient_table(self.comparison)
        self.table.grid(row=2, column=0, sticky="nsew", padx=12)

    def build_ingredient_table(self, parent, *, favorite=False):
        headings = ("", "Nom", "Requis", "Possédé", "Tout", "Prix")
        table = ScrollTable(parent, headings)
        table.pool = []
        table.entries = []
        table.is_favorite = favorite
        table.after_idle(self.reserve_ingredients, table, 8)
        table.select_part = self.select_favorite_ingredient if favorite else self.select_ingredient
        table.parts = None
        table.validate_quantity = (table.register(lambda value: not value or (
            value.isascii() and value.isdecimal() and len(value) <= 12
        )), "%P")
        return table

    def refresh_catalog_view(self, *, reset=False):
        rows = list(self.catalog.search(self.query.get())) if self.catalog else []
        words = normalize(self.query.get()).split()
        rows.extend(entry for entry in self.legacy_history if all(word in normalize(entry[0]) for word in words))
        rows = [row for row in rows if self.catalog_row_matches_filters(row)]
        # Stable sort keeps unseen items in the catalogue's alphabetical order.
        rows.sort(key=lambda row: self.seen.get(row, "") if isinstance(row, int) else self.legacy_history[row],
                  reverse=True)
        self._catalog_rows_all = tuple(rows)
        if reset or self._catalog_row_limit < 1:
            self._catalog_showing_more = False
            self._catalog_row_limit = min(len(rows), self.catalog_page_size())
        else:
            self._catalog_row_limit = min(self._catalog_row_limit, len(rows))
        self.catalog_list.set_rows(rows[:self._catalog_row_limit], reset=reset)
        self.update_catalog_more_button()
        self.root.after_idle(self.position_catalog_more)

    def sync_catalog_row_limit_to_viewport(self):
        if self._catalog_showing_more or not self._catalog_rows_all:
            return
        target = min(len(self._catalog_rows_all), self.catalog_page_size())
        if self._catalog_row_limit >= target:
            return
        self._catalog_row_limit = target
        self.catalog_list.set_rows(self._catalog_rows_all[:self._catalog_row_limit])
        self.update_catalog_more_button()

    def catalog_page_size(self):
        count = self.catalog_list.visible_count()
        if count < 1:
            self.catalog_list.update_idletasks()
            count = self.catalog_list.visible_count()
        return max(1, count)

    def catalog_reach_end(self):
        self.show_more_catalog()

    def show_more_catalog(self):
        total = len(self._catalog_rows_all)
        if self._catalog_row_limit >= total:
            return
        self._catalog_showing_more = True
        self._catalog_row_limit = min(total, self._catalog_row_limit + self.catalog_page_size())
        self.catalog_list.set_rows(self._catalog_rows_all[:self._catalog_row_limit])
        self.update_catalog_more_button()

    def catalog_list_content_bottom(self):
        table = self.catalog_list
        if not table.rows:
            return table.header_height
        rows = min(len(table.rows), table.visible_count())
        return table.header_height + rows * table.row_height

    def position_catalog_more(self, _event=None):
        if len(self._catalog_rows_all) <= self._catalog_row_limit:
            return
        listing = self.catalog_listing
        width = listing.winfo_width()
        if width < 2:
            return
        top = self.catalog_list.winfo_y() + self.catalog_list_content_bottom()
        bottom = listing.winfo_height()
        if bottom <= top:
            top = self.catalog_list.winfo_y()
        self.catalog_more.place(x=width // 2, y=(top + bottom) // 2, anchor="center")

    def update_catalog_more_button(self):
        if len(self._catalog_rows_all) > self._catalog_row_limit:
            self.catalog_listing.tk.call("raise", self.catalog_more._w)
            self.position_catalog_more()
        else:
            self.catalog_more.place_forget()

    def refresh_readings(self):
        server = self.server.get()
        self.prices = self.store.server_prices(server) if server else {}
        self.catalog_costs.clear()
        self.seen = {}
        self.legacy_history = {}
        for identifier, name, seen in self.store.history(server):
            item_id = int(identifier[3:]) if identifier.startswith("id:") else None
            item = self.resolve_item(name, item_id)
            if item:
                self.seen[item.id] = max(seen, self.seen.get(item.id, ""))
            else:
                self.legacy_history[name, item_id] = seen
        self.refresh_catalog_view()
        self.refresh_favorites()

    def update_server_caption(self):
        version = f" · {self.catalog.version}" if self.catalog else ""
        self.server_caption.set((self.server.get() or UNKNOWN) + version)

    def server_changed(self, *_):
        server = self.server.get()
        self.update_server_caption()
        self.status.set("" if server else "Sélectionnez un serveur dans les paramètres.")
        self.stock = self.store.inventory(server)
        self.favorites = self.store.favorites(server)
        self.refresh_readings()
        if self.name:
            self.display(self.name, self.item_id)

    def catalog_row_matches_filters(self, row):
        if not self.catalog:
            return True
        if isinstance(row, int):
            item_id = row
        else:
            name, item_id = row
            item = self.resolve_item(name, item_id)
            if item is None:
                return True
            item_id = item.id
        if not self.catalog_show_ingredients.get() and item_id in self.catalog.ingredients:
            return False
        if not self.catalog_show_craftable.get() and item_id in self.catalog.recipes:
            return False
        return True

    def catalog_row(self, row):
        if not isinstance(row, int):
            name, item_id = row
            quote = self.get_prices(name, item_id).quote(1)
            return Row(name, "", (self.to_amount(quote, lot_note(quote, 1)), Amount(), (), ""))
        item = self.catalog.items[row]
        name = item.name or f"Objet nº {item.id}"
        output, price, craft = self.item_costs(name, item.id, item)
        badges = tuple(
            (caption, self.ui_icons[icon])
            for icon, caption, present in (
                ("recette", "Ingrédient de recette", item.id in self.catalog.ingredients),
                ("craft", "Fabricable", item.id in self.catalog.recipes),
            )
            if present
        )
        note = lot_note(price, output) or (f"×{output}" if output > 1 else "")
        return Row(
            name, self.icon(item),
            (self.to_amount(price, note), self.to_amount(craft), badges,
             item.id in self.favorites if self.server.get() else ""),
        )

    def item_costs(self, name, item_id, item):
        identifier = Store.item_key(name, item_id)
        if identifier not in self.catalog_costs:
            recipe = self.recipe_for(name, item_id, item)
            output, parts = recipe if recipe else (1, ())
            craft = self.ingredients_cost(parts) if recipe else Quote()
            self.catalog_costs[identifier] = output, self.get_prices(name, item_id).quote(output), craft
        return self.catalog_costs[identifier]

    @staticmethod
    def to_amount(quote, note="", *, empty=UNKNOWN):
        return Amount(quote.value, note, empty=empty, market=quote.market, date=quote.date)

    def queue_sheet(self, event):
        listing = self.catalog_list
        row = listing.hover
        if row == getattr(listing, "warming", None):
            return
        listing.warming = row
        if getattr(listing, "warm_job", None):
            listing.after_cancel(listing.warm_job)
            listing.warm_job = None
        if row is not None:
            listing.warm_job = listing.after(90, self.prepare_catalog_item, row)

    def prepare_catalog_item(self, row):
        if (not isinstance(row, int) or self.active_tab != "Catalogue"
                or not self.catalog or row not in self.catalog.items):
            return
        item = self.catalog.items[row]
        name = item.name or f"Objet nº {row}"
        # Lay out the selected recipe while the catalogue still covers it.
        # A single click must not change the last opened item.
        if self.pending_sheet != (name, row):
            self.pending_sheet = (name, row)
            self.render_sheet(name, row)

    def open_catalog_item(self, row):
        if isinstance(row, int):
            item = self.catalog.items[row]
            self.open_item(item.name or f"Objet nº {item.id}", row)
        else:
            self.open_item(*row)

    def open_item(self, name, item_id):
        origin = self.active_tab
        self.display(name, item_id)
        self.show_page("Fiche")
        if origin in ("Catalogue", "Favoris"):
            self.sheet_origin = origin

    def return_from_sheet(self, _event):
        if self.sheet_origin and self.active_tab == "Fiche" and not self.root.grab_current():
            self.show_page(self.sheet_origin)
            return "break"

    def resolve_item(self, name, item_id):
        if self.catalog:
            return self.catalog.items.get(item_id) if item_id is not None else self.catalog.identify(name)
        return None

    def get_prices(self, name, item_id=None):
        row = self.prices.get(self.store.item_key(name, item_id))
        if row is not None:
            return row
        if item_id is not None and self.catalog and self.catalog.identify(name):
            return self.prices.get(key(name), Prices())
        return Prices()

    def recipe_for(self, name, item_id, item):
        if item:
            recipe = self.catalog.recipes.get(item.id)
            if not recipe:
                return False
            quantity, parts = recipe
            return quantity, [
                (self.catalog.items[part].name or f"Objet nº {part}", part, count) for part, count in parts
            ]
        old_recipe = self.store.recipe(name) if item_id is None else None
        if isinstance(old_recipe, Recipe):
            return old_recipe.quantity, [(part, None, count) for part, count in old_recipe.ingredients]
        return old_recipe

    def display(self, name, item_id=None, highlight=None):
        self.pending_sheet = None
        changed = (name, item_id) != (self.name, self.item_id)
        self.name, self.item_id = name, item_id
        if changed:
            self.selected_part = None
        parts = self.ingredient_parts = self.render_sheet(name, item_id)
        if highlight is not None:
            self.selected_part = next(((part, part_id) for part, part_id, _ in parts if part_id == highlight), None)
        if self.selected_part not in {(part, part_id) for part, part_id, _ in parts}:
            self.selected_part = None
        self.paint_ingredients()

    def render_sheet(self, name, item_id):
        if not name:
            self.comparison.pack_forget()
            self.empty.place(relx=.5, rely=.43, anchor="center")
            return ()
        self.empty.place_forget()
        self.comparison.pack(fill="both", expand=True)
        item = self.resolve_item(name, item_id)
        self.show_item_art(item)
        metadata = []
        if item and item.level is not None:
            metadata.append(f"Niveau {item.level}")
        if item and item.kind:
            metadata.append(item.kind)
        self.favorite_button.update_state(bool(item and item.id in self.favorites), bool(item and self.server.get()))
        recipe = self.recipe_for(name, item_id, item)
        parts = recipe[1] if recipe else ()
        output, price, full = self.item_costs(name, item_id, item)
        self.show_quote(self.item_market, price, "Item")
        self.item_lot.set(lot_note(price, output) or (f"Pour {output} objets" if output > 1 else ""))
        self.heading.note = self.item_lot.get()
        self.update_ingredient_table(self.table, parts)
        if recipe is False:
            caption = ""
            self.heading.prices = [self.item_market]
            for label in self.cost_labels:
                label.place_forget()
        else:
            count = len(parts)
            caption = "Recette indisponible" if recipe is None else f"{count} ingrédient" + ("s" if count != 1 else "")
            self.heading.prices = [self.item_market, *self.cost_labels]
            self.update_craft_totals(price, full, recipe, parts)
        self.heading.show(name, " • ".join(metadata), caption)
        if parts:
            self.table.grid()
        else:
            self.table.grid_remove()
        self.comparison.rowconfigure(2, weight=1 if parts else 0)
        return parts

    def update_craft_totals(self, price, full, recipe, parts):
        best = self.best.get()
        if recipe and best:
            full = self.ingredients_cost(parts, best=True)
        remaining = self.ingredients_cost(parts, remaining=True, best=best) if recipe else Quote()
        for label, quote in zip(self.cost_labels, (full, remaining)):
            self.show_quote(label, quote, "Item", empty="Incomplet")
        savings = self.cost_labels[2]
        dates = [date for date in (price.date, full.date) if date]
        value = price.value - full.value if price.value is not None and full.value is not None else None
        style = "Positive" if value and value > 0 else "Negative" if value else "Savings"
        savings.show(value, style=f"{style}.TLabel", signed=True, date=max(dates, default=None), empty="Incomplet")

    def ingredients_cost(self, parts, *, remaining=False, best=False):
        return total_quote(
            self.get_prices(name, item_id).quote(self.remaining(name, item_id, count) if remaining else count, best=best)
            for name, item_id, count in parts
        )

    def remaining(self, name, item_id, count):
        return max(0, count - self.stock.get(Store.item_key(name, item_id), 0))

    def show_quote(self, label, quote, style, *, empty=UNKNOWN, prefix=""):
        suffix = "Market" if quote.market and quote.value is not None else "Estimate"
        label.hint.caption = "Prix moyen" if not quote.market and quote.value is not None and quote.date else ""
        label.show(quote.value, empty=f"{prefix}{empty}", prefix=prefix, date=quote.date,
                   style=f"{style}{suffix}.TLabel")

    def build_ingredient_row(self, table, row):
        entry = SimpleNamespace(part=None, server=None, state=None, updating=False)
        entry.icon = table.add(ttk.Label(table.body, style="TableRow.TLabel"), row, 0)
        copier = self.ui_icons["copier"]
        name_cell = ttk.Frame(table.body, style="TableRow.TFrame")
        name_row = ttk.Frame(name_cell, style="TableRow.TFrame")
        title = ttk.Label(name_row, style="TableRow.TLabel", anchor="w")
        copy_btn = CopyNameButton(name_row, copier, lambda: entry.part[0] if entry.part else "")
        copy_room = copy_button_outer(copier) + COPY_NAME_GAP
        title.pack(side="left", anchor="w")
        copy_btn.pack(side="left", anchor="w", padx=(COPY_NAME_GAP, 0))
        name_row.pack(side="left", anchor="w", fill="y")
        name_cell.bind(
            "<Configure>",
            lambda event: title.configure(wraplength=max(40, event.width - copy_room - 4)),
        )
        entry.title = title
        entry.name_cell = table.add(name_cell, row, 1, "ew")
        entry.required = table.add(ttk.Label(table.body, style="TableSmall.TLabel"), row, 2, "")
        entry.owned = tk.StringVar(table)
        entry.check = tk.BooleanVar(table)
        entry.field = table.add(ttk.Entry(
            table.body, style="Stock.TEntry", width=6, justify="center", textvariable=entry.owned,
            validate="key", validatecommand=table.validate_quantity,
        ), row, 3, "")
        entry.checkbox = table.add(TableCheckbutton(
            table.body, variable=entry.check,
            command=lambda: entry.owned.set(str(entry.part[2] if entry.check.get() else 0))
            if entry.server == self.server.get() and entry.part else None,
        ), row, 4, "")
        entry.price = table.add(MoneyLabel(table.body, self.currency), row, 5, "e")

        entry.backdrop = table.backdrops[row]
        cells = [entry.icon, entry.name_cell, entry.required, entry.checkbox, entry.price]

        def hover(event):
            active = event.type == tk.EventType.Enter
            color = colors.ROW_HOVER if active else colors.TABLE_ROW
            entry.field.state(["user1" if active else "!user1"])
            entry.backdrop.hovered = active
            entry.backdrop.row_color = color
            entry.backdrop.itemconfigure("all", fill=color)
            for cell in cells:
                if isinstance(cell, tk.Canvas):
                    cell.configure(background=color)
                else:
                    cell.state(["user1" if active else "!user1"])
            title.state(["user1" if active else "!user1"])
            name_row.state(["user1" if active else "!user1"])
            copy_btn.set_background(color)

        for cell in (*cells, entry.field, entry.backdrop, title, copy_btn, name_row):
            cell.bind("<Enter>", hover, add="+")
            cell.bind("<Button-1>", lambda _: table.select_part(entry.part[:2])
                      if entry.server == self.server.get() and entry.part else None, add="+")
            if cell not in (entry.field, entry.checkbox):
                cell.configure(cursor="hand2")
                cell.bind("<Double-Button-1>", lambda _: self.open_prices(entry.part[:2], entry.icon))
            cell.bind("<Leave>", hover, add="+")

        def stock_changed(*_):
            if not entry.updating and entry.server == self.server.get() and entry.part:
                self.update_stock(Store.item_key(*entry.part[:2]), int(entry.owned.get() or "0"))

        trace = entry.owned.trace_add("write", stock_changed)
        entry.field.bind("<Destroy>", lambda _: entry.owned.trace_remove("write", trace))
        return entry

    @staticmethod
    def outline_ingredient(entry, selected):
        outline = colors.GOLD if entry.part and entry.part[:2] == selected else ""
        if getattr(entry.backdrop, "row_outline", "") != outline:
            entry.backdrop.row_outline = outline
            entry.backdrop.itemconfigure("all", outline=outline)

    def render_ingredient_row(self, table, entry, part):
        name, item_id, count = part
        server = self.server.get()
        reassigned = (entry.part, entry.server) != (part, server)
        if reassigned:
            if entry.part and entry.part[:2] != part[:2] and table.focus_get() == entry.field:
                table.canvas.focus_set()
            entry.part, entry.server = part, server
            entry.title.configure(text=name)
            entry.required.configure(text=format_amount(count))
            selected = self.favorite_selected_part if table.is_favorite else self.selected_part
            self.outline_ingredient(entry, selected)
        image = self.icon(self.resolve_item(name, item_id))
        quantity = self.stock.get(Store.item_key(name, item_id), 0)
        prices = self.get_prices(name, item_id)
        entered = entry.owned.get()
        if int(entered or "0") != quantity or (not entered and (reassigned or table.focus_get() != entry.field)):
            entry.updating = True
            try:
                entry.owned.set(str(quantity))
            finally:
                entry.updating = False
        best = self.favorite_best.get() if table.is_favorite else self.best.get()
        state = image, quantity, bool(server), prices, count, best
        if entry.state == state:
            return
        previous = entry.state
        entry.state = state
        if previous is None or previous[0] != image:
            entry.icon.configure(image=image)
        if previous is None or previous[2] != bool(server):
            enabled = "normal" if server else "disabled"
            entry.field.configure(state=enabled)
            entry.checkbox.configure(state=enabled)
        entry.check.set(quantity >= count)
        needed = max(0, count - quantity)
        quote = prices.quote(needed, best=best)
        self.show_quote(entry.price, quote, "Row")

    def reserve_ingredients(self, table, count):
        for row in range(len(table.pool), count):
            first = len(table.rows)
            entry = self.build_ingredient_row(table, row)
            entry.cells = (entry.backdrop, *table.rows[first:])
            table.pool.append(entry)
            for cell in entry.cells:
                cell.grid_remove()
            table.body.rowconfigure(row, minsize=0)

    def update_ingredient_table(self, table, parts):
        parts = tuple(parts)
        layout = table.parts != parts or len(table.entries) != len(parts)
        if layout:
            self.reserve_ingredients(table, len(parts))
            for row, entry in enumerate(table.pool):
                visible = row < len(parts)
                for cell in entry.cells:
                    if visible:
                        cell.grid()
                    else:
                        cell.grid_remove()
                table.body.rowconfigure(row, minsize=56 if visible else 0)
            table.parts = parts
            table.entries = table.pool[:len(parts)]
            table.canvas.yview_moveto(0)
        for part, entry in zip(parts, table.entries):
            self.render_ingredient_row(table, entry, part)
        if layout or parts:
            table.layout()
        if getattr(table, "is_favorite", False) and parts:
            table.after_idle(table.layout)

    def update_stock(self, identifier, owned):
        if self.stock.get(identifier, 0) == owned:
            return
        self.store.set_owned(self.server.get(), identifier, owned)
        self.stock[identifier] = owned
        if self.ingredient_parts:
            self.update_ingredient_table(self.table, self.ingredient_parts)
            item = self.resolve_item(self.name, self.item_id)
            _, price, full = self.item_costs(self.name, self.item_id, item)
            self.update_craft_totals(price, full, True, self.ingredient_parts)
            self.heading.layout()
        self.refresh_favorites()

    def select_ingredient(self, part):
        self.selected_part = None if self.selected_part == part else part
        self.paint_ingredients()

    def paint_ingredients(self):
        for entry in getattr(self.table, "entries", ()):
            self.outline_ingredient(entry, self.selected_part)

    def build_prices(self):
        # Separate windows keep the price panel opaque over the translucent shade.
        shade = tk.Toplevel(self.root, background="#303030")
        host = tk.Toplevel(shade)
        for window, owner in ((shade, self.root), (host, shade)):
            window.withdraw()
            window.overrideredirect(True)
            window.transient(owner)
            window.attributes("-topmost", self.root.attributes("-topmost"))
        shade.attributes("-alpha", 0)
        host.attributes("-alpha", 0)
        dialog = InlineDialog(host, "Détail du prix", on_dismiss=shade.destroy, item_header=True)
        dialog.body.configure(padding=0)
        banner = tk.Canvas(dialog.body, width=318, height=76, highlightthickness=0, background=colors.SURFACE)
        banner.pack(fill="x")
        frame = ttk.Frame(dialog.body, style="Surface.TFrame", padding=(12, 9))
        frame.pack(fill="x")
        frame.columnconfigure(1, weight=1)
        close = GameButton(dialog.actions, "Fermer", dialog.dismiss)
        close.pack(side="right")
        dialog.bind("<Button-1>", dialog.dismiss)
        shade.bind("<Button-1>", dialog.dismiss)
        prepared_theme = colors.name
        gradient = item_gradient(banner, 318, 76)
        rows = self.build_lots(frame)

        def show(part, icon):
            nonlocal gradient
            if prepared_theme != colors.name:
                dialog.refresh_colors()
                close.refresh_colors()
                banner.configure(background=colors.SURFACE)
                gradient = item_gradient(banner, 318, 76)
            for window in (host, shade):
                window.attributes("-topmost", self.root.attributes("-topmost"))
            self.lot_frame = frame
            self.show_details(rows, self.get_prices(*part))
            self.present_prices(part, icon, dialog, banner, gradient, close)
        return shade, show

    def open_prices(self, part, icon=None):
        self.take_dialog("prices", self.build_prices, part, icon)

    def present_prices(self, part, icon, dialog, banner, gradient, close):
        host = dialog.master
        shade = host.master
        title = banner.create_text(81, 0, text=part[0], width=226, anchor="w", fill=colors.TEXT,
                                   font=ITEM_FONT)
        bounds = banner.bbox(title)
        height = max(76, bounds[3] - bounds[1] + 20)
        banner.configure(height=height)
        banner.coords(title, 81, height // 2)
        banner.gradient = gradient if height == 76 else item_gradient(banner, 318, height)
        banner.tag_lower(banner.create_image(0, 0, anchor="nw", image=banner.gradient))
        banner.item = self.resolve_item(*part)
        banner.art = banner.create_image(40, height // 2, image=self.icon(banner.item, full_size=True))
        self.lot_banner = banner
        host.update_idletasks()
        w, h = dialog.panel.winfo_reqwidth(), dialog.panel.winfo_reqheight()
        x, y = self.root.winfo_rootx(), self.root.winfo_rooty()
        width, height = self.root.winfo_width(), self.root.winfo_height()
        shade.geometry(f"{width}x{height}+{x}+{y}")
        if icon is None:
            icon = self.heading
            cx, cy = icon.coords(icon.art)
        else:
            cx, cy = icon.winfo_width() / 2, icon.winfo_height() / 2
        center = icon.winfo_rootx() + cx, icon.winfo_rooty() + cy
        host.geometry(f"{w}x{h}+{x + (width-w)//2}+{y + (height-h)//2}")
        shade.attributes("-alpha", .01)
        shade.deiconify()
        host.deiconify()
        dialog.open(close)
        host.lift()
        host.attributes("-alpha", .01)
        host.after_idle(host.lift)
        # Native children finish painting after mapping. Capture the panel only
        # once the price labels and the icon have been drawn.
        host.update()
        if not host.winfo_exists() or dialog.closing:
            return
        if sys.platform == "win32":
            bind_window_rounding(host, radius=dialog.header.radius)
        layer = dialog._overlay = Overlay.capture(host, visible=False)

        def move(progress):
            shade.attributes("-alpha", .55 * progress)
            if layer and progress < 1 and layer.zoom(progress, center):
                host.attributes("-alpha", 0)
            else:
                host.attributes("-alpha", progress)
                if layer:
                    layer.hide()

        dialog.motion = move
        animate(dialog, dialog.render_motion)

    def select_favorite_ingredient(self, part):
        self.favorite_selected_part = None if self.favorite_selected_part == part else part
        self.update_favorite_details()

    def update_favorite_details(self):
        part = self.favorite_selected_part
        if part and not any((name, item_id) == part for name, item_id, _ in self.favorite_parts):
            self.favorite_selected_part = None
        for entry in getattr(self.favorite_recipe_list, "entries", ()):
            self.outline_ingredient(entry, self.favorite_selected_part)

    def build_lots(self, frame):
        rows = {}
        for index, size in enumerate(LOTS, 1):
            ttk.Label(frame, text=f"Lot de {format_amount(size)}", style="PriceCaption.TLabel").grid(
                row=index, column=0, sticky="w", padx=(0, 9),
            )
            price = MoneyLabel(frame, self.currency)
            price.grid(row=index, column=1, sticky="e", padx=(0, 10))
            label = ttk.Label(frame, style="PriceNote.TLabel")
            label.grid(row=index, column=2, sticky="w")
            rows[size] = price, label
        return rows

    def show_details(self, rows, prices):
        offers = prices.offers or {}
        for size, (price, label) in rows.items():
            amount, date = offers.get(size, (None, prices.no_offers_at))
            price.configure(style="ItemMarket.TLabel" if amount else "PriceCaption.TLabel")
            price.show(amount, empty="Aucune offre" if date else UNKNOWN, date=date)
            label.reading_date = date
            if date:
                label.configure(text=relative_date(date))

    def update_favorite_button(self):
        item = self.resolve_item(self.name, self.item_id) if self.name else None
        self.favorite_button.update_state(bool(item and item.id in self.favorites), bool(item and self.server.get()))

    def toggle_favorite(self):
        item = self.resolve_item(self.name, self.item_id)
        if item:
            self.toggle_item_favorite(item)

    def toggle_catalog_favorite(self, item_id):
        self.toggle_item_favorite(self.catalog.items[item_id])

    def toggle_item_favorite(self, item):
        if self.server.get():
            name = item.name or f"Objet nº {item.id}"
            self.set_favorite(item.id, name, None if item.id in self.favorites else False)
            self.update_favorite_button()
            self.catalog_list.refresh()

    def set_favorite(self, item_id, name, excluded):
        self.store.set_favorite(self.server.get(), item_id, name, excluded)
        self.favorites = self.store.favorites(self.server.get())
        self.refresh_favorites()

    def refresh_favorites(self):
        if self.favorite_draw_job is None:
            self.favorite_draw_job = self.root.after_idle(self.draw_favorites)

    def favorite_list_row(self, key):
        server, item_id, name, skip, item, recipe, output, price, craft = self.favorite_list_payload[key]
        count = sum(size * lots for size, lots in price.lots) or output
        title = f"{name} ×{count}" if count > 1 else name
        note = lot_note(price, output) or (f"×{output}" if output > 1 else "")
        craft_empty = "Sans recette" if recipe is False else "Incomplet"
        craft_amount = self.to_amount(craft, empty=craft_empty)
        tint = None
        if price.market and price.value is not None and craft.value is not None:
            tint = colors.NEGATIVE if craft.value > price.value else colors.POSITIVE
        if tint:
            craft_amount = Amount(
                craft_amount.value, craft_amount.note, empty=craft_amount.empty,
                market=craft_amount.market, date=craft_amount.date, tint=tint,
            )
        return Row(title, self.icon(item), (self.to_amount(price, note), craft_amount, RowCheck(skip)), copy_name=name)

    def select_favorite_item(self, key):
        self.favorite_selection = key

    def open_favorite_item(self, key):
        server, item_id = key
        if server == self.server.get():
            name = self.favorites[item_id][0]
            self.open_item(name, item_id)

    def toggle_favorite_exclude(self, key):
        server, item_id = key
        if server == self.server.get():
            name, skip = self.favorites[item_id]
            self.set_favorite(item_id, name, False if skip else True)

    def draw_favorites(self):
        self.favorite_draw_job = None
        server = self.server.get()
        entries = sorted(self.favorites, key=lambda item_id: (normalize(self.favorites[item_id][0]), item_id))
        rows = []
        payload = {}
        hdv_prices = []
        counts = Counter()
        recipes_missing = False
        for item_id in entries:
            name, skip = self.favorites[item_id]
            item = self.resolve_item(name, item_id)
            recipe = self.recipe_for(name, item_id, item)
            output, price, craft = self.item_costs(name, item_id, item)
            if recipe and self.favorite_best.get():
                craft = self.ingredients_cost(recipe[1], best=True)
            key = str(server), item_id
            rows.append(key)
            payload[key] = (server, item_id, name, skip, item, recipe, output, price, craft)
            if not skip:
                hdv_prices.append(price)
            if skip:
                continue
            if recipe:
                for part, part_id, quantity in recipe[1]:
                    counts[part, part_id] += quantity
            elif recipe is None:
                recipes_missing = True
        self.favorite_parts = tuple(
            (name, item_id, quantity)
            for (name, item_id), quantity in sorted(counts.items(), key=lambda entry: (normalize(entry[0][0]), entry[0][1] or 0))
        )
        total = self.ingredients_cost(self.favorite_parts, best=self.favorite_best.get())
        remaining = self.ingredients_cost(self.favorite_parts, remaining=True, best=self.favorite_best.get())
        if recipes_missing:
            total = Quote(date=total.date)
            remaining = Quote(date=remaining.date)
        self.favorite_list_payload = payload
        reset = self.favorite_row_server != server
        self.favorite_list.set_rows(rows, reset=reset)
        if self.favorite_selection in payload:
            self.favorite_list.selected = self.favorite_selection
        elif reset:
            self.favorite_list.selected = None
        self.favorite_row_server = server
        prompt = "Ajoutez des favoris depuis leur fiche." if server else "Sélectionnez un serveur."
        self.favorite_empty.configure(text="" if entries else prompt)
        self.show_quote(self.favorite_hdv_total, total_quote(hdv_prices), "Item", empty="Incomplet")
        self.show_quote(self.favorite_craft_total, total, "Item", empty="Incomplet")
        self.show_quote(self.favorite_craft_remaining, remaining, "Item", empty="Incomplet")
        if self.favorite_recipe_server != server:
            self.favorite_recipe_list.parts = None
        self.update_ingredient_table(self.favorite_recipe_list, self.favorite_parts)
        self.favorite_recipe_server = server
        self.show_quote(self.favorite_recipe_total, total, "Item", empty="Incomplet")
        self.show_quote(self.favorite_recipe_remaining, remaining, "Item", empty="Incomplet")
        self.favorite_recipe_empty.configure(text=(
            "Au moins une recette est indisponible." if recipes_missing else
            "" if self.favorite_parts else "Aucun ingrédient à acheter pour les favoris inclus."
        ))
        self.update_favorite_details()
    def refresh_relative_dates(self):
        self.catalog_list.refresh()
        self.favorite_list.refresh()
        if self.favorite_parts:
            self.update_ingredient_table(self.favorite_recipe_list, self.favorite_parts)
        frame = getattr(self, "lot_frame", None)
        if frame and frame.winfo_exists():
            for label in frame.winfo_children():
                if getattr(label, "reading_date", None):
                    label.configure(text=relative_date(label.reading_date))
        self.root.after(30_000, self.refresh_relative_dates)

    def run_job(self, work, on_success, on_error):
        result = Queue(maxsize=1)

        def worker():
            try:
                result.put((on_success, work()))
            except Exception as error:
                result.put((on_error, error))

        def poll():
            try:
                callback, value = result.get_nowait()
            except Empty:
                self.root.after(40, poll)
            else:
                callback(value)

        Thread(target=worker, daemon=True).start()
        self.root.after(40, poll)

    def catalog_badge(self):
        if self.catalog:
            recipes = len(self.catalog.recipes)
            items = len(self.catalog.craft_scope)
            return (
                f"Catalogue {self.catalog.version}  ·  "
                f"{format_amount(recipes)} {'recette' if recipes == 1 else 'recettes'}  ·  "
                f"{format_amount(items)} {'objet' if items == 1 else 'objets'}"
            )
        return "Catalogue indisponible"

    def loaded_catalog(self, catalog):
        if catalog:
            self.use_catalog(catalog)
        self.update_catalog()

    def sync_catalog_refresh(self):
        self.refresh_button.set_enabled(
            self.catalog is not None and self.reader is None and not self.starting,
        )

    def use_catalog(self, catalog):
        self.catalog = catalog
        self.update_server_caption()
        self.catalog_status.set(self.catalog_badge())
        self.refresh_readings()
        if self.name:
            self.display(self.name, self.item_id)
        if not self.starting:
            self.capture_button.set_enabled(True)
        self.sync_catalog_refresh()

    def update_catalog(self):
        if self.reader is not None:
            return
        self._catalog_job_generation += 1
        generation = self._catalog_job_generation
        self.refresh_button.set_enabled(False)
        if self.catalog is None:
            self.catalog_status.set("Vérification du catalogue…")
        version = self.catalog.version if self.catalog else None
        path = self.data_path / "catalogue.json"

        def work():
            return generation, refresh_catalog(path, version)

        def finished(payload):
            job_generation, catalog = payload
            if job_generation != self._catalog_job_generation:
                return
            self.catalog_updated(catalog)

        def failed(error):
            if generation != self._catalog_job_generation:
                return
            self.catalog_error(error)

        self.run_job(work, finished, failed)

    def catalog_updated(self, catalog):
        if catalog:
            self.use_catalog(catalog)
        else:
            self.sync_catalog_refresh()

    def catalog_error(self, error):
        self.catalog_status.set(self.catalog_badge())
        self.sync_catalog_refresh()
        if self.catalog is None:
            self.status.set(f"Import du catalogue impossible. {error}")
        elif self.reader is None:
            self.status.set("Mise à jour indisponible · catalogue local conservé.")

    def load_icons(self, jobs):
        while True:
            icon = jobs.get()
            try:
                payload = fetch_icon(self.data_path / "icones", icon,
                                     cache_only=jobs is self.cached_jobs, refresh=jobs is self.icon_jobs)
            except (OSError, ValueError):
                payload = None
            if jobs is self.cached_jobs and not payload:
                self.icon_jobs.put(icon)
            else:
                self.icon_results.put((icon, payload))

    def icon(self, item, *, full_size=False):
        if item is None or item.icon is None:
            return ""
        if item.icon not in self.requested_icons:
            self.requested_icons.add(item.icon)
            self.cached_jobs.put(item.icon)
        images = self.item_images if full_size else self.icon_images
        return images.get(item.icon, "")

    def show_item_art(self, item):
        image = self.icon(item, full_size=True)
        self.heading.itemconfigure(self.heading.art, image=image)

    def apply_icons(self):
        # Defer image decoding and table redraws while a reveal is in progress.
        for view in (self.root.grab_current(), self.pages["Fiche"].master,
                     self.favorite_pages["Liste"].master):
            if getattr(view, "_motion_job", None):
                self.root.after(50, self.apply_icons)
                return
        changed = False
        for _ in range(6):
            try:
                icon, payload = self.icon_results.get_nowait()
            except Empty:
                break
            if payload:
                try:
                    photo = tk.PhotoImage(master=self.root, data=payload)
                    dimension = max(photo.width(), photo.height())
                    self.icon_images[icon] = round_icon(photo.subsample(max(1, (dimension + 31) // 32)), radius=5)
                    self.item_images[icon] = photo.subsample(max(1, (dimension + 63) // 64))
                    changed = True
                    self.failed_icons.discard(icon)
                    continue
                except tk.TclError:
                    pass
            if icon not in self.failed_icons:
                self.failed_icons.add(icon)
                self.root.after(3000, self.icon_jobs.put, icon)
            else:
                self.root.after(60000, self.requested_icons.discard, icon)
        if changed:
            banner = getattr(self, "lot_banner", None)
            if banner and banner.winfo_exists():
                banner.itemconfigure(banner.art, image=self.icon(banner.item, full_size=True))
            if self.pending_sheet:
                name, row = self.pending_sheet
                self.show_item_art(self.resolve_item(name, row))
                self.update_ingredient_table(self.table, self.table.parts)
            elif self.name:
                item = self.resolve_item(self.name, self.item_id)
                self.show_item_art(item)
            if self.ingredient_parts is not None and not self.pending_sheet:
                self.update_ingredient_table(self.table, self.ingredient_parts)
            self.favorite_list.refresh()
            self.update_ingredient_table(self.favorite_recipe_list, self.favorite_parts)
            self.catalog_list.refresh()
        self.root.after(120, self.apply_icons)

    def refresh_page_colors(self):
        # Keep Tk image names stable for buttons and catalogue badges.
        for key, source in load_icons(self.root).items():
            self.root.tk.call(self.ui_icons[key], "copy", source, "-compositingrule", "set")
        for target, source in zip(self.stars, favorite_stars(self.root)):
            self.root.tk.call(target, "copy", source, "-compositingrule", "set")

        self.header.configure(background=colors.WINE)
        self.header_image = None
        for button in (self.settings_button, self.pin_button, *self.window_actions):
            button.configure(background=colors.WINE)
        self.draw_header()
        self.footer_border.configure(background=colors.BORDER)
        self.capture_button.refresh_colors(colors.BACKGROUND)
        self.reading_progress.refresh_colors()
        self.refresh_button.refresh_colors()
        self.catalog_more.refresh_colors()
        self.prices_button.refresh_colors()
        for check in (self.best_check, *self.favorite_checks):
            check.sync_caption()
        self.tabs.refresh_colors()
        self.favorite_tabs.refresh_colors()
        self.catalog_search.refresh_colors()
        for check in (self.catalog_ingredient_filter, self.catalog_craft_filter):
            check.icon.configure(background=colors.SURFACE)
        self.catalog_list.canvas.configure(background=colors.SURFACE)
        self.catalog_list.track.refresh_colors()
        self.catalog_list.refresh()
        self.favorite_list.canvas.configure(background=colors.SURFACE)
        self.favorite_list.track.refresh_colors()
        self.favorite_list.refresh()
        self.heading.refresh_colors()
        for price in (self.item_market, *self.cost_labels):
            price.refresh_colors()
        for table in (self.table, self.favorite_recipe_list):
            table.refresh_colors()

    def cancel_preparation(self, event):
        if event.widget is self.root and self.prepare_job:
            self.root.after_cancel(self.prepare_job)

    def queue_preparation(self):
        if self.prepare_job is None:
            self.prepare_job = self.root.after_idle(self.prepare_dialogs)

    def prepare_dialogs(self):
        self.prepare_job = None
        for name, build in (("settings", self.build_settings), ("help", self.build_help),
                            ("prices", self.build_prices)):
            if name in self.prepared or name in self.open_dialogs:
                continue
            self.prepared[name] = build()
            window, _ = self.prepared[name]
            if isinstance(window, InlineDialog):
                # Lay out and paint the controls below the visible application.
                clip_view(window, (0, 0, 0, 0))
                window.lower()
                window.place(x=0, y=0, width=self.root.winfo_width(), height=self.root.winfo_height())

    def take_dialog(self, name, build, *args):
        window, show = self.prepared.pop(name, None) or build()
        self.open_dialogs.add(name)

        def replenish(event):
            if event.widget is window:
                self.open_dialogs.discard(name)
                self.queue_preparation()

        window.bind("<Destroy>", replenish, add="+")
        show(*args)

    def show_help(self):
        self.take_dialog("help", self.build_help)

    def build_help(self):
        dialog = InlineDialog(self.root, f"Comment utiliser {APP_NAME}")
        width = min(650, max(620, self.root.winfo_width()) - 70)
        height = min(600, max(640, self.root.winfo_height()) - 165)
        content = ttk.Frame(dialog.body, style="Surface.TFrame", width=width, height=height)
        content.pack()
        content.pack_propagate(False)
        guide = tk.Text(content, wrap="word", borderwidth=0, highlightthickness=0, cursor="arrow",
                        background=colors.SURFACE, foreground=colors.TEXT, font=("Montserrat Medium", -14), spacing2=3, padx=8)
        track = TableScrollbar(content, guide.yview_moveto)
        track.pack(side="right", fill="y")
        guide.configure(yscrollcommand=track.set)
        guide.pack(fill="both", expand=True)
        guide.tag_configure("title", foreground=colors.GOLD, font=("Montserrat Bold", -16), spacing1=12, spacing3=5)
        guide.tag_configure("accent", foreground=colors.GOLD)
        guide.tag_configure("bullet", lmargin1=8, lmargin2=24, spacing3=3)
        guide.insert("end", "Prifus compare le prix d’achat d’un objet en hôtel de vente au coût de sa "
                     "fabrication à partir des prix relevés dans Dofus sur votre serveur.\n")
        guide.insert("end", "Pour commencer\n", "title")
        for number, step in enumerate((
            "Choisissez le serveur sur lequel enregistrer les prix.",
            "Ouvrez Dofus et cliquez sur « Démarrer la lecture » dans Prifus.",
        ), 1):
            guide.insert("end", f"{number}.  ", ("bullet", "accent"))
            guide.insert("end", step + "\n", "bullet")
        line = ttk.Frame(guide, width=width - 24, height=1)
        ttk.Separator(line).place(relwidth=1, relheight=1)
        guide.window_create("end", window=line, pady=5)
        guide.insert("end", "\n")
        sections = (
            ("Lecture du jeu", (
                "Gardez la fenêtre d’achat d’un objet ouverte pour que Prifus lise son contenu et l’enregistre.",
                "Vous pouvez également parcourir les infobulles des ingrédients d’une recette pour mémoriser "
                "les prix moyens. Laissez chaque infobulle affichée environ 2 secondes.",
            )),
            ("Catalogue", (
                "Double-cliquez sur un objet du catalogue pour ouvrir sa fiche.",
            )),
            ("Fiche", (
                "Cliquez sur « Voir les prix » pour afficher les prix des lots HDV de l’objet en fiche.",
                "Double-cliquez sur un ingrédient pour afficher les prix de ses lots HDV.",
            )),
            ("Favoris", (
                "Ajoutez des objets aux favoris depuis le catalogue ou la fiche d’un objet.",
                "Un objet exclu reste dans vos favoris. Il ne compte plus dans les totaux et ses ingrédients "
                "ne sont plus comptabilisés dans la liste des ingrédients.",
            )),
            ("Afficher les meilleurs prix", (
                "Cochez cette option pour calculer le coût des ingrédients au tarif unitaire le plus bas, "
                "même si vous devez acheter un lot plus grand.",
                "Prifus estime le coût du meilleur lot, avec revente des ingrédients excédentaires, "
                "sans prise en compte de la taxe de remise en vente.",
            )),
            ("Autres infos", (
                "Prifus affiche en priorité le prix en HDV. À défaut, il affiche le prix moyen.",
                "Cliquez sur l’épingle pour garder la fenêtre de Prifus au-dessus du jeu.",
            )),
        )
        for title, tips in sections:
            guide.insert("end", title + "\n", "title")
            for tip in tips:
                guide.insert("end", "•  ", ("bullet", "accent"))
                guide.insert("end", tip + "\n", "bullet")
        guide.configure(state="disabled")

        close = GameButton(dialog.actions, "Fermer", dialog.close)
        close.pack(side="right")

        prepared_theme = colors.name

        def show():
            if prepared_theme != colors.name:
                guide.configure(background=colors.SURFACE)
                for tag in ("title", "accent"):
                    guide.tag_configure(tag, foreground=colors.GOLD)
                track.refresh_colors()
                close.refresh_colors()
                dialog.refresh_colors()
            content.configure(width=min(650, self.root.winfo_width() - 70),
                              height=min(600, self.root.winfo_height() - 165))
            dialog.open(guide, origin=self.help_button)

        return dialog, show

    def settings(self):
        self.take_dialog("settings", self.build_settings)

    def build_settings(self):
        original = colors.name
        dialog = InlineDialog(self.root, "Paramètres")
        pending = None
        accepted = False

        def repaint():
            nonlocal pending
            pending = None
            try:
                self.refresh_page_colors()
            finally:
                self.page_frame.pack(fill="both", expand=True)

        def before_close():
            if not dialog.foreground_motion:
                return
            if pending:
                dialog.after_cancel(pending)
            if not accepted and colors.name != original:
                self.page_frame.pack_forget()
                colors.use(original)
                configure_theme(self.root)
            if pending or not accepted:
                repaint()
            self.root.update_idletasks()
            dialog.motion = reveal_from(dialog, self.settings_button, foreground=True)

        dialog.before_close = before_close

        def preview(name):
            nonlocal pending
            if dialog.closing:
                return
            # The opening snapshot still contains the previous palette.
            cancel(dialog)
            dialog.render_motion(1)
            dialog.foreground_motion = True
            # Ttk redraws every mapped stock field on a style change, even
            # behind the full-screen settings panel. Keep all widgets alive.
            self.page_frame.pack_forget()
            colors.use(name)
            configure_theme(self.root)
            dialog.refresh_colors()
            selector.draw()
            for group in (server_controls, add_controls, actions):
                for button in group.winfo_children():
                    if isinstance(button, GameButton):
                        button.refresh_colors()
            # Paint the preview first and coalesce rapid keyboard selections.
            if pending:
                dialog.after_cancel(pending)
            pending = dialog.after_idle(repaint)

        content, actions = dialog.body, dialog.actions
        ttk.Label(content, text="Choix du thème", style="Section.TLabel").pack(anchor="w")
        picker = ThemePicker(content, preview)
        picker.pack(fill="x", pady=(3, 6))
        ttk.Separator(content).pack(fill="x", pady=(0, 10))
        servers = {key(name): name for name in self.store.servers()}
        added = {}
        selected = tk.StringVar(dialog, self.server.get())
        new_name = tk.StringVar(dialog)
        feedback = tk.StringVar(dialog)
        last_reading = tk.StringVar(dialog)
        ttk.Label(content, text="Serveur enregistré", style="Section.TLabel").pack(anchor="w")
        server_controls = ttk.Frame(content, style="Surface.TFrame")
        server_controls.pack(fill="x", pady=(5, 3))
        selector = Selector(server_controls, dialog, list(servers.values()), selected)
        selector.pack(side="left", fill="x", expand=True)
        ttk.Label(content, textvariable=last_reading, style="Small.TLabel").pack(anchor="w", pady=(0, 10))

        ttk.Label(content, text="Ajouter un serveur", style="Section.TLabel").pack(anchor="w")
        add_controls = ttk.Frame(content, style="Surface.TFrame")
        add_controls.pack(fill="x", pady=(5, 3))
        field = ttk.Entry(add_controls, textvariable=new_name)
        field.pack(side="left", fill="x", expand=True)
        ttk.Label(content, textvariable=feedback, style="SurfaceMuted.TLabel", wraplength=355).pack(anchor="w")

        ttk.Separator(content).pack(fill="x", pady=(13, 10))
        ttk.Label(content, text="Informations", style="Section.TLabel").pack(anchor="w")
        ttk.Label(content, textvariable=self.catalog_status, style="Small.TLabel").pack(anchor="w", pady=(2, 0))
        ttk.Label(content, text=f"{APP_NAME} {VERSION}", style="Small.TLabel").pack(anchor="w")
        help_button = GameButton(actions, "Aide", self.show_help)
        help_button.pack(side="left")

        def add():
            name = clean_name(new_name.get())
            if not name:
                feedback.set("Saisissez le nom du serveur à ajouter.")
                return
            canonical = servers.setdefault(key(name), name)
            added[key(canonical)] = canonical
            selector.values = list(servers.values())
            selected.set(canonical)
            new_name.set("")
            feedback.set("Serveur sélectionné. Validez pour l’utiliser.")

        def save():
            nonlocal accepted
            if dialog.closing:
                return
            try:
                self.store.save_settings(selected.get(), added.values(), picker.value)
            except (ValueError, sqlite3.Error) as error:
                feedback.set(str(error))
                return
            if self.server.get() != self.store.active_server():
                self.server.set(self.store.active_server())
            accepted = True
            dialog.close()

        def delete(name, *, confirmed=False):
            if not name:
                return
            try:
                self.store.delete_server(name, confirmed=confirmed)
            except ServerHasPrices:
                self.confirm_server_deletion(name, lambda: delete(name, confirmed=True))
                return
            except sqlite3.Error as error:
                feedback.set(str(error))
                return
            servers.pop(key(name), None)
            added.pop(key(name), None)
            selector.values = list(servers.values())
            if key(self.server.get()) == key(name):
                self.server.set(self.store.active_server())
            selected.set(self.server.get() or next(iter(servers.values()), ""))
            feedback.set(f"Serveur « {name} » supprimé.")

        def update_selection(*_):
            server = selected.get()
            remove.set_enabled(bool(server))
            seen = self.store.latest_reading(server) if server else None
            last_reading.set(f"Dernière lecture · {relative_date(seen)}" if seen else f"Dernière lecture : {UNKNOWN}")

        remove = GameButton(server_controls, "Supprimer", lambda: delete(selected.get()))
        remove.pack(side="right", padx=(6, 0))
        selected.trace_add("write", update_selection)
        update_selection()
        GameButton(add_controls, "Ajouter", add).pack(side="right", padx=(6, 0))
        field.bind("<Return>", lambda _: add())
        GameButton(actions, "Valider", save, primary=True).pack(side="right")
        GameButton(actions, "Annuler", dialog.dismiss).pack(side="right", padx=(0, 7))

        def show():
            self.help_button = help_button
            selected.set(self.server.get())
            dialog.open(selector if servers else field, origin=self.settings_button)

        return dialog, show

    def confirm_server_deletion(self, name, on_delete):
        dialog = InlineDialog(self.root, "Supprimer le serveur ?")
        content, actions = dialog.body, dialog.actions
        ttk.Label(
            content, text=f"Les relevés, les favoris et le stock de « {name} » seront supprimés définitivement.",
            style="SurfaceMuted.TLabel", wraplength=380,
        ).pack(anchor="w")

        def close(confirm=False):
            dialog.close()
            if confirm:
                on_delete()

        GameButton(actions, "Supprimer", lambda: close(True), primary=True).pack(side="right")
        cancel = GameButton(actions, "Annuler", close)
        cancel.pack(side="right", padx=(0, 7))
        dialog.open(cancel)

    def toggle_reader(self):
        if self.reader is not None:
            self.stop_reader("Lecture arrêtée.")
            return
        server = clean_name(self.server.get())
        if not server:
            self.settings()
            return
        self.starting = True
        self.capture_button.set_enabled(False)
        self.settings_button.set_enabled(False)
        self.sync_catalog_refresh()
        self.sync_reading_progress(True)
        self.status.set("Recherche de la fenêtre Dofus…")
        self.run_job(game_windows, lambda windows: self.choose_window(windows, server), self.reader_error)

    def choose_window(self, windows, server):
        if not windows:
            self.stop_reader("Ouvrez une fenêtre de Dofus 3, puis redémarrez la lecture.")
            return
        if len(windows) == 1:
            self.start_reader(windows[0], server)
            return
        dialog = InlineDialog(
            self.root, "Choisir une fenêtre Dofus", on_dismiss=lambda: self.stop_reader("Lecture annulée."),
        )
        content, actions = dialog.body, dialog.actions
        ttk.Label(content, text=f"Serveur · {server}", style="SurfaceMuted.TLabel").pack(anchor="w")
        selection = Selector(
            content, dialog, width=385,
            values=[f"{window['title']} (PID {window['process_id']})" for window in windows],
        )
        selection.pack(fill="x", pady=(8, 0))

        def choose():
            window = windows[selection.current()]
            dialog.close()
            self.start_reader(window, server)

        GameButton(actions, "Démarrer", choose, primary=True).pack(side="right")
        GameButton(actions, "Annuler", dialog.dismiss).pack(side="right", padx=(0, 7))
        dialog.open(selection)

    def start_reader(self, window, server):
        try:
            process = watch(window)
        except OSError as error:
            self.reader_error(error)
            return
        self.reader = process
        self.starting = False
        self.capture_button.set_label("Arrêter la lecture", primary=False)
        self.capture_button.set_enabled(True)
        self.sync_catalog_refresh()
        self.status.set("Lecture en cours · affichez une infobulle, une recette ou une offre en HDV.")
        self.previous_frames.clear()
        self.confirmed_frame.clear()
        self.market_session.clear()
        frames = Queue()

        def collect():
            error = "La fenêtre Dofus a été fermée."
            with process.stdout:
                for line in process.stdout:
                    try:
                        frame = json.loads(line)
                    except json.JSONDecodeError:
                        error = line.strip() or error
                        continue
                    frames.put((frame, None))
            process.wait()
            frames.put(({"stopped": error}, None))

        def poll():
            if self.reader is not process:
                return
            try:
                frame, error = frames.get_nowait()
            except Empty:
                pass
            else:
                if frame is None:
                    self.reader_error(error)
                    return
                if "stopped" in frame:
                    self.stop_reader(frame["stopped"])
                    return
                try:
                    self.handle_frame(frame, server)
                except (sqlite3.Error, ValueError) as error:
                    self.reader_error(error)
                    return
            self.root.after(35, poll)

        Thread(target=collect, daemon=True).start()
        self.root.after(35, poll)

    def reading_identification_pending(self, frame, current, stable, uncertain):
        if self.starting:
            return True
        if self.reader is None:
            return False
        if "unavailable" in frame:
            return False
        if uncertain:
            return True
        if current and not stable:
            return True
        if frame.get("views") and current:
            return not any(entry.offers for entry in self.confirmed_frame & current)
        return False

    def sync_reading_progress(self, pending):
        if pending:
            self.reading_progress.show()
        else:
            self.reading_progress.hide()

    def handle_frame(self, frame, server):
        if "unavailable" in frame:
            self.previous_frames.clear()
            self.confirmed_frame.clear()
            self.market_session.clear()
            self.status.set(frame["unavailable"])
            self.sync_reading_progress(False)
            return
        if self.catalog is None:
            return
        readings, uncertain = scan_frame(frame, self.catalog)
        parts = [part for reading in readings for part in reading_parts(reading)]
        current = set(parts)
        previous = set().union(*self.previous_frames)
        stable = current & previous
        newly_stable = stable - self.confirmed_frame
        recent = current | previous
        # A brief missed OCR result can occur between two matching samples.
        self.confirmed_frame &= recent
        self.confirmed_frame |= stable
        self.previous_frames.append(current)
        visible_markets = {entry.item.id for entry in recent if entry.offers}
        self.market_session = {
            identifier: offers for identifier, offers in self.market_session.items() if identifier in visible_markets
        }
        if uncertain:
            self.status.set("Identification incertaine · " + ", ".join(uncertain))
        elif frame.get("views") and not any(entry.offers for entry in self.confirmed_frame & current):
            self.status.set("HDV · en attente d’un lot et d’un prix concordants.")
        elif stable:
            names = list(dict.fromkeys(entry.item.name for entry in parts if entry in stable))
            self.status.set("Lecture en cours · " + ", ".join(names))
        else:
            self.status.set("Lecture en cours · affichez une infobulle, une recette ou une offre en HDV.")
        self.sync_reading_progress(self.reading_identification_pending(frame, current, stable, uncertain))
        if not newly_stable:
            return

        latest = combine_readings(entry for entry in parts if entry in newly_stable)
        recipe = next((entry.item for entry in parts if entry.recipe and entry in stable), None)
        target = recipe or self.resolve_item(self.name or "", self.item_id)
        highlight = None
        for entry in latest:
            if entry.recipe:
                if any(other.item.id == entry.item.id and not other.recipe for other in latest):
                    continue
            else:
                target_recipe = self.catalog.recipes.get(target.id) if target else None
                if target_recipe and any(part == entry.item.id for part, _ in target_recipe[1]):
                    highlight = entry.item.id
                elif recipe is None:
                    target = entry.item
            offers = None
            if entry.offers:
                session = self.market_session.setdefault(entry.item.id, {})
                offers = {}
                for size, price in entry.offers:
                    previous = session.get(size)
                    offers[size] = min(previous, price) if previous is not None and price is not None else price
                session.update(offers)
            self.store.save_reading(
                server, entry.item.name, entry.average, 1, offers, item_id=entry.item.id,
                migrate_name=self.catalog.identify(entry.item.name) == entry.item,
            )
        self.refresh_readings()
        if target:
            self.display(target.name, target.id, highlight)

    def stop_reader(self, status):
        process = self.reader
        self.reader = None
        self.starting = False
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
        self.settings_button.set_enabled(True)
        self.capture_button.set_label("Démarrer la lecture", primary=True)
        self.capture_button.set_enabled(self.catalog is not None)
        self.sync_catalog_refresh()
        self.sync_reading_progress(False)
        self.status.set(status)

    def reader_error(self, error):
        if isinstance(error, sqlite3.OperationalError) and "locked" in str(error).lower():
            self.stop_reader("Historique verrouillé. Fermez l’autre fenêtre Prifus ou réessayez.")
            return
        self.stop_reader(f"Lecture indisponible. {error}")

    def close(self):
        try:
            placement = window_placement(self.root)
            if placement is not None:
                self.store.set_window_placement(placement)
        finally:
            self.stop_reader("")
            self.root.destroy()


def data_directory(local_app_data):
    current = local_app_data / APP_NAME
    legacy = local_app_data / "Dofus Prix"
    if not current.exists() and legacy.is_dir():
        try:
            legacy.rename(current)
        except OSError:
            if not current.exists():
                # Another instance may still have the history database open.
                return legacy
    return current


def main():
    if sys.platform != "win32":
        raise SystemExit(f"{APP_NAME} nécessite Windows 10 ou 11.")
    set_app_id("Dewaxe.Prifus")
    root = tk.Tk()
    root.iconbitmap(default=str(APP_ICON))
    root.iconbitmap(str(APP_ICON))
    try:
        data_path = data_directory(Path(os.environ["LOCALAPPDATA"]))
        store = Store(data_path / "historique.sqlite3")
    except (OSError, sqlite3.Error) as error:
        root.withdraw()
        configure_theme(root)
        dialog, content, actions = dialog_shell(root, "Historique inaccessible")
        ttk.Label(content, text=str(error), style="Surface.TLabel", wraplength=420).pack(anchor="w")
        close = GameButton(actions, "Fermer", dialog.destroy, primary=True)
        close.pack(side="right")
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        show_dialog(dialog, root, close)
        root.wait_window(dialog)
        root.destroy()
        return
    try:
        App(root, store, data_path)
        root.mainloop()
    finally:
        store.close()
