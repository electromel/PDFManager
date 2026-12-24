"""Lance les tests : un processus par classe de tests, en parallèle.

    python tests/run.py                  toute la suite
    python tests/run.py viewer ocr       seulement ces modules
    python tests/run.py --couverture     mesure aussi les lignes exécutées

Un plantage de Qt ou de MuPDF n'emporte ainsi que la classe concernée, et la
suite complète tient en quelques secondes. Code de sortie 0 si tout réussit.
"""

from __future__ import annotations

import ast
import concurrent.futures
import faulthandler
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PACKAGE = os.path.join(ROOT, "pdf_manager")
TIMEOUT = 100                     # secondes, par classe


# --------------------------------------------------------------------------- #
#  Processus fils : une classe de tests
# --------------------------------------------------------------------------- #
def run_class(name: str, report_path: str, coverage: bool) -> int:
    sys.path[:0] = [ROOT, HERE]
    # Un test bloqué (boîte de dialogue qui attend) dit où, au lieu de se taire.
    faulthandler.dump_traceback_later(TIMEOUT - 10, exit=True)
    lines = _watch_lines() if coverage else {}
    suite = unittest.defaultTestLoader.loadTestsFromName(name)
    result = unittest.TextTestRunner(verbosity=1, stream=sys.stderr).run(suite)
    report = {
        "run": result.testsRun,
        "failures": len(result.failures) + len(result.errors)
                    + len(result.unexpectedSuccesses),
        "skipped": len(result.skipped),
        "expected": len(result.expectedFailures),
        "defects": [_defect(test, trace) for test, trace in result.expectedFailures],
        "unexpected": [str(test) for test in result.unexpectedSuccesses],
        "lines": {path: sorted(numbers) for path, numbers in lines.items()},
    }
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f)
    sys.stderr.flush()
    # Sortie immédiate : le verdict est écrit, inutile de dépendre de l'ordre
    # dans lequel Qt et Python se démontent.
    os._exit(1 if report["failures"] else 0)


def _defect(test, trace: str) -> str:
    """« D4  test_merge…  : raison », pour suivre les défauts connus."""
    function = getattr(test, test._testMethodName, None)
    reason = [line for line in trace.splitlines() if re.match(r"[\w.]+(Error|Exception)\b", line)]
    reason = reason[-1] if reason else trace.strip().splitlines()[-1]
    return f"{getattr(function, 'defect', '?'):4} {test._testMethodName} : {reason}"


def _watch_lines() -> dict:
    """Relève les lignes exécutées du paquet, tous fils confondus."""
    seen: dict = {}
    monitoring = sys.monitoring
    tool = monitoring.COVERAGE_ID
    prefix = PACKAGE + os.sep

    def on_line(code, line):
        if code.co_filename.startswith(prefix):
            seen.setdefault(code.co_filename, set()).add(line)
        return monitoring.DISABLE           # une fois par ligne suffit

    monitoring.use_tool_id(tool, "couverture")
    monitoring.register_callback(tool, monitoring.events.LINE, on_line)
    monitoring.set_events(tool, monitoring.events.LINE)
    return seen


# --------------------------------------------------------------------------- #
#  Processus principal : lancement et synthèse
# --------------------------------------------------------------------------- #
def test_classes(module: str) -> list:
    """« test_files.WriteTest », … : les classes d'un module qui ont des tests,
    les leurs ou ceux d'une classe dont elles héritent."""
    with open(os.path.join(HERE, module + ".py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    found = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            own = any(isinstance(item, ast.FunctionDef) and item.name.startswith("test")
                      for item in node.body)
            inherited = any(getattr(base, "id", "") in found for base in node.bases)
            if own or inherited:
                found[node.name] = f"{module}.{node.name}"
    return list(found.values())


def launch(name: str, folder: str, coverage: bool) -> dict:
    report_path = os.path.join(folder, name + ".json")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    start = time.monotonic()
    command = [sys.executable, "-W", "ignore", os.path.abspath(__file__),
               "--classe", name, report_path] + ["--couverture"] * coverage
    try:
        done = subprocess.run(command, capture_output=True, text=True, cwd=ROOT,
                              encoding="utf-8", errors="replace", env=env,
                              timeout=TIMEOUT)
        output, code = done.stdout + done.stderr, done.returncode
    except subprocess.TimeoutExpired as error:
        output = (error.stderr or b"").decode("utf-8", "replace")
        code = "délai dépassé"
    report = {"run": 0, "failures": 1, "skipped": 0, "expected": 0,
              "defects": [], "unexpected": [], "lines": {}}
    if os.path.isfile(report_path):
        with open(report_path, encoding="utf-8") as f:
            report = json.load(f)
    else:
        output += f"\nArrêt sans verdict (code {code})."
    report.update(name=name, output=output, seconds=time.monotonic() - start)
    return report


def executable_lines(path: str) -> set:
    """Lignes d'un module qui portent une instruction exécutable."""
    with open(path, encoding="utf-8") as f:
        code = compile(ast.parse(f.read()), path, "exec")
    lines, todo = set(), [code]
    while todo:
        block = todo.pop()
        lines.update(line for _s, _e, line in block.co_lines() if line)
        todo += [const for const in block.co_consts if hasattr(const, "co_lines")]
    return lines


def show_coverage(reports) -> None:
    seen: dict = {}
    for report in reports:
        for path, lines in report["lines"].items():
            seen.setdefault(os.path.normcase(path), set()).update(lines)
    total = covered = 0
    print("\nLignes exécutées par les tests")
    for path in sorted(glob.glob(os.path.join(PACKAGE, "**", "*.py"), recursive=True)):
        wanted = executable_lines(path)
        done = wanted & seen.get(os.path.normcase(path), set())
        total, covered = total + len(wanted), covered + len(done)
        if wanted:
            print(f"  {os.path.relpath(path, PACKAGE):34}"
                  f"{len(done):5} / {len(wanted):5}  {100 * len(done) // len(wanted):3} %")
    print(f"  {'total':34}{covered:5} / {total:5}  {100 * covered // max(1, total):3} %")


def main(argv) -> int:
    coverage = "--couverture" in argv
    argv = [arg for arg in argv if arg != "--couverture"]
    if argv[:1] == ["--classe"]:
        return run_class(argv[1], argv[2], coverage)

    modules = [f"test_{arg.removeprefix('test_')}" for arg in argv] or sorted(
        os.path.splitext(os.path.basename(path))[0]
        for path in glob.glob(os.path.join(HERE, "test_*.py")))
    # Modules les plus gros d'abord : les petits comblent les places libres.
    modules.sort(key=lambda name: -os.path.getsize(os.path.join(HERE, name + ".py")))
    names = [name for module in modules for name in test_classes(module)]
    start = time.monotonic()
    workers = max(2, min(len(names), (os.cpu_count() or 4) // 2))
    with tempfile.TemporaryDirectory(prefix="pdfm_run_") as folder, \
            concurrent.futures.ThreadPoolExecutor(workers) as pool:
        reports = list(pool.map(lambda name: launch(name, folder, coverage), names))

    for module in sorted(modules):
        group = [r for r in reports if r["name"].startswith(module + ".")]
        state = "échec" if any(r["failures"] for r in group) else "ok"
        print(f"  {module:20}{sum(r['run'] for r in group):4} tests  {state:6}"
              f"{max((r['seconds'] for r in group), default=0):6.1f} s")
    for report in reports:
        if report["failures"]:
            print(f"\n===== {report['name']} =====\n{report['output'].strip()}")
            for test in report["unexpected"]:
                print(f"Réussite inattendue, retirer known_defect : {test}")

    def total(key):
        return sum(report[key] for report in reports)
    passed = total("run") - total("failures") - total("skipped") - total("expected")
    print(f"\n{total('run')} tests : {passed} réussis, {total('failures')} échoués, "
          f"{total('expected')} défauts connus, {total('skipped')} ignorés "
          f"({time.monotonic() - start:.0f} s)")
    for line in sorted(line for report in reports for line in report["defects"]):
        print("  défaut connu " + line[:150])
    if coverage:
        show_coverage(reports)
    return 1 if total("failures") else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main(sys.argv[1:]))
