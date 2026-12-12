"""A regra do console (`85-console.sh`) com o pam_access DE VERDADE.

O teste de texto (`test_stuffgen_round_trip.py`) só conferia a linha
`-:icpc:ALL` e a posição dela no `/etc/pam.d/login`. Passou duas vezes com a
regra errada:
  * em 11/11/2026 a linha ia no fim do arquivo e nunca era lida (o icpc entrou
    no tty3 da VM);
  * de 03/12 a 12/12/2026 ela barrava também o `systemd-run --machine
    icpc@.host` de root, que abre a sessão pelo mesmo serviço `login`, sem
    terminal. É por ali que o `zera-home-icpc` da base marca os atalhos de
    documentação da área de trabalho como confiáveis, e toda home limpa nasceu
    com eles travados ("Untrusted Desktop File").

Aqui a pilha roda pela libpam (`pam_start_confdir`, sem root), com o arquivo
que o stuff grava. O pam_access confere se o usuário existe, então o `icpc` da
regra vira o usuário que roda o teste. Sem tty nem host remoto, a origem que
ele vê é o nome do serviço (`login`), e o processo filho roda com a entrada em
/dev/null para o `ttyname(0)` não achar o terminal de quem chamou o pytest.
"""

from __future__ import annotations

import ctypes.util
import os
import pwd
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_stuffgen_round_trip import imagem, raiz, roda_consumidor  # noqa: F401

PAM_SUCCESS = 0
PAM_PERM_DENIED = 6

_MODULOS = ("/usr/lib64/security", "/usr/lib/security", "/usr/lib/x86_64-linux-gnu/security")

_CHAMADOR = r"""
import ctypes, sys
servico, usuario, confdir, tty = sys.argv[1:5]
pam = ctypes.CDLL(sys.argv[5])
CONV = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
class Conv(ctypes.Structure):
    _fields_ = [("conv", CONV), ("appdata_ptr", ctypes.c_void_p)]
responde = CONV(lambda *a: 19)  # PAM_CONV_ERR: o pam_access não pergunta nada
conv = Conv(responde, None)
pam.pam_start_confdir.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.POINTER(Conv),
                                  ctypes.c_char_p, ctypes.POINTER(ctypes.c_void_p)]
pam.pam_set_item.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p]
pam.pam_acct_mgmt.argtypes = [ctypes.c_void_p, ctypes.c_int]
pam.pam_end.argtypes = [ctypes.c_void_p, ctypes.c_int]
h = ctypes.c_void_p()
rc = pam.pam_start_confdir(servico.encode(), usuario.encode(), ctypes.byref(conv),
                           confdir.encode(), ctypes.byref(h))
if rc != 0:
    print("start", rc)
    sys.exit(2)
if tty:
    pam.pam_set_item(h, 3, tty.encode())  # PAM_TTY, como o login do getty
rc = pam.pam_acct_mgmt(h, 0)
pam.pam_end(h, rc)
print(rc)
"""


def _libpam() -> str:
    nome = ctypes.util.find_library("pam")
    if not nome:
        pytest.skip("sem libpam")
    if not hasattr(ctypes.CDLL(nome), "pam_start_confdir"):
        pytest.skip("libpam sem pam_start_confdir (antes da 1.4)")
    if not any(Path(d, "pam_access.so").is_file() for d in _MODULOS):
        pytest.skip("sem pam_access.so")
    return nome


def _eu() -> str:
    return pwd.getpwuid(os.getuid()).pw_name


def _outro() -> str:
    return "root" if _eu() != "root" else "nobody"


@pytest.fixture
def login(tmp_path):
    """Monta o serviço `login` só com a linha que o stuff põe, apontando para
    um arquivo de regras; devolve quem grava as regras e quem pergunta."""
    libpam = _libpam()
    confdir = tmp_path / "pam.d"
    confdir.mkdir()
    regras = tmp_path / "nb3-login.conf"
    (confdir / "login").write_text(f"account required pam_access.so accessfile={regras}\n")

    def grava(texto: str) -> None:
        regras.write_text(texto.replace("icpc", _eu()))

    def pergunta(usuario: str, tty: str) -> int:
        r = subprocess.run(
            [sys.executable, "-I", "-c", _CHAMADOR, "login", usuario, str(confdir), tty, libpam],
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
        )
        assert r.returncode == 0, r.stdout + r.stderr
        return int(r.stdout.strip())

    return grava, pergunta


@pytest.fixture
def regra_do_stuff(imagem, raiz):  # noqa: F811
    r = roda_consumidor(imagem, "nb3_post_console", raiz)
    assert r.returncode == 0, r.stderr
    return (raiz / "etc/security/nb3-login.conf").read_text()


@pytest.mark.parametrize("tty", ["tty3", "/dev/tty4", "ttyS0"])
def test_o_icpc_nao_entra_pelo_console(login, regra_do_stuff, tty):
    grava, pergunta = login
    grava(regra_do_stuff)
    assert pergunta(_eu(), tty) == PAM_PERM_DENIED


def test_root_entra_pelo_console(login, regra_do_stuff):
    grava, pergunta = login
    grava(regra_do_stuff)
    assert pergunta(_outro(), "tty3") == PAM_SUCCESS


def test_o_systemd_run_de_root_abre_a_sessao_do_icpc(login, regra_do_stuff):
    """O caminho do `zera-home-icpc`: sem tty, a origem é `login`."""
    grava, pergunta = login
    grava(regra_do_stuff)
    assert pergunta(_eu(), "") == PAM_SUCCESS


def test_a_regra_de_dezembro_barrava_o_systemd_run(login):
    """Prova que o teste enxerga o defeito: com a regra que foi ao ar em
    03/12/2026, o mesmo caminho é recusado."""
    grava, pergunta = login
    grava("-:icpc:ALL\n")
    assert pergunta(_eu(), "") == PAM_PERM_DENIED
