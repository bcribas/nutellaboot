"""As bibliotecas de terceiros em web/vendor/ (web/vendor/README.md).

São copiadas sem alteração do pacote publicado: o teste de estilo das telas
não vale para elas, e a conferência é esta. Trocar o arquivo sem trocar o
sha256 aqui (e a versão no README) falha.
"""

import hashlib
from pathlib import Path

import pytest

VENDOR = Path(__file__).resolve().parents[1] / "web" / "vendor"

ESPERADO = {
    "qrcode.js": "ea91d7118a5395289170da848b7c6758b996163bfbccf312591ab65a4911b7c0",
    "jsQR.js": "bc40c8a15196236b2314db0856f72ca0b49980cd5413b8c852a7349f5fee0859",
}


@pytest.mark.parametrize("nome", sorted(ESPERADO))
def test_arquivo_e_o_do_pacote(nome):
    assert hashlib.sha256((VENDOR / nome).read_bytes()).hexdigest() == ESPERADO[nome]


@pytest.mark.parametrize("nome", sorted(ESPERADO))
def test_licenca_vai_junto(nome):
    licenca = VENDOR / f"{Path(nome).stem}.LICENSE"
    assert licenca.is_file() and licenca.stat().st_size > 500
    assert nome in (VENDOR / "README.md").read_text(encoding="utf-8")


def test_nada_alem_do_que_o_readme_lista():
    arquivos = {p.name for p in VENDOR.iterdir()}
    assert arquivos == set(ESPERADO) | {f"{Path(n).stem}.LICENSE" for n in ESPERADO} | {"README.md"}
