"""A tela de bloqueio (maratona-wait) e o que a fez morrer em 1 s.

O `activate` busca o lockinfo por um curl assíncrono e só cria as janelas no
callback. Um GApplication cujo `activate` volta sem janela e sem `hold()`
encerra ali mesmo. Até setembro de 2026 o `mac` vinha vazio (pendrive sem
BOOTIF), o caminho era síncrono, e a tela nascia dentro do activate por acaso;
o `--mac` do agente novo virou o caminho assíncrono e a tela sumiu em toda
máquina, em silêncio (o stderr do agente vai para /dev/null).
"""

import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TELA = REPO / "client" / "telemetry" / "usr" / "bin" / "maratona-wait"
AGENTE = REPO / "client" / "telemetry" / "usr" / "share" / "mlog" / "agent.sh"


def test_o_activate_segura_o_app_ate_a_janela_existir():
    js = TELA.read_text(encoding="utf-8")
    ativa = js[js.index('app.connect("activate"'):]
    assert ativa.index("app.hold()") < ativa.index("loadLockInfo("), "o hold vem antes do trabalho assíncrono"
    assert "finally {" in ativa and "app.release()" in ativa[ativa.index("finally {"):]
    assert "app.quit()" in ativa[ativa.index("} catch (e) {"):ativa.index("finally {")], (
        "exceção ao montar a tela tem de encerrar: senão fica um processo invisível que o pgrep toma por tela"
    )
    assert ativa.index("win.show_all()") < ativa.index("finally {")


def test_o_que_a_tela_diz_vai_para_o_journal():
    sh = AGENTE.read_text(encoding="utf-8")
    inicio = sh.index("ensure_locked() {")
    fim = sh.index("ensure_unlocked() {")
    bloco = sh[inicio:fim]
    assert "2>&1 | logger -t nb3-lock" in bloco
    tag = bloco.split("logger -t ")[1].split()[0]
    assert "maratona-wait" not in tag, "o pgrep -f maratona-wait casaria o logger"


@pytest.mark.skipif(shutil.which("gjs") is None, reason="sem gjs")
def test_gapplication_sem_hold_encerra_antes_do_callback(tmp_path):
    """O mecanismo, não o texto: sem hold o app volta em milissegundos e o
    callback nunca roda; com hold, espera."""
    roteiro = textwrap.dedent("""
        const { Gio, GLib } = imports.gi;
        const comHold = ARGV[0] === "hold";
        const app = new Gio.Application({ application_id: "br.com.naquadah.TesteLock",
                                          flags: Gio.ApplicationFlags.NON_UNIQUE });
        let rodou = false;
        app.connect("activate", () => {
            if (comHold) app.hold();
            GLib.timeout_add(GLib.PRIORITY_DEFAULT, 300, () => {
                rodou = true;
                if (comHold) app.release();
                return GLib.SOURCE_REMOVE;
            });
        });
        app.run([]);
        print(rodou ? "callback rodou" : "encerrou antes");
    """)
    arq = tmp_path / "t.js"
    arq.write_text(roteiro)
    sem = subprocess.run(["gjs", str(arq), "nada"], capture_output=True, text=True, timeout=20)
    com = subprocess.run(["gjs", str(arq), "hold"], capture_output=True, text=True, timeout=20)
    assert "encerrou antes" in sem.stdout, sem.stdout + sem.stderr
    assert "callback rodou" in com.stdout, com.stdout + com.stderr


# --- o lockinfo cortado (final de 07/11/2026) ---------------------------------
#
# A sala inteira travou de uma vez, o curl cortou o lockinfo em 28 máquinas, o
# texto cortado foi para o cache antes de ser conferido, e a reserva releu o
# cache envenenado e lançou fora de qualquer catch: a janela nunca nasceu e o
# processo ficou vivo e invisível. Aqui roda o loadLockInfo DE VERDADE (o
# arquivo fatiado antes do Gtk.Application), com um curl de mentira.


def _carregador(tmp_path, resposta: str | None, cache: str | None, servidor: bool = True) -> tuple[str, Path]:
    binarios = tmp_path / "bin"
    binarios.mkdir()
    saida = tmp_path / "resposta"
    if resposta is not None:
        saida.write_text(resposta)
    curl = binarios / "curl"
    curl.write_text(f'#!/bin/sh\n[ -f "{saida}" ] && cat "{saida}"\nexit 0\n')
    curl.chmod(0o755)
    runtime = tmp_path / "run"
    runtime.mkdir(mode=0o700)
    if cache is not None:
        (runtime / "nb3-lockinfo.json").write_text(cache)
    js = TELA.read_text(encoding="utf-8")
    fatia = js[: js.index("const app = new Gtk.Application")]
    roteiro = tmp_path / "carrega.js"
    roteiro.write_text(
        fatia
        + textwrap.dedent("""
            const loop = new GLib.MainLoop(null, false);
            try {
                loadLockInfo((info) => { print("INFO " + JSON.stringify(info)); loop.quit(); });
            } catch (e) {
                print("LANCOU " + e);
                loop.quit();
            }
            GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 15, () => { print("PRESO"); loop.quit(); return false; });
            loop.run();
        """)
    )
    args = ["--server", "http://servidor", "--image", "img", "--mac", "52-54-00-12-34-56"] if servidor else []
    # XDG_RUNTIME_DIR próprio: sem ele o GDK acharia a sessão gráfica de quem
    # roda o teste
    env = {"PATH": f"{binarios}:/usr/bin:/bin", "XDG_RUNTIME_DIR": str(runtime), "HOME": str(tmp_path)}
    r = subprocess.run(["gjs", str(roteiro), *args], capture_output=True, text=True, timeout=30, env=env)
    return r.stdout + r.stderr, runtime / "nb3-lockinfo.json"


BOM = '{"team": {"name": "Os Batatinhas"}, "organization": {}, "warning": ""}'


@pytest.mark.skipif(shutil.which("gjs") is None, reason="sem gjs")
def test_lockinfo_cortado_nao_envenena_o_cache(tmp_path):
    saida, cache = _carregador(tmp_path, BOM[:30], cache=None)
    assert "INFO {}" in saida, saida
    assert not cache.exists(), "texto cortado não pode ir para o cache"


@pytest.mark.skipif(shutil.which("gjs") is None, reason="sem gjs")
def test_lockinfo_cortado_usa_o_cache_bom(tmp_path):
    saida, cache = _carregador(tmp_path, BOM[:30], cache=BOM)
    assert 'INFO {"team":{"name":"Os Batatinhas"}' in saida, saida


@pytest.mark.skipif(shutil.which("gjs") is None, reason="sem gjs")
def test_lockinfo_bom_vai_para_o_cache(tmp_path):
    saida, cache = _carregador(tmp_path, BOM, cache=None)
    assert '"Os Batatinhas"' in saida and cache.read_text() == BOM


@pytest.mark.skipif(shutil.which("gjs") is None, reason="sem gjs")
@pytest.mark.parametrize("servidor", [True, False])
def test_cache_envenenado_nao_lanca(tmp_path, servidor):
    """O cache cortado de uma versão antiga ainda pode estar lá: nem o caminho
    com rede nem o sem rede podem lançar."""
    saida, _ = _carregador(tmp_path, "", cache=BOM[:30], servidor=servidor)
    assert "INFO {}" in saida and "LANCOU" not in saida, saida


def test_a_janela_nasce_mesmo_sem_lockinfo():
    """Um prazo monta a janela vazia se o lockinfo não chegar, e ela só nasce
    uma vez."""
    js = TELA.read_text(encoding="utf-8")
    ativa = js[js.index('app.connect("activate"'):]
    assert "if (montada) return;" in ativa
    assert "monta({});" in ativa[ativa.index("GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, MONTA_EM"):]
    assert "loadLockInfo(monta)" in ativa


# --- o código da máquina: a tela recarrega quando o vínculo muda ---------------
#
# A tela de dezembro de 2026 pede o lockinfo com `tela=2` (o bloco `machine`,
# com o código e o QR) e o lockstate com `versao=1` ("locked <n>"). Quando a
# versão muda, busca o lockinfo de novo e recarrega o tema NO LUGAR. Com o
# servidor antigo nada disso aparece, e ela se comporta como a de antes.


def _funcoes(tmp_path, corpo: str, resposta: str | None = None, cache: str | None = None) -> str:
    binarios = tmp_path / "bin"
    binarios.mkdir(exist_ok=True)
    saida = tmp_path / "resposta"
    if resposta is not None:
        saida.write_text(resposta)
    pedidos = tmp_path / "pedidos"
    curl = binarios / "curl"
    curl.write_text(f'#!/bin/sh\nfor a; do :; done\necho "$a" >> "{pedidos}"\n[ -f "{saida}" ] && cat "{saida}"\nexit 0\n')
    curl.chmod(0o755)
    runtime = tmp_path / "run"
    runtime.mkdir(mode=0o700, exist_ok=True)
    if cache is not None:
        (runtime / "nb3-lockinfo.json").write_text(cache)
    js = TELA.read_text(encoding="utf-8")
    fatia = js[: js.index("const app = new Gtk.Application")]
    roteiro = tmp_path / "f.js"
    roteiro.write_text(fatia + "\n" + textwrap.dedent(corpo))
    env = {"PATH": f"{binarios}:/usr/bin:/bin", "XDG_RUNTIME_DIR": str(runtime), "HOME": str(tmp_path)}
    args = ["--server", "http://servidor", "--image", "img", "--mac", "52-54-00-12-34-56"]
    r = subprocess.run(["gjs", str(roteiro), *args], capture_output=True, text=True, timeout=30, env=env)
    return r.stdout + r.stderr + (pedidos.read_text() if pedidos.exists() else "")


@pytest.mark.skipif(shutil.which("gjs") is None, reason="sem gjs")
def test_versao_do_lockstate_e_quando_recarregar(tmp_path):
    saida = _funcoes(tmp_path, """
        print("V " + JSON.stringify([
            versaoDoLockstate("locked 1734190000\\n"), versaoDoLockstate("locked\\n"),
            versaoDoLockstate("unlocked\\n"), versaoDoLockstate(null), versaoDoLockstate("locked abc"),
        ]));
        print("R " + JSON.stringify([
            precisaRecarregar({version: 5}, 5), precisaRecarregar({version: 5}, 7),
            precisaRecarregar({version: 0}, null), precisaRecarregar({}, 3), precisaRecarregar({}, null),
        ]));
    """)
    assert "V [1734190000,null,null,null,null]" in saida, saida
    # servidor antigo (null) nunca recarrega; a tela que nasceu vazia, sim
    assert "R [false,true,false,true,false]" in saida, saida


@pytest.mark.skipif(shutil.which("gjs") is None, reason="sem gjs")
def test_lockinfo_pede_a_tela_nova(tmp_path):
    saida = _funcoes(tmp_path, """
        const loop = new GLib.MainLoop(null, false);
        loadLockInfo(() => loop.quit());
        loop.run();
    """, resposta=BOM)
    assert "http://servidor/boot/v3/img/lockinfo/52-54-00-12-34-56?tela=2" in saida, saida


@pytest.mark.skipif(shutil.which("gjs") is None, reason="sem gjs")
def test_recarga_cortada_nao_troca_a_tela_nem_o_cache(tmp_path):
    saida = _funcoes(tmp_path, """
        const loop = new GLib.MainLoop(null, false);
        refreshLockInfo((novo) => { print("NOVO " + JSON.stringify(novo)); loop.quit(); });
        loop.run();
    """, resposta=BOM[:30], cache=BOM)
    assert "NOVO null" in saida, saida
    assert (tmp_path / "run" / "nb3-lockinfo.json").read_text() == BOM


@pytest.mark.skipif(shutil.which("gjs") is None, reason="sem gjs")
def test_recarga_boa_vai_para_o_cache(tmp_path):
    novo = '{"team": {"name": "Novo"}, "version": 9}'
    saida = _funcoes(tmp_path, """
        const loop = new GLib.MainLoop(null, false);
        refreshLockInfo((novo) => { print("NOVO " + JSON.stringify(novo)); loop.quit(); });
        loop.run();
    """, resposta=novo, cache=BOM)
    assert 'NOVO {"team":{"name":"Novo"},"version":9}' in saida, saida
    assert (tmp_path / "run" / "nb3-lockinfo.json").read_text() == novo


def test_recarrega_no_lugar_sem_janela_nova():
    """A recarga troca o endereço das WebViews que já existem: recriar as
    janelas abriria uma fresta com a área de trabalho."""
    js = TELA.read_text(encoding="utf-8")
    consulta = js[js.index("const recarrega = () =>"): js.index("} catch (e) {\n        // sem o quit")]
    assert "lockstate?versao=1" in consulta
    assert "view.load_uri(themeUrl(atual, i))" in consulta
    assert "ApplicationWindow" not in consulta
    # o "unlocked" continua fechando a tela antes de qualquer outra coisa
    assert consulta.index('text.trim() === "unlocked"') < consulta.index("precisaRecarregar(")
