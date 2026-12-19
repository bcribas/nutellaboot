# Notas para agentes de IA

Contexto rápido para quem for mexer neste repositório sem tê-lo lido inteiro.

## O que é

Sistema de boot em rede da Maratona SBC de Programação. Máquinas de
laboratório ligam por um pendrive, baixam o sistema operacional do servidor
em camadas squashfs e montam tudo com overlayfs. Durante a prova, o servidor
recebe telemetria e envia comandos (bloquear tela, limpar home, reiniciar).

Três partes: **servidor** (FastAPI, `server/`), **cliente de boot**
(initramfs + shell, `client/`) e **telas web** (JavaScript puro, `web/`).

## Invariantes — quebrar qualquer uma destas causa dano real

1. **Escrita atômica sempre.** Todo acesso ao disco passa por
   `server/app/fsdb.py` (tmp + `os.replace` + `flock`). Nunca escreva direto
   com `open(..., "w")` no diretório `data/`.

2. **O servidor roda com UM único worker uvicorn.** `services/notify.py`
   guarda os sinais de long-poll e SSE em memória do processo. Com dois
   workers, metade dos comandos demoraria os 5 s do mecanismo de segurança em
   vez de chegar na hora, e metade dos painéis não receberia eventos.

3. **`/boot/v3/*` responde texto puro.** Quem consome é shell dentro do
   initramfs, sem `jq`. Não converta essas rotas para JSON.

4. **Camadas extras vêm ANTES no manifest.** A ordem das linhas é a ordem do
   `lowerdir` do overlayfs, e a primeira ganha. Inverter faz a imagem base
   sobrescrever silenciosamente as personalizações.

5. **Nada de `read` interativo no caminho de boot.** Máquina de prova boota
   sozinha; um prompt esperando ENTER trava a sala inteira. Há um teste que
   falha se aparecer (`tests/test_bootstrap_shell.py`). Três exceções
   sancionadas, todas com prazo e saída desatendida:
   - o hold do modo seed (`50-seed.sh`): opt-in da sede, `read` com timeout
     de 1 s e liberação remota no configureitor;
   - a pergunta do instalador (`27-install.sh`, `nb_inst_le`): só com
     `nb3install=`, que só uma entrada fora do padrão do menu do pendrive de
     instalação põe, e sem resposta em 10 min nada muda e a máquina reinicia;
   - o YES do factory reset (`30-storage.sh`, `nb_reset_pergunta`), que é a
     MESMA pergunta (`nb_inst_pergunta`) e só existe com `factoryreset=y`, da
     entrada Remover do menu do pendrive. Há teste contando os chamadores.

6. **Certificado sempre verificado.** Nada de `--check-certificate=false`. A
   única exceção é `GET /boot/v3/time`, que existe justamente para acertar o
   relógio e tornar a validação possível. Também há teste para isso.

7. **A rede pertence ao bootstrap do initrd.** O `stuff` servido não pode
   redefinir `configure_localnetwork`/`configure_wifi` — foi exatamente essa
   sobreposição que deixou o wifi morto na versão anterior. Há teste.

8. **Toda string de interface nasce nos três idiomas** (pt, en, es), em
   `web/common/locales/`. Teste compara as chaves dos três arquivos.

9. **O pendrive é liberado cedo.** O initrd copia a configuração para a RAM e
   desmonta antes de qualquer coisa de rede, avisando na tela. Não adicione
   leituras do pendrive depois desse ponto. No boot pela rede não há pendrive:
   o carregador (iPXE) põe o conf dentro do initrd, em `/nutellaboot.conf`; o
   initrd não procura a NB3CFG e marca `NB_NETBOOT`, que faz o
   `25-usbupdate.sh` avisar em vez de regravar. Quem liga `NB_NETBOOT` é o
   arquivo, nunca a cmdline. Instalado ao lado de outro sistema, o GRUB da ESP
   entrega do mesmo jeito o conf, o `wifi.conf` e o marcador `/nb3-disco`, que
   liga `NB_DISKBOOT` (e não o `NB_NETBOOT`): a regravação vai para
   `nutellaboot/boot/`. Com duas NB3CFG (pendrive numa máquina instalada no
   disco), vale a do UUID que o GRUB passou em `nb3cfg=`, e o stuff regrava
   essa (`NB_CFG_DEV`). Há teste.

10. **`/api/v1/images/...` continua respondendo, para sempre.** O agente de
    telemetria (`client/telemetry/usr/share/mlog/agent.sh`) monta
    `"$NB_SERVER/api/v1/images/$IMAGEROOT"` e esse arquivo vai DENTRO da camada
    squashfs publicada: máquinas já instaladas chamam o caminho antigo, e não
    há como atualizá-las remotamente sem telemetria — que é justamente o que
    quebraria. O alias vive em `LegacyImagePathMiddleware`
    (`server/app/main.py`) e há teste-guarda em `tests/test_legacy_paths.py`.
    O mesmo vale para o contrato de boot (`/boot/v3/*`, `IMAGEROOT`,
    `nutellaboot.conf`, `NB_*`) e para os links já distribuídos
    (`/configureitor/?id=&tk=`). E para a FORMA do `lockinfo` sem `tela=`: é
    a que a tela de bloqueio das camadas até 2026.12.1 lê (o código da
    máquina no nome do time, o QR no logotipo), e ela fica em campo até cada
    máquina rebootar.

11. **O que é de outro dono responde 404, não 403 — e sem credencial é 401,
    exista o objeto ou não.** Vale para todo o console
    (`services/ownership.py`) **e** para `auth.require_image_access`, que
    devolvia 403 e conferia a existência antes da credencial: eram dois
    oráculos de nomes de sala em ~26 rotas (config, machines, roster, alerts,
    layers). Chave de serviço DA ADMINISTRAÇÃO é a exceção: quem a emite
    enxerga tudo, então 403 de escopo/glob ali é o erro útil. A chave criada
    por um sub-admin segue o console dele: imagem de outro dono é 404
    (`auth.exigir_imagem_do_servico`). Há teste (`tests/test_subadmin.py`,
    `tests/test_service_keys_subadmin.py`).

12. **As mensagens do caminho de boot são em inglês, e saem pelo
    `client/stuff/05-ui.sh`.** É a única parte do sistema que não é traduzida
    em tempo de execução: quando a mensagem aparece, muitas vezes não há rede
    nem disco para carregar dicionário. As letras grandes são **espaços em
    fundo colorido**, não caracteres de desenho — no console do initrd não há
    `tput`, terminfo nem garantia de fonte. Uma tela fatal cabe em 25 linhas
    (VGA texto) e limpa o console antes de desenhar; passar disso rola o
    banner para fora. Há teste medindo altura e rejeitando acento em texto de
    tela. O `LANGUAGE` do formulário continua valendo para a tela de bloqueio
    e o agente.

13. **A camada base é a última da lista e é marcada com `role: base`.** Trocar
    a base entre temporadas usa `replace_role`, nunca o nome do arquivo — o
    nome muda todo ano (`icpc-latam2025` → `maratonalinux2026`) e casar por
    nome deixa as DUAS no modelo: a máquina baixa as duas raízes e as monta
    sobrepostas, sem erro no registro, no manifest nem no boot. Papéis:
    `base`, `telemetry`, `wifi`, `extra`. **Camada sem papel é o mesmo bug
    por outra porta**: `replace_role` não a reconhece, a antiga fica, e a
    trava que conta bases acha 1 porque a órfã nem entra na conta. Ferramenta
    que grava camada em disco marca o papel (`services/layer_roles.py`), e
    `nb3-nova-temporada`/`nb3-gerar-squash --register` recusam modelo com
    camada sem papel. Há teste (`tests/test_layer_roles.py`,
    `tests/test_nova_temporada.py`).

14. **O navegador não guarda credencial; o cookie de sessão só vale com o
    cabeçalho `X-NB-Console`.** A chave é trocada uma vez em
    `POST /api/v1/session` e vira cookie `HttpOnly`. O cabeçalho é o que
    impede CSRF nas 46 rotas de escrita — um `<form>` de outro site manda o
    cookie, mas não define cabeçalho. **Bearer continua sendo o caminho das
    ferramentas e do MOJ** e não pode quebrar. Não volte a escrever a
    credencial em `sessionStorage`/`localStorage`: foi essa ida e volta que
    fazia o console deslogar a cada reload (a tela regravava o campo de login
    vazio por cima da chave). **Rota que não usa `Depends` chama
    `auth.principal`** — nunca lê `Authorization` na mão: as duas rotas de
    layerbuild por imagem faziam isso e ficaram 401 para o console inteiro
    quando a sessão entrou, sem nenhum teste notar (todos usavam Bearer). As
    exceções são `GET` puro que um `<img>`/`EventSource` precisa carregar
    (SSE e prévia do wallpaper), que aceitam `?tk=` ou o cookie sem o
    cabeçalho. Há teste (`tests/test_session.py`,
    `tests/test_layer_builds_console.py`). **O gerenciador de senhas do
    navegador é o lugar certo para a chave** — não é storage da página: o
    `<form>` da home e do `/admin/` tem `autocomplete=username` +
    `current-password` e `<button type=submit>` para isso; nunca volte a pôr
    `autocomplete=off` no campo de chave (era o que fazia "a chave nunca ser
    lembrada"). A sessão desliza: renovação em disco + reemissão do cookie só
    em requisição de console (`auth.principal` → `SessionCookieMiddleware`),
    no máximo uma vez por dia — renovar só no disco não adianta, o navegador
    apaga o cookie no fim do Max-Age original.

15. **Ferramenta que fala com a API tem que falhar alto.** O
    `nb3-gerar-squash` usava `curl -sS` sem `--fail`: um 404 (nome de modelo
    errado) devolvia o JSON de erro com código de saída **zero**, e o script
    terminava dizendo que registrou. Dois modelos ficaram vazios assim. Use
    `--fail-with-body` no shell, ou o helper `api()` em Python. O mesmo
    regrediu no `nb3-pack-upper --attach`; `publish.publish_file()` também
    nunca levanta exceção (falha vira `status: failed`), então quem publica
    confere o status. Há teste de texto nas duas coisas
    (`tests/test_nova_temporada.py`).

16. **Em `05-ui.sh`, cada temporário pertence a uma função só** (prefixo
    `_nbu_`). Não existe `local` em sh POSIX: `nb_banner` usava a mesma
    variável de laço que `nb_fatal_screen` usava para o tempo de espera, e o
    resultado era `sleep RAM` — a tela sumia antes de alguém ler. Há teste.

17. **O alerta de dispositivo fica até alguém dispensar — e é de MUDANÇA de
    estado.** Não some quando o pendrive é removido, e a chave de máquina
    **não** dispensa alerta — adulterar o agente não pode apagar o rastro.
    Mas o que já estava conectado no boot não alarma (o agente descarta a
    fila do coldplug ao subir; não há mais "varredura de presente no boot"),
    a regra de udev só olha nós com `ID_FS_USAGE` (no nó do disco inteiro a
    label `NB3CFG` da partição ainda não estava no udev durante o boot — o
    pendrive de boot alarmava a cada ligada, e a faixa virou ruído na
    Maratona 2026), e alerta igual ainda aberto não repete (`repeated`).
    Está em `services/alerts.py`, com teste. **Exceção declarada:
    `display.multiple`** (mais monitores acesos que `MAXMONITORS`) alarma
    também no boot — a regra do boot existe por causa do pendrive de boot, e
    um segundo monitor já ligado é justamente o caso. Conta só saída
    `connected` + `enabled` (o eDP de notebook com a tampa fechada não) e
    exige duas leituras seguidas (`monitores_tick` no agente).

18. **O código de convite nunca sai para quem não é o console dono.** Ele é a
    credencial do console de sub-admin, e o `owner` gravado no `image.json` (e
    no `model.json`) é `"invite:<CÓDIGO>"`: **o `owner` cru É a credencial**.
    Por meses `GET /site-images/{img}` devolveu o `image.json` inteiro ao token
    da sede (o hotconfig lê essa rota) e o teste só conferia que não havia uma
    chave chamada `invite`. Toda rota que devolve imagem ou modelo a quem não
    é admin nem o próprio dono passa por `ownership.site_image_para` /
    `ownership.owner_publico` (`owner_kind`, `owner_label`, `owner_ref`). O
    teste (`tests/test_owner_leak.py`) confere pelo VALOR, varrendo os GET que
    o token alcança. Rota nova que devolva `owner`: passe pelo mesmo funil.

19. **O boot REGRAVA o pendrive da sede quando ele está para trás**, e por isso
    `client/stuff/25-usbupdate.sh` é o arquivo mais perigoso do projeto: errar
    ali não dá tela feia, dá pendrive que não liga mais no meio de uma prova.
    A ordem não é negociável — baixar para o disco local, **conferir o md5**, e
    só então tocar na partição (não cabem os dois pares: ~399 MB para 202 MB de
    conteúdo, então os antigos saem antes). `nutellaboot.conf` e `wifi.conf`
    são da sede e não se toca. Falha de REDE não conta como tentativa (nada foi
    tocado, e blip de rede não pode condenar máquina); falha de ESCRITA conta, e
    o marcador em `$STORAGEDIR/.usbupd-tried` é o que impede um pendrive
    protegido contra escrita de reiniciar a máquina para sempre: na segunda
    vez a máquina segue com o pendrive velho. O marcador e os arquivos baixados
    só sobrevivem ao reinício porque o `nb_usb_update` monta o disco local
    antes (`nb_find_storage`/`nb_mount_storage`, do `40-mount.sh`): quem
    montava era o `mount_layers`, que roda depois, e até 2026-10 tudo ia para a
    RAM do initrd. O laço só apareceu em VM com o pendrive em readonly; o teste
    tinha um STORAGEDIR que persistia, e agora modela a RAM e o disco. A identidade
    vem de `tools/nb3-build-initrd`, que carimba `/etc/nutellaboot-build`
    dentro do initrd e o md5 em `client/build/build.json` — o md5 sai da
    ferramenta porque o servidor tem um worker só. Initrd sem carimbo não
    confere nada. Há teste com pendrive de mentira em disco
    (`tests/test_usb_update.py`). **O par é do MODELO**: `boot_build` escolhe
    `client/builds/<nome>/` (sem ele, `client/build/`), porque o kernel tem de
    ter módulos na base, e com um par só uma base nova obrigava a frota
    inteira a trocar de kernel junto. Par nomeado ausente nunca cai no padrão
    (`BUILD unknown`): o padrão regravaria o pendrive com um kernel sem módulos
    naquela base, e a sala subiria sem som, vídeo e wifi, calada. O nome vira
    caminho numa rota que só pede a chave de boot, por isso a regex
    (`usb.NOME_BUILD_RE`). Há teste (`tests/test_kernel_por_modelo.py`).

20. **A produção não recebe edição manual.** Conserto se faz aqui, entra no
    repositório, e chega lá por `git pull` + o que o deploy manda instalar. Foi
    quebrada uma vez, com um `sed -i` no snippet do nginx direto no servidor: a
    máquina passou a ser diferente do repositório sem nada registrando a
    diferença, e o próximo reinstall apagaria a correção em silêncio. Por isso
    tudo que a produção precisa é ARQUIVO versionado (`deploy/`, `systemd/`) e
    não instrução em comentário. O procedimento está em `docs/operations.md`.

21. **O instalador apaga discos, e por isso só com prova e com o YES de quem
    está na frente.**
    `client/stuff/27-install.sh` (`nb3install=disco|lado`, posto pelo menu do
    pendrive de instalação, `nb3-genusb --installer`) é da mesma classe do
    `25-usbupdate.sh`. As regras:
    - sem a flag, não faz nada (há teste que roda o `nb_install` sem ela);
    - nunca escolhe disco removível, USB, nem aquele de onde o boot veio. No
      rig de VM o pendrive é um disco IDE comum, então o disco do boot sai
      pelo NOME (`NB_CFG_DEV` ou o UUID de `nb3cfg=`), e initrd que não diz
      de onde veio não instala;
    - empate entre discos não se decide sozinho: a tela CHOOSE lista os
      discos e quem está na frente digita o nome (a mesma leitura com prazo),
      e o YES ainda vem na tela do disco escolhido;
    - a imagem é baixada para a RAM e conferida pelo md5 ANTES de tocar no
      disco;
    - a linha `IMAGE` só leva URL que entrega os MESMOS bytes do md5. O
      `aria2c` trata as URLs da linha como cópias do mesmo arquivo e baixa um
      pedaço de cada; o pendrive vai COMPACTADO ao servidor de arquivos
      (`publish.COMPRIMIDOS`), e com o `.gz` na lista toda instalação da
      produção parou no md5 (18 a 22/10/2026). As VMs não pegaram porque o
      servidor de teste não publica. Há teste que confere os bytes de cada URL;
    - o `.gz` vem numa linha própria, `GZ <url>`, só quando a cópia de lá é
      desta construção. O instalador o tenta primeiro (download, `gunzip`,
      md5) e, com qualquer falha, apaga e baixa pela rota. Só a rota para a
      instalação: nada do servidor de arquivos pode levar à tela FAILED. Para
      testar em VM, aponte a marca de `dados/publish/<arquivo>.json` para um
      nginx sem root que sirva o `.gz` (`published_at` depois do mtime);
    - duas confirmações: a escolha no menu e o YES digitado na tela que
      mostra o disco e o que vai ser feito. A pergunta vem ANTES do download
      (o técnico responde e segue para a próxima máquina) e é a segunda
      exceção da invariante 5: uma leitura só (`nb_inst_le`), com prazo. NO,
      fim da entrada e prazo cancelam sem tocar em nada, e o que estava no
      buffer do console antes da tela é descartado;
    - `mke2fs` sempre com `-F` e a entrada vazia, porque diante de um NTFS
      velho ele pergunta;
    - o disco gravado ganha assinatura de MBR e número de série de FAT novos
      (nas duas cópias do setor de boot), ou a entrada do firmware e o
      `nb3cfg=` podem apontar para o pendrive;
    - ao lado de outro sistema nada dele muda: o menu chama o carregador da
      entrada do firmware dele (`bootmgfw.efi`, `shimx64.efi`, `grubx64.efi`),
      e a desinstalação só leva a entrada com o rótulo exato `Maratona Linux`.
      No disco inteiro saem também as entradas que apontavam para partições
      do disco apagado, reconhecidas pelo GUID (ou pela assinatura do MBR)
      lido ANTES de apagar;
    - o GRUB gravado nunca é atualizado (a autoatualização só troca kernel e
      initrd): a imagem da sede carrega `layout` no estado
      (`usb.GRUB_LAYOUT`), e a rota `/boot/v3/<sede>/install` regera as de
      desenho anterior. Por isso o que a sede muda depois vai num arquivo à
      parte, o `menu.cfg` ao lado do kernel, que o `grub.cfg` instalado lê e
      que todo boot do Maratona Linux regrava quando o valor do configureitor
      mudou (`nb_menu_boot`). O `menu.cfg` é EXECUTADO pelo GRUB: ele só leva
      valores da lista (`nb_menu_comeca`, `nb_menu_tempo`), nunca o texto do
      formulário. Na FAT do disco inteiro, monta só para leitura e grava só
      quando muda;
    - o menu instalado não tem o Remover (um aluno o escolhia sem querer). O
      disco inteiro troca o `grub.cfg` da cópia da imagem antes do `dd`
      (`nb_inst_prepara_imagem`), e sem conseguir isso não apaga o disco. O
      GRUB de BIOS do pendrive não tem `loadenv`: o menu do disco inteiro não
      usa `load_env`/`save_env`. O `grubenv` da ESP (ao lado) nasce na
      instalação com 1024 bytes, porque o `save_env` do GRUB só regrava no
      lugar;
    - o Remover do pendrive pede o YES e desfaz também a instalação ao lado
      (`nb_inst_desinstala`), mas só quando uma ESP tem a pasta
      `EFI/nutellaboot`: a entrada do firmware do disco inteiro tem o mesmo
      rótulo, e casar só pelo rótulo a apagaria. Há teste
      (`tests/test_install.py`). No disco inteiro em UEFI o pendrive pode
      abrir o menu do disco (o GRUB embutido fica com o primeiro
      `nutellaboot.conf` do `search`, na ordem dos controladores), e aí não
      há Remover nem INSTALAR: visto em VM e aceito em 19/12/2026.

## Nomenclatura

- **modelo** (`model`, `data/models/<n>/model.json`): o que se configura uma
  vez — camadas (telemetria, wifi, pacotes) e o formulário (`schema.json` com
  os cadeados por campo). Criável pela API/tela; `from`/`duplicate` copia
  camadas e formulário.
- **site-image** (`data/site-images/<id>/`): a imagem derivada de um modelo,
  uma por sala/sede, com token, chaves e configuração próprias.
- **sub-admin** (`data/owners/<slug>.json`): quem entrou por convite. O
  próprio código é a credencial de console; o registro de identidade é
  separado do convite justamente para que revogar não deixe objetos órfãos.

O nome antigo era *template*/*image*; a migração está em
`tools/nb3-migrate-names` (idempotente, com `--dry-run`).

- **camada de telemetria**: `client/telemetry/` (agente, tela de bloqueio,
  regra de udev) empacotado por `tools/nb3-camada-telemetria`, que também
  publica e registra no modelo — removendo a anterior, senão duas versões do
  agente disputam o mesmo caminho e a primeira da lista vence em silêncio.
  Use `--all-models`: o modelo de sub-admin é cópia do da temporada e leva a
  telemetria daquele dia. Citar só o modelo da temporada deixou o do Chile
  com a tela de bloqueio quebrada depois do conserto.

## Credenciais

| Prefixo | Quem usa | Onde fica |
|---|---|---|
| `nb3a_` | administração | hash em `data/keys/admin.json` |
| cookie `nb3_session` | console no navegador | `data/sessions.json` (0600, 30 dias) |
| `NB3-…` | sub-admin (o próprio convite) | claro em `data/invites.json` |
| `nb3s_` | serviços externos (MOJ, telão), com escopos; da administração ou de um sub-admin (só as imagens dele) | hash em `data/keys/services.json` |
| `nb3i_` | dono da imagem (configureitor, hotconfig) | `data/site-images/<id>/token` |
| `nb3m_` | máquina (telemetria, fila de comandos) | `data/site-images/<id>/machine.key` |
| `nb3b_` | pendrive (endpoints de boot) | `data/site-images/<id>/boot.key` |

`auth.require_console` aceita admin **ou** sub-admin; `auth.require_admin` só
o primeiro. Rota nova de console usa `require_console` + as funções de
`services/ownership.py` — não escreva a checagem de dono à mão.

## Comandos

```bash
tools/nb3-init                     # instalação nova: emite e IMPRIME a chave
tools/nb3-dev                      # servidor em 127.0.0.1:8890
.venv/bin/python -m pytest -q      # ~1620 testes, ~4 min
tools/nb3-teste-cliques            # cliques de verdade nas telas, ~3 min
tools/nb3-seed-testdata            # dados de teste (não é instalação)
tools/nb3-layer-worker --check     # confere as ferramentas rootless
tools/nb3-journal-novidades --desde "AAAA-MM-DD HH:MM"  # erros novos na frota depois de um deploy (UTC)
```

O ambiente de teste tem um nginx externo que faz proxy de
`https://nutellaboot.charge.naquadah.com.br:8443` para `localhost:8890`.

## Armadilhas já encontradas (não repita)

- `httpx.ASGITransport` **não faz streaming**: executa a aplicação até o fim
  antes de devolver. Testes de SSE precisam de um uvicorn de verdade — veja
  `tests/test_live_server.py`.
- `asyncio.Event` guardado entre requisições quebra quando o loop muda. Os
  eventos são criados dentro da requisição que espera (`notify.py`).
- Módulos ES (`import`) **não carregam por `file://`** (CORS). Os temas da
  tela de bloqueio usam script clássico (`window.NB3Lock`) de propósito.
- `set prefix=($root)` numa imagem GRUB standalone quebra o carregamento de
  módulos (eles vivem no memdisk) e o menu abre vazio, sem erro visível.
- **`tools/nb3-dev` não recarrega sozinho.** Mudou código do servidor e foi
  testar com uma ferramenta de linha de comando? Reinicie (ou use
  `tools/nb3-dev --reload`). O sintoma engana: a suíte passa (importa o código
  do disco) e o comando real se comporta como a versão antiga — foi assim que
  um `replace_role` recém-escrito foi ignorado e um modelo ficou com duas
  bases.
- No builder de camadas, a poda e o `mksquashfs` precisam rodar **dentro** do
  mesmo namespace de usuário: os arquivos do apt pertencem a subuids e não
  dão nem para apagar de fora.
- **O initrd não tem `head`, e a falta dele não aparece.** `nb_conf_value`
  terminava em `| head -n1`: o pipe morria com "head: not found" e a função
  devolvia VAZIO para tudo que vem do pendrive — `IMAGEROOT`, `NB_BOOT_KEY`,
  `NB_SERVER`. O pendrive genérico caía na tela "NO IMAGE" com o arquivo
  preenchido, e o de sede ignorava o servidor configurado, indo para o padrão
  embutido. Só apareceu num boot de verdade em qemu. Comando externo no
  caminho de boot: confira se o hook o copia (`tests/test_bootstrap_shell.py`
  roda com um PATH mínimo).
- **`copy_exec ORIGEM DIRETÓRIO` grava COM O NOME DO DIRETÓRIO** quando o
  diretório ainda não existe no initrd em construção — o initramfs-tools só
  acrescenta o nome do arquivo se o destino já for um diretório lá dentro.
  `/usr/bin` existe, então funciona; `/usr/libexec/coreutils` não existia, e a
  `libstdbuf.so` virou o ARQUIVO `/usr/libexec/coreutils`. O `stdbuf` achou
  arquivo onde esperava diretório, saiu 125 **antes de executar o aria2c**, e
  nenhuma máquina baixou mais nada. Destino sempre com o caminho completo, e
  `mkdir -p "$DESTDIR/..."` antes. O `nb3-build-initrd` agora confere a lista
  do que entrou (`lsinitramfs`) e falha alto.
- **O awk do initrd é o do busybox, e o `printf "%d"` dele é de 32 bits.** A
  camada base tem 6,1 GiB: o total da barra saía `-2147483648`. Use `%.0f` para
  qualquer contagem de bytes. O awk de desenvolvimento é de 64 bits, então o
  teste passa — o guarda que vale é o estático
  (`tests/test_download_progress.py`). Aritmética do `ash` e `test -ge` são de
  64 bits, esses não truncam.
- **Nada do caminho de boot pode depender de enfeite.** A barra de progresso
  tinha poder de veto sobre o download: com `2>&1 | awk` filtrando só as linhas
  de progresso, todo diagnóstico do aria2 (TLS, 404, DNS) e o próprio erro do
  `stdbuf` iam para o lixo. Quem filtra repassa o que não casou para
  `/dev/stderr`, e quem usa ferramenta opcional sonda antes
  (`nb_progress_probe`) e degrada em vez de falhar.
- **`nb3-qemu-shot` com 2 GB não boota**: o kernel não descompacta um initrd de
  185 MB e a tela fica parada em "Booting", sem erro. Use `--mem 4G`.
- **`configure_networking` do initramfs-tools roda na NOSSA shell e deixa
  `IP="done"`.** Ele marca isso assim que existe um `/run/net-*.conf`, e a
  chamada seguinte cai em `case ${IP} in none|done|off)` e **não roda DHCP
  nenhum**. Chamá-lo duas vezes (cabo, depois wifi) é o padrão daqui, então
  `configure_localnetwork` guarda `IP`/`IP6` na entrada e restaura antes de
  cada chamada (`nb_net_reset`). Sem isso, basta o cabo pegar um lease que não
  alcança o servidor para o wifi ficar sem endereço para sempre, calado. O
  arquivo de verdade está DENTRO do initrd construído (`scripts/functions`) —
  para lê-lo, extraia o cpio: o initrd é uma concatenação de arquivos cpio, o
  último comprimido com zstd.
- **Wifi que associa e cai em 1 s é negociação de chave, não DHCP.**
  `deauthenticating ... by local choice` quer dizer que o CLIENTE desistiu:
  senha recusada, ou AP em WPA2/WPA3 misto exigindo PMF contra um bloco só com
  `key_mgmt=WPA-PSK`. O log do `wpa_supplicant` (`-f`) morre com o initrd, por
  isso `nb_wifi_report` o leva para a tela — sem a senha.
- **`WRONG_KEY` não prova senha errada.** O supplicant carimba isso em
  QUALQUER desconexão durante o 4-way — inclusive firmware cochilando no meio
  (MediaTek mt792x, caso documentado upstream). Por isso o boot desliga o
  power-save antes de conectar, tenta o bloco mínimo quando o rico não fecha,
  e imprime o tamanho + md5 curto de cada senha para fechar a dúvida dos bytes
  sem expô-los.
- **O mac80211 pede `ccm(aes)` ao kernel POR NOME, na hora de instalar a chave
  do 4-way.** `request_module`, não dependência de símbolo: `modules.dep` não
  arrasta os templates de crypto e o `MODULES=most` não copia `kernel/crypto/`.
  O initrd saiu com TODOS os drivers de wifi e SEM o `ccm.ko` — associava, a
  chave não instalava, e o log dizia `WRONG_KEY` com a senha certa, em Intel e
  MediaTek. **Rede aberta funcionando com WPA falhando é a assinatura** (aberta
  não instala chave). O hook embarca `ccm cmac michael_mic gcm ctr`, o
  `nb3-build-initrd` recusa initrd sem eles, e `nb_wifi_crypto_check` denuncia
  initrd antigo no console. Foram TRÊS rodadas de campo caçando senha e driver.
- **O `modinfo -F firmware` declara firmware que ainda não existe, e o
  copiador cala.** O iwlwifi declara o TOPO da faixa de API
  (`...-hr-b0-100.ucode`); o linux-firmware da imagem-mestre parava na 89; o
  `dracut-install` do initramfs-tools copia só o nome LITERAL e a flag `-o`
  engole a falta. O initrd saiu com 74 MiB de firmware de rádio e zero
  arquivos da família `hr` — AX201 de campo sem wifi, com o `.ucode` certo
  parado na imagem-mestre. O driver desce a faixa de API em runtime; o
  copiador não. O hook embarca a MAIOR API existente de cada combo por glob +
  `sort -V` (nunca lista fixa de nomes), o `nb3-build-initrd` recusa initrd
  sem os canários (`so-a0-hr-b0`, `ty-a0-gf-a0`, `QuZ-a0-hr-b0`), e sem rádio
  com `wifi.conf` preenchido o boot interroga o dmesg e nomeia o firmware
  ausente na tela.
- **O padrão embutido de servidor era o host do NutellaBoot 2, e a chave de
  boot só vive na partição do pendrive.** Um SATA morrendo prendeu o
  `blkid -L NB3CFG` por 33 s, a partição não foi lida em 10 s de tentativas,
  e o boot seguiu com `IMAGEROOT` da cmdline, servidor do nb2 e chave VAZIA —
  dez tentativas de rede e uma tela `NO NETWORK` mandando procurar cabo.
  Hoje: padrão = `NB3_BASE_URL` do `systemd/nutellaboot3.service` (há teste
  cruzando os dois); `/dev/disk/by-label/NB3CFG` antes do `blkid` (o link
  nasce do evento do próprio pendrive), 20×2 s; `NB_SERVER` também na cmdline
  do GRUB (`nb3-genusb`), a chave nunca; e sem `nutellaboot.conf` ou sem
  `NB_BOOT_KEY` o boot para na tela `NO CONF` com a causa. Precedência:
  cmdline > conf > padrão, para o servidor como para a sede.
- **A chave da máquina é o MAC ESTÁVEL de `/etc/mac-icpc`, não o da
  interface de boot.** O initrd escolhe (`client/stuff/10-identidade.sh`:
  cabeada interna > wifi interna > `BOOTIF` > qualquer física, nunca USB se
  houver outra) e grava o arquivo; o agente e a tela de bloqueio o leem, com
  `BOOTIF`/detecção só de reserva para initrd antigo. Antes a mesma máquina
  bootando por cabo, wifi e USB virava três, e sem `BOOTIF` a tela nem
  consultava o `lockstate`. O `/etc/machine-id` é `md5(MAC)` e é
  **sobrescrito a cada boot de propósito** — não "corrija" para preservar o
  antigo: era o id herdado da home clonada que o MOJ viu duplicado em 62
  grupos. O user-agent tem QUATRO campos (`MLinux/<img>/<mid>/<bid>/<mac>`,
  o MAC no fim); quem lê por posição não pode assumir três. Campos novos de
  telemetria (`t_agent`, PSI, `hwinfo.mac`…) são OPCIONAIS nos dois lados: a
  frota é heterogênea e um agente antigo continua válido (invariante 10).
- **O `/run` do initrd vai inteiro para o sistema montado** (`mount -n -o
  move /run ${rootmnt}/run` no `/init` do initramfs-tools). A cópia do
  `nutellaboot.conf` em `/run/nutellaboot` chegava ao sistema da prova com a
  chave de boot em 644, ao lado do `/etc/.nb3` em 600 que existe justamente
  para ninguém lê-la; o `wifi.conf` ia junto com as senhas. O initrd apaga o
  conf assim que o lê e o stuff apaga os dois no fim (`nb3_limpa_run`, que
  cobre initrd antigo). Arquivo com segredo no initrd: `/tmp` ou apagar antes
  do fim, nunca largar em `/run`. Há teste.
- **`truncated` das séries vem de `samples.meta.json`, não do tamanho do
  arquivo.** O `append_capped` corta para a METADE do teto, então um limiar
  de "90% do teto" dizia `false` por dias com histórico comprovadamente
  descartado; e o downsample `int(i*passo)` nunca alcançava o último ponto.
  O reamostrador é `reamostrar()` (primeiro e último sempre) e a resposta
  diz o que fez (`resampled`, `native_points`, `interval_s`) — sem isso o
  MOJ concluiu que o agente mandava a cada 2 min quando era o passo do
  reamostrador.
- **`POST …/commands` sem `target` é a sala inteira**, e o `nb3-api command`
  mandou as máquinas em `macs` (campo que o servidor nunca leu) por meses:
  `command <sede> mlpoweroff <mac>` desligava a sala. O teste comparava só os
  CAMINHOS da ferramenta com o OpenAPI, nunca o corpo. Hoje o servidor recusa
  (400) corpo com `macs`/`mac`/`targets` sem `target`, a ferramenta exige
  `--all` por extenso, e `tests/test_cli_api.py` confere o EFEITO (a fila de
  cada máquina). Subcomando destrutivo novo: teste o efeito, não a rota.
- **A rota da sede inteira (`/site-images/{sede}/lock` e `/unlock`) recusa
  corpo com lista de máquinas.** A tela da frota postava ali as sedes em que
  só ALGUMAS máquinas estavam marcadas: a confirmação dizia "3 máquinas" e a
  sala inteira travava. Hoje a frota manda a lista por `/machines/{mac}/{cmd}`,
  e a rota da sede devolve 400 `no_target` para `target` diferente de `"all"`,
  `targets`, `macs`, `mac` ou `machines`. Há teste do efeito
  (`tests/test_commands.py`).
- **Remendo de pacote da base em tempo de boot confere o texto da camada
  PUBLICADA, não o histórico do git.** O `30-firewall.sh` troca o script do
  `maratona-firewall` quando reconhece o filtro defeituoso do `/etc/hosts`. O
  gatilho procurava o `egrep -v` do commit que o pacote tinha no git, e a base
  publicada vinha com a versão seguinte, escrita com `grep --invert-match`: a
  troca nunca disparou numa máquina, e o teste passava contra um script que
  não existia na base. O texto real está em `tests/fixtures/` (tirado com
  `unsquashfs -cat` da camada), o texto embutido é idêntico ao arquivo do
  pacote, e há teste de que ele não dispara o próprio gatilho.
- **Texto de fora não entra cru em `innerHTML`.** O pedido de imagem do
  formulário PÚBLICO (`wanted_name`, `contact`, `note`) era interpolado na
  tela do admin: um anônimo rodava script na sessão que gere as chaves. Nome
  de sede, time do roster, `vendor`/`detail` de alerta e o status da máquina
  são a mesma coisa. Use `esc()` de `web/common/ui.js` (ou `textContent`);
  `tests/test_web_js.py` acusa template com marcação que interpola esses
  campos sem `esc(`. Ele não enxerga template ANINHADO: confira à mão.
- O no-undef caseiro de `tests/test_web_js.py` lia a flag de regex (`/x/g`)
  como identificador; só passava onde a tela declarava um `g` por acaso.
  Hoje as flags são apagadas junto com a regex.
- **Evento se publica por `services/eventos.publicar`, e nunca segurando
  `fsdb.locked`.** Havia cinco cópias de `notify.publish(...)` +
  `webhook_push.emit(...)` nas rotas, todas supondo o event loop: de uma rota
  `def` (threadpool) o `emit` desistia calado e o `notify` mexia em
  `asyncio.Queue` fora da thread dele. O `publicar` faz o salto de volta ao
  loop. E quem segura um lock e espera o loop trava se o loop estiver esperando
  aquele lock: solte, depois publique. Os testes trocam `webhook_push.emit` por
  um espião de TRÊS posicionais, pelo atributo do módulo: não mude a
  assinatura nem importe o `emit` por nome.
- O corpo do webhook é montado UMA vez por assinante (`delivery` + `at` do
  evento) e reenviado byte a byte nas tentativas. Montar dentro do laço de
  tentativas mudaria o `at` e a assinatura, e o destinatário deduplica por
  `delivery`.
- **Formato de resposta é `server/app/schemas.py`, e NÃO é `response_model`.**
  Ligar um modelo numa rota faz o FastAPI reescrever a resposta por ele: coage
  tipos (`2.0` vira `2`), reordena chaves e engole campo desconhecido, e o
  status da máquina é JSON livre de propósito. Os esquemas são injetados no
  documento OpenAPI (`schemas.aplicar`); o fio continua sendo o dict do
  serviço. Todo modelo é aberto e todo campo opcional. Rota nova que o MOJ lê:
  acrescente em `schemas.DOCS`; `tests/test_openapi_shapes.py` valida respostas
  reais e prende o contrato.
- **Rota que cunha ou mata chave de ADMIN chama `auth.conferir_reauth`.** É o
  único ato que sobrevive à sessão que o fez: por cookie exige `current_key` (a
  MESMA chave da sessão, por id e impressão digital), por Bearer a posse já
  está provada. A recusa é 403 `reauth_required`, nunca 401 (a tela concluiria
  que a sessão morreu). A sessão de admin guarda `key_fp`: revogar uma chave
  derruba as sessões DELA, e recriar o mesmo id não revive sessão antiga.
- **`last_used` de chave nunca escreve por requisição e nunca toca o
  `admin.json`** (`services/keyusage.py`): mapa em memória, despejo 1x/min em
  `keys/last-used.json`. Um defeito ali não pode trancar a administração.
- `admin.json` e `services.json` só se escrevem por `services/keys.py` (lock,
  data, quem criou). Nome de chave de serviço repetido é 409: sobrescrever
  trocava a credencial do MOJ calado. Trocar é `rotate`.
- **Chave de serviço não baixa nada do pendrive** (`routers/usb.py`,
  `_quem_baixa`), com escopo nenhum. O `conf` e as imagens da sala levam a
  chave de boot, que abre o `stuff` (com a chave de máquina) e o `clionkey`. A
  chave do link do telão (`labs:read`) viaja na URL e baixava o `conf` de toda
  imagem do glob. Rota nova que entrega segredo de imagem por `?tk=` confere o
  `kind` antes do glob, e o SSE pede `machines:read` ou `roster:read`.
- **Chave de serviço de sub-admin: o glob vale dentro das imagens do dono,
  conferido A CADA requisição** (`auth.servico_alcanca`, um lugar só, usado por
  `Principal.can_see_image`, `auth.exigir_imagem_do_servico` e o `covers` da
  lista). Conferir o glob na criação não segura a imagem que outra pessoa cria
  depois com um nome que casa. A chave guarda `owner` (o código do convite: só
  sai como `owner_ref`/rótulo), ganha o sufixo `@<owner_ref>` no nome e vale
  enquanto o console do dono vale. A conferência do dono no `identify` não
  passa por `identify_subadmin`: o `owners.ensure` dele grava em disco, e o MOJ
  sonda o tempo todo.
- Os mapas em memória do processo (`keyusage`, `presence`, `ratelimit`) valem
  entre testes: `conftest.data_root` zera os dois primeiros; teste que mexe em
  limite de taxa chama `ratelimit.reset()`.
- **As telas são módulos ES, e o navegador guarda módulo em cache.** Depois
  de um deploy, um `app.js` novo importando um `times.js` antigo (ou um CSS
  velho) abre a tela em branco ou torta, sem erro. O nginx manda
  `Cache-Control: no-cache` para `web/` (revalida por ETag; nada trafega quando
  não mudou); `tests/test_web_ids.py` confere TODOS os `.js` de cada tela e que
  todo `import` aponta para arquivo existente. Ao testar no navegador, recarregue
  sem cache antes de concluir que o CSS está errado.
- O no-undef caseiro de `tests/test_web_js.py` não entende: método abreviado em
  objeto (`{ ack() {} }`), função usada antes da declaração (hoisting), regex
  com aspa dentro de classe (`/[",]/`), `import { a as b }`, reexportação
  (`export { x } from`) e import padrão. Escreva `const f = () => …` e
  `{ acompanhar, ack }`, declare antes de usar, importe pelo nome e monte a
  aspa com `String.fromCharCode(34)`.
- **O console tem três modos: lista, página de detalhe e diálogo.** A tela
  antiga chegou a 15 cartões numa página, 9 botões por linha de imagem, quatro
  construtores de `<dialog>` copiados um do outro, `prompt()`/`confirm()` e um
  painel pendurado no fim do `<body>`: cada remendo trazia mais um jeito. Hoje
  `<dialog>` só nasce em `web/common/dialogo.js` (`confirmar`, `formulario`,
  `mostrarSegredo`, `abrirDialogo`), handler assíncrono passa por `acao()` de
  `web/common/acao.js` (desliga o botão, mostra o erro de um jeito só) e a rota
  é o hash (`#aba/id/secao`, em `web/admin/rotas.js`). Ação nova vira seção da
  página do objeto ou um desses diálogos, nunca um cartão ou mais um botão na
  linha. Dois detalhes que custaram caro: o `<dialog>` modal fica na camada de
  cima, então `toast()` põe o aviso DENTRO do diálogo aberto (no `<body>` ele
  ficava atrás); e o segredo mostrado uma vez barra o `keydown` do Esc, porque
  o `cancel` só é cancelável depois de um gesto do usuário. O endereço da
  página de uma pessoa usa o `owner_ref`, nunca o código de convite (que é
  credencial e iria para o histórico). `tests/test_console.py` segura a porta.
- **Classe de CSS vem do CSS que a tela carrega.** O painel de camadas do
  console usava `div.detail`, que só existe no `lab.css` do laboratório: saía
  sem estilo, e cada clique empilhava mais um no fim da página. Componente
  comum mora em `web/common/style.css`; `tests/test_web_css.py` confere cada
  classe usada (no HTML e em todo o grafo de módulos) contra o CSS da tela, e
  os ganchos só de JavaScript ficam numa lista, cada um com o motivo.
- **O `attach` de uma construção vai ao modelo DELA.** O worker instala os
  pacotes por cima das camadas daquele modelo, e o estado do apt da camada só
  confere com aquela base (a tela avisa antes de pôr a camada noutro modelo
  pela rota comum de camadas). `POST /layerbuilds/{id}/attach` com `model: true`
  grava no `job.model` (posição 0, papel `extra`, `from_build`); o `attach_to`
  do pedido só vale com o corpo vazio. E `store.site_image_layers` descarta
  arquivo repetido (o primeiro vence): uma camada na imagem e no modelo não
  pode ir duas vezes ao manifest. Há teste (`tests/test_camadas_anexar.py`).
- **O formulário do modelo se lê por `store.get_schema` (`_esquema`), nunca o
  arquivo.** O `schema.json` cru não tem o campo acrescentado ao esquema padrão
  depois da criação do modelo. Três leitores crus viraram três defeitos no dia
  do `MAXMONITORS`: o "Salvar" dos cadeados recusou todo modelo (a tela devolve
  os campos que o `GET /schema` mostrou), o `schema` de `GET /models/{nome}`
  vinha sem o campo, e o modelo derivado nascia copiando a falta. Há teste que
  conta os leitores. E o servidor grava os campos novos em todos os modelos ao
  subir (`store.completar_esquemas`, no lifespan): o deploy de sempre propaga.
  A regra de formato do item (`item_pattern`, `item_reserved`) é
  `config.DITADOS_PELO_PADRAO`: vale a do padrão POR CIMA do arquivo. Com "o
  arquivo vence", afrouxar a regra do allowlist para aceitar o `_` do nome que
  o MOJ gera não chegou a nenhum modelo, porque o `completar_esquemas` já tinha
  gravado a regra antiga em todos. Texto (`label`, `help`) é do modelo: mudar
  o do padrão não chega a modelo nenhum. Texto do padrão que estava ERRADO vai
  para `default_schema.AJUDAS_ANTIGAS`, e só a cópia idêntica é trocada.
- **O padrão de senha do formulário é hash, e hash não sai pela API.** O
  `default_hash` do `ROOT_PASSWORD` é o `$6$` da senha de root da organização,
  e o `GET /config` o entregava ao token da sede, que o quebrava offline. O
  filtro (`config.esquema_publico`) mora no funil `store.get_model` e no
  `/config`; quem precisa do hash (o stuff, a validação) lê o formulário por
  `store.get_schema`. Rota nova que devolva o formulário passa pelo funil.
  `tests/test_owner_leak.py` varre as rotas de modelo do OpenAPI pelo valor.
- **`--check` que só confere `which` mente.** O worker de camadas dizia
  "pré-requisitos ok" numa máquina sem `uidmap` e com userns proibido pelo
  kernel; o job morreu com código 127 depois de baixar a base. A construção
  precisa de faixa de subuid + newuidmap + userns E mount namespace liberados
  (sysctl `kernel.apparmor_restrict_unprivileged_userns` no Ubuntu 24.04): o
  check faz um `unshare --user --map-auto --mount true` de verdade e traduz o
  stderr em providência. Pré-requisito novo de construção entra no check, não
  só na doc.
- **GApplication cujo `activate` só dispara trabalho assíncrono encerra em
  1 ms.** Sem janela e sem `hold()`, a contagem de uso é zero e `app.run()`
  volta antes de o callback rodar. A tela de bloqueio (`maratona-wait`) montava
  a janela no callback do curl do lockinfo: com `mac` vazio o caminho era
  síncrono e funcionava por acaso; o `--mac` do agente novo virou o caminho
  assíncrono e a tela morreu em toda máquina por uma semana, em silêncio,
  porque o agente nasce com stderr em /dev/null. `app.hold()` antes do
  assíncrono, `release()` no `finally`, e o que a tela imprime vai para o
  journal (`logger -t nb3-lock`). Teste com gjs de verdade em
  `tests/test_lock_screen.py`.
- **O tema da tela de bloqueio abre de `file://`, então recurso que vem no
  lockinfo vai EMBUTIDO (`data:`).** O `logo_url` era `/boot/v3/<sede>/roster/logos/<org>`:
  o WebKit o resolvia como `file:///boot/v3/...`, e a rota do logo ainda pede a
  chave de boot, que um `<img>` não manda. De agosto a novembro de 2026 nenhum
  logo apareceu, e ninguém notou até a final. A tela em campo (camada
  `telemetria-2026-09-22`) põe o `logo_url` direto no `<img>`, por isso o
  conserto é no servidor (`roster._logo_url`), sem camada nova. O lockinfo
  inteiro vai na query string do tema e é baixado por toda a sala no mesmo
  instante do bloqueio. Na final de 07/11/2026, com o logo cru embutido (até
  2 MB de lockinfo), o `curl --max-time 8` cortou o JSON em 28 máquinas e a
  tela de então NÃO abriu: gravava o texto cortado no cache antes de
  conferir, a reserva relia o cache e lançava fora de qualquer `catch`, e o
  processo ficava vivo e invisível (o `pgrep` do agente o tomava por tela
  aberta). Hoje o logo vai reduzido (`services/logo_cartao`: PNG de até
  408×256, alguns KB, Pillow e resvg-py para SVG, gerado uma vez por arquivo
  em `roster/logos-cartao/`, fora de `roster/logos/`, cuja listagem é a das
  organizações), e a tela só põe JSON válido no cache e monta a janela
  SEMPRE, vazia se for preciso (prazo `MONTA_EM`). Teste com gjs de verdade e
  curl de mentira em `tests/test_lock_screen.py`. O logo vai dentro de um
  cartão SVG branco de tamanho fixo: logo escuro sobre transparente sumia no
  fundo escuro. O cartão vai em base64, nunca `%`-codificado: o `lock.js` em
  campo decodifica a query duas vezes.
- **Espaço em disco é alerta do SERVIDOR e portão do destrave da sala.** O
  `sysdisk` do agente basta (`services/disco.py`): `disk.home_low` abaixo de
  `MIN_HOME_FREE_GB`, `disk.root_low` com a raiz em RAM abaixo de 1 GB, como
  alerta de mudança de estado (estado em `machine.json`, com folga de 1 GB).
  O destrave da SALA (`/unlock`, `cantouch` com `"all"`, frota) pula a
  máquina e a devolve em `skipped`; o destrave por MAC força. O status
  anterior à última limpeza confirmada (mais `LIMPEZA_ASSENTA_S`) não barra:
  o `cleanhomenow` volta antes de a limpeza acabar. No boot, `nb_home_check`
  mostra LOW DISK (aviso, não parada) e grava `/etc/nb3-home` com o tipo da
  home (ext4, ntfs ou ram), e `nb_prune_storage` apaga as camadas fora do
  manifest e as homes `.old`. **Home na RAM só por escolha** (`persistenthome=n`,
  a entrada "modo live" do menu): sem o parâmetro vale disco, e a home de 20G
  que não cabe para em NO HOME, nunca cai na RAM calada. O modo live fica fora
  do mínimo (`disco.home_na_ram`: `home_kind`, ou home e raiz com o mesmo
  espaço livre no agente antigo).
- **O serviço PAM `login` não é só o console de texto.** O `systemd-run
  --machine usuario@.host` (e o `machinectl shell`) abre a sessão com
  `PAMName=login`, sem terminal, e o pam_access vê como origem o nome do
  serviço, `login`. O `zera-home-icpc` da base usa esse caminho para marcar os
  atalhos de documentação da área de trabalho como confiáveis (`gio set ...
  metadata::trusted`). A regra do console (`85-console.sh`) era `-:icpc:ALL` e
  barrou isso também: de 03/12 a 12/12/2026, toda home limpa nasceu com os
  atalhos travados ("Untrusted Desktop File"), o journal só dizia `access
  denied for user icpc from login`, e o teste, que conferia o TEXTO da regra,
  passava. Hoje há `+:icpc:login` antes, e `tests/test_console_pam.py` roda a
  regra pelo pam_access de verdade (`pam_start_confdir`, sem root). Mudança em
  `client/stuff/`, camada, initrd ou base: faça as duas conferências de
  "Conferir depois de atualizar" (`docs/operations.md`), a da VM antes do
  deploy e a do `tools/nb3-journal-novidades` depois.
- **O boot nunca escreve na home do icpc** (só a marca `.clean-home`, do
  `10-home.sh`). O que a home precisa vai para o
  `${rootmnt}/etc/skel`, e a limpeza (`zera-home-icpc`, com `.clean-home`) leva
  o skel para ela com `cp --archive` e passa tudo para o icpc. A home que ficou
  de antes ganha o que mudou na próxima limpeza. O busybox do initrd não tem
  `chown`: em 19/12/2026, na VM, o chaveiro criado na home que ficou saiu de
  root, e o icpc recebia "Permission denied" em `~/.local/share/keyrings`. E a
  home é do icpc, que pode deixar symlinks lá para o initrd seguir.

## Pull requests

Todo PR segue `docs/pull-requests.md`: levantamento, revisão adversária,
decisão do mantenedor PR a PR, execução num worktree e publicação só com o OK
dele. Mesclar não é deployar.

## Estilo

Código, comentários, mensagens e documentação em **português do Brasil**.
Comentário só quando explica uma restrição que o código não mostra (por que
algo é assim), nunca narrando o que a linha faz.

**Manual e ajuda das telas.** Toda tela tem o botão "?" (`web/common/ajuda.js`),
que mostra a `<section>` do manual (`web/manual/{pt,en,es}/index.html`) cujo id
a tela pede. Tela nova, aba nova ou mudança visível de tela:
- chame `montarAjuda()` (ou ponha a aba no mapa `AJUDA` da tela) e escreva a
  seção nos três idiomas, com os mesmos ids (`tests/test_manual.py` confere);
- regere as figuras com `tools/nb3-manual-figuras` (servidor de teste com dados
  de mentira, Firefox sem tela; nenhum dado real entra numa figura). Figura
  nova é uma chamada `figura(...)` no script e um `<img>` nos três idiomas;
- o texto em inglês é STE, e nenhum idioma usa travessão.

**Documentação entra junto: documentação atrasada é bug.** O commit que muda
um comportamento leva tudo o que descreve aquele comportamento: `docs/`
(`operations.md` é o manual de operação), o `README.md`, o manual das telas
(`web/manual/`), este arquivo e a wiki das sedes (`maratona-linux.wiki`,
repositório à parte, que descreve a produção e é publicada junto com o
deploy). Antes do commit, procure nos docs cada nome que a mudança toca
(campo, rota, tela, botão, arquivo, ferramenta) e leia o trecho: texto que
ficou falso é defeito do mesmo commit. Falta também é defeito: a tabela de
campos do configureitor, a lista de telas, o runbook do dia da prova, a
tabela de testes.

**Roteiro de cliques.** `tools/nb3-teste-cliques` clica de verdade (WebDriver:
`ElementClick`, `ElementSendKeys`) nas telas, contra o servidor de mentira das
figuras, e confere cada efeito na API. Tela nova, aba nova, botão novo ou
mudança visível de tela ganham passos nele NO MESMO COMMIT, e ele roda antes do
commit (`tools/nb3-teste-cliques`, uns 3 min; `--so <nome>` para um roteiro).
`tests/test_teste_cliques.py` recusa tela de `web/` e tema da tela de bloqueio
fora do roteiro. O clique de verdade falha quando outro elemento cobre o botão,
e o `.click()` por JavaScript não: com a suíte inteira passando, foi ele que
mostrou, no modo celular, o aviso de erro cobrindo o botão Vincular, o rodapé
fixo cobrindo o último time e o lugar do time tocado antes indo para o time
escolhido depois.

**Configuração nova se confere numa VM.** Campo novo ou mudado do
configureitor, e ação nova ou mudada do hotconfig, só estão prontos depois de
vistos APLICADOS numa VM de teste: o efeito na máquina (a tela, o journal, o
arquivo), não o valor gravado no servidor. Cada opção do campo conta. O
procedimento está em `docs/operations.md`, "Conferir uma configuração numa VM".
A armadilha: depois do boot a VM não alcança o servidor de teste (o `NB_HOSTS`
só vale dentro do initrd), e a telemetria, o `lockstate` e os comandos ficam
mudos sem erro nenhum na tela. Até 12/2026 nenhum teste de VM tinha chegado à
API depois do boot, e ninguém notou.
