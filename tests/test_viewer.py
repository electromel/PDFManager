"""Visionneuse : ouverture, pages, annotations, enregistrement, OCR."""

import os
import unittest
from unittest import mock

import pymupdf

from support import (
    PASSWORD, QtCase, add_field, added_texts, describe, make_damaged,
    make_encrypted, make_pdf, make_rich_pdf, make_scan, make_signed, page_texts,
)

from PySide6.QtCore import QPoint, QPointF, QSize, Qt
from PySide6.QtGui import QDropEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QListWidget

from pdf_manager.core import annotations, document, ocr
from pdf_manager.ui import icons, rendering
from pdf_manager.ui.library.gallery import THUMB as CARD_THUMB
from pdf_manager.ui.viewer import find_bar, page_drag, tools
from pdf_manager.ui.viewer.continuous import PAGE_WIDTH
from pdf_manager.ui.viewer.dialogs import select_combo
from pdf_manager.ui.viewer.thumbnails import THUMB
from pdf_manager.ui.viewer.window import CONTINUOUS, THUMBNAILS, ZOOM_MIN


class ViewerCase(QtCase):
    window = None

    def open(self, path):
        """Ouvre un document dans un nouvel onglet, sur lequel portent ensuite
        toutes les aides ci-dessous."""
        self.window = self.window or self.library()
        self.panel = self.viewer(path, self.window)
        return self.panel

    @property
    def doc(self):
        return self.panel.session.doc

    def modified(self) -> bool:
        return self.panel.session.modified

    def orders(self):
        """Premiers mots de chaque page, dans l'ordre courant du document."""
        return [page.get_text()[:6] for page in self.doc]

    def rotations(self):
        return [page.rotation for page in self.doc]

    def select(self, *pages):
        self.panel.thumbnails.select(pages)

    def selected(self):
        return self.panel.thumbnails.selected()

    def status(self) -> str:
        return self.panel.statusBar().currentMessage()

    # ---------------------------------------------------- gestes de souris --
    def label(self, page=0):
        return self.panel.continuous.page_views[page]

    def spot(self, page, point) -> QPoint:
        """Point de la page affichée -> position dans l'étiquette à l'écran."""
        view = self.label(page)
        corner = view._corner()
        return QPoint(round(point[0] * view.scale + corner.x()),
                      round(point[1] * view.scale + corner.y()))

    def thumbnail_menu(self, entry, page):
        """Clic droit sur une vignette, puis choix de cette entrée."""
        view = self.panel.thumbnails
        self.dialogs.menu = entry
        view.customContextMenuRequested.emit(view.visualItemRect(view.item(page)).center())

    def click(self, point, page=0, button=Qt.LeftButton):
        QTest.mouseClick(self.label(page), button, pos=self.spot(page, point))
        self.settle()

    def double_click(self, point, page=0):
        QTest.mouseDClick(self.label(page), Qt.LeftButton, pos=self.spot(page, point))
        self.settle()

    def drag(self, *points, page=0):
        label = self.label(page)
        spots = [self.spot(page, point) for point in points]
        QTest.mousePress(label, Qt.LeftButton, pos=spots[0])
        for spot in spots[1:]:
            QTest.mouseMove(label, spot)
        QTest.mouseRelease(label, Qt.LeftButton, pos=spots[-1])
        self.settle()


class OpeningTest(ViewerCase):
    def test_document_is_shown_unmodified(self):
        panel = self.open(make_pdf(self.path("a.pdf")))
        self.assertEqual(self.window.tabs.tabText(0), "a.pdf")
        self.assertFalse(self.modified())
        self.assertEqual(len(panel.continuous.page_views), 3)
        self.assertEqual(panel.thumbnails.count(), 3)
        self.assertFalse(self.label().pixmap().isNull())

    def test_only_nearby_pages_are_drawn(self):
        panel = self.open(make_pdf(self.path("a.pdf"), 60))
        drawn = [view for view in panel.continuous.page_views if view.drawn]
        self.assertLess(len(drawn), 8)
        bar = panel.continuous.verticalScrollBar()
        bar.setValue(bar.maximum())
        self.settle()
        self.assertFalse(self.label(59).pixmap().isNull())
        self.assertTrue(self.label(0).pixmap().isNull())

    def test_file_is_never_locked(self):
        path = make_pdf(self.path("a.pdf"))
        self.open(path)
        os.replace(path, self.path("ailleurs.pdf"))

    def test_password_is_asked(self):
        path = make_encrypted(self.path("a.pdf"))
        self.dialogs.inputs = ["faux", PASSWORD]
        self.open(path)
        self.assertIn("confidentiel", self.doc[0].get_text())

    def test_damaged_document_can_be_edited_and_saved(self):
        path = make_damaged(self.path("a.pdf"))
        self.open(path)
        self.panel.page_actions.rotate(90)
        self.assertTrue(self.panel.save())
        with pymupdf.open(path) as doc:
            self.assertFalse(doc.is_repaired)

    def test_wrong_or_cancelled_password(self):
        path = make_encrypted(self.path("a.pdf"))
        window = self.library()
        for answers in (["a", "b", "c", PASSWORD], [None]):
            with self.subTest(answers):
                self.dialogs.inputs = list(answers)
                window.open_files([path])
                self.assertEqual(window.tabs.count(), 0)
                self.assertEqual(self.dialogs.last()[:2],
                                 ("critical", "Ouverture impossible"))

    def test_unreadable_file(self):
        with open(self.path("bad.pdf"), "wb") as f:
            f.write(b"pas un pdf")
        window = self.library()
        window.open_files([self.path("bad.pdf")])
        self.assertEqual(window.tabs.count(), 0)
        self.assertEqual(self.dialogs.last()[1], "Ouverture impossible")


class PagesTest(ViewerCase):
    def setUp(self):
        super().setUp()
        self.open(make_pdf(self.path("a.pdf"), 4))
        self.dialogs.answers["Supprimer ?"] = "Oui"

    def test_rotate_all_or_selection(self):
        self.panel.page_actions.rotate(90)
        self.assertEqual(self.rotations(), [90] * 4)
        self.select(1)
        self.panel.page_actions.rotate(90)
        self.assertEqual(self.rotations(), [90, 180, 90, 90])
        self.assertTrue(self.modified())
        self.assertEqual(self.window.tabs.tabText(0), "a.pdf*")

    def test_selection_survives_rotation(self):
        self.select(1)
        self.panel.page_actions.rotate(90)
        self.panel.page_actions.rotate(90)
        self.assertEqual(self.rotations(), [0, 180, 0, 0])

    def test_delete(self):
        self.select(0, 2)
        self.panel.delete()
        self.assertEqual(self.orders(), ["Page 2", "Page 4"])

    def test_delete_refused(self):
        self.select(0)
        self.dialogs.answers["Supprimer ?"] = "Non"
        self.panel.delete()
        self.select(0, 1, 2, 3)
        self.panel.delete()
        self.assertEqual(self.doc.page_count, 4)
        self.assertFalse(self.modified())
        self.assertEqual(self.dialogs.last()[1], "Suppression impossible")

    def test_move(self):
        self.panel.page_actions.move([0, 2], 4)
        self.assertEqual(self.orders(), ["Page 2", "Page 4", "Page 1", "Page 3"])
        self.assertEqual(self.selected(), [2, 3])
        self.panel.page_actions.move([3], 0)
        self.assertEqual(self.orders(), ["Page 3", "Page 2", "Page 4", "Page 1"])

    def test_move_to_same_place_changes_nothing(self):
        self.panel.page_actions.move([1], 1)
        self.panel.page_actions.move([1], 2)
        self.assertFalse(self.modified())

    def test_copy_cut_paste(self):
        self.select(3)
        self.panel.copy()
        self.panel.page_actions.paste(0)
        self.assertEqual(self.orders()[0], "Page 4")
        self.select(1)
        self.panel.page_actions.cut()
        self.assertEqual(self.orders(), ["Page 4", "Page 2", "Page 3", "Page 4"])
        self.panel.continuous.gapClicked.emit(2)
        self.panel.page_actions.paste()
        self.assertEqual(self.orders(),
                         ["Page 4", "Page 2", "Page 1", "Page 3", "Page 4"])

    def test_paste_into_another_document(self):
        self.select(1)
        self.panel.copy()
        self.open(make_pdf(self.path("b.pdf"), 1, "Autre {n}"))
        self.panel.page_actions.paste()
        self.assertEqual(self.orders(), ["Autre ", "Page 2"])

    def test_click_selects_pages(self):
        self.click((300, 400), page=0)
        self.assertEqual(self.selected(), [0])
        self.click((300, 400), page=0)
        self.assertEqual(self.selected(), [])

    def test_thumbnail_menu(self):
        self.panel.show_mode(THUMBNAILS)
        self.settle()
        self.thumbnail_menu("Pivoter 90° horaire", 1)
        self.assertEqual(self.rotations(), [0, 90, 0, 0])
        self.thumbnail_menu("Supprimer", 0)
        self.assertEqual(self.orders(), ["Page 2", "Page 3", "Page 4"])

    def test_thumbnail_menu_rotates_whole_selection(self):
        self.panel.show_mode(THUMBNAILS)
        self.settle()
        self.select(1, 2)
        self.thumbnail_menu("Pivoter 90° horaire", 1)
        self.assertEqual(self.rotations(), [0, 90, 90, 0])

    def drop(self, view, target, spot, *pages):
        """Dépose dans `target` des pages qui viennent de cette vue."""
        data = page_drag.payload(view, pages)        # à garder : Qt n'en fait rien
        event = QDropEvent(QPointF(spot), Qt.MoveAction, data, Qt.LeftButton,
                           Qt.NoModifier)
        target.dropEvent(event)
        self.settle()

    def test_drag_and_drop(self):
        view = self.panel.continuous
        self.drop(view, view._column, view._column.gaps[4].geometry().center(), 0)
        self.assertEqual(self.orders(), ["Page 2", "Page 3", "Page 4", "Page 1"])
        self.panel.show_mode(THUMBNAILS)
        self.settle()
        view = self.panel.thumbnails
        first = view.visualItemRect(view.item(0))
        self.drop(view, view, QPoint(first.left() + 2, first.center().y()), 2, 3)
        self.assertEqual(self.orders(), ["Page 4", "Page 1", "Page 2", "Page 3"])
        self.assertEqual(self.selected(), [0, 1])

    def test_pages_of_another_document_are_not_dropped(self):
        other = self.panel.continuous
        self.open(make_pdf(self.path("b.pdf"), 3))
        self.drop(other, self.panel.continuous._column, QPoint(5, 5), 2)
        self.assertFalse(self.modified())

    def test_keys_reach_the_pages_after_a_click(self):
        self.window.activateWindow()
        self.click((300, 300))
        self.assertIs(QApplication.focusWidget(), self.panel.continuous)
        QTest.keyClick(QApplication.focusWidget(), Qt.Key_Delete)
        self.assertEqual(self.orders(), ["Page 2", "Page 3", "Page 4"])

    def test_split(self):
        self.panel.page_actions.split(2)
        self.assertEqual(len(page_texts(self.path("a_partie1.pdf"))), 2)
        self.assertEqual(len(page_texts(self.path("a_partie2.pdf"))), 2)
        self.assertEqual(self.doc.page_count, 4)

    def test_split_again(self):
        """Des parties déjà découpées ne sont jamais écrasées sans accord."""
        self.panel.page_actions.split(2)
        parts = [self.path("a_partie1.pdf"), self.path("a_partie2.pdf")]
        for answer, first, count in (("Annuler", 2, 3),
                                     ("Garder les deux versions", 2, 5),
                                     ("Remplacer", 1, 5)):
            with self.subTest(answer):
                self.dialogs.answers["Fichiers existants"] = answer
                self.panel.page_actions.split(1)
                self.assertEqual(len(page_texts(parts[0])), first)
                self.assertEqual(len(self.files()), count)
        self.assertEqual(len(page_texts(self.path("a_partie2 (2).pdf"))), 3)

    def test_split_needs_two_parts(self):
        self.panel.page_actions.split(0)
        self.assertEqual(self.dialogs.last()[1], "Découpe impossible")


class ViewsCase(ViewerCase):
    PAGES = 60

    def setUp(self):
        super().setUp()
        self.panel = self.open(make_pdf(self.path("a.pdf"), self.PAGES))
        self.pages, self.thumbs = self.panel.continuous, self.panel.thumbnails
        self.bar = self.pages.verticalScrollBar()

    def show_thumbnails(self):
        self.panel.show_mode(THUMBNAILS)
        self.wait_until(lambda: self.thumbs._drawn and not self.thumbs._timer.isActive(),
                        seconds=2)


class ViewsTest(ViewsCase):
    """Zoom et défilement des deux vues."""

    def wheel(self, view, spot, steps):
        """Molette, touche Ctrl enfoncée."""
        QApplication.sendEvent(view.viewport(), QWheelEvent(
            QPointF(spot), QPointF(view.mapToGlobal(spot)), QPoint(),
            QPoint(0, 120 * steps), Qt.NoButton, Qt.ControlModifier,
            Qt.NoScrollPhase, False))
        self.settle()

    def under(self, spot, page):
        """Point de la page sous cette position de la vue."""
        view = self.label(page)
        return view.to_page(view.mapFrom(self.pages.viewport(), spot))

    def test_buttons(self):
        width = self.label().pixmap().width()
        self.panel.zoom_in()
        self.settle()
        self.assertGreater(self.label().pixmap().width(), width)
        for _ in range(20):
            self.panel.zoom_out()
        self.assertEqual(self.pages.zoom, ZOOM_MIN)

    def test_wheel_zooms_around_the_mouse(self):
        self.bar.setValue(self.label(3).y() + 200)
        spot = QPoint(300, 250)
        before = self.under(spot, 3)
        for steps, zoom in ((2, 1.5625), (-1, 1.25), (-3, 0.64)):
            self.wheel(self.pages, spot, steps)
            self.assertAlmostEqual(self.pages.zoom, zoom)
            after = self.under(spot, 3)
            self.assertAlmostEqual(after.y, before.y, delta=3)
            if zoom > 1.5:                   # sinon les bords de la page se voient
                self.assertAlmostEqual(after.x, before.x, delta=3)

    def test_fit_to_width(self):
        """Les pages occupent la largeur, et la lecture reprend au même endroit."""
        for page in (0, 5):
            self.bar.setValue(self.label(page).y() if page else 0)
            for width in (1500, 1100):
                self.window.resize(width, 800)
                self.panel.zoom_fit()
                self.settle()
                room = self.pages.viewport().width()
                self.assertEqual(self.pages.horizontalScrollBar().maximum(), 0)
                self.assertGreater(self.label(page).width(), room - 30)
                self.assertAlmostEqual(
                    self.bar.value(), self.label(page).y() if page else 0, delta=2)

    def test_first_and_last_page(self):
        self.pages.setFocus()
        self.press(Qt.Key_End)
        self.assertEqual(self.bar.value(), self.bar.maximum())
        self.press(Qt.Key_Home)
        self.assertEqual(self.bar.value(), 0)

    def test_only_nearby_thumbnails_are_drawn(self):
        self.assertEqual(self.thumbs._drawn, set())      # vue jamais affichée
        self.show_thumbnails()
        self.assertIn(0, self.thumbs._drawn)
        self.assertNotIn(59, self.thumbs._drawn)
        self.thumbs.scrollToBottom()
        self.wait_until(lambda: 59 in self.thumbs._drawn, seconds=2)
        self.assertNotIn(0, self.thumbs._drawn)

    def test_thumbnails_keep_selection_and_place(self):
        self.show_thumbnails()
        self.select(30, 31)
        self.thumbs.scrollToItem(self.thumbs.item(30), QListWidget.PositionAtCenter)
        for change in (lambda: self.wheel(self.thumbs, QPoint(50, 50), 1),
                       lambda: self.panel.page_actions.rotate(90)):
            change()
            self.settle()
            self.assertEqual(self.selected(), [30, 31])
            shown = self.thumbs.visualItemRect(self.thumbs.item(30))
            self.assertTrue(self.thumbs.viewport().rect().intersects(shown))
        self.assertEqual(self.thumbs.zoom, 1.25)


class DenseScreenTest(ViewsCase):
    """Écran réglé à 150 % : une image doit avoir une fois et demie plus de pixels."""

    PAGES = 2

    @classmethod
    def setUpClass(cls):
        # Lu à la création de l'application : `run.py` donne un processus à chaque
        # classe.
        patcher = mock.patch.dict(os.environ, QT_SCALE_FACTOR="1.5")
        patcher.start()
        cls.addClassCleanup(patcher.stop)

    def setUp(self):
        super().setUp()
        if self.window.devicePixelRatioF() != 1.5:
            self.skipTest("à lancer dans son propre processus")

    def test_images_are_sharp(self):
        picture = self.label().pixmap()
        self.assertAlmostEqual(picture.width(), 1.5 * PAGE_WIDTH, delta=2)
        self.assertAlmostEqual(picture.width() / picture.devicePixelRatio(), PAGE_WIDTH,
                               delta=2)
        self.show_thumbnails()
        self.assertAlmostEqual(self.thumbs.item(0).icon().availableSizes()[0].height(),
                               1.5 * THUMB, delta=2)
        card = self.window.gallery._cards[self.path("a.pdf")]
        self.wait_until(lambda: not card.thumb.pixmap().isNull())
        self.assertAlmostEqual(card.thumb.pixmap().height(), 1.5 * CARD_THUMB, delta=2)
        self.assertEqual(icons.icon("printer").availableSizes(), [QSize(33, 33)])

    def test_memory_is_bounded(self):
        """Très agrandie, une page est dessinée moins finement, à la même taille."""
        images = []

        def render(*args):
            images.append(rendering_render(*args))
            return images[-1]
        rendering_render = rendering.render
        self.pages.set_zoom(5)
        with mock.patch.object(rendering, "render", render):
            self.settle(100)
        self.assertLess(images[0].width() * images[0].height(), 25_000_000)
        self.assertAlmostEqual(images[0].deviceIndependentSize().width(),
                               5 * PAGE_WIDTH, delta=5)


class AnnotationTest(ViewerCase):
    def setUp(self):
        super().setUp()
        self.open(make_pdf(self.path("a.pdf"), 2))

    def annotations(self, page=0):
        return [annotations.family(annot) for annot in self.doc[page].annots()]

    def use(self, tool):
        self.panel.annotator.set_tool(tool)

    def set(self, setting, value):
        """Choisit cette valeur dans les menus de la barre d'outils."""
        next(action for action, name, other in self.panel.toolbar._choices
             if (name, other) == (setting, value)).trigger()

    def annot_at(self, point):
        return annotations.annot_at(self.doc, 0, pymupdf.Point(point))

    def type_text(self, text):
        self.dialogs.forms["TextDialog"] = lambda dialog: dialog.edit.setPlainText(text)

    def test_every_drawing_tool(self):
        for tool in tools.DRAWINGS:
            with self.subTest(tool):
                self.set("shape", tool)
                self.drag((100, 200), (150, 230), (220, 260))
                self.assertEqual(self.annotations().pop(), "draw")
        self.assertEqual(len(self.annotations()), 5)
        self.assertTrue(self.modified())

    def test_highlighter_and_marker(self):
        word = self.doc[0].search_for("hello world")[0]
        self.set("highlighter", tools.HIGHLIGHT)
        self.drag(word.tl, word.br)
        self.assertIn("Texte surligné", self.status())
        self.set("highlighter", tools.MARKER)
        self.drag((100, 300), (150, 300), (200, 305))
        self.assertEqual(self.annotations(), ["highlight", "highlight"])

    def test_text_life(self):
        """Poser, modifier, déplacer puis effacer un texte."""
        self.use(tools.TEXT)
        self.type_text("Bonjour")
        self.click((100, 300))
        self.assertEqual(added_texts(self.doc), ["Bonjour"])
        self.type_text("Bonsoir")
        self.double_click((110, 308))
        self.assertEqual(added_texts(self.doc), ["Bonsoir"])
        self.drag((110, 308), (150, 350), (210, 408))
        self.assertAlmostEqual(self.annot_at((210, 408))["rect"].x0, 200, delta=3)
        self.use(tools.PICK)
        self.click((210, 408))
        self.panel.delete()
        self.assertEqual(self.annotations(), [])

    def test_pick_and_move_a_drawing(self):
        self.set("shape", tools.RECT)
        self.drag((100, 200), (200, 260))
        self.use(tools.PICK)
        self.drag((150, 230), (180, 260), (250, 330))
        self.assertAlmostEqual(self.annot_at((250, 330))["rect"].x0, 200, delta=4)
        self.assertEqual(len(self.annotations()), 1)

    def test_restyle_a_drawing(self):
        self.set("shape", tools.RECT)
        self.drag((100, 200), (200, 260))
        self.use(tools.PICK)
        self.dialogs.forms["ShapeDialog"] = lambda dialog: select_combo(
            dialog.width_box, 8.0)
        self.double_click((150, 230))
        xref = self.annot_at((150, 230))["xref"]
        self.assertEqual(annotations.annot_style(self.doc, 0, xref)["width"], 8)

    def test_copy_selected_text(self):
        word = self.doc[0].search_for("hello world")[0]
        self.use(tools.TEXT_SELECT)
        middle = (word.y0 + word.y1) / 2
        self.drag((word.x0 + 1, middle), (word.x1 - 1, middle + 2))
        self.panel.copy()                    # Ctrl+C avec l'outil de sélection
        self.assertEqual(QApplication.clipboard().text().strip(), "hello world")
        self.panel.annotator.highlight_text()
        self.assertEqual(self.annotations(), ["highlight"])

    def test_checkboxes(self):
        with pymupdf.open() as doc:
            add_field(doc.new_page(), "accord", (100, 100, 118, 118), checkbox=True)
            doc.save(self.path("form.pdf"))
        self.open(self.path("form.pdf"))
        self.use(tools.CHECK)
        self.click((109, 109))
        self.assertIn("« accord » cochée", self.status())
        self.click((109, 109))
        self.assertIn("« accord » décochée", self.status())
        self.click((300, 300))
        self.assertEqual(self.annotations(), ["draw"])

    def test_context_menu_on_annotation(self):
        self.set("shape", tools.RECT)
        self.drag((100, 200), (200, 260))
        self.dialogs.menu = "Supprimer ce tracé"
        self.panel.continuous.menuRequested.emit(0, pymupdf.Point(150, 230), QPoint())
        self.assertEqual(self.annotations(), [])

    def test_clear_a_family(self):
        for page in (0, 1):
            annotations.add_drawing(self.doc, page, "rect", [(10, 10), (90, 90)])
            annotations.add_text_box(self.doc, page, (50, 300), "note")
        self.select(1)
        self.panel.clear_annotations("draw")
        self.assertEqual((self.annotations(0), self.annotations(1)),
                         (["draw", "text"], ["text"]))
        self.select()
        self.panel.clear_annotations("text")
        self.assertEqual((self.annotations(0), self.annotations(1)), (["draw"], []))

    def test_escape_leaves_selection_then_tool(self):
        self.set("shape", tools.RECT)
        self.drag((100, 200), (200, 260))
        self.use(tools.PICK)
        self.click((150, 230))
        QTest.keyClick(self.panel, Qt.Key_Escape)
        self.assertIsNone(self.panel.annotator.picked)
        self.assertEqual(self.panel.annotator.tool, tools.PICK)
        QTest.keyClick(self.panel, Qt.Key_Escape)
        self.assertIsNone(self.panel.annotator.tool)

    def test_tools_exclude_each_other(self):
        bar = self.panel.toolbar
        bar.text_button.click()
        bar.pick_button.click()
        self.assertFalse(bar.text_button.isChecked())
        self.assertEqual(self.panel.annotator.tool, tools.PICK)
        bar.pick_button.click()
        self.assertIsNone(self.panel.annotator.tool)


class UndoTest(ViewerCase):
    """Annuler rend exactement le document d'avant, quelle que soit l'action."""

    def use(self, tool, *points):
        self.panel.annotator.set_tool(tool)
        self.drag(*points) if len(points) > 1 else self.click(*points)
        self.panel.annotator.set_tool(None)

    def fingerprint(self):
        """Tout ce qui se voit et tout ce que porte le document, s'il était enregistré
        maintenant : écrire arrondit les coordonnées."""
        with document.open_bytes(document.snapshot(self.doc)) as doc:
            return ([(page.rotation, page.get_text(),
                      hash(page.get_pixmap(dpi=50).samples),
                      [(annot.type[1], tuple(annot.rect), annot.info["content"])
                       for annot in page.annots()],
                      [(field.field_name, field.field_value) for field in page.widgets()],
                      [link["kind"] for link in page.get_links()])
                     for page in doc],
                    doc.get_toc(), doc.get_page_labels(), doc.embfile_names(),
                    doc.metadata["title"])

    def assertShown(self):
        """Les deux vues montrent le document tel qu'il est."""
        count = self.doc.page_count
        self.assertEqual(len(self.panel.continuous.page_views), count)
        self.assertEqual(self.panel.thumbnails.count(), count)

    def test_every_action(self):
        panel = self.open(make_rich_pdf(self.path("a.pdf")))
        actions = panel.page_actions
        self.dialogs.answers["Supprimer ?"] = "Oui"
        self.dialogs.forms["TextDialog"] = lambda dialog: dialog.edit.setPlainText("Note")
        steps = {
            "pivoter": lambda: (self.select(1), actions.rotate(90)),
            "déplacer": lambda: actions.move([2], 0),
            "copier et coller": lambda: (self.select(0), actions.copy(), actions.paste(2)),
            "couper": lambda: (self.select(1), actions.cut()),
            "supprimer": lambda: (self.select(1), actions.delete()),
            "surligner": lambda: self.use(tools.HIGHLIGHT, (70, 60), (150, 76)),
            "marqueur": lambda: self.use(tools.MARKER, (100, 300), (200, 310)),
            "dessiner": lambda: self.use(tools.RECT, (300, 300), (400, 400)),
            "écrire": lambda: self.use(tools.TEXT, (300, 500)),
            "déplacer un dessin": lambda: self.use(tools.PICK, (300, 350), (250, 350)),
            "effacer un surlignage": lambda: panel.clear_annotations("highlight"),
            "reconnaître": panel.run_ocr,
        }
        states = [self.fingerprint()]
        for name, action in steps.items():
            with self.subTest(name):
                action()
                self.settle()
                states.append(self.fingerprint())
                self.assertNotEqual(states[-1], states[-2])
                self.assertTrue(self.modified())
        self.window.activateWindow()         # la progression a pris l'écran
        self.settle()
        for state in reversed(states[:-1]):
            self.press(Qt.Key_Z, Qt.ControlModifier)
            self.assertEqual(self.fingerprint(), state)
            self.assertShown()
        self.assertFalse(self.modified())
        self.assertFalse(panel.toolbar._undo.isEnabled())
        self.press(Qt.Key_Z, Qt.ControlModifier)             # plus rien à annuler
        for state in states[1:]:
            self.press(Qt.Key_Y, Qt.ControlModifier)
            self.assertEqual(self.fingerprint(), state)
            self.assertShown()
        self.assertFalse(panel.toolbar._redo.isEnabled())
        self.assertTrue(self.modified())

    def test_the_page_that_changes_is_shown(self):
        panel = self.open(make_pdf(self.path("a.pdf"), pages=12))
        bar = panel.continuous.verticalScrollBar()
        panel.show_page(8)
        self.settle()
        panel.session.edit(lambda doc: annotations.add_text_box(doc, 8, (72, 200), "Note"),
                           page=8)
        self.settle()
        there = bar.value()
        panel.undo()
        self.settle()
        self.assertEqual(bar.value(), there)                 # déjà à l'écran
        self.assertIn("(page 9)", self.status())
        bar.setValue(0)
        panel.redo()
        self.settle()
        self.assertEqual(bar.value(), self.label(8).y())
        self.assertEqual(added_texts(self.doc), ["Note"])

    def test_a_failure_changes_nothing(self):
        panel = self.open(make_pdf(self.path("a.pdf")))

        def fail_halfway(doc):
            doc.delete_page(0)
            raise ValueError("page illisible")
        with self.assertRaises(ValueError):
            panel.session.edit(fail_halfway)
        self.assertEqual(self.orders(), ["Page 1", "Page 2", "Page 3"])
        self.assertShown()
        self.assertFalse(self.modified() or panel.session.history.can_undo)

    def test_after_saving(self):
        """Enregistrer n'empêche pas de revenir en arrière."""
        path = make_pdf(self.path("a.pdf"))
        panel = self.open(path)
        self.select(0)
        panel.page_actions.rotate(90)
        self.assertTrue(panel.save())
        self.assertFalse(self.modified())
        panel.undo()
        self.assertEqual((self.rotations(), self.modified()), ([0, 0, 0], True))
        self.assertTrue(panel.save())
        with pymupdf.open(path) as saved:
            self.assertEqual([page.rotation for page in saved], [0, 0, 0])

    def test_protected_document(self):
        panel = self.open_protected()
        panel.page_actions.rotate(90)
        panel.undo()
        self.assertEqual(self.rotations(), [0])
        panel.redo()
        self.assertTrue(panel.save())
        self.assertTrue(describe(self.path("a.pdf"), PASSWORD)["mot de passe"])

    def open_protected(self):
        self.dialogs.inputs = [PASSWORD]
        return self.open(make_encrypted(self.path("a.pdf")))


class FindTest(ViewerCase):
    """Recherche dans le document ouvert."""

    def setUp(self):
        super().setUp()
        self.panel = self.open(make_pdf(self.path("a.pdf"), pages=8))
        self.finder = self.panel.finder

    def search(self, text):
        """Ctrl+F, puis saisie au clavier."""
        self.press(Qt.Key_F, Qt.ControlModifier)
        QTest.keyClicks(self.app.focusWidget(), text)
        self.wait_until(lambda: not self.finder._timer.isActive())
        self.settle()

    def assertAt(self, summary, page):
        """Ce passage est le passage courant, et il est à l'écran."""
        self.settle()
        self.assertEqual(self.finder.status.text(), summary)
        [view] = [each for each in self.panel.continuous.page_views if each._found[0]]
        self.assertEqual(view.index, page)
        spot = view.to_screen(view._found[0][0]).center() + view.pos()
        top = self.panel.continuous.verticalScrollBar().value()
        self.assertTrue(top < spot.y() < top + self.panel.continuous.viewport().height())

    def marked(self):
        """Pages où des passages sont surlignés, avec leur nombre."""
        return {view.index: len(view._found[1])
                for view in self.panel.continuous.page_views if view._found[1]}

    def test_from_one_passage_to_the_next(self):
        self.search("hello")
        self.assertAt("1 sur 8", 0)
        self.assertEqual(self.marked(), dict.fromkeys(range(8), 1))
        for key, modifier, summary, page in (
                (Qt.Key_Return, Qt.NoModifier, "2 sur 8", 1),
                (Qt.Key_F3, Qt.NoModifier, "3 sur 8", 2),
                (Qt.Key_F3, Qt.ShiftModifier, "2 sur 8", 1),
                (Qt.Key_Return, Qt.ShiftModifier, "1 sur 8", 0),
                (Qt.Key_F3, Qt.ShiftModifier, "8 sur 8", 7),        # en boucle
                (Qt.Key_F3, Qt.NoModifier, "1 sur 8", 0)):
            self.press(key, modifier)
            self.assertAt(summary, page)
        self.panel.focus_pages()
        self.press(Qt.Key_F3)                # vaut aussi depuis les pages
        self.assertAt("2 sur 8", 1)

    def test_passages_are_highlighted(self):
        view = self.label(0)
        self.settle()
        before = view.grab().toImage()
        self.search("hello world")
        after, spot = view.grab().toImage(), view.to_screen(view._found[0][0])
        density = after.devicePixelRatio()
        corner = spot.topLeft() * density
        self.assertNotEqual(before.pixelColor(corner), after.pixelColor(corner))
        self.assertEqual(before.pixelColor(corner / 2), after.pixelColor(corner / 2))

    def test_starts_from_what_is_shown(self):
        self.panel.show_page(5)
        self.settle()
        self.search("hello")
        self.assertAt("6 sur 8", 5)
        self.search("page 2")                # il n'y en a que plus haut
        self.assertAt("1 sur 1", 1)

    def test_close(self):
        self.search("hello")
        self.press(Qt.Key_Escape)
        self.assertFalse(self.finder.isVisible())
        self.assertEqual(self.marked(), {})
        self.assertTrue(self.panel.continuous.hasFocus())
        self.press(Qt.Key_F3)                # reprend la même recherche
        self.wait_until(lambda: self.finder.status.text() == "1 sur 8")
        self.panel.focus_pages()
        self.press(Qt.Key_Escape)
        self.assertFalse(self.finder.isVisible())

    def test_nothing_found(self):
        self.search("introuvable")
        self.assertEqual(self.finder.status.text(), "Aucun résultat")
        self.press(Qt.Key_F3)
        self.finder.edit.clear()
        self.search("")
        self.assertEqual((self.finder.status.text(), self.marked()), ("", {}))
        self.panel = self.open(make_scan(self.path("scan.pdf")))
        self.finder = self.panel.finder
        self.search("contrat")
        self.assertIn("lancez d'abord l'OCR", self.finder.status.text())

    def test_long_document_does_not_freeze(self):
        """Une page par tranche : le premier passage est montré sans attendre la fin,
        et la recherche s'arrête avec la barre."""
        with mock.patch.object(find_bar, "_SLICE", 0):
            status = self.finder.status
            with mock.patch.object(status, "setText", wraps=status.setText) as said:
                self.finder.open("hello")
                self.wait_until(lambda: not self.finder._timer.isActive())
            self.assertEqual([call.args[0] for call in said.call_args_list],
                             [f"1 sur {read}…" for read in range(1, 8)] + ["1 sur 8"])
            self.assertAt("1 sur 8", 0)
            self.finder.open("world")
            self.app.processEvents()
            self.finder.dismiss()
            self.settle()
            self.assertEqual(self.finder._found, [])

    def test_passages_follow_the_document(self):
        self.search("hello")
        self.press(Qt.Key_F3)
        self.press(Qt.Key_F3)
        self.assertAt("3 sur 8", 2)
        zone = self.label(2)._found[0][0]
        # Annoter ou pivoter la page : le passage courant reste le même.
        self.panel.session.edit(lambda doc: annotations.highlight_lines(doc, 2, [zone]),
                                page=2)
        self.assertAt("3 sur 8", 2)
        self.select(2)
        self.panel.page_actions.rotate(90)
        self.wait_until(lambda: not self.finder._timer.isActive())
        self.assertAt("3 sur 8", 2)
        self.assertGreater(self.label(2)._found[0][0].x0, zone.x0)
        self.dialogs.answers["Supprimer ?"] = "Oui"
        self.select(0, 1)
        self.panel.page_actions.delete()
        self.wait_until(lambda: self.finder.status.text().endswith("sur 6"))
        self.assertEqual(self.marked(), dict.fromkeys(range(6), 1))

    def test_from_the_thumbnails(self):
        self.search("hello")
        self.panel.show_mode(THUMBNAILS)
        self.panel.focus_pages()
        self.press(Qt.Key_F3)
        self.assertTrue(self.panel.continuous.isVisible())
        self.assertAt("2 sur 8", 1)

    def test_list_and_document_have_their_own(self):
        """Ctrl+F cherche là où l'on se trouve."""
        self.window.gallery.setFocus()
        self.press(Qt.Key_F, Qt.ControlModifier)
        self.assertTrue(self.window.search_edit.hasFocus())
        self.panel.focus_pages()
        self.press(Qt.Key_F, Qt.ControlModifier)
        self.assertTrue(self.finder.edit.hasFocus())


class PageNumberTest(ViewerCase):
    """Numéro de la page affichée."""

    def setUp(self):
        super().setUp()
        self.panel = self.open(make_pdf(self.path("a.pdf"), pages=8))
        self.settle()

    def ask(self, text):
        self.press(Qt.Key_G, Qt.ControlModifier)
        QTest.keyClicks(self.app.focusWidget(), text)

    def assertPage(self, number, count=8):
        self.settle()
        self.assertEqual(self.panel.page_box.text(), f"Page {number} sur {count}")

    def test_number_is_readable(self):
        """Le texte se voit : clair sur fond sombre, et entier."""
        box = self.panel.page_box
        image = box.grab().toImage()
        light = [x for x in range(image.width()) for y in range(3, image.height() - 3)
                 if image.pixelColor(x, y).lightness() > 150]
        self.assertGreater(max(light) - min(light),
                           box.fontMetrics().horizontalAdvance("Page 1 sur 8") * 0.8)

    def test_follows_the_view(self):
        self.assertPage(1)
        bar = self.panel.continuous.verticalScrollBar()
        bar.setValue(self.label(4).y())
        self.assertPage(5)
        bar.setValue(bar.maximum())
        self.assertPage(8)

    def test_go_to_a_page(self):
        bar = self.panel.continuous.verticalScrollBar()
        for number in (6, 2, 8):
            self.ask(str(number))
            self.assertNotEqual(bar.value(), self.label(number - 1).y())
            self.press(Qt.Key_Return)
            self.assertPage(number)
            self.assertEqual(bar.value(), min(self.label(number - 1).y(), bar.maximum()))
            self.assertTrue(self.panel.continuous.hasFocus())

    def test_last_page_of_a_view_that_shows_them_all(self):
        """Rien à faire défiler, mais la page demandée est la page courante."""
        self.panel.show_mode(CONTINUOUS)
        while self.panel.continuous.zoom > ZOOM_MIN:
            self.panel.zoom_out()
        self.ask("8")
        self.press(Qt.Key_Return)
        self.assertPage(8)

    def test_abandoned(self):
        for leave in (lambda: self.press(Qt.Key_Escape),
                      lambda: self.panel.continuous.setFocus()):
            self.ask("7")
            leave()
            self.assertPage(1)
            self.assertTrue(self.panel.continuous.hasFocus())

    def test_leaving_for_another_field(self):
        self.ask("7")
        self.press(Qt.Key_F, Qt.ControlModifier)
        self.assertPage(1)
        self.assertTrue(self.panel.finder.edit.hasFocus())

    def test_from_the_thumbnails(self):
        self.panel.show_mode(THUMBNAILS)
        self.panel.focus_pages()
        self.ask("3")
        self.press(Qt.Key_Return)
        self.assertTrue(self.panel.continuous.isVisible())
        self.assertPage(3)

    def test_follows_the_number_of_pages(self):
        self.panel.show_page(7)
        self.assertPage(8)
        self.dialogs.answers["Supprimer ?"] = "Oui"
        self.select(5, 6, 7)
        self.panel.page_actions.delete()
        self.assertPage(5, 5)
        self.panel.undo()
        self.settle()
        self.assertTrue(self.panel.page_box.text().endswith(" sur 8"))


class SavingTest(ViewerCase):
    def edit(self):
        """Une modification de chaque sorte : texte ajouté, page pivotée."""
        annotations.add_text_box(self.doc, 0, (50, 300), "TRAVAIL IMPORTANT")
        self.panel.page_actions.rotate(90)

    def save(self):
        self.panel.save()
        self.settle()

    def save_as(self, path):
        self.dialogs.save_path = path
        self.panel.save_as()
        self.settle()

    def assertSaved(self, path, password=""):
        with pymupdf.open(path) as doc:
            if password:
                self.assertTrue(doc.authenticate(password))
            self.assertEqual(added_texts(doc), ["TRAVAIL IMPORTANT"])
            self.assertEqual(doc[0].rotation, 90)

    def test_replace_original(self):
        path = make_pdf(self.path("a.pdf"))
        self.open(path)
        self.edit()
        self.save()
        self.assertSaved(path)
        self.assertFalse(self.modified())
        self.assertEqual(self.window.tabs.tabText(0), "a.pdf")
        self.assertEqual(self.files(), ["a.pdf"])

    def test_nothing_is_lost(self):
        path = make_rich_pdf(self.path("a.pdf"))
        before = describe(path)
        self.open(path)
        self.edit()
        self.save()
        self.assertEqual(describe(path), before)

    def test_bookmarks_follow_moved_and_deleted_pages(self):
        path = make_rich_pdf(self.path("a.pdf"))
        self.open(path)
        self.panel.page_actions.move([0], 3)
        self.dialogs.answers["Supprimer ?"] = "Oui"
        self.select(0)
        self.panel.delete()
        self.save()
        with pymupdf.open(path) as doc:
            targets = {title: page for _level, title, page in doc.get_toc()}
        self.assertEqual((targets["Chapitre 3"], targets["Chapitre 1"]), (1, 2))

    def test_moving_pages_keeps_attachments_and_fields(self):
        path = make_rich_pdf(self.path("a.pdf"))
        before = describe(path)
        self.open(path)
        self.panel.page_actions.move([0], 3)
        self.save()
        self.assertEqual(describe(path), before)

    def test_save_under_another_name(self):
        path = make_pdf(self.path("a.pdf"))
        with open(path, "rb") as f:
            before = f.read()
        self.open(path)
        self.edit()
        self.save_as(self.path("copie"))
        self.assertSaved(self.path("copie.pdf"))
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(self.window.tabs.tabText(0), "copie.pdf")
        self.window.open_document(self.path("copie.pdf"))
        self.assertEqual(self.window.tabs.count(), 1)

    def test_cancelled(self):
        self.open(make_pdf(self.path("a.pdf")))
        self.edit()
        self.save_as("")
        self.assertTrue(self.modified())
        self.assertEqual(self.files(), ["a.pdf"])

    def test_nothing_to_save(self):
        path = make_pdf(self.path("a.pdf"))
        before = os.stat(path).st_mtime_ns
        self.open(path)
        self.assertTrue(self.panel.save())
        self.assertIn("Aucune modification", self.status())
        self.assertEqual(os.stat(path).st_mtime_ns, before)

    def test_shortcuts_work_wherever_the_focus_is(self):
        path = make_pdf(self.path("a.pdf"))
        self.open(path)
        for widget in (self.window.search_edit, self.panel.continuous):
            with self.subTest(type(widget).__name__):
                self.edit()
                widget.setFocus()
                QTest.keyClick(widget, Qt.Key_S, Qt.ControlModifier)
                self.assertFalse(self.modified())
        self.dialogs.save_path = self.path("copie.pdf")
        QTest.keyClick(self.window.search_edit, Qt.Key_S,
                       Qt.ControlModifier | Qt.ShiftModifier)
        self.assertEqual(self.panel.session.path, self.path("copie.pdf"))

    def test_save_button_is_always_in_sight(self):
        self.open(make_pdf(self.path("a.pdf")))
        for width in (900, 1280, 1920):
            with self.subTest(width):
                self.window.resize(width, 800)
                self.settle()
                self.assertTrue(self.panel.toolbar.save_button.isVisible())

    def test_view_is_not_rebuilt_by_saving(self):
        self.open(make_pdf(self.path("a.pdf"), 20))
        self.edit()
        bar = self.panel.continuous.verticalScrollBar()
        bar.setValue(bar.maximum() // 2)
        position, first = bar.value(), self.label(0)
        self.save()
        self.assertEqual(bar.value(), position)
        self.assertIs(self.label(0), first)

    def test_signed_document(self):
        path = make_signed(self.path("a.pdf"))
        with open(path, "rb") as f:
            before = f.read()
        self.open(path)
        self.edit()
        self.dialogs.answers["Document signé"] = "Annuler"
        self.save()
        self.assertTrue(self.modified())
        self.dialogs.answers["Document signé"] = "Enregistrer une copie…"
        self.save_as(self.path("copie.pdf"))
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_signature_is_waived_once(self):
        path = make_signed(self.path("a.pdf"))
        self.open(path)
        self.dialogs.answers["Document signé"] = "Enregistrer quand même"
        for _ in range(2):
            self.edit()
            self.save()
            self.assertFalse(self.modified())
        self.assertEqual(self.dialogs.titles("box"), ["Document signé"])

    def test_file_changed_by_another_program(self):
        """L'autre version n'est pas effacée sans le dire."""
        path = make_pdf(self.path("a.pdf"))
        self.open(path)
        self.edit()
        make_pdf(path, pages=7)
        self.dialogs.answers["Fichier modifié ailleurs"] = "Annuler"
        self.assertFalse(self.panel.save())
        self.assertEqual(len(page_texts(path)), 7)
        self.dialogs.answers["Fichier modifié ailleurs"] = "Enregistrer une copie…"
        self.dialogs.save_path = self.path("copie.pdf")
        self.assertTrue(self.panel.save())
        self.assertEqual((len(page_texts(path)), len(page_texts(self.path("copie.pdf")))),
                         (7, 3))
        self.edit()
        make_pdf(self.path("copie.pdf"), pages=7)
        self.dialogs.answers["Fichier modifié ailleurs"] = "Remplacer le fichier"
        for _twice in range(2):              # une fois remplacé, plus de question
            self.assertTrue(self.panel.save())
            self.assertEqual(len(page_texts(self.path("copie.pdf"))), 3)
            self.edit()
        self.assertEqual(self.dialogs.titles("box"), ["Fichier modifié ailleurs"] * 3)

    def test_locked_file_keeps_the_work(self):
        path = make_pdf(self.path("a.pdf"))
        self.open(path)
        self.edit()
        with open(path, "rb"), mock.patch("time.sleep"):
            self.save()
        self.assertEqual(self.dialogs.last()[1], "Enregistrement impossible")
        self.assertTrue(self.modified())
        self.assertEqual(added_texts(self.doc), ["TRAVAIL IMPORTANT"])
        self.save()                         # l'autre programme est refermé
        self.assertSaved(path)
        self.assertEqual(self.files(), ["a.pdf"])

    def test_protection_is_kept(self):
        path = make_encrypted(self.path("a.pdf"))
        self.dialogs.inputs = [PASSWORD]
        self.open(path)
        self.edit()
        self.save()
        self.assertTrue(describe(path)["mot de passe"])
        self.assertSaved(path, PASSWORD)
        self.edit()                         # on continue sans ressaisir
        self.save()
        self.assertFalse(self.modified())

    def test_split_keeps_protection(self):
        path = make_encrypted(self.path("a.pdf"), pages=2)
        self.dialogs.inputs = [PASSWORD]
        self.open(path)
        self.panel.page_actions.split(1)
        self.assertTrue(describe(self.path("a_partie1.pdf"))["mot de passe"])


class OcrTest(ViewerCase):
    def test_text_is_added_to_the_open_document(self):
        path = make_scan(self.path("a.pdf"))
        self.open(path)
        annotations.add_text_box(self.doc, 0, (50, 300), "note")
        self.panel.run_ocr()
        self.assertIn("TEXTE RECONNU", self.doc[0].get_text())
        self.assertEqual(added_texts(self.doc), ["note"])
        self.assertIn("(français)", self.status())
        # Rien n'est écrit tant que l'utilisateur n'enregistre pas.
        self.assertEqual(page_texts(path), [""])
        self.assertTrue(self.modified())
        self.panel.save()
        self.assertIn("TEXTE RECONNU", page_texts(path)[0])
        self.assertEqual(self.files(), ["a.pdf"])

    def test_failure_and_cancel_change_nothing(self):
        for name, shown in (("echec.pdf", "moteur en panne"),
                            ("plante.pdf", "inattendue")):
            with self.subTest(name), self.assertLogs("pdf_manager", "ERROR"):
                self.open(make_scan(self.path(name)))
                self.panel.run_ocr()
                self.assertEqual(self.dialogs.last()[1], "Erreur OCR")
                self.assertIn(shown, self.dialogs.last()[2])
                self.assertFalse(self.modified())
        self.open(make_scan(self.path("bloque.pdf")))
        self.during_task(lambda box: box.canceled.emit())
        self.panel.run_ocr()
        self.assertIn("annulé", self.status())
        self.assertFalse(self.modified())

    def test_nothing_to_recognise(self):
        for name, said in (("fait.pdf", "Déjà cherchable"), ("vide.pdf", "Aucun texte")):
            with self.subTest(name):
                self.open(make_scan(self.path(name)))
                self.panel.run_ocr()
                self.assertIn(said, self.dialogs.last()[2])
                self.assertFalse(self.modified())

    def test_protection_is_kept(self):
        path = make_encrypted(self.path("a.pdf"))
        self.dialogs.inputs = [PASSWORD]
        self.open(path)
        self.panel.run_ocr()
        self.panel.save()
        self.assertTrue(describe(path)["mot de passe"])

    def test_quitting_during_ocr(self):
        self.open(make_scan(self.path("bloque.pdf")))
        self.during_task(lambda _box: self.window.close())
        self.panel.run_ocr()
        self.assertTrue(self.doc.is_closed)
        self.assertEqual(self.files(), ["bloque.pdf"])

    def test_missing_engine(self):
        self.open(make_scan(self.path("a.pdf")))
        with mock.patch.object(ocr, "is_available", lambda: False):
            self.panel.run_ocr()
        self.assertEqual(self.dialogs.last()[1], "OCR indisponible")


if __name__ == "__main__":
    unittest.main()
