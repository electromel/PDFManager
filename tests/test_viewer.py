"""Visionneuse : ouverture, pages, annotations, enregistrement, OCR."""

import os
import unittest
from unittest import mock

import fitz

import support
from support import (
    PASSWORD, QtCase, add_field, added_texts, describe, make_damaged,
    make_encrypted, make_pdf, make_rich_pdf, make_scan, make_signed, page_texts,
)

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolButton

from pdf_manager import ocr, pdf_ops, viewer


class ViewerCase(QtCase):
    def open(self, path):
        self.panel = self.viewer(path)
        return self.panel

    def orders(self):
        """Premiers mots de chaque page, dans l'ordre courant du document."""
        return [page.get_text()[:6] for page in self.panel.doc]

    def select(self, *pages):
        self.panel.page_list.clearSelection()
        for index in pages:
            self.panel._item_for_index(index).setSelected(True)

    def status(self) -> str:
        return self.panel.statusBar().currentMessage()

    # ---------------------------------------------------- gestes de souris --
    def label(self, page=0):
        return next(lbl for index, lbl in self.panel._cont_pages if index == page)

    def spot(self, page, point) -> QPoint:
        """Point de la page affichée -> position dans l'étiquette à l'écran."""
        _label, scale, left, top = self.panel._page_view(page)
        return QPoint(round(point[0] * scale + left), round(point[1] * scale + top))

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
        self.assertEqual(panel.tab_title(), "a.pdf")
        self.assertFalse(panel._dirty)
        self.assertEqual(len(panel._cont_pages), 3)
        self.assertEqual(panel.page_list.count(), 3)
        self.assertFalse(self.label().pixmap().isNull())

    def test_only_nearby_pages_are_drawn(self):
        panel = self.open(make_pdf(self.path("a.pdf"), 60))
        drawn = [i for i, lbl in panel._cont_pages if not lbl.pixmap().isNull()]
        self.assertLess(len(drawn), 8)
        bar = panel.cont_area.verticalScrollBar()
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
        panel = self.open(path)
        self.assertIn("confidentiel", panel.doc[0].get_text())

    def test_damaged_document_can_be_edited_and_saved(self):
        path = make_damaged(self.path("a.pdf"))
        self.open(path)
        self.panel.rotate(90)
        self.assertTrue(self.panel.save())
        with fitz.open(path) as doc:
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
        self.panel.rotate(90)
        self.assertEqual([p.rotation for p in self.panel.doc], [90] * 4)
        self.select(1)
        self.panel.rotate(90)
        self.assertEqual([p.rotation for p in self.panel.doc], [90, 180, 90, 90])
        self.assertTrue(self.panel._dirty)
        self.assertEqual(self.panel.tab_title(), "a.pdf*")

    @support.known_defect("U3")
    def test_selection_survives_rotation(self):
        self.select(1)
        self.panel.rotate(90)
        self.panel.rotate(90)
        self.assertEqual([p.rotation for p in self.panel.doc], [0, 180, 0, 0])

    def test_delete(self):
        self.select(0, 2)
        self.panel.delete_selected()
        self.assertEqual(self.orders(), ["Page 2", "Page 4"])

    def test_delete_refused(self):
        self.select(0)
        self.dialogs.answers["Supprimer ?"] = "Non"
        self.panel.delete_selected()
        self.select(0, 1, 2, 3)
        self.panel.delete_selected()
        self.assertEqual(self.panel.doc.page_count, 4)
        self.assertFalse(self.panel._dirty)
        self.assertEqual(self.dialogs.last()[1], "Suppression impossible")

    def test_move(self):
        self.panel._move_pages([0, 2], 4)
        self.assertEqual(self.orders(), ["Page 2", "Page 4", "Page 1", "Page 3"])
        self.assertEqual(self.panel._selected_indices(), [2, 3])
        self.panel._move_pages([3], 0)
        self.assertEqual(self.orders(), ["Page 3", "Page 2", "Page 4", "Page 1"])

    def test_move_to_same_place_changes_nothing(self):
        self.panel._move_pages([1], 1)
        self.panel._move_pages([1], 2)
        self.assertFalse(self.panel._dirty)

    def test_copy_cut_paste(self):
        self.select(3)
        self.panel.copy_pages()
        self.panel.paste_pages(at=0)
        self.assertEqual(self.orders()[0], "Page 4")
        self.select(1)
        self.panel.cut_pages()
        self.assertEqual(self.orders(), ["Page 4", "Page 2", "Page 3", "Page 4"])
        self.panel._on_gap_clicked(2)
        self.panel.paste_pages()
        self.assertEqual(self.orders(),
                         ["Page 4", "Page 2", "Page 1", "Page 3", "Page 4"])

    def test_paste_into_another_document(self):
        self.select(1)
        self.panel.copy_pages()
        other = self.viewer(make_pdf(self.path("b.pdf"), 1, "Autre {n}"),
                            self.panel.library)
        other.paste_pages()
        self.assertEqual([p.get_text()[:6] for p in other.doc], ["Autre ", "Page 2"])

    def test_click_selects_pages(self):
        self.click((300, 400), page=0)
        self.assertEqual(self.panel._selected_indices(), [0])
        self.click((300, 400), page=0)
        self.assertEqual(self.panel._selected_indices(), [])

    def test_thumbnail_menu(self):
        self.panel._change_mode(1)
        self.settle()
        item = self.panel.page_list.item(1)
        spot = self.panel.page_list.visualItemRect(item).center()
        self.dialogs.menu = "Pivoter 90° horaire"
        self.panel._page_context_menu(spot)
        self.assertEqual([p.rotation for p in self.panel.doc], [0, 90, 0, 0])
        self.dialogs.menu = "Supprimer"
        spot = self.panel.page_list.visualItemRect(self.panel.page_list.item(0)).center()
        self.panel._page_context_menu(spot)
        self.assertEqual(self.panel.doc.page_count, 3)

    @support.known_defect("U3")
    def test_thumbnail_menu_rotates_whole_selection(self):
        self.panel._change_mode(1)
        self.settle()
        self.select(1, 2)
        spot = self.panel.page_list.visualItemRect(self.panel.page_list.item(1)).center()
        self.dialogs.menu = "Pivoter 90° horaire"
        self.panel._page_context_menu(spot)
        self.assertEqual([p.rotation for p in self.panel.doc], [0, 90, 90, 0])

    def test_split(self):
        self.panel._split_at(1, before=False)
        self.assertEqual(len(page_texts(self.path("a_partie1.pdf"))), 2)
        self.assertEqual(len(page_texts(self.path("a_partie2.pdf"))), 2)
        self.assertEqual(self.panel.doc.page_count, 4)

    def test_split_again(self):
        """Des parties déjà découpées ne sont jamais écrasées sans accord."""
        self.panel._split_at(1, before=False)
        parts = [self.path("a_partie1.pdf"), self.path("a_partie2.pdf")]
        for answer, first, count in (("Annuler", 2, 3),
                                     ("Garder les deux versions", 2, 5),
                                     ("Remplacer", 1, 5)):
            with self.subTest(answer):
                self.dialogs.answers["Fichiers existants"] = answer
                self.panel._split_at(0, before=False)
                self.assertEqual(len(page_texts(parts[0])), first)
                self.assertEqual(len(self.files()), count)
        self.assertEqual(len(page_texts(self.path("a_partie2 (2).pdf"))), 3)

    def test_split_needs_two_parts(self):
        self.panel._split_at(0, before=True)
        self.assertEqual(self.dialogs.last()[1], "Découpe impossible")

    def test_zoom(self):
        width = self.label().pixmap().width()
        self.panel.zoom_in()
        self.settle()
        self.assertGreater(self.label().pixmap().width(), width)
        for _ in range(20):
            self.panel.zoom_out()
        self.assertGreaterEqual(self.panel._zoom, viewer.ZOOM_MIN)


class AnnotationTest(ViewerCase):
    def setUp(self):
        super().setUp()
        self.open(make_pdf(self.path("a.pdf"), 2))

    def annotations(self, page=0):
        return [pdf_ops._family(a) for a in self.panel.doc[page].annots()]

    def type_text(self, text, **style):
        def form(dialog):
            dialog.edit.setPlainText(text)
        self.dialogs.forms["_TextDialog"] = form
        self.dialogs.forms["TextDialog"] = form

    def test_every_drawing_tool(self):
        for tool in viewer.DRAW_TOOLS:
            with self.subTest(tool):
                self.panel._set_draw_kind(tool)
                self.drag((100, 200), (150, 230), (220, 260))
                self.assertEqual(self.annotations().pop(), "draw")
        self.assertEqual(len(self.annotations()), 5)
        self.assertTrue(self.panel._dirty)

    def test_highlighter_and_marker(self):
        word = self.panel.doc[0].search_for("hello world")[0]
        self.panel._set_hl_kind(viewer.TOOL_HL_SELECT)
        self.drag(word.tl, word.br)
        self.assertIn("Texte surligné", self.status())
        self.panel._set_hl_kind(viewer.TOOL_HL_PEN)
        self.drag((100, 300), (150, 300), (200, 305))
        self.assertEqual(self.annotations(), ["highlight", "highlight"])

    def test_text_life(self):
        """Poser, modifier, déplacer puis effacer un texte."""
        self.panel._set_tool(viewer.TOOL_TEXT)
        self.type_text("Bonjour")
        self.click((100, 300))
        self.assertEqual(added_texts(self.panel.doc), ["Bonjour"])
        self.type_text("Bonsoir")
        self.double_click((110, 308))
        self.assertEqual(added_texts(self.panel.doc), ["Bonsoir"])
        self.drag((110, 308), (150, 350), (210, 408))
        info = pdf_ops.annot_at(self.panel.doc, 0, (210, 408))
        self.assertAlmostEqual(info["rect"].x0, 200, delta=3)
        self.panel._set_tool(viewer.TOOL_PICK)
        self.click((210, 408))
        self.panel.delete_selected()
        self.assertEqual(self.annotations(), [])

    def test_pick_and_move_a_drawing(self):
        self.panel._set_draw_kind(viewer.TOOL_RECT)
        self.drag((100, 200), (200, 260))
        self.panel._set_tool(viewer.TOOL_PICK)
        self.drag((150, 230), (180, 260), (250, 330))
        info = pdf_ops.annot_at(self.panel.doc, 0, (250, 330))
        self.assertAlmostEqual(info["rect"].x0, 200, delta=4)
        self.assertEqual(len(self.annotations()), 1)

    def test_restyle_a_drawing(self):
        self.panel._set_draw_kind(viewer.TOOL_RECT)
        self.drag((100, 200), (200, 260))
        self.panel._set_tool(viewer.TOOL_PICK)

        def form(dialog):
            viewer.select_combo(dialog.width_box, 8.0)
        self.dialogs.forms.update(_ShapeDialog=form, ShapeDialog=form)
        self.double_click((150, 230))
        xref = pdf_ops.annot_at(self.panel.doc, 0, (150, 230))["xref"]
        self.assertEqual(pdf_ops.annot_style(self.panel.doc, 0, xref)["width"], 8)

    def test_copy_selected_text(self):
        word = self.panel.doc[0].search_for("hello world")[0]
        self.panel._set_tool(viewer.TOOL_TEXT_SELECT)
        middle = (word.y0 + word.y1) / 2
        self.drag((word.x0 + 1, middle), (word.x1 - 1, middle + 2))
        self.panel.copy_pages()              # Ctrl+C avec l'outil de sélection
        self.assertEqual(QApplication.clipboard().text().strip(), "hello world")
        self.panel.highlight_text_selection()
        self.assertEqual(self.annotations(), ["highlight"])

    def test_checkboxes(self):
        with fitz.open() as doc:
            add_field(doc.new_page(), "accord", (100, 100, 118, 118), checkbox=True)
            doc.save(self.path("form.pdf"))
        self.panel = self.viewer(self.path("form.pdf"), self.panel.library)
        self.panel._set_tool(viewer.TOOL_CHECK)
        self.click((109, 109))
        self.assertIn("« accord » cochée", self.status())
        self.click((300, 300))
        self.assertEqual(self.annotations(), ["draw"])

    def test_context_menu_on_annotation(self):
        self.panel._set_draw_kind(viewer.TOOL_RECT)
        self.drag((100, 200), (200, 260))
        self.dialogs.menu = "Supprimer ce tracé"
        self.panel._on_page_context_menu(0, self.spot(0, (150, 230)))
        self.assertEqual(self.annotations(), [])

    def test_clear_a_family(self):
        for page in (0, 1):
            pdf_ops.add_drawing(self.panel.doc, page, "rect", [(10, 10), (90, 90)])
            pdf_ops.add_text_box(self.panel.doc, page, (50, 300), "note")
        self.select(1)
        self.panel.clear_drawings()
        self.assertEqual((self.annotations(0), self.annotations(1)),
                         (["draw", "text"], ["text"]))
        self.select()
        self.panel.clear_texts()
        self.assertEqual((self.annotations(0), self.annotations(1)), (["draw"], []))

    def test_escape_leaves_selection_then_tool(self):
        self.panel._set_draw_kind(viewer.TOOL_RECT)
        self.drag((100, 200), (200, 260))
        self.panel._set_tool(viewer.TOOL_PICK)
        self.click((150, 230))
        QTest.keyClick(self.panel, Qt.Key_Escape)
        self.assertIsNone(self.panel._picked)
        self.assertEqual(self.panel._tool, viewer.TOOL_PICK)
        QTest.keyClick(self.panel, Qt.Key_Escape)
        self.assertIsNone(self.panel._tool)

    def test_tools_exclude_each_other(self):
        self.panel.text_btn.setChecked(True)
        self.panel.pick_btn.setChecked(True)
        self.assertFalse(self.panel.text_btn.isChecked())
        self.assertEqual(self.panel._tool, viewer.TOOL_PICK)
        self.panel.pick_btn.setChecked(False)
        self.assertIsNone(self.panel._tool)


class SavingTest(ViewerCase):
    def edit(self):
        """Une modification de chaque sorte : texte ajouté, page pivotée."""
        pdf_ops.add_text_box(self.panel.doc, 0, (50, 300), "TRAVAIL IMPORTANT")
        self.panel.rotate(90)

    def save(self):
        self.panel.save()
        self.settle()

    def save_as(self, path):
        self.dialogs.save_path = path
        self.panel.save_as()
        self.settle()

    def assertSaved(self, path, password=""):
        with fitz.open(path) as doc:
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
        self.assertFalse(self.panel._dirty)
        self.assertEqual(self.panel.tab_title(), "a.pdf")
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
        self.panel._move_pages([0], 3)
        self.dialogs.answers["Supprimer ?"] = "Oui"
        self.select(0)
        self.panel.delete_selected()
        self.save()
        with fitz.open(path) as doc:
            targets = {title: page for _level, title, page in doc.get_toc()}
        self.assertEqual((targets["Chapitre 3"], targets["Chapitre 1"]), (1, 2))

    def test_moving_pages_keeps_attachments_and_fields(self):
        path = make_rich_pdf(self.path("a.pdf"))
        before = describe(path)
        self.open(path)
        self.panel._move_pages([0], 3)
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
        window = self.panel.library
        self.assertEqual(window.tabs.tabText(0), "copie.pdf")
        window.open_viewer(self.path("copie.pdf"))
        self.assertEqual(window.tabs.count(), 1)

    def test_cancelled(self):
        self.open(make_pdf(self.path("a.pdf")))
        self.edit()
        self.save_as("")
        self.assertTrue(self.panel.modified)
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
        window = self.open(path).library
        for widget in (window.search_edit, self.panel.cont_area):
            with self.subTest(type(widget).__name__):
                self.edit()
                widget.setFocus()
                QTest.keyClick(widget, Qt.Key_S, Qt.ControlModifier)
                self.assertFalse(self.panel.modified)
        self.dialogs.save_path = self.path("copie.pdf")
        QTest.keyClick(window.search_edit, Qt.Key_S,
                       Qt.ControlModifier | Qt.ShiftModifier)
        self.assertEqual(self.panel.path, self.path("copie.pdf"))

    def test_save_button_is_always_in_sight(self):
        window = self.open(make_pdf(self.path("a.pdf"))).library
        for width in (900, 1280, 1920):
            with self.subTest(width):
                window.resize(width, 800)
                self.settle()
                button = next(b for b in self.panel.findChildren(QToolButton)
                              if b.defaultAction() is self.panel.act_save)
                self.assertTrue(button.isVisible())

    def test_view_is_not_rebuilt_by_saving(self):
        self.open(make_pdf(self.path("a.pdf"), 20))
        self.edit()
        bar = self.panel.cont_area.verticalScrollBar()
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
        self.assertTrue(self.panel.modified)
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
            self.assertFalse(self.panel.modified)
        self.assertEqual(self.dialogs.titles("box"), ["Document signé"])

    def test_locked_file_keeps_the_work(self):
        path = make_pdf(self.path("a.pdf"))
        self.open(path)
        self.edit()
        with open(path, "rb"), mock.patch("time.sleep"):
            self.save()
        self.assertEqual(self.dialogs.last()[1], "Enregistrement impossible")
        self.assertTrue(self.panel._dirty)
        self.assertEqual(added_texts(self.panel.doc), ["TRAVAIL IMPORTANT"])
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
        self.assertFalse(self.panel._dirty)

    def test_split_keeps_protection(self):
        path = make_encrypted(self.path("a.pdf"), pages=2)
        self.dialogs.inputs = [PASSWORD]
        self.open(path)
        self.panel._split_at(0, before=False)
        self.assertTrue(describe(self.path("a_partie1.pdf"))["mot de passe"])


class OcrTest(ViewerCase):
    def test_text_is_added_to_the_open_document(self):
        path = make_scan(self.path("a.pdf"))
        self.open(path)
        pdf_ops.add_text_box(self.panel.doc, 0, (50, 300), "note")
        self.panel.run_ocr()
        self.assertIn("TEXTE RECONNU", self.panel.doc[0].get_text())
        self.assertEqual(added_texts(self.panel.doc), ["note"])
        self.assertIn("langue : fra", self.status())
        # Rien n'est écrit tant que l'utilisateur n'enregistre pas.
        self.assertEqual(page_texts(path), [""])
        self.assertTrue(self.panel.modified)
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
                self.assertFalse(self.panel.modified)
        self.open(make_scan(self.path("bloque.pdf")))
        self.during_task(lambda box: box.canceled.emit())
        self.panel.run_ocr()
        self.assertIn("annulé", self.status())
        self.assertFalse(self.panel.modified)

    def test_protection_is_kept(self):
        path = make_encrypted(self.path("a.pdf"))
        self.dialogs.inputs = [PASSWORD]
        self.open(path)
        self.panel.run_ocr()
        self.panel.save()
        self.assertTrue(describe(path)["mot de passe"])

    def test_quitting_during_ocr(self):
        window = self.open(make_scan(self.path("bloque.pdf"))).library
        self.during_task(lambda _box: window.close())
        self.panel.run_ocr()
        self.assertTrue(self.panel.doc.is_closed)
        self.assertEqual(self.files(), ["bloque.pdf"])

    def test_missing_engine(self):
        self.open(make_scan(self.path("a.pdf")))
        with mock.patch.object(ocr, "is_available", lambda: False):
            self.panel.run_ocr()
        self.assertEqual(self.dialogs.last()[1], "OCR indisponible")


if __name__ == "__main__":
    unittest.main()
