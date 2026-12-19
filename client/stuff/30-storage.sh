# shellcheck shell=sh
# Descoberta de disco local e checagens de pré-montagem.

# 30 GB livres: o que o boot grava no disco. A home persistente (ligada por
# padrão no GRUB e no iPXE) tem 20 GB, o swap 2 GB, e a base e as outras
# camadas em cache passam de 6 GB. Com o mínimo antigo, de 15 GB, a máquina
# passava na checagem, não cabia a home e seguia SEM home persistente, com só
# um aviso: os arquivos do competidor sumiam no reinício. Partição já usada
# antes não é medida de novo (o espaço dela já está tomado pelo próprio boot).
NB_MIN_FREE_KB=${NB_MIN_FREE_KB:-31457280} # 30 GB

# Procura uma partição ext3/ext4/ntfs gravável com espaço suficiente.
# Resultado em $possibledisks (ext4 na frente; partição já usada vence tudo).
nutella_findblock() {
    possibledisks=
    : > /tmp/diskslog
    log_begin_msg "Looking for local storage"
    for disk in /dev/nvme*n*p* /dev/sd?? /dev/vd?? /dev/mmcblk*p*; do
        [ -e "$disk" ] || continue
        fstype=$(/sbin/blkid --probe -s TYPE -o value "$disk" 2>/dev/null)
        case "$fstype" in
            ext3 | ext4 | ntfs) ;;
            *)
                echo "$disk|$fstype|unsupported filesystem" >> /tmp/diskslog
                continue
                ;;
        esac

        mountopts=$fstype
        [ "$fstype" = ntfs ] && mountopts="$fstype -o remove_hiberfile"
        # shellcheck disable=SC2086
        if ! mount -t $mountopts "$disk" "$BLOCKROOT" 2>/dev/null; then
            echo "$disk|$fstype|could not be mounted" >> /tmp/diskslog
            continue
        fi

        if ! touch "$BLOCKROOT/ml-test" 2>/dev/null; then
            echo "$disk|$fstype|mounted read-only" >> /tmp/diskslog
            umount "$BLOCKROOT"
            continue
        fi
        rm -f "$BLOCKROOT/ml-test"

        # `awk END` e não `| tail -n1 | awk`: `tail` tem a mesma chance de
        # não existir no initrd que o `head` não tinha — e a falha seria a
        # mesma, muda, com o espaço livre voltando vazio
        free=$(df "$BLOCKROOT" | awk 'END {print $4}')
        if [ -d "$STORAGEDIR" ] && [ "$factoryreset" = y ]; then
            nb_warn "removing nutellaboot from $disk"
            rm -rf "$STORAGEDIR"
        fi
        if [ -d "$STORAGEDIR" ]; then
            echo "$disk|$fstype|already used before - reusing" >> /tmp/diskslog
            possibledisks=$disk
            umount "$BLOCKROOT"
            break
        fi
        if [ "$free" -gt "$NB_MIN_FREE_KB" ]; then
            echo "$disk|$fstype|$((free / 1024)) MB free - usable" >> /tmp/diskslog
            if [ "$fstype" = ext4 ]; then
                possibledisks="$disk $possibledisks"
            else
                possibledisks="$possibledisks $disk"
            fi
        else
            echo "$disk|$fstype|only $((free / 1024)) MB free, needs $((NB_MIN_FREE_KB / 1024)) MB" >> /tmp/diskslog
        fi
        umount "$BLOCKROOT"
    done
    log_end_msg
    nb_disk_table
}

# Tabela do que foi encontrado. O formato do diskslog é "dispositivo|tipo|
# motivo" justamente para poder ser alinhado aqui e classificado no
# nb_disk_advice — antes era texto solto que só servia para leitura humana.
nb_disk_table() {
    if [ ! -s /tmp/diskslog ]; then
        nb_ui_dim "    no partition was detected on this machine"
        return 0
    fi
    _nbd_max=${1:-4}
    _nbd_n=0
    while IFS='|' read -r _nbd_dev _nbd_fs _nbd_why; do
        [ -n "$_nbd_dev" ] || continue
        _nbd_n=$((_nbd_n + 1))
        if [ "$_nbd_n" -ge "$_nbd_max" ]; then
            nb_ui_dim "    ... and more (the full list is printed above)"
            break
        fi
        printf '    %-18s %-10s %s\n' "$_nbd_dev" "$_nbd_fs" "$_nbd_why"
    done < /tmp/diskslog
}

# Escolhe a causa mais provável e o que fazer. A ordem importa: NTFS que não
# monta é quase sempre o Fast Startup do Windows, e é o caso que mais aparece
# em sala — hibernar deixa o sistema de arquivos travado, e a máquina não tem
# como saber disso sozinha.
nb_disk_advice() {
    if grep -qE '\|ntfs\|(could not be mounted|mounted read-only)' /tmp/diskslog 2>/dev/null; then
        nb_ui_text "Most likely cause: WINDOWS FAST STARTUP"
        nb_ui_dim "Windows was hibernated, not shut down, so the disk stays locked."
        nb_ui_dim "  1. Start Windows and run:  shutdown /s /t 0"
        nb_ui_dim "  2. Turn Fast Startup off in Control Panel > Power Options"
    elif grep -q '|only ' /tmp/diskslog 2>/dev/null; then
        nb_ui_text "Most likely cause: NOT ENOUGH FREE SPACE"
        nb_ui_dim "A disk was found, but none has $(((NB_MIN_FREE_KB + 1048575) / 1048576)) GB free."
        nb_ui_dim "Free up space on the partition above, or use another machine."
    elif [ ! -s /tmp/diskslog ]; then
        nb_ui_text "Most likely cause: THE DISK WAS NOT DETECTED AT ALL"
        nb_ui_dim "This usually means the controller is in RAID / Intel RST mode."
        nb_ui_dim "  1. Enter the BIOS/UEFI setup (F2, F10 or DEL at power on)"
        nb_ui_dim "  2. Set the SATA/NVMe controller mode to AHCI, then save"
    else
        nb_ui_text "Most likely cause: NO SUPPORTED FILESYSTEM"
        nb_ui_dim "Only ext3, ext4 and NTFS work. A BitLocker-encrypted partition"
        nb_ui_dim "also shows up like this, because it cannot be read."
        nb_ui_dim "  -> turn BitLocker off, or add an unencrypted partition"
    fi
}

# A tela que a sala inteira precisa entender sem ajuda.
nb_no_disk_screen() {
    # O orçamento é de 25 linhas (console VGA texto). Passar disso rola a
    # tela e joga o banner para fora — que foi exatamente o que apareceu na
    # primeira verificação em VM. Há teste medindo isso.
    nb_screen "NO DISK" \
        "!This computer has no disk where the system can be stored." \
        "" \
        "The system needs a local partition with $(((NB_MIN_FREE_KB + 1048575) / 1048576)) GB FREE." \
        "Windows is NOT erased and your files are NOT touched." \
        "" \
        "!What was found on this machine:"
    nb_disk_table 4
    printf '\n'
    nb_disk_advice
    _nbd_wait=$(nb_screen_wait)
    printf '\n'
    nb_ui_text "This machine will restart in ${_nbd_wait} seconds."
    sleep "$_nbd_wait"
    reboot -f
    panic=60 panic "no usable disk"
}

checkforvirtualization() {
    [ "$ALLOWVM" = t ] && return 0
    _virt=0
    dmesg | grep -q "bare hardware" || _virt=1
    grep -q hypervisor /proc/cpuinfo && _virt=1
    [ -e /dev/vda ] && _virt=1
    [ "$_virt" = 1 ] && nb_fatal_screen "NO VM" \
        "!This image only runs on real hardware." \
        "" \
        "A virtual machine was detected, and this image is configured to" \
        "refuse them. During a contest this keeps the exam environment" \
        "identical on every machine." \
        "" \
        "!If this IS a real machine:" \
        "  -> ask the site coordinator to allow virtual machines in the" \
        "     image settings (option \"Allow virtual machines\")."
    return 0
}

checkminram() {
    [ -z "$MINRAM" ] && return 0
    [ "$MINRAM" = 0 ] && return 0
    _cur=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
    if [ "$MINRAM" -gt $((_cur * 120 / 100)) ]; then
        nb_fatal_screen "LOW RAM" \
            "!This machine does not have enough memory." \
            "" \
            "Installed:  ${_cur} MB" \
            "Required:   ${MINRAM} MB" \
            "" \
            "The system runs from memory, so a machine below the minimum" \
            "would freeze in the middle of the contest instead of failing" \
            "now." \
            "" \
            "!What to do:" \
            "  -> use another machine, or add memory to this one" \
            "  -> if the memory was just added, check that it is seated" \
            "     properly: the BIOS may be seeing only one module"
    fi
    nb_log "RAM: ${_cur} MB (minimum ${MINRAM} MB)"
}

# --- factory reset (`factoryreset=y`) ---
#
# Apaga o sistema baixado e as homes de TODAS as imagens, e ao lado de outro
# sistema desinstala. Só com o YES de quem está na frente, na pergunta do
# instalador (nb_inst_pergunta, 27-install.sh: uma leitura só, com prazo; sem
# resposta nada muda e a máquina reinicia). É a terceira exceção da
# invariante 5, e só existe com factoryreset=y, que só a entrada "Remover" do
# menu do pendrive põe (e a dos menus instalados antes de 12/2026). O menu do
# computador instalado não tem mais a entrada: um aluno desinstalava a
# máquina com uma seta e um Enter.

# As partições com a pasta nutellaboot, só lendo: "dispositivo tipo".
nb_reset_achados() {
    nb_storage_drivers
    mkdir -p "$BLOCKROOT"
    # shellcheck disable=SC2086
    for _nra_d in ${NB_RESET_DEVS:-/dev/nvme*n*p* /dev/sd?? /dev/vd?? /dev/mmcblk*p*}; do
        [ -e "$_nra_d" ] || continue
        _nra_t=$(blkid -p -s TYPE -o value "$_nra_d" 2> /dev/null)
        case "$_nra_t" in
            ext3 | ext4 | ntfs) ;;
            *) continue ;;
        esac
        mount -t "$_nra_t" -o ro "$_nra_d" "$BLOCKROOT" 2> /dev/null || continue
        [ -d "$STORAGEDIR" ] && printf '%s %s\n' "$_nra_d" "$_nra_t"
        umount "$BLOCKROOT" 2> /dev/null
    done
    return 0
}

# $1 marca de erro, $2 o arquivo do nb_reset_achados, $3 o das ESPs
nb_reset_tela() {
    nb_screen "REMOVE?" \
        "!NutellaBoot will be REMOVED from this computer." \
        ""
    if [ -s "$2" ]; then
        nb_ui_text "The folder nutellaboot (system, homes of all sites, swap file) on:"
        awk 'NR <= 3 {printf "%s (%s)\n", $1, $2} END {if (NR > 3) print "... and more"}' "$2" |
            while read -r _nrt_l; do
                nb_ui_dim "    $_nrt_l"
            done
    fi
    if [ -s "$3" ]; then
        nb_ui_text "$(printf 'The boot loader EFI/nutellaboot on: %.40s' \
            "$(awk '{printf "%s%s", (NR > 1 ? ", " : ""), $1}' "$3")")"
        nb_ui_text "and the firmware boot entry '$NB_INST_LABEL'."
    fi
    printf '\n'
    nb_ui_dim "Other systems and their files are not touched."
    nb_inst_tela_pe "$1" "Type YES and press Enter to remove. NO cancels." \
        "Only the whole word YES removes: type YES or NO."
}

# Não volta. Nada foi apagado.
nb_reset_cancelado() {
    case "${NB_INST_MOTIVO:-}" in
        no) _nrc_r="the answer was NO." ;;
        prazo) _nrc_r="there was no answer in time." ;;
        *) _nrc_r="no answer could be read from the keyboard." ;;
    esac
    nb_warn "factory reset cancelled: $_nrc_r"
    nb_fatal_screen "STOPPED" \
        "!The removal was cancelled: $_nrc_r" \
        "Nothing was changed on this computer." \
        "" \
        "!What to do:" \
        "  -> to remove NutellaBoot, select the removal entry again and type YES" \
        "  -> to start Maratona Linux, select the first entry of the boot menu"
}

# Volta só com o YES.
nb_reset_pergunta() {
    mkdir -p "$NB_INST_TMP"
    nb_reset_achados > "$NB_INST_TMP/reset"
    nb_inst_esps_nossas > "$NB_INST_TMP/reset-esp"
    if [ ! -s "$NB_INST_TMP/reset" ] && [ ! -s "$NB_INST_TMP/reset-esp" ]; then
        nb_fatal_screen "NOTHING" \
            "!NutellaBoot was not found on this computer. Nothing was changed." \
            "" \
            "No partition has the folder nutellaboot, and no EFI system" \
            "partition has the Maratona Linux boot loader." \
            "" \
            "!What to do:" \
            "  -> if the disk has NutellaBoot, it was not detected: check the" \
            "     controller mode (AHCI) in the firmware setup"
    fi
    nb_inst_pergunta nb_reset_tela nb_inst_sim "$NB_INST_TMP/reset" "$NB_INST_TMP/reset-esp" ||
        nb_reset_cancelado
}

runpremountconfigs() {
    if [ "$factoryreset" = y ]; then
        nb_reset_pergunta
        nutella_findblock
        # Instalado no disco (27-install.sh) não há pendrive para tirar: ao
        # lado de outro sistema a remoção desfaz a entrada do firmware e a pasta
        # da ESP, e no disco inteiro a partição de boot fica (o disco é do
        # Maratona Linux) e o sistema desce de novo.
        case "$(nb_boot_origem)" in
            lado)
                nb_inst_desinstala
                nb_fatal_screen "REMOVED" \
                    "!NutellaBoot has been removed from this computer." \
                    "" \
                    "The downloaded system, the persistent home, the swap file" \
                    "and the boot entry were all deleted. Your other systems and" \
                    "files were not touched: the next boot starts the system" \
                    "that was the default before." \
                    "" \
                    "!What to do:" \
                    "  -> nothing; to install it again, use the installer USB drive"
                ;;
            disco)
                nb_fatal_screen "REMOVED" \
                    "!The downloaded system was removed from this disk." \
                    "" \
                    "The system, the persistent home and the swap file were" \
                    "deleted. The boot partition stays (the disk belongs to" \
                    "Maratona Linux), so the next start downloads it all again." \
                    "" \
                    "!What to do:" \
                    "  -> nothing: let it restart and download the system again"
                ;;
        esac
        # pelo pendrive: a instalação ao lado de outro sistema também sai.
        # Só com a pasta EFI/nutellaboot numa ESP: a entrada do firmware do
        # disco inteiro tem o mesmo rótulo, e lá o disco é do Maratona Linux
        # (a entrada fica, e a tela "volta o sistema de antes" seria falsa)
        NB_INST_DESFEZ=
        if [ -s "$NB_INST_TMP/reset-esp" ]; then
            nb_inst_desinstala
        fi
        if [ -n "${NB_INST_DESFEZ:-}" ]; then
            nb_fatal_screen "REMOVED" \
                "!NutellaBoot has been removed from this computer." \
                "" \
                "The downloaded system, the persistent home, the swap file," \
                "the boot loader on the disk and the boot entry were all" \
                "deleted. Your other systems and files were not touched." \
                "" \
                "!What to do:" \
                "  -> take the USB drive out NOW: without it, the next boot" \
                "     starts the system that was the default before"
        fi
        nb_fatal_screen "REMOVED" \
            "!NutellaBoot has been removed from this machine." \
            "" \
            "The downloaded system, the persistent home and the swap file" \
            "were all deleted from the local disk. Windows and your own" \
            "files were not touched." \
            "" \
            "!What to do:" \
            "  -> take the USB drive out NOW if you do not want NutellaBoot" \
            "     to install itself again on the next boot" \
            "  -> leave it in if you meant to start over from scratch"
    fi
    checkforvirtualization
    checkminram
}
