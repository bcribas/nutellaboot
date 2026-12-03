"""Cliente mínimo do Marionette, o protocolo de automação nativo do Firefox.

Existe para o `nb3-manual-figuras` fotografar as telas sem geckodriver nem
selenium: o Firefox já fala Marionette sozinho quando sobe com `--marionette`.
A mensagem é `<tamanho>:<json>`; o pedido é `[0, id, comando, parâmetros]` e a
resposta `[1, id, erro, resultado]`.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path


class ErroMarionette(RuntimeError):
    pass


class Firefox:
    """Um Firefox sem tela com perfil descartável, falando Marionette."""

    def __init__(self, porta: int = 2828, largura: int = 1280, altura: int = 860, idioma: str = "pt-BR",
                 locale_so: str = ""):
        """`idioma` vai no Accept-Language; `locale_so` (ex.: "pt_BR.UTF-8") é o
        formato de data e hora que o JavaScript usa: sem ele, o Firefox sem
        pacote de idioma formata tudo como en-US."""
        self.porta = porta
        self.perfil = Path(tempfile.mkdtemp(prefix="nb3-ff-"))
        prefs = {
            "marionette.port": porta,
            "intl.accept_languages": idioma,
            "browser.shell.checkDefaultBrowser": False,
            "browser.startup.homepage_override.mstone": "ignore",
            "datareporting.policy.dataSubmissionEnabled": False,
            "toolkit.telemetry.reportingpolicy.firstRun": False,
            "app.update.disabledForTesting": True,
            "browser.tabs.warnOnClose": False,
            "layout.css.devPixelsPerPx": "1.0",
            "ui.prefersReducedMotion": 1,
            "ui.systemUsesDarkTheme": 1,
            "media.autoplay.default": 5,
            "intl.regional_prefs.use_os_locales": bool(locale_so),
        }
        (self.perfil / "user.js").write_text(
            "".join(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in prefs.items())
        )
        env = {**os.environ, "MOZ_HEADLESS": "1", "MOZ_HEADLESS_WIDTH": str(largura), "MOZ_HEADLESS_HEIGHT": str(altura)}
        if locale_so:
            env.update(LANG=locale_so, LC_ALL=locale_so)
        self.proc = subprocess.Popen(
            ["firefox", "--headless", "--marionette", "--no-remote", "--profile", str(self.perfil)],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.sock = self._conectar()
        self.id = 0
        self._ler()  # a saudação: {"applicationType": "gecko", ...}
        self.comando("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {"acceptInsecureCerts": False}}})
        self.comando("WebDriver:SetWindowRect", {"width": largura, "height": altura})

    def _conectar(self) -> socket.socket:
        fim = time.time() + 60
        while time.time() < fim:
            try:
                return socket.create_connection(("127.0.0.1", self.porta), timeout=120)
            except OSError:
                if self.proc.poll() is not None:
                    raise ErroMarionette("o Firefox saiu antes de abrir o Marionette")
                time.sleep(0.3)
        raise ErroMarionette("o Marionette não abriu em 60 s")

    def _ler(self):
        tamanho = b""
        while not tamanho.endswith(b":"):
            c = self.sock.recv(1)
            if not c:
                raise ErroMarionette("conexão fechada")
            tamanho += c
        falta = int(tamanho[:-1])
        dados = b""
        while len(dados) < falta:
            pedaco = self.sock.recv(falta - len(dados))
            if not pedaco:
                raise ErroMarionette("conexão fechada no meio da mensagem")
            dados += pedaco
        return json.loads(dados)

    def comando(self, nome: str, params: dict | None = None):
        self.id += 1
        corpo = json.dumps([0, self.id, nome, params or {}]).encode()
        self.sock.sendall(str(len(corpo)).encode() + b":" + corpo)
        while True:
            resp = self._ler()
            if isinstance(resp, list) and resp[0] == 1 and resp[1] == self.id:
                break
        if resp[2]:
            raise ErroMarionette(f"{nome}: {resp[2].get('error')}: {resp[2].get('message')}")
        return resp[3]

    # --- atalhos ---

    def abrir(self, url: str) -> None:
        self.comando("WebDriver:Navigate", {"url": url})

    def js(self, script: str, *args):
        """Roda `script` como corpo de função; `arguments[i]` são os args."""
        return self.comando("WebDriver:ExecuteScript", {"script": script, "args": list(args)}).get("value")

    def js_async(self, script: str, *args):
        """Corpo de função assíncrona: o último argumento é o `resolve`."""
        return self.comando("WebDriver:ExecuteAsyncScript", {"script": script, "args": list(args)}).get("value")

    def esperar(self, seletor: str, segundos: float = 20, visivel: bool = True) -> None:
        fim = time.time() + segundos
        while time.time() < fim:
            ok = self.js(
                "const e = document.querySelector(arguments[0]);"
                "if (!e) return false;"
                "if (!arguments[1]) return true;"
                "const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0;",
                seletor,
                visivel,
            )
            if ok:
                return
            time.sleep(0.2)
        raise ErroMarionette(f"não apareceu: {seletor}")

    def elemento(self, seletor: str) -> dict:
        r = self.comando("WebDriver:FindElement", {"using": "css selector", "value": seletor})
        return r["value"]

    def foto(self, seletor: str | None = None) -> bytes:
        params = {"hash": False, "full": False, "scroll": True}
        if seletor:
            el = self.elemento(seletor)
            params["id"] = next(iter(el.values())) if isinstance(el, dict) else el
        r = self.comando("WebDriver:TakeScreenshot", params)
        return base64.b64decode(r["value"])

    def fechar(self) -> None:
        try:
            self.comando("Marionette:Quit", {"flags": ["eForceQuit"]})
        except Exception:
            pass
        try:
            self.proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        shutil.rmtree(self.perfil, ignore_errors=True)
