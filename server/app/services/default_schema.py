"""Esquema de configuração padrão das imagens da Maratona.

O esquema é DADO, não código: fica em models/<nome>/schema.json e pode ser
editado. Esta função só constrói o padrão inicial.

Formato de cada campo:
  key       nome da variável que chega ao stuff (maiúsculas)
  type      bool | select | text | password | list
  label/help  dicionários {pt, en, es} — as telas são trilíngues
  options   [{value, label}] para select; para list, as opções disponíveis
  default   valor inicial
  locked    true = só administração altera (o "perfil bloqueado" da maratona)
  group     opcional: os campos do mesmo grupo aparecem juntos no configureitor,
            numa linha que abre (o título vem de `config_group_<grupo>` nos
            idiomas das telas)
"""

from __future__ import annotations

try:
    from zoneinfo import available_timezones
except ImportError:  # pragma: no cover
    available_timezones = None


def _tz_options() -> list[dict]:
    if available_timezones is None:
        zones = ["America/Sao_Paulo", "America/Santiago", "America/Mexico_City", "UTC"]
    else:
        zones = sorted(
            z
            for z in available_timezones()
            if z.startswith(("America/", "Atlantic/", "Pacific/")) or z == "UTC"
        )
    return [{"value": z, "label": z} for z in zones]


def _t(pt: str, en: str, es: str) -> dict:
    return {"pt": pt, "en": en, "es": es}


# Ajuda que o padrão já teve e que estava ERRADA. O texto é do modelo (o console
# o edita), então só a cópia idêntica à antiga é trocada pela atual
# (`config._com_padroes`); texto que alguém escreveu fica.
AJUDAS_ANTIGAS = {
    "ROOT_PASSWORD": [
        # "em branco não altera a base": em branco mantém a senha atual, e o
        # padrão do modelo vale antes da base
        _t(
            "Em branco, a senha de root da imagem base não é alterada. "
            "Guardada só como hash, no formato do /etc/shadow.",
            "Blank leaves the base image's root password untouched. "
            "Stored only as a hash, in /etc/shadow format.",
            "En blanco, la contraseña de root de la imagen base no se altera. "
            "Guardada solo como hash, en el formato de /etc/shadow.",
        ),
    ],
}


def build_default_schema() -> dict:
    return {
        "version": 1,
        "fields": [
            {
                "key": "ICPC_AUTOLOGIN",
                "type": "bool",
                "default": True,
                "locked": True,
                "label": _t("Login automático", "Automatic login", "Inicio de sesión automático"),
                "help": _t(
                    "Entra direto no usuário icpc ao ligar, sem pedir senha.",
                    "Logs straight into the icpc user at boot, with no password prompt.",
                    "Entra directamente al usuario icpc al arrancar, sin pedir contraseña.",
                ),
            },
            {
                "key": "FORCE_CLEAN_HOME_ON_BOOT",
                "type": "bool",
                "default": False,
                "label": _t("Limpar a home a cada boot", "Clean home on every boot", "Limpiar la home en cada arranque"),
                "help": _t(
                    "Apaga os arquivos do usuário icpc toda vez que a máquina liga. "
                    "Use com cuidado: equivale a rodar limpar-home-agora em todo boot.",
                    "Wipes the icpc user's files every time the machine boots. "
                    "Use with care: same as running clean-home-now on every boot.",
                    "Borra los archivos del usuario icpc cada vez que arranca la máquina. "
                    "Úselo con cuidado: equivale a ejecutar limpiar-home-ahora en cada arranque.",
                ),
            },
            {
                "key": "TIMEZONE",
                "type": "select",
                "default": "America/Sao_Paulo",
                "options": _tz_options(),
                "label": _t("Fuso horário", "Time zone", "Zona horaria"),
                "help": _t(
                    "Fuso horário das máquinas desta sede.",
                    "Time zone for the machines at this site.",
                    "Zona horaria de las máquinas de esta sede.",
                ),
            },
            {
                "key": "INPUT_SOURCES",
                "type": "list",
                "default": ["('xkb','br')", "('xkb','us')", "('xkb','latam')"],
                "options": [
                    {"value": "('xkb','br')", "label": "br"},
                    {"value": "('xkb','us')", "label": "us"},
                    {"value": "('xkb','es')", "label": "es"},
                    {"value": "('xkb','latam')", "label": "latam"},
                    {"value": "('xkb','br+thinkpad')", "label": "br+thinkpad"},
                ],
                "label": _t("Layouts de teclado", "Keyboard layouts", "Distribuciones de teclado"),
                "help": _t(
                    "Ordem dos layouts; o primeiro é o padrão.",
                    "Layout order; the first one is the default.",
                    "Orden de las distribuciones; la primera es la predeterminada.",
                ),
            },
            {
                "key": "LANGUAGE",
                "type": "select",
                "default": "pt",
                "options": [
                    {"value": "pt", "label": "Português"},
                    {"value": "en", "label": "English"},
                    {"value": "es", "label": "Español"},
                ],
                "label": _t("Idioma das telas", "Screen language", "Idioma de las pantallas"),
                "help": _t(
                    "Idioma das mensagens mostradas na máquina (inclusive a tela de bloqueio).",
                    "Language of the messages shown on the machine (including the lock screen).",
                    "Idioma de los mensajes mostrados en la máquina (incluida la pantalla de bloqueo).",
                ),
            },
            {
                "key": "SEEDIMAGE",
                "type": "bool",
                "default": False,
                "label": _t("Semear a imagem (P2P)", "Seed the image (P2P)", "Sembrar la imagen (P2P)"),
                "help": _t(
                    "Esta máquina serve a imagem para as outras da rede local, acelerando o boot da sala.",
                    "This machine serves the image to the others on the local network, speeding up the room's boot.",
                    "Esta máquina sirve la imagen a las demás de la red local, acelerando el arranque de la sala.",
                ),
            },
            {
                "key": "SEEDMAX",
                # não há tipo numérico no schema; select limita as opções e
                # valida de graça (mesmo desenho do MINRAM)
                "type": "select",
                "default": "4",
                "options": [
                    {"value": str(n), "label": str(n)} for n in (1, 2, 3, 4, 6, 8, 12)
                ],
                "label": _t("Limite de semeadores", "Seeder limit", "Límite de sembradores"),
                "help": _t(
                    "Quantas máquinas podem semear ao mesmo tempo. Quem chegar depois "
                    "do limite pula a semeadura e boota direto.",
                    "How many machines may seed at once. Machines past the limit skip "
                    "seeding and just boot.",
                    "Cuántas máquinas pueden sembrar a la vez. Las que lleguen después "
                    "del límite omiten la siembra y arrancan directo.",
                ),
            },
            {
                "key": "MINRAM",
                "type": "select",
                "default": "8192",
                "locked": True,
                "options": [
                    {"value": "0", "label": "sem mínimo"},
                    {"value": "4096", "label": "4 GB"},
                    {"value": "8192", "label": "8 GB"},
                    {"value": "16384", "label": "16 GB"},
                ],
                "label": _t("RAM mínima", "Minimum RAM", "RAM mínima"),
                "help": _t(
                    "Memória mínima exigida para a máquina bootar.",
                    "Minimum memory required for the machine to boot.",
                    "Memoria mínima requerida para que la máquina arranque.",
                ),
            },
            {
                "key": "MIN_HOME_FREE_GB",
                "type": "select",
                "default": "10",
                "locked": True,
                "options": [
                    {"value": "0", "label": "sem mínimo"},
                    {"value": "5", "label": "5 GB"},
                    {"value": "10", "label": "10 GB"},
                    {"value": "20", "label": "20 GB"},
                ],
                "label": _t("Home livre mínima", "Minimum free home", "Home libre mínima"),
                "help": _t(
                    "Espaço livre mínimo na home para a máquina começar a prova. Abaixo "
                    "disso o boot avisa, sobe um alerta, e o destrave da sala pula a "
                    "máquina (o destrave da máquina sozinha ainda a libera).",
                    "Minimum free space in the home for the machine to start the "
                    "contest. Below it the boot warns, an alert is raised, and unlocking "
                    "the room skips the machine (unlocking that machine alone still "
                    "releases it).",
                    "Espacio libre mínimo en la home para que la máquina empiece la "
                    "competencia. Por debajo, el arranque avisa, se levanta una alerta "
                    "y el desbloqueo de la sala omite la máquina (desbloquear solo esa "
                    "máquina todavía la libera).",
                ),
            },
            {
                "key": "DISABLE_FIREWALL",
                "type": "bool",
                "default": False,
                "locked": True,
                "label": _t("Desligar o firewall", "Disable the firewall", "Desactivar el cortafuegos"),
                "help": _t(
                    "O firewall é obrigatório durante a maratona.",
                    "The firewall is mandatory during the contest.",
                    "El cortafuegos es obligatorio durante la maratón.",
                ),
            },
            {
                "key": "FIREWALL_ALLOWLIST",
                "type": "list",
                "default": ["global.naquadah.com.br 177.70.23.143"],
                "locked": True,
                "options": [],
                # o par que o `help` promete. O nome vira NOME DE ARQUIVO no
                # cliente (usr/share/maratona-firewall/hosts/<nome>), então
                # aqui é o lugar de garantir que ele não tem `/` nem `..`.
                # O `_` entra: o MOJ gera nome de prova com ele
                # (saad_2026_2_tg_prova_1_parte_1.moj.naquadah.com.br), o DNS
                # aceita, e na máquina o nome é arquivo e linha do /etc/hosts,
                # comparados como texto. Recusá-lo impedia salvar a sede.
                "item_pattern": r"[A-Za-z0-9][A-Za-z0-9._-]*\s+[0-9a-fA-F.:]+",
                # "maratona" é o hostname fixo das máquinas: o boot grava
                # hosts/maratona com 127.0.1.1 DEPOIS do whitelist, então uma
                # entrada com esse nome seria sobrescrita em silêncio
                "item_reserved": ["maratona"],
                "label": _t("Liberados no firewall", "Firewall allowlist", "Permitidos en el cortafuegos"),
                "help": _t(
                    "Pares \"nome ip\" liberados durante a prova.",
                    'Pairs "hostname ip" allowed during the contest.',
                    'Pares "nombre ip" permitidos durante la prueba.',
                ),
            },
            {
                "key": "DEFAULTBROWSERURL",
                "type": "text",
                "default": "https://moj.naquadah.com.br",
                "locked": True,
                "label": _t("Página inicial do navegador", "Browser home page", "Página inicial del navegador"),
                "help": _t(
                    "Endereço do juiz (MOJ/BOCA) aberto pelo navegador.",
                    "Judge address (MOJ/BOCA) opened by the browser.",
                    "Dirección del juez (MOJ/BOCA) abierta por el navegador.",
                ),
            },
            {
                "key": "ALLOWUSBMOUNT",
                "type": "bool",
                "default": False,
                "locked": True,
                "label": _t("Permitir pendrives", "Allow USB drives", "Permitir memorias USB"),
                "help": _t(
                    "Montagem de dispositivos USB pelos competidores.",
                    "Mounting USB devices by contestants.",
                    "Montaje de dispositivos USB por los competidores.",
                ),
            },
            {
                "key": "ALLOWVM",
                "type": "bool",
                "default": False,
                "locked": True,
                "label": _t("Permitir máquina virtual", "Allow virtual machine", "Permitir máquina virtual"),
                "help": _t(
                    "Se desligado, a imagem se recusa a bootar dentro de virtualização.",
                    "When off, the image refuses to boot inside virtualization.",
                    "Si está apagado, la imagen se niega a arrancar dentro de virtualización.",
                ),
            },
            {
                "key": "ALLOWNETWORKCHANGE",
                "type": "bool",
                "default": False,
                "locked": True,
                "label": _t("Permitir mexer na rede", "Allow network changes", "Permitir cambios de red"),
                "help": _t(
                    "Deixa o competidor reconfigurar a rede.",
                    "Lets the contestant reconfigure networking.",
                    "Permite al competidor reconfigurar la red.",
                ),
            },
            {
                "key": "MAXMONITORS",
                # sem tipo numérico no schema: select, como SEEDMAX e MINRAM.
                # "0" é sem limite (nenhum alerta de monitor)
                "type": "select",
                "default": "1",
                "options": [{"value": str(n), "label": str(n)} for n in (1, 2, 3, 4)]
                + [{"value": "0", "label": _t("sem limite", "no limit", "sin límite")}],
                "locked": True,
                "label": _t("Monitores permitidos", "Allowed monitors", "Monitores permitidos"),
                "help": _t(
                    "Com mais monitores acesos que isto, a máquina gera um alerta para o fiscal "
                    "(no boot e ao conectar). Não bloqueia nada.",
                    "With more active monitors than this, the machine raises an alert for the "
                    "proctor (at boot and on connect). It blocks nothing.",
                    "Con más monitores encendidos que esto, la máquina genera una alerta para el "
                    "fiscal (al arrancar y al conectar). No bloquea nada.",
                ),
            },
            {
                "key": "LOCK_THEME",
                "type": "select",
                "default": "classico",
                "options": [
                    {"value": "classico", "label": "Clássico"},
                    {"value": "animado", "label": "Animado"},
                    {"value": "minimal", "label": "Minimalista"},
                ],
                "label": _t("Tema da tela de bloqueio", "Lock screen theme", "Tema de la pantalla de bloqueo"),
                "help": _t(
                    "Aparência da tela mostrada quando as máquinas são bloqueadas.",
                    "Look of the screen shown when machines are locked.",
                    "Apariencia de la pantalla mostrada cuando las máquinas están bloqueadas.",
                ),
            },
            {
                # quem decide é o servidor (lockinfo): a máquina recebe a
                # variável com as outras e não a usa, e a tela antiga também vale
                "key": "LOCK_MACHINE_CODE",
                "type": "select",
                "default": "auto",
                "options": [
                    {
                        "value": "auto",
                        "label": _t(
                            "Automático: só quando a sede tem times cadastrados",
                            "Automatic: only when the site has registered teams",
                            "Automático: solo cuando la sede tiene equipos registrados",
                        ),
                    },
                    {"value": "always", "label": _t("Sempre", "Always", "Siempre")},
                    {
                        "value": "never",
                        "label": _t(
                            "Nunca: tela genérica, sem código",
                            "Never: generic screen, no code",
                            "Nunca: pantalla genérica, sin código",
                        ),
                    },
                ],
                "label": _t(
                    "Código da máquina na tela de bloqueio",
                    "Machine code on the lock screen",
                    "Código de la máquina en la pantalla de bloqueo",
                ),
                "help": _t(
                    "Mostra um código curto e um QR na máquina sem time, para a equipe vincular o "
                    "time pelo celular (hotconfig). Com time, o código fica pequeno no rodapé. "
                    "Nunca deixa a tela como a de uma máquina qualquer.",
                    "Shows a short code and a QR code on a machine without a team, so the staff "
                    "can link the team from a phone (hotconfig). With a team, the code is small "
                    "at the bottom. Never keeps the screen the same as on any machine.",
                    "Muestra un código corto y un QR en la máquina sin equipo, para que el equipo "
                    "de la sede vincule el equipo desde el celular (hotconfig). Con equipo, el "
                    "código queda pequeño al pie. Nunca deja la pantalla como la de una máquina "
                    "cualquiera.",
                ),
            },
            {
                "key": "LOCK_FALLBACK_PASSWORD",
                "type": "password",
                "default": "",
                "label": _t(
                    "Senha para destravar a tela",
                    "Password to unlock the screen",
                    "Contraseña para desbloquear la pantalla",
                ),
                "help": _t(
                    "Digitada na própria máquina destrava a tela sem depender da rede. "
                    "Guardada só como hash; deixe em branco para manter a atual.",
                    "Typed on the machine itself, unlocks the screen without needing the network. "
                    "Stored only as a hash; leave blank to keep the current one.",
                    "Escrita en la propia máquina, desbloquea la pantalla sin depender de la red. "
                    "Guardada solo como hash; déjela en blanco para mantener la actual.",
                ),
            },
            {
                "key": "ROOT_PASSWORD",
                "type": "password",
                # `crypt` e não o sha256 dos outros: este hash vai para o
                # /etc/shadow da máquina, e lá só serve o formato do crypt(3).
                # Trocar um pelo outro dá uma conta cuja senha nunca casa — e o
                # erro aparece na sala, não aqui.
                "hash": "crypt",
                "default": "",
                # trancado por padrão: quem decide se a sede pode ter root é a
                # organização. Destrancar no modelo É a permissão.
                "locked": True,
                "label": _t(
                    "Senha de root das máquinas",
                    "Root password on the machines",
                    "Contraseña de root en las máquinas",
                ),
                "help": _t(
                    "Para o console de texto (Ctrl+Alt+F3). Em branco mantém a senha atual; sem senha "
                    "nesta imagem nem no modelo, vale a senha de root da imagem base. Guardada só como "
                    "hash, no formato do /etc/shadow.",
                    "For the text console (Ctrl+Alt+F3). Blank keeps the current password; with no "
                    "password on this image or on the model, the base image's root password applies. "
                    "Stored only as a hash, in /etc/shadow format.",
                    "Para la consola de texto (Ctrl+Alt+F3). En blanco mantiene la contraseña actual; sin "
                    "contraseña en esta imagen ni en el modelo, vale la contraseña de root de la imagen "
                    "base. Guardada solo como hash, en el formato de /etc/shadow.",
                ),
            },
            # Os dois só valem no computador instalado no disco (27-install.sh):
            # o instalador os escreve no `menu.cfg` que o GRUB lê, e cada boot do
            # Maratona Linux o regrava quando mudam. O pendrive não os lê. No fim
            # da lista porque é ali que o campo novo entra nos modelos que já
            # existem; o `group` junta os dois numa linha só do configureitor.
            {
                "key": "BOOT_MENU_DEFAULT",
                "type": "select",
                "group": "boot_menu",
                "default": "maratona",
                "options": [
                    {"value": "maratona", "label": "Maratona Linux"},
                    {
                        "value": "ultimo",
                        "label": _t(
                            "O último sistema escolhido no menu",
                            "The last system chosen in the menu",
                            "El último sistema elegido en el menú",
                        ),
                    },
                    {
                        "value": "outro",
                        "label": _t(
                            "O outro sistema (Windows ou Linux)",
                            "The other system (Windows or Linux)",
                            "El otro sistema (Windows o Linux)",
                        ),
                    },
                ],
                "label": _t(
                    "O que o menu de boot começa sozinho",
                    "What the boot menu starts by itself",
                    "Lo que el menú de arranque inicia solo",
                ),
                "help": _t(
                    "Com \"o último escolhido\", depois que os alunos escolhem o Maratona Linux uma "
                    "vez, todo reinício volta a ele, inclusive o reinício pelo console. Com \"o outro "
                    "sistema\", o reinício pelo console e a atualização automática começam o Windows "
                    "ou o Linux. Num computador só com o Maratona Linux, ele sempre começa.",
                    "With \"the last system chosen\", after the students choose Maratona Linux one "
                    "time, each restart goes back to it, also a restart from the console. With \"the "
                    "other system\", a restart from the console and the automatic update start "
                    "Windows or Linux. On a computer with only Maratona Linux, it always starts.",
                    "Con \"el último elegido\", después de que los alumnos eligen Maratona Linux una "
                    "vez, todo reinicio vuelve a él, incluso el reinicio desde la consola. Con \"el "
                    "otro sistema\", el reinicio desde la consola y la actualización automática "
                    "inician Windows o Linux. En un computador solo con Maratona Linux, siempre "
                    "inicia él.",
                ),
            },
            {
                "key": "BOOT_MENU_TIMEOUT",
                "type": "select",
                "group": "boot_menu",
                "default": "10",
                "options": [
                    {"value": "10", "label": _t("10 segundos", "10 seconds", "10 segundos")},
                    {"value": "30", "label": _t("30 segundos", "30 seconds", "30 segundos")},
                    {"value": "60", "label": _t("60 segundos", "60 seconds", "60 segundos")},
                    {
                        "value": "espera",
                        "label": _t(
                            "Esperar a escolha (sem contagem)",
                            "Wait for a choice (no countdown)",
                            "Esperar la elección (sin cuenta regresiva)",
                        ),
                    },
                ],
                "label": _t("Tempo do menu de boot", "Boot menu time", "Tiempo del menú de arranque"),
                "help": _t(
                    "Quanto tempo o menu espera antes de começar o sistema. Com \"esperar a "
                    "escolha\", a máquina para no menu em todo boot, inclusive no reinício pelo "
                    "console e na atualização automática. O pendrive continua com 10 segundos.",
                    "How long the menu waits before it starts the system. With \"wait for a "
                    "choice\", the computer stops at the menu on each boot, also on a restart from "
                    "the console and on the automatic update. The USB drive keeps 10 seconds.",
                    "Cuánto tiempo espera el menú antes de iniciar el sistema. Con \"esperar la "
                    "elección\", la máquina se detiene en el menú en cada arranque, incluso en el "
                    "reinicio desde la consola y en la actualización automática. El pendrive sigue "
                    "con 10 segundos.",
                ),
            },
        ],
    }
