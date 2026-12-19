# O caminho do boot

Este documento descreve o que acontece entre ligar a máquina e ter o Maratona
Linux na tela. Vale para quem precisa entender uma falha na sala de prova e
para quem vai mexer no código do cliente.

## Visão geral

```
   ┌─────────────┐
   │  pendrive   │  partição única FAT32, label NB3CFG
   │  (NB3CFG)   │  /EFI/BOOT/BOOTX64.EFI  /vmlinuz  /initrd.img
   └──────┬──────┘  /grub.cfg  /nutellaboot.conf  /wifi.conf
          │
          ▼
   ┌─────────────┐  acha a partição pelo arquivo nutellaboot.conf
   │    GRUB     │  (não depende de número de disco) e carrega o
   │             │  grub.cfg editável da própria partição
   └──────┬──────┘
          │  linux /vmlinuz boot=nutellaboot ...
          ▼
   ┌─────────────┐
   │   kernel +  │  initramfs-tools chama o script `nutellaboot`
   │    initrd   │  porque a linha de comando tem boot=nutellaboot
   └──────┬──────┘
          │
          ▼
   ┌──────────────────────────────────────────────────────────┐
   │ BOOTSTRAP (client/initramfs-tools/scripts/nutellaboot)    │
   │                                                            │
   │  1. lê nutellaboot.conf e wifi.conf da partição NB3CFG,    │
   │     copia para a memória e desmonta: "PODE RETIRAR O       │
   │     PENDRIVE AGORA" — ou, no boot pela rede, usa o conf    │
   │     que o carregador entregou dentro do initrd             │
   │  2. sobe a rede: cabeada primeiro, wifi se preciso —       │
   │     ESPERANDO a associação de verdade                      │
   │  3. acerta o relógio (/boot/v3/time)                       │
   │  4. confere o servidor (/boot/v3/sanity → "penguin")       │
   │     com TLS validado                                       │
   │  5. baixa /boot/v3/<imagem>/stuff, autenticado com a       │
   │     chave de boot, e faz `.` nele                          │
   └──────┬───────────────────────────────────────────────────┘
          │  chama nb3_mountroot(), definido pelo stuff
          ▼
   ┌──────────────────────────────────────────────────────────┐
   │ STUFF v3 (montado pelo servidor a cada requisição)        │
   │                                                            │
   │  • checagens: virtualização, RAM mínima, factory reset     │
   │  • acha um disco local com espaço (cache e home)           │
   │  • baixa o manifest e as camadas .squash (md5 conferido)   │
   │  • monta tudo como overlayfs                               │
   │  • semeia a imagem para a rede local, se configurado       │
   │  • swap, home persistente                                  │
   │  • ~15 ajustes no sistema montado (firewall, teclado,      │
   │    fuso, autologin, wallpaper, perfis de wifi…)            │
   └──────┬───────────────────────────────────────────────────┘
          │
          ▼
   ┌─────────────┐  a rede volta para o NetworkManager;
   │   sistema   │  o agente sobe pelo rc.local e passa a
   │   pronto    │  escutar comandos do servidor
   └─────────────┘
```

No boot pela rede, as duas primeiras caixas viram o servidor PXE da sede e o
iPXE, que carrega o mesmo kernel e o mesmo initrd e põe o `nutellaboot.conf`
dentro deste — ver [Boot pela rede](#boot-pela-rede-pxe-sem-pendrive).

## Configuração: quem manda em quem

A ordem de precedência é sempre a mesma:

| Prioridade | Origem | Como se escreve |
|---|---|---|
| 1 (maior) | Linha de comando do kernel | `IMAGEROOT=26brbr NB_SERVER=https://…` no `grub.cfg` |
| 2 | `nutellaboot.conf` do pendrive — ou o que o carregador de rede entregou no initrd | `IMAGEROOT=26brbr` |
| 3 (menor) | Padrão embutido no initrd | `/etc/nutellaboot.defaults` |

A imagem pré-configurada leva `IMAGEROOT` **e** `NB_SERVER` na linha de
comando do GRUB: o GRUB lê a FAT sozinho, então os dois sobrevivem a uma
partição que o Linux não conseguiu ler. A chave de boot **nunca** vai para a
cmdline (ficaria legível em `/proc/cmdline` na máquina de prova) — ela só
existe no `nutellaboot.conf`, e por isso a partição não lida é fatal (abaixo).

O arquivo `nutellaboot.conf` aceita:

```sh
# Qual imagem esta máquina deve bootar (obrigatório).
IMAGEROOT=26brbr

# Chave de boot da imagem: autoriza este pendrive a baixar o script de boot e
# a lista de camadas. Sem ela, o servidor recusa o download.
NB_BOOT_KEY=nb3b_...

# Servidor do NutellaBoot (opcional; use para apontar a um servidor de teste).
#NB_SERVER=https://nutellaboot.mdp.naquadah.com.br

# Fixa nomes no /etc/hosts do initrd: "nome ip", uma linha por entrada.
#NB_HOSTS=nutellaboot.charge.naquadah.com.br 10.0.2.2
```

### O pendrive sai cedo

Assim que o `nutellaboot.conf` e o `wifi.conf` são copiados para a memória, o
initrd desmonta a partição e mostra na tela, em três idiomas, que **o pendrive
já pode ser retirado**. Nada mais é lido dele durante o resto do boot. Numa
sala com 60 máquinas, isso libera o pendrive para a próxima máquina em
segundos, em vez de ficar preso até o sistema subir.

### Quando a partição não aparece

Caso de campo: um disco SATA interno morrendo passou 33 s em `hard resetting
link`. O `blkid -L NB3CFG` varre todo bloco da máquina e ficou preso nele; as
5 tentativas de 2 s acabaram, a partição do pendrive não foi lida, e o boot
seguiu — com a sede vinda da cmdline do GRUB, o servidor vindo do padrão
embutido (que ainda era o host do NutellaBoot 2) e a chave de boot vazia. Dez
tentativas de rede depois, a tela `NO NETWORK` mandava a pessoa procurar cabo
e switch. Nada disso tinha a ver com rede.

Hoje a busca tenta primeiro `/dev/disk/by-label/NB3CFG`, o link que o udev
cria a partir do evento do **próprio** pendrive (sem ler nenhum outro disco;
o `60-persistent-storage.rules` e o `blkid` builtin do udev estão no initrd e
o `nb3-build-initrd` confere os dois), e só cai no `blkid -L` como reserva.
São 20 tentativas de 2 s (`NB_CFG_TRIES`/`NB_CFG_WAIT`), com `udevadm settle`
curto antes de cada uma. A mensagem distingue "a partição não apareceu em
40 s" de "achei `/dev/sdX` e não montei" de "montei e não há
`nutellaboot.conf`".

E sem `nutellaboot.conf` na RAM — ou com ele sem `NB_BOOT_KEY` — o boot **para
ali**, na tela `NO CONF`, dizendo a causa e o que fazer (recolocar o pendrive,
conferir se foi gravado com a imagem da sede, trocar o disco que está morrendo),
em vez de degradar para um servidor de outra geração e uma tela enganosa. O
mesmo par by-label/blkid vale para o `25-usbupdate.sh`, que reescreve o
pendrive e não pode escrever no disco errado.

### O pendrive se atualiza sozinho

Toda construção do initrd recebe um carimbo (`tools/nb3-build-initrd` grava
`/etc/nutellaboot-build` **dentro** do initrd e um `build.json` ao lado dos
artefatos). A máquina, já rodando, compara o seu carimbo com o que o servidor
diz em `/boot/v3/<sede>/usb` — e, se estiver para trás:

1. baixa o kernel e o initrd novos para o **disco local** e confere o md5;
2. só então monta a partição do pendrive, apaga os antigos e grava os novos
   (não cabem os dois pares: são ~399 MB de partição para 202 MB de conteúdo);
3. reinicia.

O `nutellaboot.conf` e o `wifi.conf` **não são tocados** — são da sede.

Se o pendrive já tiver sido retirado, a máquina para com uma tela dizendo para
recolocá-lo e ligar de novo. Se a gravação falhar (pendrive protegido contra
escrita), ela **não tenta de novo para aquela versão**: um marcador no disco
local impede o reinício em laço. Falha de rede não conta como tentativa — nada
foi tocado, e o boot segue com o initrd velho.

Para desligar num dia de aperto: `nousbupdate=y` na linha de comando do kernel.
No boot pela rede não há o que regravar: a máquina só avisa (abaixo).

> Consequência de reconstruir o initrd: **todos os pendrives em campo vão se
> atualizar no próximo boot**. Cada máquina baixa ~200 MB a mais uma vez e
> reinicia. Não é o que se faz na véspera da prova.

O par que a rota anuncia é o do **modelo da sede**: o `boot_build` do modelo
escolhe `client/builds/<nome>/`, e sem ele vale `client/build/`. Gerar um par
com nome (`nb3-build-initrd --name`) só regrava o pendrive das sedes dos
modelos que o escolheram. Um pendrive gravado com o padrão que boota numa sede
de outro par se regrava no primeiro boot, e por isso o mesmo pendrive continua
servindo para qualquer sede. Par nomeado que não existe no servidor responde
`BUILD unknown`: a máquina não regrava nada, e nunca recebe o padrão no lugar.

### Por que existe um pendrive genérico

No NutellaBoot 2, cada sede tinha a sua imagem de pendrive de 400 MB, e a
**única** diferença entre elas era o texto `IMAGEROOT=` na linha de comando do
GRUB. Eram ~45 imagens idênticas de 400 MB para trocar uma palavra.

Aqui a partição é FAT32 e monta em qualquer computador: Windows, macOS, Linux.
Trocar a sede de um pendrive é abrir o `nutellaboot.conf` no bloco de notas e
salvar. Grave a mesma imagem em todos os pendrives e edite um arquivo de texto
em cada um — ou grave já com `--imageroot`, se preferir fixar.

O `NB_HOSTS` merece atenção: ele escreve linhas no `/etc/hosts` do initrd. Isso
resolve o nome sem mexer em DNS **e sem abrir mão da validação do
certificado**, porque o nome continua sendo o mesmo — muda só o endereço. É o
que permite testar em máquina virtual (onde o hospedeiro é sempre `10.0.2.2`) e
apontar para um espelho local durante a prova.

## Boot pela rede (PXE), sem pendrive

Sala que já tem DHCP + iPXE (como muitas faziam no NutellaBoot 2) boota o mesmo
kernel e o mesmo initrd pela rede. O que o pendrive fazia — dizer a sede, a
chave de boot e o servidor — o carregador faz entregando o `nutellaboot.conf`
como um arquivo a mais **dentro do initrd**, em `/nutellaboot.conf`:

```
#!ipxe
dhcp
kernel vmlinuz boot=nutellaboot noresume pcie_aspm=off net.ifnames=0 persistenthome=y
initrd initrd.img
initrd nutellaboot.conf /nutellaboot.conf
boot
```

O segundo argumento do `initrd` é o que faz o iPXE embrulhar o arquivo num cpio
com esse nome. Sem ele, o kernel recebe texto onde espera um cpio, e o arquivo
não aparece. Vale em BIOS e em UEFI: em UEFI o iPXE entrega os initrds pelo
LoadFile2, e o kernel de hoje dispensa `initrd=` na linha de comando. Os dois
caminhos foram bootados em qemu, com a ROM iPXE do qemu e com o `snponly.efi`
oficial encadeado pelo PXE do OVMF.

Outro carregador serve se souber carregar dois initrds. O conf vira cpio com

```
echo nutellaboot.conf | cpio -o -H newc > nutellaboot.cpio
```

e entra como segundo initrd (no PXELINUX, `initrd=initrd.img,nutellaboot.cpio`).

Com o arquivo lá:

- o initrd **não procura a partição NB3CFG**. Eram 40 s por máquina e, no fim,
  a tela `NO CONF` — o que a primeira sede a tentar o iPXE encontrou;
- a precedência não muda: `IMAGEROOT` e `NB_SERVER` na linha do kernel vencem o
  arquivo;
- arquivo vazio para na tela `NO CONF` com a causa, sem os 40 s;
- o stuff **não regrava pendrive nenhum** (`25-usbupdate.sh`): kernel e initrd
  são do servidor de boot da sede, e só quem cuida dele pode trocá-los. Quando
  a construção do servidor muda, o boot avisa (`the network boot files are out
  of date`) e segue. Um pendrive NB3CFG espetado por acaso também não é tocado:
  não foi dele que a máquina bootou.

Quem diz que o boot foi pela rede é a existência do arquivo, nunca a linha de
comando — um `NB_NETBOOT=1` ali desligaria a regravação do pendrive em
silêncio, e por isso o initrd zera a variável antes de olhar.

A chave de boot continua fora da linha de comando. No netboot ela mora num
arquivo do servidor PXE da sede: é a mesma proteção do pendrive largado na
mesa, e vale a mesma regra — rotacionar a chave exige trocar o arquivo lá.

Os três arquivos:

| Arquivo | De onde vem |
|---|---|
| `vmlinuz`, `initrd.img` | os do par do modelo da sede (`client/build/` ou `client/builds/<nome>/`), os mesmos do pendrive. A sede baixa com a chave de boot: `curl -fO -H "X-NB-Boot-Key: nb3b_…" https://<servidor>/boot/v3/<sede>/usbfile/initrd.img` (idem `vmlinuz`) |
| `nutellaboot.conf` | o mesmo que o console entrega para o pendrive; o `set` na frente das linhas não atrapalha |

Reconstruir o initrd (`nb3-build-initrd`) deixa as sedes de netboot para trás
até elas copiarem os arquivos novos. Nada quebra — o stuff aceita initrd
antigo —, mas uma troca de **kernel** na camada base exige o `vmlinuz` novo lá
também: os módulos do sistema montado são os do kernel da base.

## Instalado no disco, sem pendrive

O sistema já mora no disco: camadas, home e swap ficam em `nutellaboot/`, numa
partição ext4 ou NTFS da própria máquina. O pendrive só leva o **boot**: GRUB,
kernel, initrd e `nutellaboot.conf`. Instalar é levar esses quatro para o
disco. Quem faz é o pendrive de instalação (`nb3-genusb --installer`, ou o
botão no console), que é o pendrive da sede com duas entradas a mais no menu.
O padrão do menu continua sendo o boot normal.

| Entrada | Linha do kernel | O que acontece |
|---|---|---|
| INSTALAR no disco inteiro | `nb3install=disco` | apaga o disco e o transforma num pendrive |
| INSTALAR ao lado do Windows ou Linux | `nb3install=lado` | só no UEFI; nenhuma partição muda |

A lógica está em `client/stuff/27-install.sh`, que roda dentro do
`nb3_mountroot` depois das checagens de VM e de RAM. Sem a flag, ela não faz
nada. Os dados vêm do **servidor**, e não do pendrive:
`/boot/v3/<sede>/install` aponta a imagem do pendrive da sede, a mesma do
console, com o par do modelo. A imagem é baixada para a RAM e conferida pelo
md5 antes de qualquer gravação. Ela vem primeiro do servidor de arquivos, onde
o pendrive mora compactado (`.img.gz`, na linha `GZ`): o instalador a baixa, a
descompacta e confere o md5. Qualquer falha ali apaga o que veio e baixa pela
rota `installfile` do próprio servidor (linha `IMAGE`), e só essa pode parar a
instalação. O `.gz` não pode ir na linha `IMAGE`: o `aria2c` trata as URLs de
uma linha como cópias do mesmo arquivo e baixa um pedaço de cada, e com o
`.gz` nela toda instalação parou no md5 (18 a 22/10/2026). Se o md5 da rota
não confere, a tela mostra o tamanho e o md5 que chegaram, de qual servidor, ao
lado dos esperados. Por isso o pendrive pode sair na faixa de
sempre, e uma sede com iPXE instala com uma entrada a mais no menu dela, sem
pendrive nenhum. Imagem que ainda não existe, que está desatualizada ou que é
de antes do instalador é gerada ali mesmo: a rota responde `WAIT` até ela
ficar pronta, e o instalador pergunta de novo a cada 10 s.

### Disco inteiro

```
setor 0        MBR: código do GRUB (BIOS) e tabela
1 MiB          p1  FAT32 "NB3CFG", tipo EF   = a imagem do pendrive da sede (400 MB)
p1 + 400 MB    p2  ext4 "NB3DATA"           = nutellaboot/ (camadas, home)
fim - 4 GB     p3  swap "NB3SWAP"
```

1. **Escolha do disco.** O instalador escolhe um disco interno: SSD/NVMe
   antes de HD. Nunca escolhe disco USB, removível ou aquele de onde o boot
   veio. Com dois do mesmo tipo, não decide sozinho: a tela CHOOSE lista os
   discos, com o que há em cada um, e o técnico digita o nome. É a mesma
   leitura com prazo da confirmação, e o YES ainda vem na tela seguinte.
   `nb3disk=NOME` na linha do kernel escolhe direto; um nome que não serve
   leva à mesma tela.
2. **Confirmação.** Uma tela mostra o disco (modelo, tamanho, o que existe
   nele) e o que fica no lugar: os tamanhos da partição de boot, do sistema e
   do swap, e a entrada do firmware. Só a palavra YES, digitada, instala. NO
   cancela, e a tela seguinte lista os discos para o `nb3disk=`. Sem resposta
   em 10 min (`NB_INST_ASK_WAIT`), nada muda e a máquina reinicia: é a segunda
   exceção da invariante 5. A pergunta vem antes do download. Até ali o
   servidor só disse o tamanho da imagem, e o técnico responde e segue para a
   próxima máquina.
3. **Gravação.** Antes do `dd`, o instalador troca o `grub.cfg` da cópia da
   imagem na RAM pelo menu do disco instalado (sem o Remover) e grava ali o
   `wifi.conf` da sede e o `menu.cfg`. Se não consegue, para antes de apagar.
   A imagem vai para o começo do disco com `dd`, e o GPT
   reserva que o Windows deixou no fim é apagado. Depois, o instalador:
   - sorteia de novo a assinatura do MBR e o número de série da FAT (nas
     duas cópias do setor de boot), porque o disco não pode ficar com a
     identidade do pendrive;
   - acrescenta p2 e p3 à tabela com `sfdisk --append`;
   - formata a ext4 pelo deslocamento no disco inteiro, e o swap por um loop
     sobre o pedaço dele. Assim nada depende de o kernel reler a tabela.
4. **Firmware e reinício.** Em UEFI, a entrada "Maratona Linux" vai para o
   firmware em primeiro lugar. Saem as entradas que apontavam para partições
   do disco apagado (o Windows Boot Manager, o ubuntu), que não bootam mais
   nada. Elas são reconhecidas pelo GUID da partição, ou pela assinatura do
   MBR, lidos antes de apagar; as de outros discos ficam. A máquina reinicia,
   e o primeiro boot pelo disco já confere a instalação.

Daí em diante o boot do disco é o do pendrive. O initrd acha a NB3CFG (agora
num disco interno, e por isso não mostra a faixa "pode retirar"). A
autoatualização regrava o par nela. O swap usa a partição com o nosso rótulo,
e nunca a de outro sistema, que pode guardar a hibernação dele. O factory
reset (pelo pendrive) apaga o sistema baixado e mantém a partição de boot. O
menu tem o Maratona Linux e o submenu das opções avançadas; o GRUB de BIOS não
tem o `loadenv`, por isso ali não há "o último escolhido". O tamanho do swap
muda com `nb3swap=<GB>` na linha do kernel (0 é sem swap). O MBR limita a
instalação aos primeiros 2 TiB do disco.

### Ao lado do Windows ou de outro Linux (só UEFI)

- **Partições:** nenhuma muda. O sistema usa a partição que o boot de sempre
  escolheria, a NTFS ou ext4 com 30 GB livres, e a ext4 vem antes. Numa
  máquina com Windows e Linux, os 30 GB ficam na partição do Linux. Raiz em
  btrfs (o padrão do Fedora), criptografada (LUKS) ou em XFS não serve: sem
  outra partição, o instalador para na tela NO DISK sem mexer em nada, e só
  o disco inteiro resolve.
- **Confirmação:** a tela mostra a ESP e a partição do sistema (o disco, o
  tamanho e o espaço livre de cada uma) e o que vai para cada uma. Só o YES
  digitado instala, como no disco inteiro, e antes do download.
- **Na ESP**, em `\EFI\nutellaboot\`, ficam o GRUB, o `grub.cfg` e os
  arquivos que o GRUB entrega ao initrd. A ESP não tem letra no Windows,
  então a chave de boot não fica em `C:\`.
- **Kernel e initrd** ficam em `nutellaboot/boot/`, na partição do sistema. A
  ESP do Windows costuma ter 100 MB e não cabe o par. O instalador confere o
  espaço livre para o GRUB (~13 MB) antes de gravar.
- **Os arquivos entregues ao initrd** (o `nutellaboot.conf`, o `wifi.conf` e
  o marcador `nb3-disco`) vão num cpio, o `nb3conf.cpio` que o instalador
  grava na ESP. O GRUB o passa como segundo initrd, e os três aparecem na
  raiz, como o conf do iPXE. O `newc:` do GRUB faria isso sem o cpio, mas o
  carregador EFI do GRUB do Fedora não o conhece (visto em VM). O marcador
  liga o `NB_DISKBOOT`, e o `NB_NETBOOT` continua sendo só do boot pela rede.
  Quem diz isso é o arquivo, nunca a linha de comando (invariante 9). Trocar
  a chave de boot exige instalar de novo, como exige regravar o pendrive.
- **Autoatualização:** com `NB_DISKBOOT` ela troca o par em
  `nutellaboot/boot/` por `mv`, no mesmo disco onde o conferiu.
- **Menu:** primeiro o "Maratona Linux", depois o "Windows" (o
  `bootmgfw.efi`) e um item para cada Linux da ESP, com o nome da pasta dele
  (`EFI/ubuntu`). O item chama o mesmo arquivo que a entrada do firmware da
  distribuição: o `shimx64.efi`, ou o `grubx64.efi` (no openSUSE
  `shim.efi`/`grub.efi`; o `systemd-bootx64.efi`). Pasta sem carregador
  conhecido fica de fora, e o sistema dela continua no menu de boot do
  firmware. Por último, o submenu "opções avançadas" (limpar a home, modo
  live). Não há o Remover. Cada entrada tem um id (`maratona`, `windows`,
  `os-<pasta>`), e o padrão é escolhido pelo id:
  - o `grub.cfg` põe o valor da instalação e lê por cima o
    `nutellaboot/boot/menu.cfg` (`nb3_comeca` e `timeout`), que o boot do
    Maratona Linux regrava quando o configureitor mudou;
  - "o último escolhido" lê `saved_entry` do `\EFI\nutellaboot\grubenv`, e
    cada entrada o grava (`save_env`) antes de começar o sistema;
  - o `next_entry=maratona` que a instalação deixa no `grubenv` faz o primeiro
    boot ser o do Maratona Linux, uma vez só;
  - o `grubenv` nasce na instalação com 1024 bytes: o `save_env` do GRUB só
    regrava um arquivo que já existe, no lugar. Sem ele (ESP cheia), o menu
    funciona e só o "último escolhido" deixa de lembrar.
- **Remover o NutellaBoot** (pelo pendrive, com o YES): desfaz tudo: a entrada
  do firmware, `\EFI\nutellaboot\` e `nutellaboot/`. O sistema que era o
  padrão antes volta a ser, exatamente como estava. A ESP e a entrada saem
  também pelo pendrive (até 12/2026 ficavam). Pelo pendrive, a entrada só sai
  quando uma ESP tem a pasta `EFI/nutellaboot`: a do disco inteiro tem o mesmo
  rótulo e fica.
- **O que os outros sistemas impõem:**
  - o Secure Boot tem de estar desligado, como no pendrive;
  - com BitLocker, mudar a cadeia de boot faz o Windows pedir a chave de
    recuperação;
  - uma atualização do Windows pode pôr o Windows de volta em primeiro na
    ordem do firmware. A do GRUB do Ubuntu e do Debian também (o
    `grub-install` se põe em primeiro); a do Fedora não. Rodar o instalador
    de novo corrige, sem apagar nada.
- **BIOS legado:** não instala ao lado; seria reescrever o MBR do outro
  sistema.

### Um GRUB só, e a partição de onde ele bootou

O `BOOTX64.EFI` (e o `core.img` do BIOS) que o `nb3-genusb` gera serve aos
três lugares, e procura nesta ordem:
1. o `nutellaboot.conf` na raiz de uma partição (o pendrive, ou a p1 do disco
   inteiro);
2. o rótulo `NB3CFG`;
3. o menu na pasta `EFI/nutellaboot` da ESP (ao lado de outro sistema).

Nada disso usa o `$cmdpath`, porque numa imagem standalone ele chega vazio
(visto em VM).

Com o pendrive espetado numa máquina já instalada existem duas NB3CFG, e o
GRUB fica com a que achar primeiro. O `grub.cfg` dela passa o UUID da
partição em `nb3cfg=`, então tudo fica na mesma partição:
- o initrd lê o conf da que tem esse UUID (nas primeiras tentativas só ela
  vale);
- a autoatualização regrava a mesma partição (`NB_CFG_DEV`).

O GRUB e o `grub.cfg` gravados nunca são atualizados (a autoatualização só
troca kernel e initrd). Por isso a imagem da sede guarda a versão do desenho
(`layout` no estado), e a rota do instalador regera as anteriores. O que a
sede muda depois de instalado vai no `menu.cfg`, um arquivo à parte que o
`grub.cfg` lê.

### Factory reset

A entrada "Remover o NutellaBoot deste computador" do pendrive põe
`factoryreset=y`. Antes de procurar o que apagar, o `30-storage.sh` monta
só para leitura cada partição NTFS ou ext4 e mostra a tela `REMOVE?`: as
pastas `nutellaboot/`, as ESPs com `EFI/nutellaboot` e a entrada do firmware.
Só o YES digitado remove; é a mesma pergunta do instalador
(`nb_inst_pergunta`), a terceira exceção da invariante 5. `NO`, fim da
entrada e o prazo de 10 min reiniciam sem tocar em nada. Sem nada achado, a
tela `NOTHING` reinicia.

Num computador instalado no disco inteiro, o pendrive nem sempre mostra a
entrada: o GRUB embutido abre o primeiro `nutellaboot.conf` que o `search`
acha, e a partição de boot do disco tem um. Em UEFI a ordem é a dos
controladores, não a do dispositivo do boot (em VM, disco IDE ganhou do USB, e
o USB ganhou do NVMe); no BIOS o disco do boot é o `hd0` e o pendrive ganha.
Com o menu do disco, que não tem o Remover, não há remoção pelo menu
(decidido em 19/12/2026). As entradas INSTALAR do pendrive de instalação têm a
mesma limitação desde 10/2026.

## Wifi

O arquivo `wifi.conf`, na mesma partição, tem uma rede por linha com campos
separados por **TAB**:

```
ssid <TAB> senha <TAB> [hidden]
```

```
ICPC-BR	senha-da-rede-da-maratona
ICPC-BR-EMG
minha-rede-oculta	senha123	hidden
```

Rede aberta: deixe só o nome na linha. Rede oculta: escreva `hidden` no
terceiro campo — vira `scan_ssid=1`, sem o qual a rede não é encontrada. A
senha do WPA tem de 8 a 63 caracteres, ou 64 hexadecimais para a chave já
derivada (`wpa_passphrase` mostra); fora disso o boot avisa e pula a rede.

Este arquivo alimenta **duas** coisas, a partir de uma fonte só:

1. o `wpa_supplicant.conf` que o initrd gera para conectar antes de baixar o
   sistema (`nb_write_wpaconf`);
2. os perfis `.nmconnection` do NetworkManager no sistema já montado
   (`nb3_post_nm_wifi`, módulo `80-nm-wifi.sh`).

No NutellaBoot 2 eram duas bases de credenciais mantidas à mão: o
`wpa_supplicant.conf` embutido no initrd e a camada `wifis.squash` com os
perfis do NetworkManager. Trocar a senha da rede exigia lembrar das duas — e
regravar o initrd.

**A camada `wifis.squash` saiu dos modelos em agosto de 2026.** Ela tinha 4 kB
e três redes fixas (`ICPC-BR`, `ICPC-BR-EMG`, `inverno`) que não têm relação
com a rede de cada sede — nenhum firmware, nenhum driver, só três perfis.

A consequência, que é preciso dizer em voz alta: **wifi agora existe apenas se
a sede preencher o `wifi.conf` do pendrive**, e isso vale também para o sistema
já rodando, não só para o boot. Quem conectava em `ICPC-BR` porque a camada
trazia o perfil deixa de conectar até pôr a rede no arquivo.

O papel `wifi` continua existindo em `layer_roles.PAPEIS`: quem quiser mesmo
despachar perfis numa camada pode. O que saiu foi a camada deste modelo, não a
possibilidade.

### A espera de associação

`configure_wifi()` não dá um `sleep` e torce. Ele sobe o `wpa_supplicant` e
consulta o `wpa_cli` em laço até ver `wpa_state=COMPLETED`, com teto de 30
segundos (`NB_WIFI_TIMEOUT`). Só então o DHCP roda.

O NutellaBoot 2 dava um `sleep 3` cego — tempo insuficiente para o handshake
WPA2 seguido de DHCP. Mas o problema maior era outro: **o wifi nunca era
sequer tentado**. O initrd trazia `wpa_supplicant` e os drivers, e o
`stuff` servido pelo servidor sobrescrevia `configure_localnetwork()` sem
chamar `configure_wifi()`. A função existia e nunca era executada. (E "todo o
firmware" nunca foi verdade — ver "O firmware do rádio viaja junto", abaixo.)

No v3 a rede pertence **exclusivamente ao bootstrap**. O `stuff` recebe a rede
pronta e não pode redefinir essas funções — há um teste automatizado
(`test_stuff_does_not_redefine_network_functions`) que falha se alguém
declarar `configure_localnetwork`, `configure_wifi` ou `nb_write_wpaconf`
dentro de `client/stuff/`.

A ordem prática de `configure_localnetwork()` é: tenta a rede cabeada, checa se
o servidor responde; se não, tenta o wifi e checa de novo. Até 10 rodadas
(`NB_NET_TRIES`); esgotadas, a máquina avisa e reinicia — nunca fica parada
esperando alguém.

**Sem carrier na porta cabeada, o rádio vem primeiro.** O `dhcpcd` do
initramfs-tools tenta em quatro rodadas de 30, 60, 90 e 120 s: são cinco
minutos antes de o `wpa_supplicant` sequer subir, e foi o que uma sala mediu no
console. Se nenhuma interface cabeada reporta carrier e o `wifi.conf` tem
redes, o wifi é tentado antes. Placa que não reporta carrier continua no
caminho cabeado — só quem responde `0` explicitamente é considerada sem link.

O carrier não se lê no instante em que o link sobe: a autonegociação gigabit
leva de 1 a 3 s, e a placa responde `0` nesse meio-tempo, com cabo perfeito.
Por isso, só com `wifi.conf` preenchido, a primeira rodada sobe todas as
cabeadas e espera até `NB_CARRIER_WAIT` segundos (15) por um carrier; as
rodadas seguintes leem na hora. Máquina sem placa cabeada não espera. O boot
diz o que cada placa respondeu: `using the wired path: eth0=1`, ou
`no cable detected (after 15s: eth0=0); trying wifi first`.

### O arquivo é limpo uma vez, na entrada

O `wifi.conf` é digitado à mão pela sede, no computador que ela tiver. O initrd
**normaliza a cópia que vai para a RAM** (`nb_wifi_normalize`): tira o CR do
fim de linha do Windows, o BOM e os espaços das pontas de cada campo, e grava
os três campos separados por um TAB. O arquivo do pendrive não é tocado.

A limpeza é feita aqui, e não em cada consumidor, porque são dois — este script
e o `80-nm-wifi.sh` do NetworkManager — e duas limpezas seriam duas verdades
sobre o mesmo arquivo. Um `\r` grudado na senha faz o handshake falhar com a
senha certa digitada, e nada na tela diz isso.

Linha sem TAB é **avisada, não adivinhada**: cortar no espaço quebraria quem
tem SSID com espaço ("sala de aula"), que é legítimo.

### WPA2, WPA2+PMF e WPA3

O bloco gerado declara `key_mgmt=WPA-PSK WPA-PSK-SHA256 SAE` com
`ieee80211w=1`. Roteador atual costuma vir em modo WPA2/WPA3 misto, que **exige
proteção de quadro de gerência**; um cliente que só oferece `WPA-PSK` associa e
se desconecta sozinho um segundo depois — no console aparece `associated`
seguido de `deauthenticating ... by local choice`, nas duas bandas do mesmo
roteador, e mais nada. O `ieee80211w=1` é opcional, não obrigatório: AP velho
sem PMF continua conectando.

Um `wpa_supplicant` compilado sem SAE rejeita o **arquivo inteiro**, não a
linha. Por isso `configure_wifi` tem um caminho de volta: se ele não subir,
regrava em modo básico (`nb_write_wpaconf basico`, só `WPA-PSK`) e tenta mais
uma vez — uma, não em laço.

Senha fora de 8..63 caracteres é avisada e a rede é pulada. O wpa_supplicant
descartaria o bloco em silêncio, e o sintoma seria "não associou". Chave já
derivada (64 hexadecimais) vai sem aspas, que é como ele a distingue de uma
senha de 64 caracteres.

### A crypto do kernel viaja junto

O 4-way handshake termina com o kernel instalando a chave da sessão, e o
mac80211 pede `ccm(aes)` por `request_module` NESSA HORA — mesmo com crypto em
hardware. `ccm`, `cmac` e `michael_mic` são templates carregados por nome:
nenhuma dependência de símbolo os arrasta para o initrd, e o `MODULES=most` do
initramfs-tools não copia `kernel/crypto/`. O initrd bootava, associava, e a
chave não instalava: o supplicant desistia com `WRONG_KEY` — senha certa, em
Intel e MediaTek igualmente, com rede ABERTA funcionando (não instala chave).
Três rodadas de campo caçaram senha e driver antes disto.

Hoje o hook os embarca (`manual_add_modules ccm cmac michael_mic gcm ctr`), o
`nb3-build-initrd` recusa initrd sem eles (aceitando builtin), e o
`configure_wifi` os carrega antes de conectar — se o `modprobe ccm` falhar
(initrd antigo), o console avisa na hora, com o rebuild como ação.

### O firmware do rádio viaja junto

A mesma classe de silêncio, pela porta do firmware. O copiador do
initramfs-tools (`dracut-install`, acionado pelo `copy_modules_dir`) lê o
`modinfo -F firmware` de cada módulo e copia **o nome literal** — e o
`iwlwifi.ko` declara o TOPO da faixa de API que ele aceita (ex.:
`iwlwifi-so-a0-hr-b0-100.ucode`), uma versão que o linux-firmware da
imagem-mestre ainda nem publica (o topo real era 89). O nome não casa com
arquivo nenhum, nada é copiado, e a flag `-o` (optional) engole o aviso. Em
runtime o driver desce a faixa de API até achar — mas dentro de um initrd
onde não há nada para achar. Resultado de campo: um AX201 detectado, pedindo
`iwlwifi-so-a0-hr-b0-89.ucode` (que EXISTIA na imagem-mestre), num initrd com
74 MiB de firmware de rádio e **zero** arquivos da família `hr`.

Hoje o hook embarca, para cada combo do iwlwifi (o prefixo antes de
`-<API>.ucode`), o arquivo de **maior API que existe no disco** — glob +
`sort -V`, sem lista fixa de nomes, imune ao descompasso entre kernel e
linux-firmware — e todos os `.pnvm` (tabelas de potência, ~0,13 MiB). O
`nb3-build-initrd` recusa initrd sem os três combos que mordem em campo
(`so-a0-hr-b0` = AX201, `ty-a0-gf-a0` = AX210, `QuZ-a0-hr-b0` = AX201 em
Comet Lake). E como sem `.ucode` a interface nem chega a existir — nenhum
relatório de wifi rodava, a máquina caía na tela genérica de rede mandando
conferir o cabo —, o `configure_wifi` agora interroga o dmesg quando não
acha rádio com `wifi.conf` preenchido: `no suitable firmware found` vira a
mensagem "the boot image is missing firmware for this wifi card", que aponta
a organização, não a sede. Os demais firmwares de rádio (MediaTek, Realtek,
Broadcom, Atheros) não têm número de API no nome e sempre entraram pelo
mecanismo normal.

### Power-save desligado, de propósito

Antes de conectar, o boot desliga o power-save do rádio (`iw ... set
power_save off` e o runtime-PM via sysfs). Não é otimização: a família
MediaTek mt792x tem histórico documentado de firmware cochilando no meio da
troca de chaves — o AP reenvia, o cliente desiste, e o log mostra `WRONG_KEY`
com a senha certa, em qualquer rede. Upstream chegou a desligar o power-save
por padrão no mt7921. Nos demais chips o efeito é nulo; a economia de energia
volta quando o sistema montado assume a rede.

Pela mesma família de tropeços, um handshake que não fecha com o bloco
WPA3-capaz ganha UMA segunda tentativa com o bloco mínimo (`WPA-PSK` puro, sem
PMF) — pelo mesmo supplicant, via `reconfigure`. O relatório diz em qual modo
conectou ou falhou, e essa diferença é ela mesma um diagnóstico.

### Quando não conecta, a tela diz por quê

O log do `wpa_supplicant` vai para um arquivo (`-f`) e morre com o initrd: o
console mostrava a associação e a queda, e isso não distingue senha errada de
PMF exigido pelo AP. `nb_wifi_report` lê esse log, o `wpa_cli status` e o
`scan_results` e escreve na tela o estado, as linhas que importam, os SSIDs
pedidos — com o tamanho e a impressão digital (md5 curto) de cada senha, nunca
a senha — os que aparecem no ar, e as últimas linhas do dmesg do driver, para
a foto dizer qual rádio e qual firmware. Daí sai a tela `NO WIFI`, com o motivo
já traduzido em ação: senha recusada, PMF/WPA3, nome não encontrado no ar,
associado sem DHCP, crypto do kernel ausente ou firmware do rádio ausente no
initrd (estes dois vencem os diagnósticos de senha: com eles presentes,
nenhuma senha do mundo conectaria). `WRONG_KEY` não prova senha errada — é o carimbo de
qualquer desconexão no meio do 4-way. Com `nbwifidebug=y` na linha do kernel,
o supplicant roda em `-dd` e o fim do log sai no console.

## TLS: validação de verdade

O hook do initrd copia o **bundle completo de CAs do sistema** para dentro da
imagem (`/etc/ssl/certs/ca-certificates.crt`), e todo download de conteúdo
valida o certificado: `wget.good --ca-certificate=...` no bootstrap e
`aria2c --check-certificate=true --ca-certificate=...` no stuff.

O NutellaBoot 2 embutia um certificado só, dentro do próprio script, e depois
passava `--check-certificate=false` em **todos** os downloads — era impossível
saber se o sistema baixado vinha de onde deveria.

### O relógio vem antes do certificado

Certificado é validado contra a data do sistema. Máquina de laboratório com
bateria de RTC velha acorda em 1970 ou em 2035, e aí **qualquer** certificado
parece inválido. Por isso o passo 3 existe: `/boot/v3/time` devolve a hora do
servidor em texto puro, e é o **único** ponto que não valida certificado —
justamente porque existe para tornar a validação possível logo em seguida. O
ajuste só acontece se o desvio passar de 60 segundos.

O acerto roda **dentro do laço da rede, antes de cada teste com certificado**
(`nb_synctime quick` e depois `nb_online`). Até 11/2026 ele rodava só depois
do primeiro `nb_online` bem-sucedido, que com a data no passado nunca vinha:
a máquina terminava em NO NETWORK, ou em NO WIFI culpando o DHCP, e a sala ia
procurar cabo. Hoje:

- a resposta do `/time` só vale se for um número de 10 dígitos não anterior à
  data do carimbo do initrd (`/etc/nutellaboot-build`): sem TLS, uma página de
  portal cativo com dígitos não pode virar relógio;
- relógio antes da data do initrd é certamente errado. Se a rede não veio
  assim, a tela é **CLOCK** (acertar a data na BIOS, trocar a bateria do
  CMOS), não NO NETWORK;
- com o relógio em dia, endereço na mão e o certificado recusado (código 5 do
  wget), a tela é NO SERVER com esse motivo;
- o RTC não é gravado (`hwclock -w`): máquina com Windows guarda o RTC em
  hora local, e gravar UTC adiantaria ou atrasaria o relógio do Windows.

O conserto está no initrd: chega à máquina com o pendrive regravado (no boot
seguinte que conseguir chegar ao stuff) ou com o initrd novo no servidor de
boot pela rede. Uma máquina presa neste laço com o pendrive antigo não se
atualiza sozinha: acerte a data na BIOS uma vez.

Há um teste (`test_no_disabled_certificate_check`) que varre os scripts do
cliente e falha se aparecer `--check-certificate=false` ou
`--no-check-certificate` em qualquer lugar que não seja essa chamada de hora.

### A chave de boot

Os endpoints de boot não são abertos. Cada imagem tem uma chave própria
(`data/site-images/<id>/boot.key`, prefixo `nb3b_`), que vai no `nutellaboot.conf`
do pendrive e é enviada em toda requisição de `manifest`, `stuff`, `wallpaper`,
`lockinfo`, `lockstate` e registro de seeder. Sem ela, o servidor responde 401.

No NutellaBoot 2 bastava saber o nome da sede para baixar o script de boot
inteiro, com as senhas embutidas nele.

A chave chega ao servidor de três formas equivalentes, porque cada ferramenta
do cliente fala de um jeito:

| Forma | Quem usa |
|---|---|
| Corpo de POST (`key=…`) | `wget.good` no bootstrap e no `nb_get` do stuff |
| Cabeçalho `X-NB-Boot-Key` | `aria2c` (que faz GET) e a tela de bloqueio |
| Query string (`?key=…`) | conveniência para depuração com `curl` |

Para pegar a chave: `GET /api/v1/site-images/<imagem>/boot-key` (admin). Para
trocá-la: `POST /api/v1/site-images/<imagem>/boot-key/rotate` — mas atenção, todo
pendrive daquela imagem precisa ter o `nutellaboot.conf` atualizado depois,
senão para de bootar.

### Por que as camadas podem vir por HTTP

O manifest chega por HTTPS validado e traz o **md5 de cada camada**. As URLs
dentro dele apontam para os seeders da rede local (`http://<ip>/<arquivo>`,
servidos por `webfsd` na porta 80) e, por último, para o CDN. Um seeder é uma
máquina com `SEEDIMAGE` ligado que **segura o próprio boot no initrd** para
servir as outras — depois do boot o firewall bloquearia as conexões — e sai
do modo seed por ENTER no teclado ou pela liberação no configureitor.

Um seeder malicioso ou defeituoso não consegue entregar conteúdo alterado: o
`stuff` confere o md5 de cada arquivo baixado contra o valor que veio pelo
canal autenticado, e descarta o que não bater. HTTP na rede local é uma
otimização de transporte, não um buraco de confiança.

## O stuff v3

O `stuff` é o script que faz o trabalho pesado do boot. Ele **não** vive no
pendrive: é montado pelo servidor a cada requisição e baixado a cada boot.
Isso é o que permite corrigir o comportamento de todas as máquinas da maratona
sem regravar um único pendrive.

O servidor concatena, em ordem, os módulos de `client/stuff/`, precedidos das
variáveis de configuração daquela imagem:

| Módulo | O que faz |
|---|---|
| `00-header.sh` | `nb_log`, `nb_warn`, `nb_fatal`, `nb_retry` — a política de erro |
| `05-ui.sh` | o visual: cor, etapas, `[ OK ]`/`[ WARN ]`/`[ FAIL ]` e as telas de erro com letras grandes |
| `20-download.sh` | `nb_download` (multi-URL, TLS, retry), `nutella_md5sum`, `download_boot_files` |
| `30-storage.sh` | `nutella_findblock` (acha disco), checagem de virtualização e de RAM mínima |
| `40-mount.sh` | monta as camadas em overlayfs, home persistente, swap em disco e zram |
| `50-seed.sh` | segura o boot semeando para a rede local, com relatório ao vivo; sai por ENTER ou liberação no configureitor |
| `60-postmount.d/*` | os ajustes no sistema montado, um arquivo por assunto |
| `90-main.sh` | orquestra tudo (`nb3_mountroot`) e devolve a rede ao NetworkManager |

Os ajustes de `60-postmount.d/` são:

| Arquivo | Ajuste |
|---|---|
| `10-home.sh` | home do usuário `icpc`, marca de limpeza |
| `15-machineid.sh` | machine-id estável + id do boot atual |
| `20-secrets.sh` | escreve `/etc/.nb3` |
| `25-rclocal.sh` | `rc.local` e partida do agente |
| `30-firewall.sh` | firewall da maratona e serviços desligados |
| `35-limits.sh` | limites de processos, `dmesg` liberado |
| `40-locale.sh` | idioma do sistema |
| `45-timezone.sh` | fuso horário |
| `50-autologin.sh` | autologin no GDM |
| `55-dconf.sh` | teclados, página inicial do navegador |
| `60-polkit.sh` | permissões de USB, rede, sudo |
| `65-firefox.sh` | políticas do Firefox e navegador padrão |
| `70-wallpaper.sh` | papel de parede da sede |
| `75-clionkey.sh` | licença do CLion |
| `76-chaveiro.sh` | chaveiro `login` sem senha do icpc no `/etc/skel` (a limpeza da home o leva para ela) |
| `78-vscode.sh` | VS Code sem a janela de login do Copilot, sem o chat e sem a barra lateral dele (`settings.json` dos editores) |
| `80-nm-wifi.sh` | perfis de wifi do NetworkManager |
| `85-console.sh` | console de texto sem login do icpc, teclas de energia |
| `88-raiz.sh` | o que enchia a raiz em RAM (rsyslog, apport) |

Fora a marca `.clean-home` do `10-home.sh`, nenhum ajuste escreve na home do
icpc. O que ela precisa vai para o
`/etc/skel` (ou para os `editores-config` do `maratona-usuario-icpc`), e a
limpeza da home, pelo `zera-home-icpc` da base, copia isso para ela. O busybox
do initrd não tem `chown`, e a home pode ter symlinks deixados pelo icpc.

### As mensagens da tela

Tudo que o boot escreve na tela está **em inglês** e sai pelo `05-ui.sh`. É a
única parte do sistema que não é traduzida em tempo de execução: quando a
mensagem aparece, muitas vezes não há rede, nem disco, nem forma de carregar um
dicionário. (O campo `LANGUAGE` do formulário continua valendo para a tela de
bloqueio e o agente, que rodam com o sistema já montado.)

Três níveis:

```
  ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~   faixa de etapa
  ~~  STORAGE - looking for a disk to store the system     ~~
  ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

  > Looking for local storage                       [  OK  ]   passo
  [ WARN ] using /dev/sda3                                     aviso
```

E, para o que é fatal, uma tela cheia com o nome do problema em letras
grandes, o que foi encontrado e o que fazer:

```
  ############################################################
  ##  ##   ####       ####    ###   ####  ##  ##            ##
  ##  ## # ##  ##  ##  ##  ##  ##  ##  ##  ####             ##
  ############################################################

  This computer has no disk where the system can be stored.
  ...
```

**As letras são espaços com fundo colorido**, não caracteres de desenho. No
console do initrd não há `tput`, terminfo nem garantia de qual fonte foi
carregada; espaço é o único glifo que existe em qualquer fonte. É por isso que
a tela sai igual em toda máquina.

As telas fatais **limpam o console antes de desenhar** e cabem em 25 linhas —
o piso do que se encontra em sala (VGA texto 80x25). Sem isso o banner rola
para fora e some justamente a parte que faz a pessoa olhar; há teste medindo a
altura de cada tela.

Telas existentes: `NO CONF`, `NO IMAGE`, `NO NETWORK`, `NO SERVER`, `NO DISK`,
`NO SYSTEM`, `LOW RAM`, `NO VM` e `REMOVED`. A de disco é a mais elaborada:
usa o registro que o próprio scan produziu para dizer a causa mais provável —
Fast Startup do Windows, BitLocker, falta de espaço ou controladora em RAID —
e o que fazer em cada caso.

**Uma fonte só.** O `05-ui.sh` é servido junto com o `stuff` **e** copiado
para dentro do initrd como `/scripts/nb3-ui` (pelo hook, na hora do
`nb3-build-initrd`). O bootstrap o carrega se existir; um initrd antigo,
gerado antes do kit, continua bootando com as funções originais do
initramfs-tools — perde o visual, não quebra.

### As três regras do stuff

**1. Nada de `read` interativo.** Máquina de prova boota sozinha, muitas vezes
com a sala vazia. Um `read -p "Continue anyway?"` no caminho de erro — como o
NutellaBoot 2 tinha no download do wallpaper — significa uma máquina parada
esperando alguém que não está lá. Erro grave usa `nb_fatal`, que mostra a
mensagem, espera 30 segundos e reinicia (60 nas telas com instrução, para dar
tempo de ler ou fotografar). Erro contornável usa `nb_warn` e
segue. Um teste (`test_no_interactive_read_in_client_scripts`) impede que isso
volte.

**2. Retry que funciona.** O `download_file` do nb2 só repetia quando o aria2
saía com código exatamente `1` — a maioria das falhas reais passava direto — e
ainda decidia sucesso ou fracasso pelo contador de tentativas, não pelo
resultado. O `nb_download` do v3 repete em qualquer código diferente de zero,
verifica que o arquivo não ficou vazio, e devolve o resultado real.

**3. Nada de `if` por sede.** O `stuff` do nb2 era compartilhado por 125
imagens e continha trechos do tipo `if [ "$IMAGEROOT" = "25unb-apc" ]`,
incluindo um hash de senha de root escrito no meio do arquivo. No v3 isso
virou variável de configuração: `NB_ICPC_SUDO`, `NB_ROOT_PW_HASH`,
`NB_ENABLE_QUERO_SER_SEDE`, `NB_HIDE_DOCS_APPS`.

## O que fica no sistema montado

O módulo `20-secrets.sh` escreve `/etc/.nb3` (modo 600). É o contrato entre o
boot e o sistema em execução:

```sh
NB_SERVER='https://nutellaboot.mdp.naquadah.com.br'
IMAGEROOT='26brbr'
NB_MACHINE_KEY='nb3m_...'
NB_BOOT_KEY='nb3b_...'
NB_LOCK_THEME='classico'
NB_LOCK_FALLBACK_HASH='<salt>$<sha256>'
NB_LANGUAGE='pt'
```

E só ali. O `/run` do initrd é **movido** para o sistema montado (`mount -o
move` no `/init` do initramfs-tools), e a cópia do `nutellaboot.conf` que o
bootstrap guardava em `/run/nutellaboot` chegava junto: a chave de boot legível
por qualquer usuário, ao lado do `/etc/.nb3` em 600. O mesmo com o `wifi.conf`,
cujas senhas os perfis do NetworkManager guardam em 600. Hoje o initrd apaga o
conf assim que o lê, e o stuff (`nb3_limpa_run`, depois do último consumidor, o
`80-nm-wifi.sh`) apaga os dois — o que cobre também os pendrives com initrd
antigo.

Quem lê esse arquivo:

- **`/usr/share/mlog/agent.sh`**, iniciado pelo `rc.local`. Roda cinco laços:
  - **comandos** — long-poll de até 25 s, que volta no instante em que alguém
    manda algo pelo painel;
  - **telemetria** — o estado da máquina a cada ~45 s;
  - **logs** — o journal do boot na partida e o incremento a cada 5 min
    (`journalctl --cursor-file`, que não repete nem perde linha); incremento
    vazio não vira requisição;
  - **USB** — esvazia a fila que a regra de udev enche e reporta na hora;
  - **`lock_watchdog`** — garante que a tela de bloqueio volte em até 3 s se
    alguém matar o processo.
- **`/usr/bin/maratona-wait`**, a tela de bloqueio. Roda como `icpc` e **não
  lê o `/etc/.nb3`** (não pode: 0600 root, com a chave de máquina dentro) —
  recebe tema, idioma, sede e servidor por argumento do agente, e a chave de
  boot por ambiente. A senha de emergência digitada vai INTEIRA para o agente
  por um FIFO (`/run/nb3-unlock.fifo`), e é o agente, como root, que confere o
  hash e fecha a tela. O desenho anterior — a tela lendo o hash do arquivo —
  nunca funcionou: a leitura falhava em silêncio e nenhuma senha destravava.
  O destravamento local cria um override que o long-poll respeita (senão o
  servidor, ainda `locked`, retravaria em segundos); um comando NOVO de travar
  anula o override. No nb2, esses valores eram corrigidos em tempo de execução
  com um `sed -i 16d` — apagar a linha 16 do arquivo, por número.

  Os dados do time vêm de `lockinfo?tela=2`. Travada, a tela consulta
  `lockstate?versao=1` a cada 4 s: a resposta `locked <n>` traz a versão do
  vínculo, e quando ela muda a tela busca o lockinfo de novo (cada máquina
  espera até 3 s ao acaso, para a sala não pedir no mesmo instante) e recarrega
  o tema no lugar, sem fechar a janela. É o que faz o vínculo pelo celular
  aparecer na tela em segundos. Com `tela=2` o lockinfo traz o bloco `machine`
  (o código da máquina, o endereço `/m/<código>`, o QR embutido em `data:` e
  `bound`). Sem o parâmetro, a forma que a tela das camadas até 2026.12.1 pede,
  o servidor põe o código no nome do time e o QR no logotipo, porque essa tela
  não conhece o bloco. Essa forma do lockinfo serve às máquinas que não
  rebootaram depois da camada nova, e por isso continua respondendo, como os
  caminhos da invariante 10.
- **`/etc/udev/rules.d/99-nb3-usb.rules`**, que dispara
  `/usr/share/mlog/usb-event.sh` quando alguém conecta pendrive, celular
  (MTP/PTP) ou tethering. É udev e não varredura porque o laço de telemetria
  roda a cada ~45 s: um pendrive espetado por dez segundos passaria batido, e
  é exatamente esse o caso que interessa. O script só enfileira um arquivo e
  sai — esperar rede dentro da fila do udev atrasaria a enumeração de
  dispositivos da máquina inteira. O pendrive de boot (label `NB3CFG`) é
  excluído da regra: em muitas salas ele fica espetado o dia todo.

Tudo isso vive numa camada squashfs construída por
`tools/nb3-camada-telemetria` a partir de `client/telemetry/`.

No fim do boot, `fixnetworktoreconnect()` devolve a rede ao NetworkManager do
sistema: limpa os endereços do initrd, desliga o `systemd-networkd` e encerra o
`wpa_supplicant` do initramfs. Daí em diante quem manda na rede é o sistema
normal, usando os perfis gerados a partir do mesmo `wifi.conf`.
