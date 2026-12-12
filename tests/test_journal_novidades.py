"""`tools/nb3-journal-novidades`: a conferência depois de cada atualização.

As linhas de mentira são as do caso real de 03/12/2026: a negação do PAM que
deixou os atalhos da área de trabalho travados apareceu em toda máquina que
limpou a home depois do deploy, e nunca antes.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FERRAMENTA = REPO / "tools" / "nb3-journal-novidades"

PAM = "maratona (o-bridge)[{pid}]: pam_access(login:account): access denied for user `icpc' from `login'"
VELHA = "maratona systemd[1]: Failed to start maratona-usuario-icpc.service - Maratona Zera Home ICPC Service."
UMA_SO = "maratona gsd-power[{pid}]: gsd_power_backlight_abs_to_percentage: assertion 'max > min' failed"
HARDWARE = "maratona kernel: b43-phy0 ERROR: Firmware file \"b43/ucode16_mimo.fw\" not found"


def _journal(data_root: Path, sede: str, mac: str, texto: str) -> None:
    d = data_root / "site-images" / sede / "machines" / mac
    d.mkdir(parents=True, exist_ok=True)
    (d / "journal.log").write_text(texto)


def _bloco(quando: str, *linhas: str) -> str:
    return f"===== {quando} UTC · journal =====\n" + "".join(f"Dec 04 10:00:0{i} {x}\n" for i, x in enumerate(linhas))


def _roda(data_root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(FERRAMENTA), *args],
        capture_output=True, text=True,
        env={**os.environ, "NB3_DATA_ROOT": str(data_root)},
    )


def _frota(data_root: Path) -> None:
    # a cauda cortada pelo teto (antes do primeiro cabeçalho) é antiga
    _journal(data_root, "sede-a", "aa", "Nov 07 12:00:00 " + VELHA + "\n" + _bloco(
        "2026-12-04 13:00:00", PAM.format(pid=7056), VELHA, UMA_SO.format(pid=88)))
    _journal(data_root, "sede-b", "bb", _bloco("2026-12-01 10:00:00", VELHA) + _bloco(
        "2026-12-05 09:00:00", PAM.format(pid=12336), HARDWARE))
    _journal(data_root, "sede-c", "cc", _bloco("2026-12-02 10:00:00", "maratona systemd[1]: Started x."))
    _journal(data_root, "sede-d", "dd", _bloco("2026-12-04 08:00:00", HARDWARE))


def test_mostra_o_que_so_apareceu_depois_do_deploy(data_root):
    _frota(data_root)
    r = _roda(data_root, "--desde", "2026-12-03 21:15")
    assert r.returncode == 0, r.stderr
    assert "4 máquinas lidas; 3 com log recebido desde 2026-12-03 21:15:00 UTC" in r.stdout
    pam = [x for x in r.stdout.splitlines() if "pam_access" in x]
    assert len(pam) == 1
    # duas máquinas, duas sedes, a primeira vez e o pid normalizado
    assert pam[0].split()[:4] == ["2", "2", "2026-12-04", "13:00:00"]
    assert "(o-bridge)[N]: pam_access(login:account): access denied for user `icpc' from `login'" in pam[0]
    # já estava lá antes (na cauda cortada e num bloco anterior): não é novidade
    assert "maratona-usuario-icpc" not in r.stdout
    # numa máquina só: abaixo do mínimo padrão
    assert "gsd_power" not in r.stdout
    # o kernel vem por último, separado
    linhas = r.stdout.splitlines()
    assert linhas.index(next(x for x in linhas if "-- do kernel" in x)) > linhas.index(pam[0])
    assert any(x.split()[:2] == ["2", "2"] and "kernel: bN-phyN ERROR" in x for x in linhas)


def test_min_maquinas_e_excluir(data_root):
    _frota(data_root)
    r = _roda(data_root, "--desde", "2026-12-03 21:15", "--min-maquinas", "1", "--excluir", "sede-b")
    assert r.returncode == 0, r.stderr
    assert "gsd_power" in r.stdout
    pam = [x for x in r.stdout.splitlines() if "pam_access" in x]
    assert pam[0].split()[:2] == ["1", "1"]


def test_sem_log_depois_do_deploy_avisa_e_falha(data_root):
    _frota(data_root)
    r = _roda(data_root, "--desde", "2026-12-10 00:00")
    assert r.returncode == 1
    assert "espere os primeiros boots" in r.stdout


def test_desde_mal_escrito(data_root):
    r = _roda(data_root, "--desde", "03/12/2026")
    assert r.returncode == 2
    assert "AAAA-MM-DD HH:MM" in r.stderr
