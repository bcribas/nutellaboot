"""O manual (/manual/<idioma>/) e o "?" de cada tela.

O painel de ajuda (web/common/ajuda.js) mostra a <section> do manual cujo id a
tela pede. Um id que some de um idioma não dá erro nenhum: o "?" daquela tela
passa a mostrar a visão geral, e ninguém percebe. Daí as conferências aqui.
"""

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
WEB = REPO / "web"
MANUAL = WEB / "manual"
IDIOMAS = ("pt", "en", "es")
FIGURAS = REPO / "tools" / "nb3-manual-figuras"

# a tela e o arquivo que monta o "?" dela
TELAS = {
    "index.html": "index.js",
    "admin/index.html": "admin/app.js",
    "configureitor/index.html": "configureitor/app.js",
    "hotconfig/index.html": "hotconfig/app.js",
    "laboratorios/index.html": "laboratorios/app.js",
    "criar/index.html": "criar/app.js",
    "dashboard/index.html": "dashboard/app.js",
    "lock/index.html": "lock/index.html",
    "m/index.html": "m/index.html",
}


def _html(lang: str) -> str:
    return (MANUAL / lang / "index.html").read_text(encoding="utf-8")


def _secoes(html: str) -> list[str]:
    return re.findall(r'<section id="([^"]+)"', html)


def _pedidos() -> set[str]:
    """Os ids de seção que as telas pedem ao "?"."""
    ids: set[str] = set()
    for arquivo in TELAS.values():
        texto = (WEB / arquivo).read_text(encoding="utf-8")
        ids |= set(re.findall(r'montarAjuda\(\s*"([^"]+)"', texto))
    admin = (WEB / "admin" / "app.js").read_text(encoding="utf-8")
    bloco = admin[admin.index("const AJUDA = {") : admin.index("};", admin.index("const AJUDA = {"))]
    ids |= set(re.findall(r'"([a-z-]+)"', bloco))
    funcao = admin[admin.index("const ajudaAtual") : admin.index("};", admin.index("const ajudaAtual"))]
    ids |= set(re.findall(r'return "([a-z-]+)"', funcao))
    hot = (WEB / "hotconfig" / "app.js").read_text(encoding="utf-8")
    ids |= set(re.findall(r'"([a-z-]+)"', re.search(r"const AJUDA = \{([^}]*)\}", hot).group(1)))
    ids |= set(re.findall(r'\? "([a-z-]+)" :', re.search(r"const ajudaAtual = .*", hot).group(0)))
    return ids


def test_toda_tela_tem_o_botao_de_ajuda():
    """Toda página com index.html, menos o próprio manual, monta o "?"."""
    telas = {str(p.relative_to(WEB)) for p in WEB.rglob("index.html") if "manual" not in p.parts}
    assert telas == set(TELAS), "tela nova sem o '?': acrescente montarAjuda() e a linha em TELAS"
    for arquivo in TELAS.values():
        assert "montarAjuda(" in (WEB / arquivo).read_text(encoding="utf-8"), arquivo


def test_o_que_as_telas_pedem_existe_nos_tres_idiomas():
    pedidos = _pedidos()
    # a conferência do próprio teste: se o jeito de achar os pedidos quebrar,
    # o conjunto encolhe em silêncio
    assert {"inicio", "entrar", "imagem", "modelo", "hotconfig", "times", "detalhe-maquina", "telao"} <= pedidos
    for lang in IDIOMAS:
        faltam = pedidos - set(_secoes(_html(lang)))
        assert not faltam, f"{lang}: o '?' pede seções que o manual não tem: {sorted(faltam)}"


@pytest.mark.parametrize("lang", IDIOMAS[1:])
def test_os_idiomas_tem_a_mesma_estrutura(lang):
    """Mesmas seções, na mesma ordem, os mesmos ids e as mesmas âncoras: o
    link de uma seção para outra e a troca de idioma levam ao mesmo lugar."""
    pt, outro = _html("pt"), _html(lang)
    assert _secoes(outro) == _secoes(pt)
    assert re.findall(r'\bid="([^"]+)"', outro) == re.findall(r'\bid="([^"]+)"', pt)
    assert sorted(re.findall(r'href="#([^"]+)"', outro)) == sorted(re.findall(r'href="#([^"]+)"', pt))
    figs = lambda h: [re.sub(r"/fig/\w+/", "/fig/X/", s) for s in re.findall(r'<img[^>]+src="([^"]+)"', h)]
    assert figs(outro) == figs(pt)
    assert f'<html lang="{lang}">' in outro


@pytest.mark.parametrize("lang", IDIOMAS)
def test_ancoras_e_figuras_existem(lang):
    html = _html(lang)
    ids = set(re.findall(r'\bid="([^"]+)"', html))
    for alvo in re.findall(r'href="#([^"]+)"', html):
        assert alvo in ids, f"{lang}: âncora #{alvo} sem destino"
    for src in re.findall(r'<img[^>]+src="([^"]+)"', html):
        assert src.startswith(f"../fig/{lang}/"), f"{lang}: figura de outro idioma: {src}"
        assert (MANUAL / lang / src).resolve().is_file(), f"{lang}: figura não existe: {src}"
    assert re.findall(r'<img(?![^>]*\balt="[^"]+")[^>]*>', html) == [], "toda figura tem alt"


@pytest.mark.parametrize("lang", IDIOMAS)
def test_sem_travessao(lang):
    """A regra da documentação do projeto: nada de travessão nem meia-risca."""
    html = _html(lang)
    assert "—" not in html and "–" not in html


def test_toda_figura_do_script_esta_no_manual_e_vice_versa():
    """Figura tirada e não usada é peso no repositório; figura usada e não
    tirada pelo script some na próxima vez que alguém regerar."""
    script = set(re.findall(r'^figura\("([^"]+)"', FIGURAS.read_text(encoding="utf-8"), re.M))
    usadas = set(re.findall(r'src="\.\./fig/pt/([^"]+)\.webp"', _html("pt")))
    assert usadas == script
    for lang in IDIOMAS:
        no_disco = {p.stem for p in (MANUAL / "fig" / lang).glob("*.webp")}
        assert no_disco == script, f"{lang}: sobram {sorted(no_disco - script)}, faltam {sorted(script - no_disco)}"
