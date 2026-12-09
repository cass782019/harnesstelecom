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


def executavel_absoluto(nome: str) -> str | None:
    """Caminho ABSOLUTO de um programa no PATH, ignorando entradas relativas e pastas dentro do projeto.

    No Windows, um nome solto é procurado primeiro na pasta atual (CreateProcess, e também shutil.which): um
    git.exe/hermes.exe/uv.exe plantado na raiz do projeto rodaria no lugar do verdadeiro.
    """
    nomes = [nome + ext for ext in (".exe", ".cmd")] if os.name == "nt" else [nome]
    proibidas = {RAIZ.resolve(), Path.cwd().resolve()}
    for pasta in os.environ.get("PATH", "").split(os.pathsep):
        if not pasta or not os.path.isabs(pasta):
            continue
        p = Path(pasta).resolve()
        if any(p == x or x in p.parents for x in proibidas):
            continue
        for n in nomes:
            exe = p / n
            if exe.is_file() and os.access(exe, os.X_OK):
                return str(exe)
    return None


def no_filho_isolado() -> bool:
    """True se este processo é o filho criado por `rodar_isolado` (pycache_prefix = a pasta vazia do pai)."""
    esperado = os.environ.get(_MARCA)
    return bool(esperado and sys.pycache_prefix
                and Path(sys.pycache_prefix).resolve() == Path(esperado).resolve()
                and sys.flags.isolated)


CACHE_VAZIO = RAIZ / ".cache_vazio"


def exigir_cache_vazio(modulo: str) -> None:
    """Recusa rodar `python -m <modulo>` sem `-X pycache_prefix=.cache_vazio` na LINHA DE COMANDO.

    Sem a flag, o Python lê o __pycache__ do projeto, e um .pyc plantado (por data ou por hash conferido, os dois
    forjáveis: o cabeçalho é escrito por quem escreve o corpo) roda no lugar do fonte. Com a flag, o Python nem olha
    essa pasta. Limite: se o .pyc plantado for o DESTE módulo e a flag faltar, ele roda antes desta checagem — a
    defesa é a flag escrita no comando, esta função só impede que o comando errado pareça funcionar.
    """
    if no_filho_isolado():
        return
    xopt = str(getattr(sys, "_xoptions", {}).get("pycache_prefix", ""))
    certo = xopt.replace("\\", "/").rstrip("/") in (".cache_vazio", "./.cache_vazio")
    if certo and not os.environ.get("PYTHONPYCACHEPREFIX"):
        return
    limpar_cache_vazio()
    print("Recusado: rode exatamente com a flag na linha de comando (sem PYTHONPYCACHEPREFIX):\n"
          f"  uv run --frozen python -X pycache_prefix=.cache_vazio -m {modulo}")
    sys.exit(1)


def limpar_cache_vazio() -> None:
    """Apaga .cache_vazio/ (o Python a cria ao importar). Ela não está no .gitignore: se sobrar, o gate acusa."""
    import shutil
    shutil.rmtree(CACHE_VAZIO, ignore_errors=True)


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
