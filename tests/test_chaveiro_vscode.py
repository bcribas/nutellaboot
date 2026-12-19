"""O chaveiro do icpc (`76-chaveiro.sh`) e o VS Code sem Copilot (`78-vscode.sh`).

Chaveiro: com autologin o PAM não tem senha para criar o chaveiro, e a home
nascia sem nenhum. O primeiro programa que guardava uma senha (o VS Code com o
`argv.json` vazio, visto numa máquina da final de 07/11/2026, ou outro
programa que use o libsecret) abria "Choose password for new keyring" no meio
da prova. O conserto é um chaveiro `login` no formato texto, que não tem
senha, no skel.
O boot nunca escreve na home: a limpeza (`zera-home-icpc`) leva o skel para ela.

VS Code: o 1.120 abre na primeira vez a janela de login do Copilot e deixa o
painel do agente aberto (e, sem o chat, a barra lateral dele vazia). As três
chaves entram no `settings.json` publicado
(`tests/fixtures/vscode-settings-20260701.json`, tirado da camada), logo depois
do `{`, sem estragar o resto do arquivo.

Os módulos rodam dentro do stuff inteiro, como a máquina recebe, contra um
`rootmnt` de mentira.
"""

from __future__ import annotations

import json
import re
import stat
from pathlib import Path

from tests.test_stuffgen_round_trip import imagem, raiz, roda_consumidor  # noqa: F401

REPO = Path(__file__).resolve().parents[1]
SETTINGS_PUBLICADO = REPO / "tests" / "fixtures" / "vscode-settings-20260701.json"
SETTINGS = "usr/share/maratona-usuario-icpc/editores-config/.config/Code/User/settings.json"


def _modo(p: Path) -> int:
    return stat.S_IMODE(p.stat().st_mode)


def _confere_chaveiro(d: Path) -> None:
    assert _modo(d) == 0o700
    chaveiro = d / "login.keyring"
    assert _modo(chaveiro) == 0o600 and _modo(d / "default") == 0o600
    # o formato texto do gnome-keyring: sem senha, nunca trancado
    linhas = chaveiro.read_text().splitlines()
    assert linhas[0] == "[keyring]"
    assert "lock-on-idle=false" in linhas and "lock-after=false" in linhas
    assert "display-name=Login" in linhas
    assert (d / "default").read_text() == "login"


# --- chaveiro ------------------------------------------------------------------

SKEL = "etc/skel/.local/share/keyrings"


def test_chaveiro_vai_para_o_skel(imagem, raiz):
    r = roda_consumidor(imagem, "nb3_post_chaveiro", raiz)
    assert r.returncode == 0, r.stderr
    _confere_chaveiro(raiz / SKEL)


def test_boot_nao_escreve_na_home(imagem, raiz):
    """A home que fica entre boots ganha o chaveiro na limpeza, pelo skel, e nunca no boot."""
    for limpa in (False, True):
        (raiz / "home/icpc/.config").mkdir(parents=True, exist_ok=True)
        if limpa:
            (raiz / "home/icpc/.clean-home").touch()
        antes = sorted(p.relative_to(raiz) for p in (raiz / "home").rglob("*"))
        r = roda_consumidor(imagem, "nb3_post_chaveiro", raiz)
        assert r.returncode == 0, r.stderr
        assert sorted(p.relative_to(raiz) for p in (raiz / "home").rglob("*")) == antes
        _confere_chaveiro(raiz / SKEL)


def test_skel_que_ja_tem_chaveiro_fica(imagem, raiz):
    d = raiz / SKEL
    d.mkdir(parents=True)
    (d / "default").write_text("outro")
    r = roda_consumidor(imagem, "nb3_post_chaveiro", raiz)
    assert r.returncode == 0, r.stderr
    assert sorted(p.name for p in d.iterdir()) == ["default"]
    assert (d / "default").read_text() == "outro"


def test_pacote_com_chaveiro_dispensa_o_skel(imagem, raiz):
    """O maratona-usuario-icpc que trouxer o chaveiro leva ele à home pelos editores-config."""
    pac = raiz / "usr/share/maratona-usuario-icpc/editores-config/.local/share/keyrings"
    pac.mkdir(parents=True)
    (pac / "default").write_text("login")
    r = roda_consumidor(imagem, "nb3_post_chaveiro", raiz)
    assert r.returncode == 0, r.stderr
    assert not (raiz / "etc/skel/.local").exists()


def test_chaveiro_dos_dois_boots_seguidos(imagem, raiz):
    assert roda_consumidor(imagem, "nb3_post_chaveiro", raiz).returncode == 0
    uma = {p.name: p.read_bytes() for p in (raiz / SKEL).iterdir()}
    r = roda_consumidor(imagem, "nb3_post_chaveiro", raiz)
    assert r.returncode == 0, r.stderr
    assert {p.name: p.read_bytes() for p in (raiz / SKEL).iterdir()} == uma
    _confere_chaveiro(raiz / SKEL)


def test_skel_sem_escrita_avisa_e_o_boot_segue(imagem, raiz):
    (raiz / "etc/skel").mkdir(parents=True)
    (raiz / "etc/skel/.local").write_text("arquivo no lugar do diretório")
    r = roda_consumidor(imagem, "nb3_post_chaveiro", raiz)
    assert r.returncode == 0, r.stderr
    assert "could not create the icpc keyring" in r.stdout + r.stderr


# --- VS Code -------------------------------------------------------------------


def _settings(raiz: Path, texto: str | bytes) -> Path:
    p = raiz / SETTINGS
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(texto, bytes):
        p.write_bytes(texto)
    else:
        p.write_text(texto)
    return p


def _jsonc(texto: str) -> dict:
    """O VS Code aceita vírgula depois da última chave; o json do Python não."""
    return json.loads(re.sub(r",(\s*})", r"\1", texto))


def test_vscode_no_settings_publicado(imagem, raiz):
    original = SETTINGS_PUBLICADO.read_text()
    p = _settings(raiz, original)
    r = roda_consumidor(imagem, "nb3_post_vscode", raiz)
    assert r.returncode == 0, r.stderr
    novo = p.read_text()
    linhas = novo.splitlines()
    assert linhas[:4] == [
        "{",
        '\t"workbench.welcomePage.experimentalOnboarding": false,',
        '\t"chat.disableAIFeatures": true,',
        '\t"workbench.secondarySideBar.defaultVisibility": "hidden",',
    ]
    # o resto do arquivo publicado continua byte a byte
    assert novo == "{\n" + "\n".join(linhas[1:4]) + "\n" + original.split("\n", 1)[1]
    valores = _jsonc(novo)
    assert valores["workbench.welcomePage.experimentalOnboarding"] is False
    assert valores["chat.disableAIFeatures"] is True
    assert valores["workbench.secondarySideBar.defaultVisibility"] == "hidden"
    assert valores["C_Cpp.intelliSenseCacheSize"] == 256
    assert _modo(p) == 0o644


def test_vscode_dois_boots_seguidos(imagem, raiz):
    p = _settings(raiz, SETTINGS_PUBLICADO.read_text())
    assert roda_consumidor(imagem, "nb3_post_vscode", raiz).returncode == 0
    uma = p.read_bytes()
    r = roda_consumidor(imagem, "nb3_post_vscode", raiz)
    assert r.returncode == 0, r.stderr
    assert p.read_bytes() == uma


def test_vscode_chave_que_o_arquivo_ja_tem_fica(imagem, raiz):
    p = _settings(raiz, '{\n\t"chat.disableAIFeatures": false,\n\t"update.mode": "none"\n}\n')
    r = roda_consumidor(imagem, "nb3_post_vscode", raiz)
    assert r.returncode == 0, r.stderr
    novo = p.read_text()
    assert novo.count("chat.disableAIFeatures") == 1
    assert _jsonc(novo) == {
        "workbench.welcomePage.experimentalOnboarding": False,
        "chat.disableAIFeatures": False,
        "workbench.secondarySideBar.defaultVisibility": "hidden",
        "update.mode": "none",
    }


def test_vscode_forma_inesperada_fica_como_esta(imagem, raiz):
    """Sem o `{` sozinho na primeira linha, inserir depois dela poderia quebrar o JSON."""
    texto = '// comentario\n{\n\t"update.mode": "none"\n}\n'
    p = _settings(raiz, texto)
    r = roda_consumidor(imagem, "nb3_post_vscode", raiz)
    assert r.returncode == 0, r.stderr
    assert p.read_text() == texto
    assert "AI features left on" in r.stdout + r.stderr


def test_vscode_sem_o_pacote_nao_faz_nada(imagem, raiz):
    r = roda_consumidor(imagem, "nb3_post_vscode", raiz)
    assert r.returncode == 0, r.stderr
    assert not (raiz / SETTINGS).exists()
