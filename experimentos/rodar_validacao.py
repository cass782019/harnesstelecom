"""Roda os detectores nas sementes de VALIDAÇÃO e grava o resultado com proveniência.

Uso (da raiz do repositório; a flag fica na LINHA DE COMANDO, antes de qualquer import do projeto):
    uv run --frozen python -X pycache_prefix=.cache_vazio -m experimentos.rodar_validacao [--saida ...]
Com `-X pycache_prefix=<pasta>` o Python procura bytecode SÓ nessa pasta, nunca nos __pycache__ do projeto: um .pyc
velho ou plantado em poc/ ou experimentos/ não é lido. Sem a flag o script recusa rodar. O cálculo ainda roda num
processo-filho com `-I` e cache vazio próprio (experimentos/_isolado.py). Ao terminar, `.cache_vazio/` é apagada;
ela não está no .gitignore, então o gate fica vermelho se algo for plantado nela.
Recusa rodar com mudanças não commitadas em poc/ ou experimentos/ (o número não teria commit). Uma mudança não
commitada no uv.lock não é recusada: fica registrada pelo hash do uv.lock na proveniência.
Recusa sobrescrever uma pasta que já tem resultado, salvo --sobrescrever.
Limite declarado: quem escreve proveniencia.json é o próprio processo. Um agente com terminal pode plantar bytecode
na pasta de prefixo entre duas execuções ou adulterar o interpretador; nenhum código Python do repositório se
protege disso. A defesa do número PUBLICADO é a CI, que recalcula num checkout limpo e compara com a referência.
"""
from __future__ import annotations

import sys

# Confere a flag `-X pycache_prefix=.cache_vazio` vinda da LINHA DE COMANDO (sys._xoptions) e o caminho exato;
# PYTHONPYCACHEPREFIX ou outro prefixo é recusado. No filho isolado (_isolado.py) o prefixo é um tmp vazio próprio.
# Limite: com `python -m`, o pacote experimentos/__init__.py (vazio, protegido pelo gate) é importado antes desta
# linha; a checagem vale para todo o resto do projeto.
if __name__ == "__main__":
    import os as _os
    from pathlib import Path as _P
    _xopt = str(getattr(sys, "_xoptions", {}).get("pycache_prefix", ""))
    _marca = _os.environ.get("HARNESSTELECOM_PYCACHE_VAZIO")  # o filho de _isolado.py: prefixo = tmp vazio do pai
    _no_filho = bool(_marca and sys.flags.isolated and _xopt and _P(_xopt).resolve() == _P(_marca).resolve())
    if not _no_filho and (_xopt.replace("\\", "/").rstrip("/") not in (".cache_vazio", "./.cache_vazio")
                          or _os.environ.get("PYTHONPYCACHEPREFIX")):
        import shutil as _sh
        for _p in {_xopt, _os.environ.get("PYTHONPYCACHEPREFIX", "")} - {""}:
            if _P(_p).resolve() == (_P(__file__).resolve().parents[1] / ".cache_vazio"):
                _sh.rmtree(_p, ignore_errors=True)  # o Python já pode ter criado a pasta ao importar o pacote
        print("Recusado: rode exatamente com a flag na linha de comando (sem PYTHONPYCACHEPREFIX):\n"
              "  uv run --frozen python -X pycache_prefix=.cache_vazio -m experimentos.rodar_validacao")
        sys.exit(1)

import argparse  # noqa: E402
import datetime as dt  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import platform  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
from pathlib import Path  # noqa: E402

from experimentos._isolado import executavel_absoluto, no_filho_isolado, rodar_isolado
from experimentos.config import PARAMS_GLOBAL, PARAMS_JANELA, SEMENTES_AJUSTE, SEMENTES_VALIDACAO
from experimentos.metricas import contar, f1, precisao, revocacao, wilson
from poc.detector import detectar_global, detectar_janela
from poc.kpi_sintetico import gerar_serie

RAIZ = Path(__file__).resolve().parents[1]


def _git(*args: str) -> str | None:
    git = executavel_absoluto("git")  # nunca um git.exe plantado na raiz
    if git is None:
        return None
    r = subprocess.run([git, *args], capture_output=True, text=True, cwd=RAIZ)
    return r.stdout.strip() if r.returncode == 0 else None


def _r(x: float | None) -> float | None:
    return round(x, 4) if x is not None else None


def avaliar(detector, params: dict, sementes) -> dict:
    """Casamento exato de índice com o gabarito. Séries 'sem pico' usam a mesma semente (mesmo ruído)."""
    vp = fp = fn = fp_sem_pico = 0
    for s in sementes:
        serie = gerar_serie(s)
        c = contar(detector(serie.valores, **params), serie.picos)
        vp, fp, fn = vp + c["vp"], fp + c["fp"], fn + c["fn"]
        fp_sem_pico += len(detector(gerar_serie(s, picos=()).valores, **params))
    return {"vp": vp, "fp": fp, "fn": fn, "precisao": _r(precisao(vp, fp)), "revocacao": _r(revocacao(vp, fn)),
            "f1": _r(f1(vp, fp, fn)), "ic95_precisao": wilson(vp, vp + fp), "ic95_revocacao": wilson(vp, vp + fn),
            "falsos_positivos_em_series_sem_pico": fp_sem_pico, "n_series_sem_pico": len(sementes),
            "n_series": len(sementes)}


def calcular() -> dict:
    return {
        "detector_janela": {"params": PARAMS_JANELA, **avaliar(detectar_janela, PARAMS_JANELA, SEMENTES_VALIDACAO)},
        "detector_global": {"params": PARAMS_GLOBAL, **avaliar(detectar_global, PARAMS_GLOBAL, SEMENTES_VALIDACAO)},
    }


def _hash_fontes() -> dict:
    """sha256 dos .py que entram no número (poc/ e experimentos/, recursivo)."""
    arqs = sorted(list((RAIZ / "poc").rglob("*.py")) + list((RAIZ / "experimentos").rglob("*.py")))
    return {p.relative_to(RAIZ).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in arqs}


def _versao_uv() -> str | None:
    uv = executavel_absoluto("uv")
    if not uv:
        return None
    r = subprocess.run([uv, "--version"], capture_output=True, text=True)
    return r.stdout.strip() or None


def main(argv: list[str] | None = None) -> int:
    args_app = sys.argv[1:] if argv is None else list(argv)
    if not no_filho_isolado():
        try:
            return rodar_isolado("experimentos.rodar_validacao", args_app)
        finally:
            prefixo = Path(sys.pycache_prefix) if sys.pycache_prefix else None
            if prefixo is not None and prefixo.resolve() == (RAIZ / ".cache_vazio").resolve():
                shutil.rmtree(prefixo, ignore_errors=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--saida", default=None)
    ap.add_argument("--sobrescrever", action="store_true")
    args = ap.parse_args(args_app)
    import poc.detector
    if Path(poc.detector.__file__).resolve().parents[1] != RAIZ:
        print(f"Recusado: poc.detector veio de outro lugar ({poc.detector.__file__}).")
        return 1
    sujo = _git("status", "--porcelain", "--", "poc", "experimentos")
    commit = _git("rev-parse", "HEAD")
    if sujo is None or commit is None:
        print("Recusado: git indisponível; o número não teria commit.")
        return 1
    if sujo:
        print("Recusado: há mudanças não commitadas em poc/ ou experimentos/. Faça commit e rode de novo.")
        return 1
    saida = Path(args.saida) if args.saida else RAIZ / "results" / f"{dt.date.today():%Y-%m-%d}_{commit[:12]}"
    if not saida.is_absolute():
        saida = RAIZ / saida
    if (saida / "metricas.json").exists() and not args.sobrescrever:
        print(f"Recusado: {saida} já tem resultado. Use outra --saida ou --sobrescrever.")
        return 1
    saida.mkdir(parents=True, exist_ok=True)
    metricas = calcular()
    lock = RAIZ / "uv.lock"
    prov = {
        "argumentos": args_app,
        "processo": {"executavel": Path(sys.executable).name, "isolado": bool(sys.flags.isolated),
                     "cache_de_bytecode": "pasta temporária vazia (experimentos/_isolado.py)",
                     "nota": "autodeclarado pelo próprio processo; a defesa do número publicado é a CI"},
        "sementes_validacao": list(SEMENTES_VALIDACAO),
        "sementes_ajuste_excluidas": list(SEMENTES_AJUSTE),
        "commit": commit,
        "sha256_fontes": _hash_fontes(),
        "uv_lock_sha256": hashlib.sha256(lock.read_bytes()).hexdigest() if lock.exists() else None,
        "python": platform.python_version(),
        "sistema": platform.system(),
        "uv": _versao_uv(),
        "dados": "sintéticos (poc/kpi_sintetico.py); nenhum dado de operadora",
    }
    (saida / "metricas.json").write_text(json.dumps(metricas, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (saida / "proveniencia.json").write_text(json.dumps(prov, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(metricas, ensure_ascii=False))
    print(f"-> {saida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
