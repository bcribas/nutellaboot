# shellcheck shell=sh
# Console de texto e teclas de energia.
#
# Na final de 07/11/2026 o icpc entrou pelo console de texto (Ctrl+Alt+F3, F4)
# com a senha dele: a tela de bloqueio é uma janela da sessão gráfica, e um
# login em tty não passa por ela. O PAM do `login` (só ele: o gdm tem os seus
# arquivos) recusa o icpc em qualquer console; root continua entrando, para o
# staff depurar a máquina.
#
# O mesmo serviço `login` abre a sessão do `systemd-run --machine icpc@.host`
# (PAMName=login), sem terminal: o pam_access vê como origem o NOME DO SERVIÇO,
# `login`. É por ali que o `zera-home-icpc` da base marca como confiáveis os
# atalhos de documentação da área de trabalho (`gio set ... metadata::trusted`).
# Com `-:icpc:ALL` sozinho, de 03/12 a 12/12/2026 toda home limpa nasceu com os
# atalhos travados ("Untrusted Desktop File"), e o journal só dizia
# `access denied for user icpc from login`. Só root abre essa sessão.
#
# O botão de desligar foi apertado quatro vezes durante a prova. O GNOME pega a
# tecla do logind e abre o diálogo que desliga sozinho em 60 s; aqui a tecla
# não faz nada nos dois lugares, e a tampa do notebook também não suspende.
nb3_post_console() {
    _nbc_acc=${rootmnt?}/etc/security/nb3-login.conf
    _nbc_pam=${rootmnt?}/etc/pam.d/login
    mkdir -p "${_nbc_acc%/*}"
    printf '%s\n' "# NutellaBoot: o time não entra pelo console de texto" \
        "# sem tty nem host remoto a origem é o serviço: o systemd-run de root" \
        "+:icpc:login" "-:icpc:ALL" > "$_nbc_acc"
    # ANTES do `@include common-account`: o da base termina em
    # `account sufficient pam_localuser.so`, que encerra a pilha com sucesso
    # para todo usuário local. Acrescentada no fim, a regra nunca era lida, e o
    # icpc entrou no tty3 da VM com ela instalada.
    if [ -f "$_nbc_pam" ] && ! grep -q "nb3-login.conf" "$_nbc_pam"; then
        awk -v regra="account required pam_access.so accessfile=/etc/security/nb3-login.conf" '
            !feito && ($1 == "account" || $0 ~ /^@include[ \t]+common-account/) { print regra; feito = 1 }
            { print }
            END { if (!feito) print regra }' "$_nbc_pam" > "$_nbc_pam.nb3" &&
            cat "$_nbc_pam.nb3" > "$_nbc_pam"
        rm -f "$_nbc_pam.nb3"
    fi

    mkdir -p "${rootmnt?}/etc/systemd/logind.conf.d"
    cat > "${rootmnt?}/etc/systemd/logind.conf.d/nb3-teclas.conf" << 'EOT'
[Login]
HandlePowerKey=ignore
HandlePowerKeyLongPress=ignore
HandleRebootKey=ignore
HandleSuspendKey=ignore
HandleHibernateKey=ignore
HandleLidSwitch=ignore
HandleLidSwitchExternalPower=ignore
EOT

    _nbc_db=${rootmnt?}/etc/dconf/db/local.d
    mkdir -p "$_nbc_db/locks"
    cat > "$_nbc_db/92-botao-energia" << 'EOT'
[org/gnome/settings-daemon/plugins/power]
power-button-action='nothing'
EOT
    echo "/org/gnome/settings-daemon/plugins/power/power-button-action" > "$_nbc_db/locks/92-botao-energia"
}
