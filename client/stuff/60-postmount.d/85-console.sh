# shellcheck shell=sh
# Console de texto e teclas de energia.
#
# Na final de 07/11/2026 o icpc entrou pelo console de texto (Ctrl+Alt+F3, F4)
# com a senha dele: a tela de bloqueio é uma janela da sessão gráfica, e um
# login em tty não passa por ela. O PAM do `login` (só ele: o gdm tem os seus
# arquivos) recusa o icpc em qualquer console; root continua entrando, para o
# staff depurar a máquina.
#
# O botão de desligar foi apertado quatro vezes durante a prova. O GNOME pega a
# tecla do logind e abre o diálogo que desliga sozinho em 60 s; aqui a tecla
# não faz nada nos dois lugares, e a tampa do notebook também não suspende.
nb3_post_console() {
    _nbc_acc=${rootmnt?}/etc/security/nb3-login.conf
    _nbc_pam=${rootmnt?}/etc/pam.d/login
    mkdir -p "${_nbc_acc%/*}"
    printf '%s\n' "# NutellaBoot: o time não entra pelo console de texto" "-:icpc:ALL" > "$_nbc_acc"
    if [ -f "$_nbc_pam" ] && ! grep -q "nb3-login.conf" "$_nbc_pam"; then
        printf '%s\n' "account required pam_access.so accessfile=/etc/security/nb3-login.conf" >> "$_nbc_pam"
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
