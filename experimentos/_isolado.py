"""Roda um módulo do experimento num processo NOVO, isolado e com cache de bytecode vazio.

`python -B` só impede GRAVAR .pyc; um .pyc velho com o mesmo tamanho e a mesma hora do fonte ainda seria LIDO.
Aqui o processo-filho usa `-X pycache_prefix=<pasta temporária vazia criada pelo pai>` e `-I` (ignora
PYTHONPATH, site do usuário e a pasta atual): o código executado é o fonte do repositório, compilado na hora.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
_MARCA = "HARNESSTELECOM_PYCACHE_VAZIO"


def no_filho_isolado() -> bool:
    """True se este processo é o filho criado por `rodar_isolado` (pycache_prefix = a pasta vazia do pai)."""
    esperado = os.environ.get(_MARCA)
    return bool(esperado and sys.pycache_prefix
                and Path(sys.pycache_prefix).resolve() == Path(esperado).resolve()
                and sys.flags.isolated)


def rodar_isolado(modulo: str, argv: list[str]) -> int:
    with tempfile.TemporaryDirectory() as tmp:
        pyc = Path(tmp) / "pyc"
        codigo = (f"import sys, runpy; sys.path.insert(0, {str(RAIZ)!r}); "
                  f"sys.argv = [{modulo!r}] + sys.argv[1:]; "
                  f"runpy.run_module({modulo!r}, run_name='__main__', alter_sys=True)")
        env = dict(os.environ, **{_MARCA: str(pyc), "PYTHONIOENCODING": "utf-8"})
        env.pop("PYTHONPYCACHEPREFIX", None)
        return subprocess.run([sys.executable, "-I", "-X", f"pycache_prefix={pyc}", "-c", codigo, *argv],
                              cwd=RAIZ, env=env).returncode
