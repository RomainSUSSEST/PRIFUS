import sys
import tkinter as tk
import unittest
from types import SimpleNamespace
from tkinter import ttk

from prifus.widgets import Amount, RowPrices, RowTitle, ViewportTable


class ViewportTableTest(unittest.TestCase):
    def test_catalog_scroll_and_hit_targets_use_complete_rows(self):
        from prifus.widgets import RowList

        root = self.create_root(420, 249)
        table = RowList(root, (), lambda key: SimpleNamespace(name=str(key), icon="", cells=()), None)
        table.pack(fill="both", expand=True)
        table.rows = list(range(20))
        root.update()
        for fraction in (.37, 1):
            table.scroll_to(fraction)
            root.update()
            self.assertEqual(table.offset % table.row_height, 0)
            last = table.header_height + len(table.names) * table.row_height
            self.assertLessEqual(last, table.canvas.winfo_height())
            self.assertIsNone(table.row_at(last))
        self.assertEqual(table.row_at(last-1), 19)

    def test_icon_cache_and_fallback(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from prifus.assets import ASSETS
        from prifus.catalog import fetch_icon

        image = (ASSETS / "icons" / "prifus.png").read_bytes()
        with TemporaryDirectory() as folder, patch("prifus.catalog.download") as download:
            directory = Path(folder)
            (directory / "1.png").write_bytes(image[:12])
            self.assertIsNone(fetch_icon(directory, 1, cache_only=True))
            download.assert_not_called()
            download.side_effect = [b"invalid", image]
            self.assertEqual(fetch_icon(directory, 1), image)
            self.assertEqual(fetch_icon(directory, 1, cache_only=True), image)
            self.assertEqual(download.call_count, 2)

    def test_selector_uses_theme_and_restores_dialog_grab(self):
        from prifus.palette import THEMES, colors
        from prifus.widgets import Selector

        root = self.create_root(420, 400)
        dialog = ttk.Frame(root)
        dialog.pack(fill="both", expand=True)
        selector = Selector(dialog, dialog, list("ABCDEFGHIJK"))
        selector.pack()
        root.update()
        self.addCleanup(colors.use, colors.name)
        for theme in THEMES:
            colors.use(theme)
            selector.draw()
            self.assertEqual(selector["background"], colors.SURFACE)
            selector.open()
            root.update()
            selector.move(10)
            selector.choose(SimpleNamespace(widget=selector.popup))
            self.assertEqual(selector.current(), 10)
            self.assertIs(root.grab_current(), dialog)

    def test_sheet_scrolls_by_whole_rows(self):
        from prifus.widgets import ScrollTable

        root = self.create_root(420, 249)
        table = ScrollTable(root, ("", "Nom"))
        table.pack(fill="both", expand=True)
        for row in range(8):
            table.add(ttk.Label(table.body, text=str(row)), row, 1)
        root.update()
        height = table.body.grid_bbox(0, 0)[3]
        for size in (249, 315, 400):
            root.geometry(f"420x{size}")
            root.update()
            table.canvas.yview_moveto(.37)
            self.assertEqual(table.canvas.winfo_height(), (size-table.header_height)//height*height)
            self.assertEqual(table.canvas.canvasy(0) % height, 0)

    def test_reveal_opens_at_button_and_retraces_its_path(self):
        from unittest.mock import patch
        from prifus.motion import reveal_from

        root = self.create_root(640, 800)
        button = ttk.Frame(root)
        button.place(x=20, y=700, width=60, height=30)
        dialog = ttk.Frame(root)
        root.update()
        dialog.closing = False
        with patch("prifus.motion.Overlay.capture", return_value=None), patch("prifus.motion.clip_view") as clip:
            reveal = reveal_from(dialog, button)
            reveal(0)
            self.assertEqual(clip.call_args.args[1], (50, 715, 50, 715))
            reveal(.5)
            middle = clip.call_args
            reveal(1)
            clip.assert_called_with(dialog)
            reveal(.5)
            self.assertEqual(clip.call_args, middle)

    @unittest.skipUnless(sys.platform == "win32", "Native transition overlay")
    def test_slide_reverses_without_resetting_position(self):
        from prifus.motion import slide

        root = self.create_root(400, 300)
        viewport = ttk.Frame(root)
        viewport.pack(fill="both", expand=True)
        pages = {name: ttk.Frame(viewport) for name in ("A", "B", "C")}
        slide(pages, None, "A")
        root.update()
        slide(pages, "A", "B")
        root.after(110, root.quit)
        root.mainloop()
        layer = viewport._overlay
        offset = layer.offset
        self.assertTrue(layer.buffer)
        self.assertTrue(-layer.width < offset < 0)
        slide(pages, "B", "A")
        self.assertEqual(viewport._overlay.offset, offset)
        self.assertIs(viewport.winfo_children()[-1], pages["A"])
        slide(pages, "A", "C")
        self.assertIsNone(layer.hwnd)
        root.after(500, root.quit)
        root.mainloop()
        for page in pages.values():
            self.assertEqual(page.winfo_ismapped(), page is pages["C"])
            self.assertEqual(page.winfo_x(), 0)
        self.assertIsNone(viewport._overlay)
        self.assertIs(viewport.winfo_children()[-1], pages["C"])
        self.assertEqual(pages["C"].winfo_x(), 0)
        self.assertIsNone(viewport._motion_job)

    def create_root(self, width, height):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        self.addCleanup(root.destroy)
        root.geometry(f"{width}x{height}+10000+10000")
        return root

    def wait_closed(self, dialog):
        root = dialog._root()
        finished = tk.BooleanVar(root)
        dialog.bind("<Destroy>", lambda _: finished.set(True), add="+")
        timeout = root.after(1500, finished.set, True)
        root.wait_variable(finished)
        root.after_cancel(timeout)
        self.assertFalse(dialog.winfo_exists())

    def check_rounded_window(self, host):
        import ctypes
        from ctypes import wintypes
        from prifus.chrome import window_handle, window_rect

        handle = window_handle(host)
        rect = window_rect(handle)
        width, height = rect.right - rect.left, rect.bottom - rect.top
        gdi = ctypes.windll.gdi32
        gdi.CreateRectRgn.restype = wintypes.HRGN
        region = wintypes.HRGN(gdi.CreateRectRgn(0, 0, 0, 0))
        try:
            self.assertTrue(ctypes.windll.user32.GetWindowRgn(wintypes.HWND(handle), region))
            self.assertTrue(gdi.PtInRegion(region, width // 2, height // 2))
            for x in (0, width - 1):
                for y in (0, height - 1):
                    self.assertFalse(gdi.PtInRegion(region, x, y))
        finally:
            gdi.DeleteObject(region)

    @unittest.skipUnless(sys.platform == "win32", "Native price zoom")
    def test_price_zoom_moves_and_scales_from_icon_center(self):
        from unittest.mock import patch
        from prifus.overlay import Overlay

        layer = Overlay()
        layer.width, layer.height = 300, 250
        layer.x, layer.y = 400, 200
        layer.buffer = 1
        with patch("prifus.overlay.stretch", return_value=True), patch.object(layer, "paint") as paint:
            layer.zoom(0, (90, 50))
            paint.assert_called_with(1, 72, 35, 36, 30)
            layer.zoom(.5, (90, 50))
            middle = paint.call_args
            self.assertEqual(middle.args[-2:], (168, 140))
            layer.zoom(1, (90, 50))
            paint.assert_called_with(1, 400, 200, 300, 250)
            layer.zoom(.5, (90, 50))
            self.assertEqual(paint.call_args, middle)

    def test_prepared_catalog_sheets_reuse_rows_without_changing_stock(self):
        from pathlib import Path
        from unittest.mock import patch
        from prifus.app import App, Store
        from prifus.catalog import Catalog

        root = self.create_root(650, 820)
        store = Store(Path(":memory:"))
        self.addCleanup(store.close)
        with patch.object(App, "run_job"), patch.object(App, "configure_window_header"), patch("prifus.app.Thread"):
            with patch.object(App, "apply_icons"), patch.object(App, "refresh_relative_dates"):
                app = App(root, store, Path("."))
            app.server.set("A")
            app.use_catalog(Catalog({
                "version": "test",
                "items": [(i, name, 1, "", None) for i, name in enumerate(
                    ("Arc", "Bois", "Pierre", "Anneau"), 1)],
                "recipes": [(1, 1, [(2, 4)]), (4, 1, [(3, 5), (2, 2)])],
            }))
            app.stock = {"id:2": 3, "id:3": 1}
            app.show_page("Catalogue")
            root.update()
            app.prepare_catalog_item(1)
            self.assertFalse(app.name)
            row = app.table.entries[0]
            self.assertEqual(row.owned.get(), "3")
            app.open_catalog_item(1)
            app.return_from_sheet(None)
            app.prepare_catalog_item(4)
            self.assertEqual(app.name, "Arc")
            app.show_page("Fiche")
            self.assertEqual(row.part, ("Bois", 2, 4))
            app.show_page("Catalogue")
            for identifier in (2, 4):
                app.prepare_catalog_item(identifier)
                app.open_catalog_item(identifier)
                root.update()
                self.assertEqual(len(app.table.entries), 0 if identifier == 2 else 2)
                app.return_from_sheet(None)
            self.assertIs(app.table.entries[0], row)
            self.assertEqual(row.part, ("Pierre", 3, 5))
            self.assertEqual(row.owned.get(), "1")
            self.assertEqual(app.stock, {"id:2": 3, "id:3": 1})
            self.assertEqual(store.inventory("A"), {})

    def test_sheet_prices_selection_and_lots(self):
        from pathlib import Path
        from unittest.mock import patch
        from prifus.app import App, Store, Prices
        from prifus.controls import InlineDialog

        root = self.create_root(620, 640)
        store = Store(Path(":memory:"))
        self.addCleanup(store.close)
        with patch.object(App, "run_job"), patch.object(App, "configure_window_header"), patch("prifus.app.Thread"):
            with patch.object(App, "apply_icons"), patch.object(App, "refresh_relative_dates"):
                app = App(root, store, Path("."))
            app.server.set("A")
            date = "2026-12-10T10:00:00+00:00"
            app.recipe_for = lambda *_: (1, [("Bois", None, 3)])
            app.prices = {"bois": Prices(offers={10: (101, date)}), "arc": Prices(average=120, average_at=date)}
            app.stock["bois"] = 1
            app.open_item("Arc", None)
            root.update()
            self.assertEqual(app.item_market.hint.caption, "Prix moyen")
            self.assertEqual([x.displayed_amount[0] for x in app.cost_labels], [101, 101, 19])
            app.best_check.invoke()
            root.update()
            self.assertEqual([x.displayed_amount[0] for x in app.cost_labels], [31, 21, 89])
            row = app.table.entries[0]
            self.assertEqual(row.price.displayed_amount[0], 21)
            self.assertEqual(row.field["style"], "Stock.TEntry")
            left, _, width, _ = app.table.body.grid_bbox(2, 0)
            self.assertAlmostEqual(row.required.winfo_x() + row.required.winfo_width() / 2,
                                   left + width / 2, delta=1)
            row.title.configure(wraplength=300)
            self.assertGreater(int(row.title.cget("wraplength")), 200)
            for cell in (row.icon, row.title, row.required, row.price, row.backdrop, row.checkbox):
                self.assertEqual(str(cell["cursor"]), "hand2")
            self.assertEqual(app.heading.winfo_width(), app.comparison.winfo_width())
            for line in app.heading.prices:
                self.assertEqual(line.itemcget(line.backdrop, "image"), str(app.heading.gradient))
                self.assertEqual(line.coords(line.backdrop), [-line.winfo_x(), -line.winfo_y()])
            for _ in range(2):
                row.price.event_generate("<ButtonPress-1>")
                row.price.event_generate("<ButtonRelease-1>")
                root.update()
            self.assertEqual(app.selected_part, ("Bois", None))
            self.assertIsInstance(root.grab_current(), InlineDialog)
            def check_panel():
                panel = root.grab_current().panel
                host = panel.winfo_toplevel()
                self.assertTrue(app.lot_frame.winfo_viewable())
                self.assertGreater(panel.winfo_width(), 300)
                if sys.platform == "win32":
                    self.check_rounded_window(host)
                self.assertTrue(host.tk.call("wm", "stackorder", host.master, "isabove", root))
                for window in (root, host.master):
                    self.assertTrue(host.tk.call("wm", "stackorder", host, "isabove", window))

            check_panel()
            prices = root.grab_current()
            prices.event_generate("<Button-1>", x=-10, y=15)
            self.wait_closed(prices)
            root.update()
            self.assertIsNone(root.grab_current())
            app.favorites = {1: ("Arc", False)}
            app.refresh_favorites()
            app.show_page("Favoris")
            root.update()
            self.assertEqual(app.favorite_craft_total.displayed_amount[0], 101)
            from prifus.palette import colors
            from prifus.model import Quote
            favorite = app.favorite_list.slots[0].controls
            for hdv, tint in ((Quote(120), None), (Quote(100, True), colors.NEGATIVE),
                              (Quote(101, True), colors.POSITIVE), (Quote(120, True), colors.POSITIVE),
                              (Quote(), None)):
                data = (*favorite.data[:-2], hdv, Quote(101, True))
                app.render_favorite_row(app.favorite_list, favorite, data)
                self.assertEqual(favorite.craft.itemcget(favorite.craft.lines[0][0], "fill"), tint or colors.TEXT)
            app.favorite_best.set(True)
            app.refresh_favorites()
            root.update()
            self.assertEqual(app.favorite_craft_total.displayed_amount[0], 31)
            app.show_favorite_tab("Ingrédients")
            root.update()
            self.assertEqual(app.favorite_recipe_remaining.displayed_amount[0], 21)
            app.pin_button.command()
            root.update()
            cell = app.favorite_recipe_list.slots[0].controls.price
            for _ in range(2):
                cell.event_generate("<ButtonPress-1>")
                cell.event_generate("<ButtonRelease-1>")
                root.update()
            self.assertIsInstance(root.grab_current(), InlineDialog)
            check_panel()
            root.grab_current().dismiss()

    def test_row_title_copies_full_item_name(self):
        from prifus.assets import clipboard_icon
        from prifus.widgets import RowTitle

        root = self.create_root(320, 120)
        face = ("Montserrat Medium", -14)
        title = RowTitle(root, face, wrap_limit=120, copy_icon=clipboard_icon(root))
        title.pack(fill="x")
        title.show("Anneau long ×42", copy="Anneau long")
        root.update()
        bbox = title.bbox(title.find_withtag("copy")[0])
        x = (bbox[0] + bbox[2]) // 2
        y = (bbox[1] + bbox[3]) // 2
        title.event_generate("<Button-1>", x=x, y=y)
        root.update()
        self.assertEqual(root.clipboard_get(), "Anneau long")

    def test_catalog_filters_ingredients_and_craftables(self):
        from pathlib import Path
        from unittest.mock import patch
        from prifus.app import App, Store
        from prifus.catalog import Catalog

        root = self.create_root(650, 520)
        store = Store(Path(":memory:"))
        self.addCleanup(store.close)
        with patch.object(App, "run_job"), patch.object(App, "configure_window_header"), patch("prifus.app.Thread"):
            with patch.object(App, "apply_icons"), patch.object(App, "refresh_relative_dates"):
                app = App(root, store, Path("."))
            app.use_catalog(Catalog({
                "version": "test",
                "items": [
                    (1, "Anneau", 1, "", None),
                    (2, "Bois", 1, "", None),
                    (3, "Pierre", 1, "", None),
                ],
                "recipes": [(1, 1, [(2, 1), (3, 1)])],
            }))
            app.show_page("Catalogue")
            root.update()
            self.assertEqual(set(app._catalog_rows_all), {1})
            app.catalog_show_ingredients.set(True)
            root.update()
            self.assertEqual(set(app._catalog_rows_all), {1, 2, 3})
            app.catalog_show_craftable.set(False)
            root.update()
            self.assertEqual(set(app._catalog_rows_all), {2, 3})

    def test_catalog_scroll_end_loads_more_rows(self):
        from pathlib import Path
        from unittest.mock import patch
        from prifus.app import App, Store
        from prifus.catalog import Catalog

        root = self.create_root(650, 520)
        store = Store(Path(":memory:"))
        self.addCleanup(store.close)
        items = [(i, f"Objet {i:02d}", 1, "", None) for i in range(1, 41)]
        recipes = [(i, 1, [(1, 1)]) for i in range(2, 41)]
        with patch.object(App, "run_job"), patch.object(App, "configure_window_header"), patch("prifus.app.Thread"):
            with patch.object(App, "apply_icons"), patch.object(App, "refresh_relative_dates"):
                app = App(root, store, Path("."))
            app.use_catalog(Catalog({"version": "test", "items": items, "recipes": recipes}))
            app.show_page("Catalogue")
            root.update()
            page = app.catalog_page_size()
            table = app.catalog_list
            table.scroll_to(1)
            root.update()
            self.assertGreater(len(table.rows), page)
            self.assertEqual(len(table.rows), page * 2)

    def test_catalog_defers_rows_until_afficher_plus(self):
        from pathlib import Path
        from unittest.mock import patch
        from prifus.app import App, Store
        from prifus.catalog import Catalog

        root = self.create_root(650, 520)
        store = Store(Path(":memory:"))
        self.addCleanup(store.close)
        items = [(i, f"Objet {i:02d}", 1, "", None) for i in range(1, 41)]
        recipes = [(i, 1, [(1, 1)]) for i in range(2, 41)]
        with patch.object(App, "run_job"), patch.object(App, "configure_window_header"), patch("prifus.app.Thread"):
            with patch.object(App, "apply_icons"), patch.object(App, "refresh_relative_dates"):
                app = App(root, store, Path("."))
            app.use_catalog(Catalog({"version": "test", "items": items, "recipes": recipes}))
            app.show_page("Catalogue")
            root.update()
            page = app.catalog_page_size()
            total = len(app._catalog_rows_all)
            self.assertGreater(total, page)
            self.assertEqual(len(app.catalog_list.rows), page)
            self.assertTrue(app.catalog_more.winfo_ismapped())
            app.show_more_catalog()
            root.update()
            self.assertEqual(len(app.catalog_list.rows), min(total, page * 2))
            app._catalog_row_limit = total
            app.catalog_list.set_rows(app._catalog_rows_all)
            app.update_catalog_more_button()
            self.assertFalse(app.catalog_more.winfo_ismapped())

    def test_catalog_information(self):
        from prifus.app import App

        app = App.__new__(App)
        app.catalog = None
        self.assertEqual(app.catalog_badge(), "Catalogue indisponible")
        app.catalog = SimpleNamespace(version="3.5", recipes=range(1), craft_scope=range(12345))
        self.assertEqual(app.catalog_badge(), "Catalogue 3.5  ·  1 recette  ·  12\u202f345 objets")

    def test_settings_apply_all_themes_without_a_server(self):
        from pathlib import Path
        from unittest.mock import patch
        from prifus.app import App, Store
        from prifus.controls import InlineDialog
        from prifus.palette import colors, THEMES, channels
        from prifus.widgets import ThemePicker

        root = self.create_root(620, 640)
        store = Store(Path(":memory:"))
        self.addCleanup(store.close)
        self.addCleanup(colors.use, colors.name)
        errors = []
        root.report_callback_exception = lambda _, error, tb: errors.append(error)
        with patch.object(App, "run_job"), patch.object(App, "configure_window_header"), patch("prifus.app.Thread"):
            with patch.object(App, "apply_icons"), patch.object(App, "refresh_relative_dates"):
                app = App(root, store, Path("."))
            root.update()
            root.geometry("620x640")
            root.update()
            self.assertEqual(set(app.prepared), {"settings", "help", "prices"})
            prepared = app.prepared["settings"][0]
            self.assertGreater(prepared.panel.winfo_width(), 1)
            app.settings()
            root.update()
            settings = root.grab_current()
            self.assertIs(settings, prepared)
            app.show_help()
            root.update()
            help_dialog = root.grab_current()
            self.assertLessEqual(help_dialog.panel.winfo_height(), root.winfo_height())
            self.assertLessEqual(help_dialog.panel.winfo_width(), root.winfo_width())
            guide = help_dialog.focus_target
            self.assertEqual(len(guide.tag_ranges("title")), 14)
            self.assertIn("taxe de remise en vente", guide.get("1.0", "end"))
            guide.yview_moveto(1)
            root.update()
            self.assertEqual(guide.yview()[1], 1)
            help_dialog.close()
            self.wait_closed(help_dialog)
            self.assertIs(root.grab_current(), settings)
            settings.dismiss()
            self.wait_closed(settings)
            self.assertFalse(root.attributes("-topmost"))
            for pinned, icon in ((True, "epingle-active"), (False, "epingle")):
                app.pin_button.command()
                root.update()
                self.assertEqual(root.attributes("-topmost"), pinned)
                self.assertIs(app.pin_button.image, app.ui_icons[icon])
            app.show_page("Favoris")
            for width in (960, 620):
                root.geometry(f"{width}x640+10000+10000")
                root.update()
                self.assertEqual(app.tabs.winfo_height(), app.favorite_tabs.winfo_height())
                self.assertEqual(app.tabs.winfo_rooty() + app.tabs.winfo_height(), app.favorite_tabs.winfo_rooty())
                self.assertEqual(app.favorite_list.winfo_width(), root.winfo_width() - 20)
            root.update()
            app.show_page("Catalogue")
            root.update()
            app.query.set("Arc")
            search = app.catalog_search
            search.event_generate("<Motion>", x=search.winfo_width() - 16, y=16)
            self.assertEqual(str(search["cursor"]), "hand2")
            search.event_generate("<Button-1>", x=search.winfo_width() - 16, y=16)
            self.assertEqual(app.query.get(), "")
            self.assertEqual(str(search["cursor"]), "")
            app.catalog_search.entry.focus_force()
            root.update()
            for _ in range(12):
                root.focus_get().event_generate("<Tab>")
                root.update()
                focused = str(root.focus_get())
                self.assertFalse(focused.startswith(str(app.pages["Favoris"]) + "."))
                self.assertFalse(focused.startswith(str(app.pages["Fiche"]) + "."))
                for cached, _ in app.prepared.values():
                    self.assertFalse(focused.startswith(str(cached) + "."))
            app.refresh_button.event_generate("<Enter>")
            self.assertEqual(app.refresh_button.hint.popup.winfo_children()[0]["text"], "Mettre à jour le catalogue")
            app.refresh_button.event_generate("<Leave>")
            for source in ("Favoris", "Catalogue"):
                app.show_page(source)
                app.open_item("Arc", None)
                self.assertEqual(app.active_tab, "Fiche")
                root.focus_force()
                root.update()
                root.event_generate("<Escape>")
                self.assertEqual(app.active_tab, source)
            for name in THEMES:
                app.settings()
                root.update()
                dialog = root.grab_current()
                self.assertLessEqual(dialog.panel.winfo_reqheight(), 640)
                self.assertLessEqual(dialog.panel.winfo_reqwidth(), 620)
                picker = next(w for w in dialog.body.winfo_children() if isinstance(w, ThemePicker))
                self.assertEqual(len(picker.swatches), 11)
                circle = picker.swatches[name]
                circle.event_generate("<Enter>")
                root.update()
                self.assertEqual(circle.hint.popup.winfo_children()[0]["text"], name)
                saved = store.theme_name()
                circle.event_generate("<Button-1>")
                root.update()
                self.assertEqual(picker.value, name)
                self.assertEqual(colors.name, name)
                self.assertEqual(colors.TAB_TEXT["hover"], "#FFFFFF")
                self.assertEqual(app.stars[2].get(11, 11), tuple(channels(THEMES[name][3])))
                self.assertEqual(store.theme_name(), saved)
                self.assertEqual(app.header["background"], THEMES[name][0])
                for table in (app.catalog_list, app.favorite_list, app.favorite_recipe_list, app.table):
                    self.assertEqual(table.canvas["background"], colors.SURFACE)
                    if table not in (app.catalog_list, app.favorite_list):
                        self.assertEqual(table.header["background"], colors.SURFACE)
                self.assertEqual(colors.PRIMARY_BUTTON_COLORS["normal"][1], THEMES[name][4])
                self.assertEqual(root.grab_current(), dialog)
                self.assertEqual(dialog["background"], colors.SUNKEN)
                self.assertEqual(dialog.winfo_width(), root.winfo_width())
                self.assertEqual(dialog.winfo_height(), root.winfo_height())
                self.assertIsNone(dialog._motion_job)
                if dialog._motion_job:
                    root.after(300, root.quit)
                    root.mainloop()
                self.assertIs(root.winfo_containing(root.winfo_rootx() + 2, root.winfo_rooty() + 2), dialog)
                gradient = dialog.header.gradient
                self.assertEqual(gradient.get(0, 10), tuple(channels(colors.HEADER_EDGE)))
                self.assertEqual(gradient.get(gradient.width() - 1, 10), gradient.get(0, 10))
                center = gradient.get(gradient.width() // 2, 10)
                self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(center, channels(colors.WINE))))
                next(w for w in dialog.actions.winfo_children() if w.text == "VALIDER").command()
                self.wait_closed(dialog)
                app.query.set(name)
                root.update()
                self.assertEqual(store.theme_name(), name)
                self.assertEqual(app.active_tab, "Catalogue")
                self.assertEqual(app.header["background"], THEMES[name][0])
                self.assertEqual(root.checkbox_images[1].get(4, 9), tuple(channels(THEMES[name][3])))
                self.assertFalse(errors, errors)

            app.settings()
            root.update()
            dialog = root.grab_current()
            picker = next(w for w in dialog.body.winfo_children() if isinstance(w, ThemePicker))
            field = next(w for group in dialog.body.winfo_children() for w in group.winfo_children()
                         if type(w) is ttk.Entry)
            field.insert(0, "Imagiro")
            circle = picker.swatches["Wabbit"]
            circle.focus_force()
            root.update()
            circle.event_generate("<Right>")
            root.update()
            self.assertEqual(picker.value, "Standard")
            self.assertEqual(colors.name, "Standard")
            picker.choose("Bonta")
            root.update()
            self.assertEqual(colors.name, "Bonta")
            self.assertEqual(field.get(), "Imagiro")
            next(w for w in dialog.actions.winfo_children() if w.text == "ANNULER").invoke()
            self.wait_closed(dialog)
            root.update()
            self.assertEqual(colors.name, "Wabbit")
            self.assertEqual(store.theme_name(), "Wabbit")
            app.settings()
            root.update()
            dialog = root.grab_current()
            picker = next(w for w in dialog.body.winfo_children() if isinstance(w, ThemePicker))
            picker.choose("Pandala")
            root.update()
            picker.swatches["Pandala"].event_generate("<Escape>")
            self.wait_closed(dialog)
            root.update()
            self.assertFalse(dialog.winfo_exists())
            self.assertEqual(colors.name, "Wabbit")
            self.assertEqual(store.theme_name(), "Wabbit")
            self.assertFalse(errors, errors)

    def test_fast_theme_validation_with_sheet_open(self):
        from pathlib import Path
        from unittest.mock import patch
        from prifus.app import App, Store
        from prifus.palette import colors
        from prifus.widgets import ThemePicker

        root = self.create_root(620, 640)
        store = Store(Path(":memory:"))
        self.addCleanup(store.close)
        self.addCleanup(colors.use, colors.name)
        # Stop periodic UI callbacks before this test's Tcl interpreter is destroyed.
        def stop_timers():
            for job in root.tk.splitlist(root.tk.call("after", "info")):
                script, _ = root.tk.splitlist(root.tk.call("after", "info", job))
                if str(script).endswith(("apply_icons", "refresh_relative_dates")):
                    root.after_cancel(job)

        self.addCleanup(stop_timers)
        store.save_settings("Imagiro", ["Imagiro"], "Brakmar")
        errors = []
        root.report_callback_exception = lambda _, error, tb: errors.append(error)
        with patch.object(App, "run_job"), patch.object(App, "configure_window_header"), patch("prifus.app.Thread"):
            app = App(root, store, Path("."))
            app.recipe_for = lambda *_: (1, [("Bois", None, 3)])
            app.open_item("Arc", None)
            app.best_check.invoke()
            root.update()
            heading = app.heading
            field = app.table.entries[0].field
            field.delete(0, "end")
            field.insert(0, "2")
            root.update()
            for name in ("Standard", "Bonta", "Emerald Mine", "Brakmar"):
                app.settings()
                dialog = root.grab_current()
                picker = next(w for w in dialog.body.winfo_children() if isinstance(w, ThemePicker))
                header = app.header
                picker.choose("Wabbit")
                picker.choose(name)
                self.assertIs(app.header, header)
                save = next(w for w in dialog.actions.winfo_children() if w.text == "VALIDER")
                save.invoke()
                save.invoke()
                self.wait_closed(dialog)
                root.update()
                self.assertEqual(store.theme_name(), name)
                self.assertEqual(app.active_tab, "Fiche")
                self.assertIs(app.header, header)
                self.assertIs(app.heading, heading)
                self.assertIs(app.table.entries[0].field, field)
                self.assertEqual(field.get(), "2")
                self.assertEqual(heading.itemcget(heading.lot, "fill"), colors.MUTED)
                self.assertEqual(app.table.entries[0].backdrop.row_color, colors.TABLE_ROW)
                self.assertTrue(app.best.get())
                caption = next(w for w in app.best_check.master.winfo_children() if isinstance(w, ttk.Label))
                self.assertEqual(str(caption["foreground"]), colors.GOLD)
                app.best.set(False)
                self.assertEqual(str(caption["foreground"]), colors.MUTED)
                app.best.set(True)
                self.assertTrue(app.heading.winfo_ismapped())
                self.assertFalse(errors, errors)

    def test_swatch_edges_have_partial_coverage(self):
        from prifus.assets import swatch_pixels
        from prifus.palette import THEMES, channels

        palette = THEMES["Brakmar"]
        for selected in (False, True):
            rows = swatch_pixels(palette, selected)
            alpha = [rows[y * 169 + 4 + 4 * x] for y in range(42) for x in range(42)]
            self.assertGreater(len(set(alpha)), 12)
            self.assertEqual(alpha, alpha[::-1])
            self.assertEqual(rows[21 * 169 + 85:21 * 169 + 88], channels(palette[3]))
            self.assertEqual(alpha[21], 255 if selected else 0)

    def test_theme_colors_and_keyboard_focus(self):
        from prifus.assets import load_icons
        from prifus.controls import TableCheckbutton
        from prifus.palette import colors, channels
        from prifus.theme import configure_theme

        root = self.create_root(300, 180)
        configure_theme(root)
        icons = load_icons(root)
        self.assertEqual(icons["recherche"].get(5, 5), tuple(channels(colors.MUTED)))
        from prifus.assets import ASSETS

        self.assertLess(channels(colors.TAB_UNDERLINES["inactive"][0]), channels(colors.TAB_INACTIVE_EDGE))
        self.assertEqual(colors.PRIMARY_BUTTON_COLORS["normal"][1], "#a37641")
        gear = icons["parametres"]
        self.assertEqual((gear.width(), gear.height()), (20, 22))
        self.assertEqual(gear.get(9, 3), tuple(channels(colors.GEAR)))
        self.assertEqual(gear.get(9, 20), tuple(channels(colors.GEAR_SHADOW)))
        self.assertTrue(gear.transparency_get(9, 11))
        for name in ("lecture", "craft", "recette"):
            original = tk.PhotoImage(master=root, file=ASSETS / "icons" / f"{name}.png")
            pixels = [(original.get(x, y), icons[name].get(x, y))
                      for x in range(original.width()) for y in range(original.height())
                      if not original.transparency_get(x, y)]
            self.assertTrue(all(a == b for a, b in pixels if name == "lecture" or a[0] <= 40))
            if name != "lecture":
                self.assertIn(tuple(channels(colors.DIM)), [b for _, b in pixels])
        self.assertEqual(colors.HEADER_EDGE, "#512c32")
        self.assertEqual(colors.PRIMARY_BUTTON_COLORS["hover"][1], "#c48e4e")
        self.assertEqual(colors.PRIMARY_BUTTON_COLORS["pressed"][1], "#e4a55b")
        start = ttk.Entry(root)
        start.pack()
        boxes = [TableCheckbutton(root) for _ in range(2)]
        boxes[1].state(["selected"])
        for box in boxes:
            box.pack()
        root.update()
        start.focus_force()
        root.update()
        for index, box in enumerate(boxes):
            root.focus_get().event_generate("<Tab>")
            root.update()
            self.assertIs(root.focus_get(), box)
            normal, focused = root.checkbox_images[index], root.checkbox_images[index + 4]
            self.assertEqual(normal.get(0, 9), tuple(channels(colors.DIM)))
            self.assertEqual(focused.get(0, 9), tuple(channels(colors.CHECK_FOCUS)))
            self.assertEqual(normal.get(4, 9), focused.get(4, 9))
            if index:
                self.assertEqual(normal.get(4, 9), tuple(channels(colors.GOLD)))
            box.event_generate("<ButtonPress-1>")
            box.event_generate("<ButtonRelease-1>")
            root.update()
            self.assertEqual(box["style"], "Pointer.TableRow.TCheckbutton")

    def test_catalog_reuses_items_and_moves_hit_targets_with_columns(self):
        from prifus.assets import favorite_stars
        from prifus.widgets import Row, RowList

        root = self.create_root(470, 240)
        stars = favorite_stars(root)
        row = Row("Un nom " * 7, "", (Amount(123), True))
        table = RowList(root, (("Prix", 100), ("Favori", 60)), lambda _: row,
                        stars[0], stars=stars, toggle=lambda _: None)
        table.pack(fill="both", expand=True)
        table.set_rows([7])
        root.update()
        canvas = table.canvas
        initial = canvas.find_all()
        right = {item: canvas.coords(item)[0] for item in canvas.find_withtag("right")}
        x, y = table.star_centers[7]
        price = table.price_regions[0][:2]
        for width in (671, 510, 470):
            root.geometry(f"{width}x240+10000+10000")
            root.update()
            delta = width - 470
            self.assertEqual(canvas.find_all(), initial)
            self.assertTrue(table.on_star(x + delta, y))
            self.assertEqual(table.price_regions[0][:2], tuple(v + delta for v in price))
            for item, original in right.items():
                self.assertEqual(canvas.coords(item)[0], original + delta)
            label = table.names[0][1]
            self.assertLessEqual(canvas.bbox(label)[2], table.price_regions[0][0])

    def test_tabs_keep_their_glyphs_centered_on_resize(self):
        from prifus.controls import Tabs

        root = self.create_root(660, 240)
        tabs = Tabs(root, ("Fiche", "Catalogue", "Favoris"), lambda _: None)
        tabs.pack(fill="x")
        root.update()
        items = tabs.find_all()
        x = tabs.coords(items[1])[0]
        for width in (761, 805, 660):
            root.geometry(f"{width}x240+10000+10000")
            root.update()
            self.assertEqual(tabs.find_all(), items)
            self.assertAlmostEqual(tabs.coords(items[1])[0], x + width // 2 - 330)
            self.assertEqual(tabs.at(width // 2), "Catalogue")

    def test_catalog_star_toggles_without_opening_or_selecting(self):
        from prifus.assets import favorite_stars
        from prifus.widgets import FavoriteButton, Row, RowList

        root = self.create_root(420, 220)
        stars = favorite_stars(root)
        self.assertEqual([star.get(11, 11) for star in stars],
                         [(36, 35, 36), (43, 42, 43), (255, 210, 148)])
        favorites = set()
        opened = []

        def toggle(key):
            favorites.symmetric_difference_update({key})
            button.update_state(key in favorites, True)

        button = FavoriteButton(root, stars, lambda: toggle(7))
        button.pack()
        table = RowList(root, (("Favori", 58),), lambda key: Row("Test", "", (key in favorites,)),
                        stars[0], stars=stars, toggle=toggle, open_item=opened.append)
        table.pack(fill="both", expand=True)
        table.set_rows([7])
        root.update()
        canvas = table.canvas
        x, y = canvas.winfo_width() - 28, table.header_height + 20
        canvas.event_generate("<Motion>", x=x, y=y)
        root.update()
        self.assertEqual(canvas.itemcget(canvas.find_withtag("tooltip")[-1], "text"), "Ajouter aux favoris")
        canvas.event_generate("<Button-1>", x=x, y=y)
        root.update()
        self.assertEqual(favorites, {7})
        self.assertEqual(button.hint.text, "Retirer des favoris")
        self.assertEqual(button.itemcget(button.icon, "image"), str(stars[2]))
        self.assertIsNone(table.selected)
        self.assertFalse(opened)
        button.event_generate("<ButtonPress-1>", x=10, y=10)
        button.event_generate("<ButtonRelease-1>", x=10, y=10)
        self.assertFalse(favorites)
        button.focus_force()
        root.update()
        button.event_generate("<space>")
        self.assertEqual(favorites, {7})

    @unittest.skipUnless(sys.platform == "win32", "Windows app")
    def test_item_star_fits_beside_short_and_wrapped_names(self):
        from prifus.app import App
        from prifus.assets import favorite_stars
        from prifus.palette import colors, channels
        from prifus.theme import configure_theme

        root = self.create_root(580, 400)
        configure_theme(root)
        app = App.__new__(App)
        app.item_lot = tk.StringVar(root)
        app.currency = app.large_currency = tk.PhotoImage(master=root, width=12, height=12)
        app.build_comparison(root)
        app.comparison.pack(fill="both", expand=True)
        app.item_market.show(12345678)
        button = app.favorite_button
        heading = app.heading
        size = button.stars[0].width()
        for icon, reference in zip(button.stars, favorite_stars(root, size)):
            center = size // 2
            self.assertEqual(icon.get(center, center), reference.get(center, center))
            self.assertTrue(icon.transparency_get(0, 0))
        for name in ("Cape", "Amulette de la grande aventure aux confins du monde des Douze", "Anneau"):
            heading.show(name, "Niveau 56", "3 ingrédients")
            root.update()
            _, top, right, bottom = heading.bbox(heading.title)
            self.assertEqual(button.winfo_x() - right, 6)
            self.assertEqual(button.winfo_width(), size)
            self.assertLessEqual(button.winfo_x() + size, heading.winfo_width())
            self.assertLessEqual(abs(button.winfo_y() * 2 + size - top - bottom), 1)
            self.assertLessEqual(heading.bbox(heading.recipe)[3], heading.winfo_height())
            gradient = heading.gradient
            right, base = gradient.width() - 1, gradient.height() - 1
            surface = tuple(channels(colors.ITEM_BASE))
            self.assertEqual(gradient.get(0, base), tuple(channels(colors.ITEM_LIGHT)))
            self.assertEqual(gradient.get(0, 0), surface)
            self.assertEqual(gradient.get(right, base), surface)
            peak = sum(gradient.get(0, base)) - sum(surface)
            middle = sum(gradient.get(right // 2, base)) - sum(surface)
            above = sum(gradient.get(0, base // 2)) - sum(surface)
            self.assertGreater(peak, 0)
            self.assertTrue(.3 * peak < middle < .6 * peak)
            self.assertTrue(0 < above < .3 * peak)
            self.assertEqual(button.coords(button.backdrop), [-button.winfo_x(), -button.winfo_y()])

    @unittest.skipUnless(sys.platform == "win32", "Windows app")
    def test_favorite_row_selection_open_and_checkbox_focus(self):
        from prifus.app import App
        from prifus.assets import load_icons
        from prifus.model import Quote
        from prifus.theme import configure_theme
        from prifus.widgets import RowList

        root = self.create_root(620, 280)
        configure_theme(root)
        app = App.__new__(App)
        app.ui_icons = load_icons(root)
        app.currency = app.ui_icons["kamas-compact"]
        app.favorite_selection = None
        app.server = tk.StringVar(root, "A")
        blank = tk.PhotoImage(master=root, width=1, height=1)
        app.icon = lambda _item: blank
        app.to_amount = App.to_amount
        opened = []
        app.open_item = lambda name, key: opened.append(key)
        app.favorites = {1: ("Cape", False), 2: ("Coiffe", True)}
        app.select_favorite_item = lambda key: setattr(app, "favorite_selection", key)
        excluded = []
        app.set_favorite = lambda item_id, name, skip: excluded.append((item_id, skip))

        def render(key):
            return app.favorite_list_row(key)

        app.favorite_list_row = lambda key: App.favorite_list_row(app, key)
        app.open_favorite_item = lambda key: App.open_favorite_item(app, key)
        app.toggle_favorite_exclude = lambda key: App.toggle_favorite_exclude(app, key)
        table = RowList(
            root,
            (("Prix HDV", 122), ("Prix du craft", 122), ("Exclure", 58)),
            render, app.currency, name_heading="Nom",
            open_item=app.open_favorite_item,
            select_item=app.select_favorite_item,
            copy_icon=app.ui_icons["copier"],
            check_images=root.checkbox_images[:2],
            toggle_check=app.toggle_favorite_exclude,
        )
        table.pack(fill="both", expand=True)
        rows = [("A", 1), ("A", 2)]
        app.favorite_list_payload = {
            ("A", 1): ("A", 1, "Cape", False, None, False, 1, Quote(12, market=True), Quote(10, market=True)),
            ("A", 2): ("A", 2, "Coiffe", True, None, False, 1, Quote(5), Quote()),
        }
        table.set_rows(rows)
        root.update()
        y = table.header_height + table.row_height // 2
        table.canvas.event_generate("<Button-1>", x=80, y=y)
        root.update()
        self.assertEqual(app.favorite_selection, ("A", 1))
        self.assertEqual(table.selected, ("A", 1))
        table.activate(type("E", (), {"type": tk.EventType.ButtonRelease, "x": 80, "y": y, "widget": table.canvas})())
        root.update()
        self.assertEqual(opened, [1])
        check = table.check_centers[("A", 1)]
        table.canvas.event_generate("<Button-1>", x=check[0], y=check[1])
        root.update()
        self.assertEqual(excluded, [(1, True)])

    def test_rapid_scroll_changes_content_without_moving_row_windows(self):
        root = self.create_root(360, 310)

        def make_row(table, row):
            table.add(ttk.Label(table.body), row, 0)
            return table.add(ttk.Label(table.body), row, 1)

        def render_row(_table, label, value):
            label.configure(text=str(value))

        table = ViewportTable(root, ("", "Objet"), make_row, render_row)
        table.pack(fill="both", expand=True)
        table.set_rows(tuple(range(100)))
        root.update()
        slots = tuple(table.slots)
        positions = [table.canvas.coords(slot.window) for slot in slots]
        page = len(table.indices)
        self.assertGreater(page, 1)

        def verify_page(first):
            self.assertEqual(tuple(table.slots), slots)
            self.assertEqual(table.canvas.canvasy(0), 0)
            self.assertEqual([table.canvas.coords(slot.window) for slot in slots], positions)
            self.assertEqual(list(table.indices.values()), list(range(first, first + page)))
            self.assertEqual([int(slot.controls.cget("text")) for slot in slots], list(range(first, first + page)))

        for _ in range(12):
            table.wheel(SimpleNamespace(delta=-120))
        root.update_idletasks()
        verify_page(24)

        for fraction in (0.25, 0.8, 0.1, 1):
            table.track.move(fraction)
        root.update_idletasks()
        verify_page(100 - page)
        self.assertEqual(table.track.last, 1.0)

    def test_favorite_columns_share_header_alignment_at_different_widths(self):
        root = self.create_root(520, 300)
        headings = ("", "Objet", "Prix", "Prix du craft", "Exclure")
        symbol = tk.PhotoImage(master=root, width=12, height=12)

        def make_row(table, row):
            cells = [
                ttk.Label(table.body), RowTitle(table.body, table.title_font, 165),
                RowPrices(table.body, symbol, table.title_font, table.text_font),
                RowPrices(table.body, symbol, table.title_font, table.text_font),
                ttk.Label(table.body),
            ]
            return [table.add(cell, row, column, anchor)
                    for column, (cell, anchor) in enumerate(zip(cells, ("w", "w", "e", "e", "")))]

        def render_row(table, cells, values):
            cells[1].show(values[0])
            cells[2].show(Amount(values[1], market=True))
            cells[3].show(Amount(3_247_552, market=True))
            for cell, value in zip(cells[4:], values[2:]):
                cell.configure(text=value)

        table = ViewportTable(root, headings, make_row, render_row)
        table.pack(fill="both", expand=True)
        table.set_rows([
            (title, price, "☐")
            for title, price in (
                ("Anneau", 2_899_999),
                ("Amulette de Shokkoth longue", 2_899_999),
                ("Cape", 1_000),
                ("Objet extrêmement long avec un sous-titre", 15_000),
                ("Objet après défilement", 25_000_000),
                ("Autre objet après défilement", 100_000_000),
            )
        ])
        root.update()

        def verify_columns():
            from prifus.widgets import NAME_COLUMN_HEADINGS, TABLE_NAME_HEADING_X

            headers = table.header.find_all()
            left = 0
            for header, heading, width in zip(headers, headings, table.widths(), strict=True):
                if heading in NAME_COLUMN_HEADINGS:
                    self.assertEqual(table.header.coords(header)[0], TABLE_NAME_HEADING_X)
                    self.assertEqual(table.header.itemcget(header, "anchor"), "w")
                else:
                    self.assertAlmostEqual(left + width / 2, table.header.coords(header)[0], delta=1)
                    self.assertEqual(table.header.itemcget(header, "anchor"), "center")
                left += width

        verify_columns()
        table.track.move(1)
        root.update_idletasks()
        self.assertGreater(table.track.first, 0)
        verify_columns()
        root.geometry("700x360+10000+10000")
        root.update()
        verify_columns()

    def test_scrolling_replaces_the_title_and_both_amounts_on_the_same_canvas(self):
        root = self.create_root(520, 300)
        symbol = tk.PhotoImage(master=root, width=12, height=12)

        def make_row(table, row):
            table.add(ttk.Label(table.body), row, 0)
            title = table.add(RowTitle(table.body, table.title_font, 190), row, 1)
            price = table.add(RowPrices(table.body, symbol, table.title_font, table.text_font), row, 2, "e")
            return title, price

        def render_row(_table, controls, index):
            title, price = controls
            title.show("Peau de Trithon" if index % 2 else "Ingrédient avec un nom plus long sur deux lignes")
            alternative = None if index % 2 else Amount(130)
            price.show(Amount(125 + index), alternative)

        table = ViewportTable(root, ("", "Ingrédient", "Prix"), make_row, render_row)
        table.pack(fill="both", expand=True)
        table.set_rows(tuple(range(100)))
        root.update()

        title, price = table.slots[0].controls
        title_items, price_items = title.find_all(), price.find_all()
        price_geometry = price.winfo_geometry()
        self.assertEqual(len(title_items), 1)
        self.assertEqual(len(price_items), 4)
        self.assertEqual(price.itemcget(price_items[2], "text"), "130")
        self.assertEqual(price.itemcget(price_items[2], "state"), "normal")

        for offset in (10, 52, 4, 17):
            table.set_offset(offset)
        root.update_idletasks()
        self.assertEqual(title.find_all(), title_items)
        self.assertEqual(price.find_all(), price_items)
        self.assertEqual(price.winfo_geometry(), price_geometry)
        self.assertEqual(title.itemcget(title_items[0], "text"), "Peau de Trithon")
        self.assertEqual(price.itemcget(price_items[0], "text"), "142")
        self.assertEqual(price.coords(price_items[0])[1], price.winfo_height() / 2)
        self.assertEqual(price.itemcget(price_items[2], "state"), "hidden")
        self.assertEqual(price.itemcget(price_items[3], "state"), "hidden")

        table.set_offset(18)
        root.update_idletasks()
        self.assertEqual(price.find_all(), price_items)
        self.assertEqual(price.winfo_geometry(), price_geometry)
        self.assertEqual(price.itemcget(price_items[0], "text"), "143")
        self.assertEqual(price.itemcget(price_items[2], "text"), "130")
        self.assertEqual(price.itemcget(price_items[2], "state"), "normal")


if __name__ == "__main__":
    unittest.main()
