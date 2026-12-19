# shellcheck shell=sh
# Chaveiro "login" sem senha para o usuário icpc.
#
# Com autologin o PAM não tem senha para criar nem destravar o chaveiro, e a
# home nasce sem nenhum: o primeiro programa que guarda uma senha pelo
# libsecret (o VS Code com o argv.json vazio, por exemplo) abre "Choose
# password for new keyring" no meio da prova, e o Esc só faz o pedido voltar.
# Um chaveiro no formato texto do gnome-keyring não tem senha e nunca fica
# trancado.
# O que for guardado nele fica legível na home: é o mesmo nível do
# password-store "basic" que a base já põe no VS Code, e a home é apagada
# entre provas.
#
# O boot nunca escreve na home: o chaveiro vai para o /etc/skel, e a limpeza
# da home (zera-home-icpc) leva o skel para ela com --archive, que guarda os
# modos 700/600, e depois passa tudo para o icpc. A home que ficou de antes
# ganha o chaveiro na próxima limpeza.
#
# Quando o maratona-usuario-icpc trouxer o chaveiro nos editores-config, ele
# chega à home por lá, e o skel fica como está.
nb3_post_chaveiro() {
    _ch_skel=${rootmnt?}/etc/skel/.local/share/keyrings
    [ -e "$_ch_skel/default" ] && return 0
    [ -e "${rootmnt?}/usr/share/maratona-usuario-icpc/editores-config/.local/share/keyrings/default" ] &&
        return 0
    if mkdir -p "$_ch_skel" && chmod 700 "$_ch_skel" &&
        printf '%s\n' '[keyring]' 'display-name=Login' 'ctime=0' 'mtime=0' \
            'lock-on-idle=false' 'lock-after=false' > "$_ch_skel/login.keyring" &&
        chmod 600 "$_ch_skel/login.keyring" &&
        printf 'login' > "$_ch_skel/default" && chmod 600 "$_ch_skel/default"; then
        return 0
    fi
    nb_warn "could not create the icpc keyring in /etc/skel"
    return 0
}
