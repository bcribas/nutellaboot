"""O relógio no boot: BIOS sem bateria volta para uma data velha.

Com a data no passado, todo teste com certificado falha. Até 11/2026 o `/time`
só era buscado DEPOIS do primeiro teste bem-sucedido, que nunca vinha: a
máquina terminava em NO NETWORK (ou NO WIFI com "no address came from DHCP") e
a sala ia procurar cabo. Aqui o bootstrap roda de verdade, com `wget.good`,
`date` e a rede trocados por funções roteirizadas.
"""

import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BOOTSTRAP = REPO / "client" / "initramfs-tools" / "scripts" / "nutellaboot"

BASE = f"""
log_begin_msg() {{ :; }}
log_end_msg() {{ :; }}
log_warning_msg() {{ echo "WARN: $*"; }}
log_failure_msg() {{ echo "FAIL: $*"; }}
local_top() {{ :; }}
local_premount() {{ :; }}
local_bottom() {{ :; }}
reboot() {{ echo "REBOOT-CHAMADO"; exit 0; }}
panic() {{ echo "PANIC: $*"; exit 0; }}
. "{BOOTSTRAP}"
NB_SERVER=https://servidor
nb_fatal_screen() {{ echo "TELA: $1"; for l in "$@"; do echo "  $l"; done; exit 0; }}
sleep() {{ :; }}
"""


def roda(tmp_path, script: str, carimbo: str = "20261008-185209-83599c58") -> str:
    arq = tmp_path / "nutellaboot-build"
    arq.write_text(carimbo + "\n")
    r = subprocess.run(
        # o `date -s` do boot vai para /dev/null; o de mentira anota no fd 9
        ["sh", "-c", "exec 9>&1\n" + BASE + f"NB_BUILD_FILE={arq}\n" + script],
        capture_output=True,
        text=True,
        timeout=60,
    )
    return r.stdout + r.stderr


# `date` de mentira: o relógio da máquina é HOJE_EPOCH, e `date -s` anota
RELOGIO = """
HOJE_EPOCH=${HOJE_EPOCH:-1577836800}
date() {
    case "$1" in
    +%s) echo "$HOJE_EPOCH" ;;
    -u)
        case "$2" in
        +%Y%m%d) echo "${HOJE_DIA:-20200101}" ;;
        *) echo "2020-01-01 00:00" ;;
        esac ;;
    -s) echo "DATE-S $2" >&9; HOJE_DIA=20261111 ;;
    esac
}
"""


def test_build_epoch_e_meia_noite_utc_do_carimbo(tmp_path):
    assert roda(tmp_path, "nb_build_epoch").strip() == "1791417600"
    assert roda(tmp_path, "nb_build_epoch", carimbo="sem-carimbo").strip() == ""


def test_relogio_antes_do_initrd_esta_errado(tmp_path):
    assert "ATRAS" in roda(tmp_path, RELOGIO + "nb_clock_behind && echo ATRAS")
    assert "ATRAS" not in roda(tmp_path, RELOGIO + "HOJE_DIA=20261111\nnb_clock_behind && echo ATRAS")
    # initrd sem carimbo (antigo) não acusa nada
    assert "ATRAS" not in roda(tmp_path, RELOGIO + "nb_clock_behind && echo ATRAS", carimbo="x")


def test_synctime_acerta_com_hora_valida(tmp_path):
    saida = roda(tmp_path, RELOGIO + 'wget.good() { echo 1794400000; }\nnb_synctime quick && echo OK')
    assert "DATE-S @1794400000" in saida and "OK" in saida


def test_synctime_recusa_o_que_nao_e_hora(tmp_path):
    """O /time vem sem conferir o certificado: um portal cativo responde HTML
    com dígitos, e isso não pode virar relógio."""
    for resposta in ("<html>login 2026 12345</html>", "123", "17944000001", "1600000000"):
        saida = roda(tmp_path, RELOGIO + f"wget.good() {{ echo '{resposta}'; }}\nnb_synctime quick || echo RECUSOU")
        assert "RECUSOU" in saida and "DATE-S" not in saida, resposta


def test_synctime_vem_antes_do_teste_com_certificado(tmp_path):
    """O laço da rede acerta o relógio e SÓ DEPOIS testa o servidor."""
    saida = roda(
        tmp_path,
        RELOGIO
        + """
NB_RUN=/nao/existe
nb_wired_carrier() { return 0; }
nb_net_reset() { :; }
configure_networking() { :; }
nb_resolvconf() { :; }
nb_synctime() { echo "PASSO synctime"; }
nb_online() { echo "PASSO online"; return 0; }
configure_localnetwork && echo REDE-OK
""",
    )
    assert saida.index("PASSO synctime") < saida.index("PASSO online") and "REDE-OK" in saida


def test_relogio_velho_sem_hora_do_servidor_mostra_clock(tmp_path):
    saida = roda(
        tmp_path,
        RELOGIO
        + """
NB_RUN=/nao/existe
NB_NET_TRIES=2
nb_wired_carrier() { return 0; }
nb_net_reset() { :; }
configure_networking() { :; }
nb_resolvconf() { :; }
configure_wifi() { return 1; }
wget.good() { return 5; }
configure_localnetwork
""",
    )
    assert "TELA: CLOCK" in saida, saida
    assert "NO NETWORK" not in saida
    assert "CMOS battery" in saida and "2020-01-01" in saida
    assert "before this boot drive was built" in saida  # a linha de cada rodada


def test_certificado_recusado_com_relogio_certo_e_no_server(tmp_path):
    """Relógio em dia, endereço na mão e TLS recusado: portal cativo ou proxy,
    não cabo."""
    saida = roda(
        tmp_path,
        RELOGIO
        + """
HOJE_DIA=20261111
NB_RUN=/nao/existe
NB_NET_TRIES=1
nb_wired_carrier() { return 0; }
nb_net_reset() { :; }
configure_networking() { :; }
nb_resolvconf() { :; }
configure_wifi() { return 1; }
nb_has_address() { return 0; }
nb_synctime() { return 0; }
wget.good() { return 5; }
configure_localnetwork
""",
    )
    assert "TELA: NO SERVER" in saida and "certificate check failed" in saida, saida


def test_sem_rede_continua_no_network(tmp_path):
    saida = roda(
        tmp_path,
        RELOGIO
        + """
HOJE_DIA=20261111
NB_RUN=/nao/existe
NB_NET_TRIES=1
nb_wired_carrier() { return 0; }
nb_net_reset() { :; }
configure_networking() { :; }
nb_resolvconf() { :; }
configure_wifi() { return 1; }
nb_has_address() { return 1; }
wget.good() { return 4; }
configure_localnetwork
""",
    )
    assert "TELA: NO NETWORK" in saida, saida


def test_wifi_com_endereco_nao_culpa_o_dhcp(tmp_path):
    saida = roda(
        tmp_path,
        RELOGIO
        + """
HOJE_DIA=20261111
NB_RUN=/nao/existe
NB_NET_TRIES=1
nb_wired_carrier() { return 0; }
nb_net_reset() { :; }
configure_networking() { :; }
nb_resolvconf() { :; }
configure_wifi() { return 0; }
nb_wifi_state() { :; }
nb_has_address() { return 0; }
nb_synctime() { return 0; }
wget.good() { return 4; }
nb_wifi_screen() { echo "MOTIVO: $NB_WIFI_REASON"; exit 0; }
configure_localnetwork
""",
    )
    assert "has an address, but the server did not answer" in saida, saida
    assert "no address came from DHCP" not in saida
