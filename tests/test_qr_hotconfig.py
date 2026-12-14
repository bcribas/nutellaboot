"""O QR de ponta a ponta, com as bibliotecas de verdade, no node.

- o QR que o servidor põe na tela de bloqueio (segno) é lido pelo leitor do
  celular (jsQR, o do iPhone);
- o QR que o botão Celular desenha (qrcode-generator) também;
- o leitor do modo Vincular só aceita o QR da tela de bloqueio: o do botão
  Celular, que leva a chave da sede, é ignorado;
- o código digitado acha a máquina pelo prefixo, sem confundir O com 0.
"""

import json
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
WEB = REPO / "web"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="sem node")


def _roda(tmp_path, corpo: str) -> dict:
    # o qr.js importa "/vendor/qrcode.js" (caminho do servidor): aqui o
    # import aponta para a cópia ao lado
    qr = (WEB / "hotconfig" / "qr.js").read_text(encoding="utf-8")
    assert '"/vendor/qrcode.js"' in qr
    (tmp_path / "qr.mjs").write_text(qr.replace('"/vendor/qrcode.js"', '"./qrcode.mjs"'))
    shutil.copy(WEB / "vendor" / "qrcode.js", tmp_path / "qrcode.mjs")
    shutil.copy(WEB / "vendor" / "jsQR.js", tmp_path / "jsQR.cjs")
    roteiro = tmp_path / "t.mjs"
    roteiro.write_text(
        textwrap.dedent("""
            import { createRequire } from "node:module";
            import { qrcode } from "./qrcode.mjs";
            import * as qr from "./qr.mjs";
            const require = createRequire(import.meta.url);
            const jsQR = require("./jsQR.cjs");
            // uma matriz de módulos (true = escuro) vira imagem RGBA com margem
            const ler = (matriz) => {
              const n = matriz.length, escala = 6, borda = 4, lado = (n + 2 * borda) * escala;
              const px = new Uint8ClampedArray(lado * lado * 4).fill(255);
              for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
                if (!matriz[y][x]) continue;
                for (let dy = 0; dy < escala; dy++) for (let dx = 0; dx < escala; dx++) {
                  const i = (((y + borda) * escala + dy) * lado + (x + borda) * escala + dx) * 4;
                  px[i] = px[i + 1] = px[i + 2] = 0;
                }
              }
              const achado = jsQR(px, lado, lado);
              return achado ? achado.data : null;
            };
            const matrizDe = (texto) => {
              const q = qrcode(0, "M");
              q.addData(texto);
              q.make();
              const n = q.getModuleCount();
              return Array.from({ length: n }, (_, y) => Array.from({ length: n }, (_, x) => q.isDark(y, x)));
            };
            const out = {};
        """)
        + corpo
        + "\nconsole.log(JSON.stringify(out));\n"
    )
    r = subprocess.run(["node", str(roteiro)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_o_qr_da_tela_de_bloqueio_e_lido_pelo_celular(tmp_path):
    import segno

    from server.app.services import codigo_maquina as cm

    endereco = cm.url("https://nutellaboot.mdp.naquadah.com.br", "V26A")
    matriz = [[bool(v) for v in linha] for linha in segno.make_qr(endereco, error="m", boost_error=False).matrix]
    out = _roda(tmp_path, f"out.lido = ler({json.dumps(matriz)}); out.codigo = qr.codigoDoQr(out.lido);")
    assert out == {"lido": endereco, "codigo": "V26A"}


def test_o_qr_do_botao_celular_e_lido_e_o_vincular_o_ignora(tmp_path):
    link = "https://nutellaboot.mdp.naquadah.com.br/hotconfig/?id=26example&tk=nb3i_EXEMPLO-NAO-E-UMA-CHAVE#vincular"
    out = _roda(tmp_path, f"out.lido = ler(matrizDe({json.dumps(link)})); out.codigo = qr.codigoDoQr(out.lido);")
    assert out["lido"] == link
    assert out["codigo"] == "", "o leitor do Vincular não pode aceitar o QR que leva a chave"


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("https://servidor/m/V26A", "V26A"),
        ("https://servidor/m/v26a/", "V26A"),
        ("http://servidor:8443/m/CJMV", "CJMV"),
        ("V26A", "V26A"),
        ("https://servidor/m/V26A?tk=x", "V26A"),
        ("https://servidor/hotconfig/?id=a&tk=b", ""),
        ("https://servidor/x/m/V26A", ""),
        ("javascript:alert(1)", ""),
        ("um texto qualquer", ""),
        ("", ""),
    ],
)
def test_codigo_do_qr(tmp_path, texto, esperado):
    assert _roda(tmp_path, f"out.c = qr.codigoDoQr({json.dumps(texto)});")["c"] == esperado


def test_achar_por_codigo(tmp_path):
    maquinas = [
        {"mac": "a", "code": "V26A"},
        {"mac": "b", "code": "C0RS"},
        {"mac": "c", "code": "X1Y2Z"},
        {"mac": "d", "code": "X1Y2Q"},
        {"mac": "e", "code": "V26AK"},
    ]
    corpo = f"""
        const ms = {json.dumps(maquinas)};
        const macs = (t) => qr.acharPorCodigo(ms, t).map((m) => m.mac);
        out.exato = macs("v26a");
        out.letras = macs("coRs");
        out.prefixo = macs("x1y2");
        out.l = macs("xly2z");
        out.curto = macs("V2");
    """
    out = _roda(tmp_path, corpo)
    assert out["exato"] == ["a"], "o código exato não abre o escolhedor por causa do vizinho"
    assert out["letras"] == ["b"]
    assert sorted(out["prefixo"]) == ["c", "d"]
    assert out["l"] == ["c"]
    assert out["curto"] == []
