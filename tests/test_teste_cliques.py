"""O roteiro de cliques (tools/nb3-teste-cliques) cobre toda tela nova.

A ferramenta clica de verdade, num Firefox, e leva uns minutos: não roda na
suíte. O que a suíte segura é a lista: tela nova de web/ e tema novo da tela de
bloqueio entram num roteiro no mesmo commit.
"""

import importlib.machinery
import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WEB = REPO / "web"
TEMAS = REPO / "client" / "telemetry" / "usr" / "share" / "maratona-lock" / "themes"

# as telas que já existiam quando o roteiro nasceu (12/2026); esta lista só
# diminui: tela que ganha roteiro sai daqui e de TELAS_SEM_ROTEIRO
ANTIGAS = {"/", "admin", "criar", "dashboard", "laboratorios", "lock", "manual"}


def _ferramenta():
    caminho = REPO / "tools" / "nb3-teste-cliques"
    spec = importlib.util.spec_from_loader("nb3_teste_cliques", importlib.machinery.SourceFileLoader("nb3_teste_cliques", str(caminho)))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _telas_web() -> set[str]:
    telas = {"/"} if (WEB / "index.html").exists() else set()
    telas |= {d.name for d in WEB.iterdir() if d.is_dir() and (d / "index.html").exists()}
    return telas


def test_toda_tela_de_web_tem_roteiro_ou_e_antiga():
    mod = _ferramenta()
    sem = _telas_web() - mod.TELAS_COBERTAS - mod.TELAS_SEM_ROTEIRO
    assert not sem, f"tela sem roteiro de cliques: {sorted(sem)}; escreva um @roteiro em tools/nb3-teste-cliques"


def test_a_lista_de_telas_sem_roteiro_so_diminui():
    mod = _ferramenta()
    assert mod.TELAS_SEM_ROTEIRO <= ANTIGAS, "tela nova não entra em TELAS_SEM_ROTEIRO: ganha um roteiro"
    assert not (mod.TELAS_SEM_ROTEIRO & mod.TELAS_COBERTAS), "tela com roteiro sai de TELAS_SEM_ROTEIRO"


def test_todo_tema_da_tela_de_bloqueio_passa_pelo_roteiro():
    mod = _ferramenta()
    temas = {d.name for d in TEMAS.iterdir() if d.is_dir() and (d / "index.html").exists()}
    assert set(mod.TEMAS) == temas


def test_os_roteiros_tem_nome_unico_e_dizem_o_que_fazem():
    mod = _ferramenta()
    nomes = [r["nome"] for r in mod.ROTEIROS]
    assert len(nomes) == len(set(nomes))
    for r in mod.ROTEIROS:
        assert (r["fn"].__doc__ or "").strip(), f"o roteiro {r['nome']} precisa de docstring (aparece no --listar)"


def test_importar_a_ferramenta_nao_sobe_nada():
    # o teste acima importa o módulo: nada de servidor, Firefox ou os.execv fora do main()
    texto = (REPO / "tools" / "nb3-teste-cliques").read_text(encoding="utf-8")
    antes_do_main = texto[: texto.index("def main()")]
    assert "execv" not in antes_do_main
