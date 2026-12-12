# shellcheck shell=sh
# O que enchia a raiz em RAM.
#
# A raiz é overlay com a camada de escrita na memória, sem teto. Na 26cbdodr
# (final de 07/11/2026) ela chegou a 0 livre em quatro máquinas: o rsyslog
# escrevia /var/log/syslog em RAM ("No space left on device") e o apport
# guardava relatórios de crash com core em /var/crash, também em RAM (o VS
# Code caiu 49 vezes ali). Sem espaço, o agente parou de mandar telemetria e
# as máquinas sumiram do painel com a prova em andamento.
#
# O journal fica (é volátil, em /run, com teto próprio) e é dele que o agente
# lê. O rsyslog só duplicava o journal em arquivo. O secureboot-db roda o
# sbkeysync, que não tem o que fazer numa máquina de laboratório e enchia o
# journal (1,4 milhão de linhas na frota). Core dump do time fica desligado
# por padrão; quem quiser depurar faz `ulimit -c unlimited` e o core vai para
# a home.
nb3_post_raiz() {
    _nbr_sd=${rootmnt?}/etc/systemd/system
    mkdir -p "$_nbr_sd"
    # o whoopsie.path da base só dispara o whoopsie.service: com o serviço
    # mascarado e ele ativo, cada boot terminava com "Failed to start
    # whoopsie.path" (126 máquinas em dezembro de 2026)
    for _nbr_u in rsyslog.service syslog.socket apport.service apport-autoreport.path \
        apport-autoreport.timer whoopsie.service whoopsie.path secureboot-db.service; do
        rm -f "$_nbr_sd"/*.wants/"$_nbr_u"
        ln -sf /dev/null "$_nbr_sd/$_nbr_u"
    done
    mkdir -p "${rootmnt?}/etc/security/limits.d" "${rootmnt?}/etc/sysctl.d"
    printf '%s\n' "*  soft  core  0" > "${rootmnt?}/etc/security/limits.d/nb3-core.conf"
    # sem o apport, o core_pattern volta a "core" no diretório do programa
    printf '%s\n' "kernel.core_pattern = core" > "${rootmnt?}/etc/sysctl.d/60-nb3-core.conf"
}
