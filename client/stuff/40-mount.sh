# shellcheck shell=sh
# Montagem do root (overlayfs sobre as camadas squashfs), home persistente e swap.

# Os drivers de disco, o udev e a varredura (nutella_findblock), uma vez por
# boot. Quem precisa do disco antes do mount_layers é o nb_usb_update
# (25-usbupdate.sh): o marcador de "uma tentativa por versão" e os arquivos
# novos têm de sobreviver ao reinício.
nb_find_storage() {
    [ -n "${nb_storage_scanned:-}" ] && return 0
    nb_storage_drivers

    PATH="$PATH:/usr/bin"
    nutella_findblock
    # varredura vazia não fica guardada: com o pendrive velho ela roda mais
    # cedo, e um SATA lento que ainda não apareceu ganha a segunda chance no
    # mount_layers, como tinha antes
    [ -n "$possibledisks" ] && nb_storage_scanned=1
    return 0
}

# Os drivers dos discos e dos sistemas de arquivos. Também antes da pergunta do
# factory reset (30-storage.sh), que olha os discos antes da varredura.
nb_storage_drivers() {
    for mod in squashfs overlay loop ahci ext4 fuse virtio_blk virtio_net nvme sd_mod; do
        modprobe "$mod" 2>/dev/null
    done
    wait_for_udev 10
}

# Monta $1 em $BLOCKROOT: ext4, senão NTFS (o FSTYPE diz qual).
nb_mount_storage() {
    FSTYPE=ext4
    mount "$1" "$BLOCKROOT" 2> /dev/null && return 0
    FSTYPE=ntfs
    mount -t ntfs -o permissions "$1" "$BLOCKROOT" 2> /dev/null
}

mount_layers() {
    nb_find_storage
    [ -z "$possibledisks" ] && nb_no_disk_screen

    _ok=0
    for disk in $possibledisks; do
        nb_warn "using $disk"
        nb_mount_storage "$disk" || continue
        mkdir -p "$STORAGEDIR"
        if nb_retry "${NB_MANIFEST_TRIES:-10}" 10 download_boot_files "$STORAGEDIR"; then
            _ok=1
            break
        fi
        umount "$BLOCKROOT" 2>/dev/null
    done
    [ "$_ok" = 1 ] || nb_fatal_screen "NO SYSTEM" \
        "!The system could not be downloaded." \
        "" \
        "A disk was found, but the system layers did not arrive from the" \
        "server, or arrived corrupted (the checksum did not match)." \
        "" \
        "Server: $NB_SERVER" \
        "Image:  $IMAGEROOT" \
        "" \
        "!What to check, in this order:" \
        "  1. Is the network cable connected on this machine?" \
        "  2. Are the other machines in the room booting?" \
        "     If they are, this one probably has a bad cable or port." \
        "  3. Is the room's internet link up?" \
        "  4. Ask the site coordinator to open the lab panel and look" \
        "     for this machine."

    _lower=/dev/newroot/lower
    _upper=/dev/newroot/upper
    _work=/dev/newroot/work
    _schema=""
    mkdir -p "$_lower" "$_upper" "$_work"

    while read -r MD5 FILE URLS; do
        [ -z "$FILE" ] && continue
        log_begin_msg "Preparing $FILE"
        mkdir -p "$_lower/$FILE"
        mount -o suid "$STORAGEDIR/$FILE" "$_lower/$FILE" || nb_fatal "could not mount $FILE"
        _schema="$_schema:$_lower/$FILE"
        log_end_msg
    done < "$STORAGEDIR/fstab.nutella"

    log_begin_msg "Mounting the root filesystem"
    mount -t overlay overlay -o suid \
        -olowerdir="${_schema#:}",upperdir="$_upper",workdir="$_work" "${rootmnt?}" ||
        nb_fatal "could not mount the overlay"
    log_end_msg
    nb_kernel_modules_check
}

# O kernel que bootou sem módulos na base: o sistema sobe, mas sem driver de
# som, vídeo e wifi, e nada mais reclama. É o par kernel+initrd que não casa
# com a base do modelo (o boot_build errado, ou a base trocada sem trocar o
# par), ou um servidor de boot pela rede com o kernel antigo. Aviso e não
# parada: a máquina ainda serve para a prova.
nb_kernel_modules_check() {
    _nkm_v=$(cat /proc/sys/kernel/osrelease 2> /dev/null)
    [ -n "$_nkm_v" ] || return 0
    [ -d "${rootmnt?}/usr/lib/modules/$_nkm_v" ] && return 0
    [ -d "${rootmnt?}/lib/modules/$_nkm_v" ] && return 0
    nb_warn "kernel $_nkm_v has no modules in this system image: no sound, video or wifi drivers - the boot files do not match the base of this model"
    # a tela seguinte apaga a linha em menos de um segundo; só neste caso
    sleep "${NB_KERNEL_WARN_WAIT:-5}"
    return 0
}

mount_persistenthome() {
    _home=$STORAGEDIR/home-$IMAGEROOT.ext4
    # o tipo vai para a tela de pouco disco e para a telemetria
    NB_HOME_KIND=ram
    [ "$cleanhome" = y ] && rm -rf "$STORAGEDIR"/home-"$IMAGEROOT"*

    if [ -e "$_home" ] && mount "$_home" "${rootmnt?}/home/"; then
        nb_log "persistent home mounted"
        NB_HOME_KIND=ext4
        return 0
    fi
    [ -e "$_home" ] && mv "$_home" "$_home.old"

    if [ "$FSTYPE" = ntfs ]; then
        # NTFS não suporta o arquivo de imagem com segurança: usa diretório.
        mkdir -p "$STORAGEDIR/home-$IMAGEROOT.insecure"
        if mount --bind "$STORAGEDIR/home-$IMAGEROOT.insecure" "${rootmnt?}/home"; then
            nb_log "home stored as a directory (NTFS)"
            NB_HOME_KIND=ntfs
            return 0
        fi
    fi

    log_begin_msg "Creating persistent home (20G)"
    if fallocate -x -l 20g "$_home" &&
        mke2fs.good -t ext4 -q "$_home" &&
        mount "$_home" "${rootmnt?}/home/"; then
        chmod 600 "$_home"
        log_end_msg
        NB_HOME_KIND=ext4
        return 0
    fi
    # O fallocate falha quando a partição não tem os 20G. Até 11/2026 a
    # máquina seguia com a home na RAM, com uma linha de aviso que ninguém lia,
    # e o time descobria no meio da prova. Home na RAM só por escolha: a
    # entrada "modo live" do menu (persistenthome=n).
    rm -f "$_home"
    _mph_livre=$(nb_free_mb "$STORAGEDIR")
    nb_fatal_screen "NO HOME" \
        "!There is no room on the disk for the home of the contest team." \
        "" \
        "The home is a 20 GB file on the local disk: ${_mph_livre:-?} MB are free" \
        "on the partition used by NutellaBoot (${FSTYPE:-ext4})." \
        "" \
        "!What to do:" \
        "  1. Free at least 21 GB on that partition (on Windows: empty the" \
        "     recycle bin, remove old files) or use another machine" \
        "  2. To run with the home in memory on purpose, choose the" \
        "     \"live mode\" entry in the boot menu"
}

# Camadas de outras datas e homes quebradas (`.old`) ficavam no disco para
# sempre: cada base tem ~6 GB, e o espaço que sobra para criar a home de 20G
# (ou, em NTFS, a própria home) é o que ficou livre na partição. Apaga só
# squashfs fora do manifest desta imagem e os `.old`; a home de OUTRA imagem
# (a da regional, por exemplo) fica.
nb_prune_storage() {
    _nps_d=${STORAGEDIR?}
    [ -s "$_nps_d/fstab.nutella" ] || return 0
    _nps_antes=$(nb_free_mb "$_nps_d")
    for _nps_f in "$_nps_d"/*; do
        [ -f "$_nps_f" ] || continue
        _nps_n=${_nps_f##*/}
        case "$_nps_n" in
        home-*.old)
            rm -f "$_nps_f"
            continue
            ;;
        home-* | swapfile | fstab.nutella | .* | *.part | *.aria2) continue ;;
        esac
        # só o que é squashfs (assinatura `hsqs`): o resto não é camada
        [ "$(dd if="$_nps_f" bs=4 count=1 2> /dev/null)" = hsqs ] || continue
        awk -v n="$_nps_n" '$2 == n { achou = 1 } END { exit !achou }' "$_nps_d/fstab.nutella" && continue
        rm -f "$_nps_f"
        nb_log "old layer removed: $_nps_n"
    done
    _nps_depois=$(nb_free_mb "$_nps_d")
    [ "$_nps_depois" -gt "$_nps_antes" ] 2> /dev/null &&
        nb_log "storage: $((_nps_depois - _nps_antes)) MB freed, $_nps_depois MB free"
    return 0
}

# Espaço livre, em MB, do sistema de arquivos de um caminho (df do busybox).
nb_free_mb() {
    df -Pk "$1" 2> /dev/null | awk 'NR == 2 { printf "%.0f", $4 / 1024 }'
}

# Times que começam a prova com poucos GB na home ficam sem disco no meio
# dela (relato das sedes na final de 07/11/2026; os times usaram até ~3 GB em
# 5 h). Aviso, não parada: a limpeza do precontest pode resolver, e o
# servidor ainda segura o destrave da sala (services/disco.py).
nb_home_check() {
    _nhc_kind=${NB_HOME_KIND:-ram}
    [ "$persistenthome" = n ] && _nhc_kind=ram
    _nhc_free=$(nb_free_mb "${rootmnt?}/home")
    _nhc_min=$(( ${MIN_HOME_FREE_GB:-10} * 1024 ))
    mkdir -p "${rootmnt?}/etc"
    printf 'kind=%s\nfree_mb=%s\n' "$_nhc_kind" "$_nhc_free" > "${rootmnt?}/etc/nb3-home"
    nb_log "home: $_nhc_kind, ${_nhc_free:-?} MB free (minimum $_nhc_min MB)"
    # o modo live é escolha de quem bootou: a home na RAM não tem o mínimo
    [ "$_nhc_kind" = ram ] && return 0
    [ "$_nhc_min" -gt 0 ] && [ "${_nhc_free:-0}" -lt "$_nhc_min" ] || return 0
    case $_nhc_kind in
    ntfs) _nhc_porque="The home is a folder on the Windows (NTFS) partition." ;;
    *) _nhc_porque="The home is a 20 GB file on the local disk." ;;
    esac
    nb_screen "LOW DISK" \
        "!The home has too little free space for the contest." \
        "" \
        "Free:     ${_nhc_free:-?} MB      Minimum: $_nhc_min MB" \
        "$_nhc_porque" \
        "" \
        "!What to do:" \
        "  -> free space on the disk (Windows partition) or use another" \
        "     machine; the room unlock will keep this one locked"
    sleep "${NB_LOWDISK_WAIT:-30}"
    return 0
}

createandactivateswap() {
    # Instalado no disco inteiro (27-install.sh), o swap é a partição com o
    # NOSSO rótulo. Nunca um swap sem rótulo ou de outro sistema: ele pode
    # guardar a hibernação daquele sistema, e usá-lo a destruiria.
    _swap=${NB_SWAP_BYLABEL:-/dev/disk/by-label/NB3SWAP}
    if [ -e "$_swap" ]; then
        _swap=$(readlink -f "$_swap")
        if "${rootmnt?}/sbin/swapon" "$_swap" 2> /dev/null; then
            nb_log "swap on the NB3SWAP partition ($_swap)"
            return 0
        fi
    fi
    _swap=$STORAGEDIR/swapfile
    log_begin_msg "Preparing swap on disk"
    if [ ! -e "$_swap" ]; then
        fallocate -x -l 2g "$_swap" || {
            nb_warn "could not create the swap file"
            return 1
        }
        chmod 600 "$_swap"
    fi
    mkswap "$_swap" > /dev/null && "${rootmnt?}/sbin/swapon" "$_swap"
    log_end_msg
}

createzramswap() {
    mkdir -p "${rootmnt?}/etc/rc.local.d"
    cat > "${rootmnt?}/etc/rc.local.d/swapon" << 'EOF'
#!/bin/bash
modprobe zram
zramctl /dev/zram0 -s 3G -a zstd
mkswap /dev/zram0
swapon -p 10 /dev/zram0
EOF
    chmod a+x "${rootmnt?}/etc/rc.local.d/swapon"
}
