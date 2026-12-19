# shellcheck shell=sh
# VS Code sem a janela de login do Copilot e sem o chat.
#
# O VS Code 1.120 abre, na primeira vez, "Welcome to VS Code / Sign in to
# continue with AI-powered development" e deixa o painel do agente aberto. O
# "workbench.enableExperiments": false da base não desliga isso: a janela é o
# experimento "workbench.welcomePage.experimentalOnboarding" (padrão true), e
# o chat sai com "chat.disableAIFeatures". Sem o chat, a barra lateral
# secundária, onde ele ficava, ainda abre vazia na primeira vez e ocupa um
# quarto da tela: "workbench.secondarySideBar.defaultVisibility": "hidden".
#
# As chaves entram no settings.json que o zera-home-icpc copia para a home
# limpa (o boot não escreve na home), logo depois do "{" do arquivo
# publicado; chave que o arquivo já tem fica como está.
nb3_vscode_chaves() {
    printf '%s\n' \
        '"workbench.welcomePage.experimentalOnboarding": false' \
        '"chat.disableAIFeatures": true' \
        '"workbench.secondarySideBar.defaultVisibility": "hidden"'
}

nb3_post_vscode() {
    _vs=${rootmnt?}/usr/share/maratona-usuario-icpc/editores-config/.config/Code/User/settings.json
    [ -f "$_vs" ] || return 0
    _vs_faltam=$(nb3_vscode_chaves | while IFS= read -r _vs_par; do
        grep -qF "${_vs_par%%:*}" "$_vs" || printf '\t%s,\n' "$_vs_par"
    done)
    [ -n "$_vs_faltam" ] || return 0
    if [ "$(sed -n 1p "$_vs")" != "{" ]; then
        nb_warn "VS Code settings.json is not in the expected form - AI features left on"
        return 0
    fi
    { printf '{\n%s\n' "$_vs_faltam" && sed 1d "$_vs"; } > "$_vs.nb3" && mv "$_vs.nb3" "$_vs"
}
