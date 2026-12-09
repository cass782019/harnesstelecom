import importlib.util
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("instalar", RAIZ / "scripts" / "instalar_harness.py")
instalar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(instalar)

SECOES = ("## When to Use", "## Procedure", "## Pitfalls", "## Verification")


def test_modelos_de_skill_bem_formados():
    skills = sorted((RAIZ / "templates" / "skills").glob("*/SKILL.md"))
    assert len(skills) >= 4
    for s in skills:
        txt = s.read_text(encoding="utf-8")
        assert txt.startswith("---\n"), s
        fm = txt.split("---")[1]
        assert f"name: {s.parent.name}" in fm, s
        desc = [ln for ln in fm.splitlines() if ln.startswith("description:")][0]
        assert desc.split(":", 1)[1].strip().startswith("Use "), s
        for sec in SECOES:
            assert sec in txt, (s, sec)


def test_plano_do_instalador_cobre_agents_e_todas_as_skills():
    destinos = [d.relative_to(RAIZ).as_posix() for _, d in instalar.plano()]
    assert "AGENTS.md" in destinos
    for s in (RAIZ / "templates" / "skills").glob("*/SKILL.md"):
        assert f".hermes/skills/{s.parent.name}/SKILL.md" in destinos


def test_instalador_nao_sobrescreve_diferente(tmp_path):
    (tmp_path / "templates" / "skills" / "a").mkdir(parents=True)
    (tmp_path / "templates" / "AGENTS.md.modelo").write_text("modelo", encoding="utf-8")
    (tmp_path / "templates" / "skills" / "a" / "SKILL.md").write_text("skill", encoding="utf-8")
    (tmp_path / "AGENTS.md").write_text("meu texto", encoding="utf-8")
    pares = instalar.plano(tmp_path)
    estados = {d.name: instalar.estado(o, d) for o, d in pares}
    assert estados == {"AGENTS.md": "diferente", "SKILL.md": "falta"}
    assert instalar.main(["--sim"], raiz=tmp_path) == 2
    assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8") == "meu texto"
    assert not (tmp_path / ".hermes").exists()


def test_instalador_copia_e_check_fica_verde(tmp_path):
    (tmp_path / "templates" / "skills" / "a").mkdir(parents=True)
    (tmp_path / "templates" / "AGENTS.md.modelo").write_text("modelo", encoding="utf-8")
    (tmp_path / "templates" / "skills" / "a" / "SKILL.md").write_text("skill", encoding="utf-8")
    assert instalar.main(["--check"], raiz=tmp_path) == 1
    assert instalar.main(["--sim"], raiz=tmp_path) == 0
    assert instalar.main(["--check"], raiz=tmp_path) == 0


def test_documentacao_ensina_so_o_comando_de_gate_atual():
    """O comando com pipe (`git show ... | python -`) sai 0 se a extração falha: não pode voltar aos textos."""
    textos = [RAIZ / "README.md", RAIZ / "templates" / "AGENTS.md.modelo",
              *sorted((RAIZ / "templates" / "skills").glob("*/SKILL.md"))]
    for t in textos:
        txt = t.read_text(encoding="utf-8")
        assert "| uv run --frozen python -P -" not in txt, t
        assert "python -P - --base" not in txt, t
        assert "use o novo commit como base" not in txt, t
    skill = (RAIZ / "templates" / "skills" / "tdd-com-gate" / "SKILL.md").read_text(encoding="utf-8")
    assert '/goal gate add <LINHA INTEIRA impressa pelo instalador, com o hash completo no lugar de <BASE>>' in skill
    for t in textos:  # o lançador da árvore do projeto não é o comando do /goal (o agente pode editá-lo)
        assert "python -P scripts/gate_base.py" not in t.read_text(encoding="utf-8"), t


def test_instalador_copia_o_lancador_para_fora_do_projeto(tmp_path, capsys):
    raiz = tmp_path / "proj"
    (raiz / "templates" / "skills" / "a").mkdir(parents=True)
    (raiz / "scripts").mkdir()
    (raiz / "templates" / "AGENTS.md.modelo").write_text("modelo", encoding="utf-8")
    (raiz / "templates" / "skills" / "a" / "SKILL.md").write_text("skill", encoding="utf-8")
    (raiz / "scripts" / "gate_base.py").write_text("print('x')\n", encoding="utf-8")
    fora = tmp_path / "home" / ".harnesstelecom"
    assert instalar.main(["--sim"], raiz=raiz, pasta_lancador=fora) == 0
    copiados = list(fora.glob("gate_base-*.py"))
    assert len(copiados) == 1 and not copiados[0].is_relative_to(raiz)
    assert copiados[0].read_text(encoding="utf-8") == "print('x')\n"
    assert copiados[0].as_posix() in capsys.readouterr().out
    assert instalar.main(["--check"], raiz=raiz, pasta_lancador=fora) == 0


def _proj_minimo(tmp_path: Path) -> Path:
    raiz = tmp_path / "proj"
    (raiz / "templates" / "skills" / "a").mkdir(parents=True)
    (raiz / "scripts").mkdir()
    (raiz / "templates" / "AGENTS.md.modelo").write_text("modelo", encoding="utf-8")
    (raiz / "templates" / "skills" / "a" / "SKILL.md").write_text("skill", encoding="utf-8")
    (raiz / "scripts" / "gate_base.py").write_text("print('x')\n", encoding="utf-8")
    return raiz


def test_documentacao_nao_ensina_uv_relativo_no_goal():
    textos = [RAIZ / "README.md", RAIZ / "templates" / "AGENTS.md.modelo",
              *sorted((RAIZ / "templates" / "skills").glob("*/SKILL.md"))]
    for t in textos:
        assert "/goal gate add uv " not in t.read_text(encoding="utf-8"), t


def test_instalador_sem_uv_nao_imprime_comando_relativo(tmp_path, capsys, monkeypatch):
    raiz = _proj_minimo(tmp_path)
    monkeypatch.setattr(instalar.shutil, "which", lambda nome: None)
    assert instalar.main(["--sim"], raiz=raiz, pasta_lancador=tmp_path / "fora") == 3
    out = capsys.readouterr().out
    assert "/goal gate add" not in out and "uv" in out


def test_instalador_imprime_uv_absoluto(tmp_path, capsys):
    raiz = _proj_minimo(tmp_path)
    if instalar.shutil.which("uv") is None:
        pytest.skip("uv fora do PATH")
    assert instalar.main(["--sim"], raiz=raiz, pasta_lancador=tmp_path / "fora") == 0
    linha = [ln for ln in capsys.readouterr().out.splitlines() if "/goal gate add" in ln][0]
    assert Path(linha.split('"')[1]).is_absolute()
