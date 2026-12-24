"""Pages d'un document : rien de ce qu'il porte ne doit se perdre."""

import itertools
import unittest

import fitz

from support import (
    PASSWORD, FileCase, add_field, describe, make_encrypted, make_pdf,
    make_restricted, make_rich_pdf, make_tagged, raw_content,
)

from pdf_manager import document, files, pages


class PagesTest(FileCase):
    def open(self, path, password=""):
        doc = document.open_file(path, password)
        self.addCleanup(doc.close)
        return doc

    def saved(self, doc) -> str:
        """Enregistre le document et renvoie son chemin."""
        path = self.path("resultat.pdf")
        files.write_bytes(path, document.to_bytes(doc))
        return path

    @staticmethod
    def order(doc) -> str:
        """Dernier caractère de chaque page : « 123 » pour l'ordre d'origine."""
        return "".join(page.get_text().split()[1] for page in doc)

    @staticmethod
    def bookmarks(doc) -> list:
        return [(level, title, page) for level, title, page in doc.get_toc()]


class MoveTest(PagesTest):
    def test_every_move_of_a_small_document(self):
        path = make_pdf(self.path("a.pdf"), 4)
        for size in (1, 2, 3):
            for moving in itertools.combinations(range(4), size):
                for position in range(5):
                    with self.subTest(moving=moving, position=position):
                        doc = self.open(path)
                        rest = [i for i in range(4) if i not in moving]
                        at = sum(1 for i in rest if i < position)
                        wanted = rest[:at] + list(moving) + rest[at:]
                        found = pages.move(doc, moving, position)
                        self.assertEqual(self.order(doc),
                                         "".join(str(i + 1) for i in wanted))
                        if wanted != [0, 1, 2, 3]:
                            self.assertEqual(found, list(range(at, at + size)))
                        else:
                            self.assertEqual(found, [])

    def test_everything_follows(self):
        path = make_rich_pdf(self.path("a.pdf"))
        doc = self.open(path)
        pages.move(doc, [0], 3)
        self.assertEqual(describe(self.saved(doc)), describe(path))
        self.assertEqual(self.bookmarks(doc), [
            (1, "Chapitre 1", 3), (1, "Chapitre 2", 1), (1, "Chapitre 3", 2)])

    def test_out_of_range_is_ignored(self):
        doc = self.open(make_pdf(self.path("a.pdf")))
        self.assertEqual(pages.move(doc, [7, -1], 0), [])
        self.assertEqual(pages.move(doc, [0], 99), [2])
        self.assertEqual(self.order(doc), "231")


class DeleteTest(PagesTest):
    def test_document_content_is_kept(self):
        path = make_rich_pdf(self.path("a.pdf"))
        doc = self.open(path)
        pages.delete(doc, [1, 1, 99])
        before, after = describe(path), describe(self.saved(doc))
        self.assertEqual({key for key in before if before[key] != after[key]},
                         {"pages", "signets"})
        self.assertEqual(self.bookmarks(doc), [(1, "Chapitre 1", 1), (1, "Chapitre 3", 2)])

    def test_parent_bookmark_stays_while_it_has_children(self):
        doc = self.open(make_pdf(self.path("a.pdf"), 4))
        doc.set_toc([[1, "Partie A", 1], [2, "A1", 1], [2, "A2", 2],
                     [1, "Partie B", 3], [2, "B1", 4]])
        pages.delete(doc, [0, 2])
        self.assertEqual(self.bookmarks(doc), [
            (1, "Partie A", 1), (2, "A2", 1), (1, "Partie B", 2), (2, "B1", 2)])
        pages.delete(doc, [0])
        self.assertEqual(self.bookmarks(doc), [(1, "Partie B", 1), (2, "B1", 1)])

    def test_nothing_of_a_deleted_page_stays_in_the_file(self):
        path = make_tagged(self.path("a.pdf"))
        for doomed, kept in (([0], (2, 3)), ([1], (1, 3)), ([0, 2], (2,))):
            with self.subTest(doomed=doomed):
                doc = self.open(path)
                pages.delete(doc, doomed)
                saved = self.open(self.saved(doc))
                content = raw_content(saved)
                for number in (1, 2, 3):
                    present = f"secret{number}" in content
                    self.assertEqual(present, number in kept, f"page {number}")
                self.assertEqual([w.field_name for p in saved for w in p.widgets()],
                                 [f"champ{number}" for number in kept])

    def test_objects_shared_with_other_pages_are_spared(self):
        """La compression réunit les objets identiques : le lien et le champ
        répétés sur chaque page n'en font plus qu'un."""
        doc = self.open(make_pdf(self.path("a.pdf"), 3))
        for page in doc:
            page.insert_link({"kind": fitz.LINK_URI, "uri": "https://example.com",
                              "from": fitz.Rect(72, 130, 200, 150)})
            add_field(page, "nom", (72, 200, 300, 220), value="Dupont")
        doc = document.open_bytes(document.to_bytes(doc))
        shared = [{xref for xref, *_ in page.annot_xrefs()} for page in doc]
        self.assertEqual(shared[0], shared[1])
        pages.delete(doc, [0])
        for page in self.open(self.saved(doc)):
            self.assertEqual(len(page.get_links()), 1)
            self.assertEqual([(w.field_name, w.field_value) for w in page.widgets()],
                             [("nom", "Dupont")])

    def test_field_with_one_widget_per_page(self):
        doc = self.open(make_pdf(self.path("a.pdf"), 2))
        for page, left in zip(doc, (72, 80)):
            add_field(page, "nom", (left, 200, 300, 220), value="Dupont")
        widgets = [next(page.widgets()).xref for page in doc]
        parent = doc.get_new_xref()
        doc.update_object(parent, "<</FT/Tx/T(nom)/V(Dupont)/Kids[%d 0 R %d 0 R]>>"
                          % tuple(widgets))
        for xref in widgets:
            doc.xref_set_key(xref, "Parent", f"{parent} 0 R")
            doc.xref_set_key(xref, "T", "null")
        doc.xref_set_key(doc.pdf_catalog(), "AcroForm/Fields", f"[{parent} 0 R]")
        pages.delete(doc, [0])
        self.assertEqual(doc.xref_get_key(parent, "Kids")[1], f"[{widgets[1]} 0 R]")
        self.assertEqual([w.field_name for w in doc[0].widgets()], ["nom"])

    def test_nothing_to_delete(self):
        doc = self.open(make_rich_pdf(self.path("a.pdf")))
        pages.delete(doc, [])
        self.assertEqual((doc.page_count, len(doc.get_toc())), (3, 3))


class RotateCopyTest(PagesTest):
    def test_rotation_adds_up(self):
        doc = self.open(make_pdf(self.path("a.pdf")))
        pages.rotate(doc, [0, 2], 90)
        pages.rotate(doc, [2], 270)
        self.assertEqual([page.rotation for page in doc], [90, 0, 0])

    def test_copy_and_paste(self):
        doc = self.open(make_pdf(self.path("a.pdf")))
        data = pages.copy(doc, [0, 2])
        self.assertEqual(pages.paste(doc, data, 1), 2)
        self.assertEqual(self.order(doc), "11323")

    def test_paste_keeps_the_target_document(self):
        doc = self.open(make_rich_pdf(self.path("a.pdf")))
        before = describe(self.path("a.pdf"))
        data = pages.copy(self.open(make_pdf(self.path("b.pdf"), 1)), [0])
        pages.paste(doc, data, 0)
        after = describe(self.saved(doc))
        self.assertEqual({**after, "étiquettes": 1}, {**before, "pages": 4})
        self.assertEqual([page.get_label() for page in doc], ["1", "A-1", "A-2", "A-3"])


class SplitTest(PagesTest):
    def test_each_part_keeps_its_own(self):
        doc = self.open(make_rich_pdf(self.path("a.pdf")))
        first, second = [document.open_bytes(part) for part in pages.split(doc, 2)]
        self.assertEqual((self.order(first), self.order(second)), ("12", "3"))
        self.assertEqual(self.bookmarks(first), [(1, "Chapitre 1", 1), (1, "Chapitre 2", 2)])
        self.assertEqual(self.bookmarks(second), [(1, "Chapitre 3", 1)])
        for part in (first, second):
            self.assertEqual(part.metadata["title"], "Contrat 2026")
            self.assertEqual(part.embfile_names(), ["note.txt"])
        self.assertEqual(self.order(doc), "123")

    def test_protection_is_kept(self):
        doc = self.open(make_encrypted(self.path("a.pdf"), pages=2), PASSWORD)
        for part in pages.split(doc, 1, PASSWORD):
            with self.assertRaises(document.PasswordError):
                document.open_bytes(part)
            self.assertEqual(document.open_bytes(part, PASSWORD).page_count, 1)


class MergeTest(PagesTest):
    def merge(self, *names) -> "fitz.Document":
        data = pages.merge([(name, self.open(self.path(name + ".pdf"))) for name in names])
        files.write_bytes(self.path("fusion.pdf"), data)
        return self.open(self.path("fusion.pdf"))

    def setUp(self):
        super().setUp()
        make_rich_pdf(self.path("contrat.pdf"))
        make_rich_pdf(self.path("annexe.pdf"), 2)
        make_pdf(self.path("simple.pdf"), 2)

    def test_everything_is_brought_along(self):
        merged = self.merge("contrat", "simple", "annexe")
        self.assertEqual(self.bookmarks(merged), [
            (1, "contrat", 1), (2, "Chapitre 1", 1), (2, "Chapitre 2", 2),
            (2, "Chapitre 3", 3), (1, "simple", 4), (1, "annexe", 6),
            (2, "Chapitre 1", 6), (2, "Chapitre 2", 7)])
        self.assertEqual(merged.embfile_names(), ["note.txt", "note (2).txt"])
        self.assertEqual(merged.embfile_get("note (2).txt"), b"bonjour")
        self.assertEqual([page.get_label() for page in merged],
                         ["A-1", "A-2", "A-3", "1", "2", "A-1", "A-2"])
        self.assertEqual(merged.metadata["author"], "Etude X")
        links = {page.number: [link.get("page") for link in page.get_links()
                               if link["kind"] == fitz.LINK_GOTO] for page in merged}
        self.assertEqual((links[0], links[5]), ([2], [6]))
        self.assertEqual(describe(self.path("fusion.pdf"))["champs"], 4)

    def test_no_labels_when_no_source_has_any(self):
        self.assertEqual(self.merge("simple", "simple").get_page_labels(), [])

    def test_restricted_and_protected_sources(self):
        make_restricted(self.path("restreint.pdf"))
        make_encrypted(self.path("prive.pdf"))
        merged = pages.merge([
            ("restreint", self.open(self.path("restreint.pdf"))),
            ("privé", self.open(self.path("prive.pdf"), PASSWORD))])
        texts = [page.get_text() for page in document.open_bytes(merged)]
        self.assertIn("relevé", texts[0])
        self.assertIn("confidentiel", texts[1])


class DocumentStateTest(PagesTest):
    def test_signed_and_restricted(self):
        from support import make_signed
        self.assertTrue(document.is_signed(self.open(make_signed(self.path("a.pdf")))))
        self.assertFalse(document.is_signed(self.open(make_rich_pdf(self.path("b.pdf")))))
        self.assertTrue(document.is_restricted(self.open(make_restricted(self.path("c.pdf")))))
        self.assertFalse(document.is_restricted(self.open(self.path("a.pdf"))))

    def test_snapshot_leaves_the_document_alone(self):
        doc = self.open(make_rich_pdf(self.path("a.pdf")))
        before = [page.xref for page in doc]
        copy = document.open_bytes(document.snapshot(doc))
        self.assertEqual([page.xref for page in doc], before)
        self.assertEqual(copy.embfile_names(), ["note.txt"])


if __name__ == "__main__":
    unittest.main()
