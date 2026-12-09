"""Fronteira entre o núcleo e a interface: avaliação, treino e motor não podem carregar o Qt.

Roda em outro processo porque o pytest-qt já carrega o PySide6 neste.
"""
import subprocess
import sys

SCRIPT = """
import importlib, pkgutil, sys
import omaker
for m in pkgutil.walk_packages(omaker.__path__, "omaker."):
    if not m.name.startswith(("omaker.ui", "omaker.__main__")):
        importlib.import_module(m.name)
print(sorted({k.split(".")[0] for k in sys.modules if k.startswith("PySide6")}))
"""


def test_core_modules_do_not_import_qt():
    out = subprocess.run([sys.executable, "-c", SCRIPT], capture_output=True, text=True, timeout=600, check=True)
    assert out.stdout.strip().splitlines()[-1] == "[]"
