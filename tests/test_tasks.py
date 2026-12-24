"""Traitements dans un processus séparé : résultats, pannes, annulation."""

import json
import os
import sys
import unittest
from unittest import mock

import pymupdf

from support import (
    PASSWORD, ROOT, FileCase, QtCase, describe, make_encrypted, make_pdf,
    make_rich_pdf, make_scan, page_texts,
)

from pdf_manager.core import document, jobs
from pdf_manager.ui import tasks

REAL = lambda: (sys.executable, [os.path.join(ROOT, "run.py"), "--tache"])  # noqa: E731


class TaskTest(QtCase):
    """Le protocole complet, avec un vrai processus."""

    def items(self, *names):
        """Un document à traiter sur place par nom."""
        return [{"path": make_pdf(self.path(name)), "out": self.path(name)}
                for name in names]

    def run_task(self, kind, items, **options):
        return tasks.run(None, "Essai", kind, items, **options)

    def test_one_result_per_document(self):
        items = self.items("a.pdf", "b.pdf")
        steps = []
        with mock.patch.object(tasks.QProgressDialog, "setLabelText",
                               lambda _box, text: steps.append(text)):
            outcome = self.run_task("ocr", items)
        self.assertFalse(outcome.cancelled)
        self.assertEqual([(r["status"], r["path"], r["out_path"], r["language"])
                          for r in outcome.results],
                         [("done", item["path"], item["out"], "français")
                          for item in items])
        self.assertIn("TEXTE RECONNU", page_texts(items[1]["path"])[0])
        self.assertEqual(steps, ["a.pdf : Reconnaissance de la page 1",
                                 "b.pdf : Reconnaissance de la page 1"])

    def test_document_in_memory(self):
        """Aller et retour sans passer par le disque, protection conservée."""
        path = make_encrypted(self.path("a.pdf"))
        with open(path, "rb") as f:
            data = f.read()
        result = self.run_task("ocr", [
            {"path": path, "password": PASSWORD, "data": data}]).results[0]
        with self.assertRaises(document.PasswordError):
            document.open_bytes(result["data"])
        doc = document.open_bytes(result["data"], PASSWORD)
        self.assertIn("TEXTE RECONNU", doc[0].get_text())
        self.assertEqual(self.files(), ["a.pdf"])

    def test_a_failure_does_not_stop_the_others(self):
        items = self.items("a.pdf", "echec.pdf", "absent.pdf", "b.pdf")
        os.remove(self.path("absent.pdf"))
        with open(self.path("illisible.pdf"), "wb") as f:
            f.write(b"pas un pdf")
        items.insert(1, {"path": self.path("illisible.pdf"), "out": self.path("x.pdf")})
        items.insert(1, {"path": make_encrypted(self.path("prive.pdf")),
                         "out": self.path("prive.pdf")})
        results = self.run_task("ocr", items).results
        self.assertEqual([r["status"] for r in results],
                         ["done", "failed", "failed", "failed", "failed", "done"])
        for result, reason in zip(results[1:], ("Mot de passe", "illisible",
                                                "moteur en panne", "introuvable")):
            self.assertIn(reason, result["error"])

    def test_a_crash_does_not_stop_the_others(self):
        items = self.items("a.pdf", "plante.pdf", "b.pdf")
        with self.assertLogs("pdf_manager", "ERROR") as journal:
            results = self.run_task("ocr", items).results
        self.assertEqual([r["status"] for r in results], ["done", "failed", "done"])
        self.assertEqual(results[1]["error"], tasks.CRASHED)
        self.assertIn("plante.pdf", journal.output[0])

    def test_nothing_to_add_leaves_the_file_alone(self):
        items = self.items("fait.pdf", "vide.pdf")
        before = [os.stat(item["path"]).st_mtime_ns for item in items]
        for result in self.run_task("ocr", items).results:
            self.assertEqual((result["status"], "out_path" in result), ("done", False))
        self.assertEqual([os.stat(item["path"]).st_mtime_ns for item in items], before)

    def test_warnings_reach_the_journal(self):
        """Le modèle d'une langue n'a pas pu être téléchargé, par exemple."""
        with self.assertLogs("pdf_manager", "ERROR") as journal:
            self.run_task("ocr", self.items("averti.pdf"))
        self.assertIn("WARNING fake_worker : modèle refusé", journal.output[0])

    def test_cancel(self):
        items = self.items("a.pdf", "bloque.pdf", "b.pdf")
        self.during_task(lambda box: box.canceled.emit())
        outcome = self.run_task("ocr", items)
        self.assertTrue(outcome.cancelled)
        self.assertEqual([r["status"] for r in outcome.results], ["done"])
        self.assertNotIn("RECONNU", page_texts(self.path("b.pdf"))[0])
        # Le fichier temporaire de l'écriture interrompue est effacé.
        self.assertEqual(self.files(), ["a.pdf", "b.pdf", "bloque.pdf"])

    def test_children_stop_with_the_process(self):
        """Annuler arrête aussi les moteurs OCR lancés par le traitement."""
        script = self.path("parent.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write("import subprocess, sys, json, time\n"
                    "sys.stdin.buffer.readline()\n"
                    "child = subprocess.Popen([sys.executable, '-c', "
                    "'import time; time.sleep(60)'])\n"
                    "print(json.dumps({'progress': [0, f'bloqué {child.pid}']}), "
                    "flush=True)\ntime.sleep(60)\n")
        seen = []

        def stop(box):
            seen.append(int(box.labelText().split()[1]))
            box.canceled.emit()
        self.during_task(stop)
        with mock.patch.object(tasks, "command", lambda: (sys.executable, [script])):
            self.run_task("ocr", self.items("a.pdf"))
        import subprocess
        self.settle(200)
        listed = subprocess.run(["tasklist", "/FI", f"PID eq {seen[0]}", "/NH"],
                                capture_output=True, text=True, errors="replace").stdout
        self.assertNotIn(str(seen[0]), listed)

    def test_missing_program(self):
        with mock.patch.object(tasks, "command", lambda: (self.path("absent.exe"), [])), \
                self.assertLogs("pdf_manager", "ERROR"):
            outcome = self.run_task("ocr", self.items("a.pdf", "b.pdf"))
        self.assertEqual([r["error"] for r in outcome.results], [tasks.NOT_STARTED] * 2)

    def test_real_worker_optimises_and_merges(self):
        first = make_rich_pdf(self.path("a.pdf"))
        with mock.patch.object(tasks, "command", REAL):
            result = self.run_task("optimise", [
                {"path": first, "out": self.path("b.pdf")}], compress="light").results[0]
            self.assertEqual((result["status"], result["path"]), ("done", first))
            merged = self.run_task("merge", [{
                "path": self.path("c.pdf"), "out": self.path("c.pdf"),
                "sources": [{"path": first}, {"path": self.path("b.pdf")}]}]).results[0]
        self.assertEqual(merged["out_path"], self.path("c.pdf"))
        self.assertEqual(describe(self.path("c.pdf"))["signets"], 8)


class JobTest(FileCase):
    """Le déroulement, sans processus."""

    def run_job(self, kind, items, **request):
        messages = []
        jobs.run({"kind": kind, "items": items, **request},
                 lambda **message: messages.append(message))
        return messages

    def test_locked_file_is_kept_beside(self):
        path = make_pdf(self.path("a.pdf"))
        with open(path, "rb"), mock.patch("time.sleep"), \
                mock.patch.object(jobs.ocr, "recognise", lambda *_a, **_k: {"words": 1}):
            result = self.run_job("ocr", [{"path": path, "out": path}])[-1]["result"]
        self.assertEqual(result["out_path"], self.path("a_ocr.pdf"))
        self.assertEqual(self.files(), ["a.pdf", "a_ocr.pdf"])

    def test_progress_follows_the_pages(self):
        def recognise(_doc, progress, **_options):
            progress(0.5, "moitié")
            return {"words": 1}
        items = [{"path": make_pdf(self.path(name), count), "out": self.path(name)}
                 for name, count in (("a.pdf", 1), ("b.pdf", 3))]
        with mock.patch.object(jobs.ocr, "recognise", recognise):
            messages = self.run_job("ocr", items)
            resumed = self.run_job("ocr", items, first=1)
        self.assertEqual([m["progress"] for m in messages if "progress" in m],
                         [[0.125, "a.pdf : moitié"], [0.625, "b.pdf : moitié"]])
        self.assertEqual([m["result"]["path"] for m in resumed if "result" in m],
                         [items[1]["path"]])

    def test_failed_merge_leaves_nothing(self):
        make_pdf(self.path("a.pdf"))
        with mock.patch.object(sys, "stderr"):
            result = self.run_job("merge", [{
                "path": self.path("c.pdf"), "out": self.path("c.pdf"), "sources": [
                    {"path": self.path("a.pdf")}, {"path": self.path("absent.pdf")}]}]
            )[-1]["result"]
        self.assertIn("introuvable", result["error"])
        self.assertEqual(self.files(), ["a.pdf"])

    def test_messages(self):
        item = {"path": "é.pdf", "data": b"\x00\n{"}
        line, blob = jobs.pack({"items": [item]}, item).split(b"\n", 1)
        self.assertEqual(json.loads(line), {"items": [{"path": "é.pdf", "data": 3}]})
        self.assertEqual(blob, b"\x00\n{")

    def test_explanations(self):
        for error, expected in (
                (document.PasswordError("Mot de passe manquant."), "Mot de passe manquant."),
                (jobs.files.FileLocked("a.pdf"), "ouvert dans un autre programme"),
                (FileNotFoundError(2, "No such file"), "introuvable"),
                (PermissionError(13, "Permission denied"), "Accès refusé"),
                (pymupdf.FileDataError("Failed to open stream"), "Fichier illisible"),
                (KeyError(), "KeyError")):
            with self.subTest(type(error).__name__):
                self.assertIn(expected, jobs.explain(error))


if __name__ == "__main__":
    unittest.main()
