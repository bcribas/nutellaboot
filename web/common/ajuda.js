// O "?" de cada tela: abre ao lado o trecho do manual que fala da tela atual.
//
// O texto é o do manual (/manual/<idioma>/), não uma cópia: cada passo a passo
// é escrito uma vez por idioma, e o painel mostra a <section> cujo id a tela
// pede. A tela diz onde está por uma função (`montarAjuda(() => "imagem")`),
// porque o console e o hotconfig trocam de aba sem trocar de página.

import { currentLang, t } from "/common/i18n.js";

let contexto = () => "inicio";
let botao = null;
let painel = null;
const manuais = new Map(); // idioma -> Promise<Document>

const manual = (lang) => {
  if (!manuais.has(lang)) {
    const pedido = fetch(`/manual/${lang}/`)
      .then((r) => {
        if (!r.ok) throw new Error(String(r.status));
        return r.text();
      })
      .then((texto) => new DOMParser().parseFromString(texto, "text/html"));
    // falhou uma vez (servidor reiniciando): a próxima abertura tenta de novo
    pedido.catch(() => manuais.delete(lang));
    manuais.set(lang, pedido);
  }
  return manuais.get(lang);
};

const aberto = () => Boolean(painel && !painel.hidden);

const no = (tag, attrs = {}, ...filhos) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  e.append(...filhos);
  return e;
};

// A seção vem do manual, que mora em /manual/<idioma>/: endereço relativo lá
// (fig/..., #outra-secao) precisa virar absoluto aqui.
const ajustarEnderecos = (raiz, lang) => {
  const base = new URL(`/manual/${lang}/`, location.origin);
  for (const img of raiz.querySelectorAll("img[src]")) {
    img.src = new URL(img.getAttribute("src"), base).href;
    img.loading = "lazy";
  }
  // todo link do painel abre em outra aba: seguir um link aqui tiraria a
  // pessoa da tela de gestão no meio da prova
  for (const a of raiz.querySelectorAll("a[href]")) {
    a.href = new URL(a.getAttribute("href"), base).href;
    a.target = "_blank";
    a.rel = "noopener";
  }
  for (const s of raiz.querySelectorAll("script")) s.remove();
};

async function desenhar() {
  const lang = currentLang();
  const id = contexto() || "inicio";
  const completo = no("a", { href: `/manual/${lang}/#${id}`, target: "_blank", rel: "noopener", class: "ajuda-link" },
    t("help_open_manual"));
  const fechar = no("button", { type: "button", class: "ajuda-fechar", "aria-label": t("help_close") }, "×");
  fechar.onclick = () => fecharPainel();
  const corpo = no("div", { class: "ajuda-corpo" }, no("p", { class: "muted" }, t("loading")));
  painel.replaceChildren(no("div", { class: "ajuda-topo" }, no("strong", {}, t("help_title")), completo, fechar), corpo);
  try {
    const doc = await manual(lang);
    const secao = doc.getElementById(id) || doc.getElementById("inicio");
    if (!secao) throw new Error(id);
    const copia = document.importNode(secao, true);
    copia.removeAttribute("id"); // o id é do manual; aqui não pode colidir com a tela
    ajustarEnderecos(copia, lang);
    corpo.replaceChildren(copia);
  } catch {
    corpo.replaceChildren(no("p", { class: "msg warn" }, t("help_unavailable")));
  }
}

function abrirPainel() {
  if (!painel) {
    painel = no("aside", { class: "ajuda-painel", role: "complementary", tabindex: "-1" });
    document.body.append(painel);
  }
  painel.hidden = false;
  document.body.classList.add("ajuda-aberta");
  botao.setAttribute("aria-expanded", "true");
  // o foco vai para o painel só ao abrir: redesenhar (aba nova, detalhe
  // aberto) não pode tirar o foco do que a pessoa está usando
  desenhar().then(() => {
    const fechar = painel.querySelector(".ajuda-fechar");
    if (fechar) fechar.focus();
  });
}

function fecharPainel() {
  if (!painel) return;
  painel.hidden = true;
  document.body.classList.remove("ajuda-aberta");
  botao.setAttribute("aria-expanded", "false");
  botao.focus();
}

const rotular = () => {
  botao.title = t("help_button");
  botao.setAttribute("aria-label", t("help_button"));
  if (painel) painel.setAttribute("aria-label", t("help_title"));
};

// Põe o "?" antes do seletor de idioma (ou dentro de `onde`). `qual` é o id
// da seção do manual, ou uma função que o devolve na hora de abrir.
export function montarAjuda(qual, onde = document.getElementById("lang")) {
  contexto = typeof qual === "function" ? qual : () => qual;
  if (botao) return;
  botao = no("button", { type: "button", class: "ajuda-botao", "aria-expanded": "false" }, "?");
  botao.onclick = () => (aberto() ? fecharPainel() : abrirPainel());
  if (onde && onde.parentNode) onde.before(botao);
  else document.body.append(botao);
  rotular();
  document.addEventListener("nb3:langchange", () => {
    rotular();
    if (aberto()) desenhar();
  });
  window.addEventListener("hashchange", () => {
    if (aberto()) desenhar();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && aberto() && !document.querySelector("dialog[open]")) fecharPainel();
  });
}

// A tela mudou de aba sem mudar o endereço: o painel aberto acompanha.
export function ajudaMudou() {
  if (aberto()) desenhar();
}
