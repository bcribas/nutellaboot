// O modo Vincular times: o hotconfig no celular da equipe, para dizer qual
// time está em qual máquina andando pela sala.
//
// A máquina sem time mostra na tela de bloqueio um código curto e um QR que
// leva só a /m/<código>, sem chave. A leitura acontece AQUI, dentro do
// hotconfig aberto pelo link da sede: a chave continua só no link, e o código
// sozinho não dá acesso a nada. O botão Celular (no computador) mostra o QR do
// próprio link para abrir este modo no celular; esse QR leva a chave, por
// isso só aparece com o clique e fecha sozinho.
import * as api from "/common/api.js";
import { t } from "/common/i18n.js";
import { el, toast } from "/common/ui.js";
import { abrirDialogo, confirmar } from "/common/dialogo.js";
import { rosterPorId, nomeDoTime } from "./times.js";
import { acharPorCodigo, desenharQr, lerPelaCamera, normalizarCodigo } from "./qr.js";

let maquinas = [];
let caixa = null;
let aoMudar = async () => {};
let aoSair = () => {};
let pararCamera = null;
let tela = { nome: "inicio" };
// o que foi feito NESTE celular, para o Desfazer; some ao recarregar a página
const recentes = [];

const base = () => `/api/v1/site-images/${encodeURIComponent(api.imageId)}`;
const rotaVinculo = (mac) => `${base()}/machines/${encodeURIComponent(mac)}/binding`;

const vinculada = (m) => Boolean(m && m.binding && (m.binding.user_id || m.binding.name));
const timeDo = (b) => (b ? (b.user_id ? nomeDoTime(b.user_id) || b.user_id : b.name || "") : "");
const codigoDe = (m) => (m && m.code) || (m ? m.mac : "");
const acharMaquina = (mac) => maquinas.find((m) => m.mac === mac) || null;

const porTime = () => {
  const mapa = new Map();
  for (const m of maquinas) if (m.binding && m.binding.user_id) mapa.set(m.binding.user_id, m);
  return mapa;
};

const corpoDe = (b) =>
  b.user_id
    ? { user_id: b.user_id, seat: b.seat || "", source: "hotconfig" }
    : { name: b.name || "", seat: b.seat || "", source: "hotconfig" };

const ha = (quando) => {
  const min = Math.floor((Date.now() - quando) / 60000);
  return min < 1 ? t("vincular_ago_now") : t("vincular_ago_min", { n: min });
};

const pararCameraSeLigada = () => {
  if (pararCamera) pararCamera();
  pararCamera = null;
};

const irPara = (proxima) => {
  pararCameraSeLigada();
  tela = proxima;
  desenhar();
  window.scrollTo(0, 0);
};

const voltar = (rotulo, fn) => el("button", { type: "button", class: "vc-volta", onclick: fn }, rotulo);

const cabecalho = (botao, titulo) =>
  el("header", { class: "vc-cab" }, botao, el("h1", {}, titulo), el("span", { class: "vc-vazio" }));

const chips = (m) =>
  el("div", { class: "vc-chips" },
    vinculada(m) ? null : el("span", { class: "pill" }, t("no_team")),
    m.lock && m.lock.locked ? el("span", { class: "pill" }, t("locked")) : null,
    el("span", { class: `pill ${m.online ? "ok" : ""}` }, m.online ? t("online") : t("offline")));

// --- a primeira tela ----------------------------------------------------------

const progresso = () => {
  const sem = maquinas.filter((m) => !vinculada(m)).length;
  if (!rosterPorId.size) {
    return el("section", { class: "vc-progresso" },
      el("p", {}, t("vincular_progress_free", { n: maquinas.length - sem, sem })));
  }
  const vinc = porTime();
  const com = [...rosterPorId.keys()].filter((u) => vinc.has(u)).length;
  const pct = Math.round((100 * com) / rosterPorId.size);
  return el("section", { class: "vc-progresso" },
    el("p", { class: "vc-forte" }, t("vincular_progress", { n: com, total: rosterPorId.size })),
    el("div", { class: "bar" }, el("i", { style: `width:${pct}%` })),
    el("p", { class: "muted" }, t("vincular_missing", { times: rosterPorId.size - com, maquinas: sem })));
};

const desfazer = async (r) => {
  try {
    if (r.antes) await api.put(rotaVinculo(r.mac), corpoDe(r.antes));
    else await api.del(rotaVinculo(r.mac));
    if (r.outra) await api.put(rotaVinculo(r.outra.mac), corpoDe(r.outra.binding));
    recentes.splice(recentes.indexOf(r), 1);
    toast(t("vincular_undone"));
    await aoMudar();
    desenhar();
  } catch (e) {
    toast(e.message, true);
  }
};

const listaRecentes = () => {
  if (!recentes.length) return null;
  return el("section", { class: "vc-recentes" },
    el("h2", {}, t("vincular_recent")),
    ...recentes.slice(0, 8).map((r) =>
      el("div", { class: "vc-linha" },
        el("div", {},
          el("p", { class: "vc-forte" }, r.rotulo),
          el("p", { class: "muted" },
            t(r.saiu ? "vincular_recent_out" : "vincular_recent_at", { code: r.codigo }), ` · ${ha(r.quando)}`)),
        el("button", { type: "button", class: "small", onclick: () => desfazer(r) }, t("vincular_undo")))));
};

const telaInicio = () => {
  const campo = el("input", {
    type: "text", id: "vc_codigo", placeholder: "V26A", autocomplete: "off",
    autocapitalize: "characters", spellcheck: "false", class: "vc-campo-codigo",
  });
  const abrir = () => abrirCodigo(campo.value);
  campo.onkeydown = (ev) => {
    if (ev.key === "Enter") abrir();
  };
  const ajuda = el("button", { type: "button", class: "vc-volta", title: t("help_button"), onclick: () => {
    const b = document.querySelector(".ajuda-botao");
    if (b) b.click();
  } }, "?");
  caixa.append(
    el("header", { class: "vc-topo" },
      el("div", { class: "vc-sede" },
        el("span", { class: "mono vc-id" }, api.imageId),
        el("span", { class: "spacer" }),
        ajuda,
        el("button", { type: "button", class: "small", onclick: () => aoSair() }, t("vincular_panel"))),
      el("h1", {}, t("vincular_title"))),
    progresso(),
    el("button", { type: "button", class: "primary vc-grande", onclick: () => irPara({ nome: "camera" }) },
      t("vincular_scan")),
    el("div", { class: "vc-digitar" },
      el("label", { for: "vc_codigo" }, t("vincular_type_label")),
      el("div", { class: "vc-junto" }, campo, el("button", { type: "button", onclick: abrir }, t("vincular_open")))));
  // o append do DOM escreveria "null" na tela
  const recentesBox = listaRecentes();
  if (recentesBox) caixa.append(recentesBox);
};

// --- a câmera -------------------------------------------------------------------

const telaCamera = () => {
  const video = el("video", { class: "vc-video", autoplay: true, playsinline: true });
  const estado = el("p", { class: "muted vc-centro" }, t("loading"));
  caixa.append(
    cabecalho(voltar(t("cancel"), () => irPara({ nome: "inicio" })), t("vincular_scan_title")),
    el("p", { class: "vc-centro" }, t("vincular_scan_hint")),
    el("div", { class: "vc-visor" }, video),
    estado,
    el("button", { type: "button", class: "vc-grande", onclick: () => irPara({ nome: "inicio" }) },
      t("vincular_type_instead")));
  const minha = tela;
  lerPelaCamera(video, (codigo) => {
    pararCamera = null;
    if (tela === minha) abrirCodigo(codigo);
  })
    .then((parar) => {
      // saiu da tela enquanto a câmera ligava: desliga já
      if (tela !== minha) parar();
      else {
        pararCamera = parar;
        estado.textContent = "";
      }
    })
    .catch(() => {
      if (tela === minha) estado.textContent = t("vincular_camera_error");
    });
};

// --- de código para máquina -------------------------------------------------------

const abrirMaquina = (m) => irPara({ nome: vinculada(m) ? "maquina" : "time", mac: m.mac });

const abrirCodigo = (texto) => {
  const achadas = acharPorCodigo(maquinas, texto);
  if (achadas.length === 1) return abrirMaquina(achadas[0]);
  if (achadas.length > 1) return irPara({ nome: "escolher", macs: achadas.map((m) => m.mac) });
  const cod = normalizarCodigo(texto);
  toast(cod ? t("vincular_not_found", { code: cod }) : t("vincular_type_label"), true);
  if (tela.nome !== "inicio") irPara({ nome: "inicio" });
};

const telaEscolher = () => {
  caixa.append(
    cabecalho(voltar(t("cancel"), () => irPara({ nome: "inicio" })), t("vincular_which")),
    el("p", { class: "muted" }, t("vincular_which_help")),
    ...tela.macs.map(acharMaquina).filter(Boolean).map((m) =>
      el("button", { type: "button", class: "vc-time", onclick: () => abrirMaquina(m) },
        el("span", {}, el("b", { class: "mono" }, codigoDe(m)), el("span", { class: "muted" }, m.mac)),
        el("span", { class: "muted" }, timeDo(m.binding) || t("no_team")))));
};

// --- escolher o time de uma máquina -------------------------------------------------

const cartaoMaquina = (m) =>
  el("section", { class: "vc-maquina" },
    el("p", { class: "vc-codigo" }, codigoDe(m)),
    el("div", { class: "vc-junto" }, chips(m), el("span", { class: "mono muted vc-mac" }, m.mac)));

const vincular = async (m, escolha, lugar) => {
  const vinc = porTime();
  const outra = escolha.user_id ? vinc.get(escolha.user_id) : null;
  const mudou = outra && outra.mac !== m.mac ? outra : null;
  const nome = escolha.user_id ? nomeDoTime(escolha.user_id) || escolha.user_id : escolha.name;
  if (mudou) {
    const ok = await confirmar({
      titulo: t("vincular_move_title", { team: nome }),
      texto: `${t("vincular_move_text", {
        de: codigoDe(mudou),
        seat: mudou.binding.seat || "—",
        para: codigoDe(m),
      })} ${t("vincular_move_history")}`,
      acao: t("vincular_move_do", { code: codigoDe(m) }),
    });
    if (!ok) return;
  }
  const antes = vinculada(m) ? m.binding : null;
  try {
    if (mudou) await api.del(rotaVinculo(mudou.mac));
    await api.put(rotaVinculo(m.mac), { ...escolha, seat: lugar, source: "hotconfig" });
  } catch (e) {
    toast(e.code === "user_not_in_roster" ? t("bind_not_in_roster") : e.message, true);
    await aoMudar();
    return;
  }
  recentes.unshift({
    mac: m.mac,
    codigo: codigoDe(m),
    rotulo: nome,
    antes,
    outra: mudou ? { mac: mudou.mac, binding: mudou.binding } : null,
    quando: Date.now(),
  });
  toast(t("vincular_done", { team: nome, code: codigoDe(m) }));
  await aoMudar();
  irPara({ nome: "inicio" });
};

const telaTime = () => {
  const m = acharMaquina(tela.mac);
  if (!m) return irPara({ nome: "inicio" });
  const vinc = porTime();
  let escolha = null;
  const lugarInicial = (m.binding && m.binding.seat) || "";
  const lugar = el("input", { type: "text", id: "vc_lugar", value: lugarInicial, autocomplete: "off" });
  // o lugar acompanha o time tocado (tocar o errado e depois o certo deixava o
  // lugar do errado); o que a pessoa digitou não se apaga
  let lugarDigitado = false;
  lugar.oninput = () => {
    lugarDigitado = true;
  };
  const botao = el("button", { type: "button", class: "primary vc-grande", disabled: true },
    t("vincular_bind_to", { code: codigoDe(m) }));
  botao.onclick = () => vincular(m, escolha, lugar.value.trim());

  const corpo = el("div", {});
  if (!rosterPorId.size) {
    const livre = el("input", { type: "text", id: "vc_livre", autocomplete: "off" });
    livre.oninput = () => {
      escolha = livre.value.trim() ? { name: livre.value.trim() } : null;
      botao.disabled = !escolha;
    };
    corpo.append(el("label", { for: "vc_livre" }, t("vincular_free_name")), livre,
      el("p", { class: "muted" }, t("vincular_free_help")));
  } else {
    const busca = el("input", { type: "search", id: "vc_busca", placeholder: t("vincular_team_search"), autocomplete: "off" });
    const listas = el("div", {});
    const linhaTime = (e) => {
      const org = e.organization || {};
      const onde = vinc.get(e.user_id);
      const aqui = onde && onde.mac === m.mac;
      const b = el("button", { type: "button", class: "vc-time", "aria-pressed": "false" },
        el("span", {},
          el("b", {}, e.display_name || e.name || e.user_id),
          el("span", { class: "muted" }, [org.name || org.id, e.seat ? `${t("roster_seat")} ${e.seat}` : ""].filter(Boolean).join(" · "))),
        onde ? el("span", { class: "muted" }, aqui ? t("vincular_here") : t("vincular_at", { code: codigoDe(onde) })) : null);
      b.onclick = () => {
        for (const x of listas.querySelectorAll(".vc-time")) x.setAttribute("aria-pressed", "false");
        b.setAttribute("aria-pressed", "true");
        escolha = { user_id: e.user_id };
        if (!lugarDigitado) lugar.value = e.seat || lugarInicial;
        botao.disabled = aqui;
      };
      return b;
    };
    const pintar = () => {
      const q = busca.value.trim().toLowerCase();
      const casa = (e) => {
        const org = e.organization || {};
        return !q || `${e.user_id} ${e.name} ${e.display_name || ""} ${org.name || ""} ${e.seat || ""}`.toLowerCase().includes(q);
      };
      const nome = (e) => (e.display_name || e.name || e.user_id).toLowerCase();
      const todos = [...rosterPorId.values()].filter(casa).sort((a, b) => (nome(a) < nome(b) ? -1 : 1));
      const sem = todos.filter((e) => !vinc.has(e.user_id));
      const com = todos.filter((e) => vinc.has(e.user_id));
      escolha = null;
      botao.disabled = true;
      listas.replaceChildren(
        el("h2", {}, t("vincular_without_machine", { n: sem.length })), ...sem.map(linhaTime),
        el("h2", {}, t("vincular_with_machine", { n: com.length })), ...com.map(linhaTime));
    };
    busca.oninput = pintar;
    pintar();
    corpo.append(el("label", { for: "vc_busca", class: "vh" }, t("vincular_team_search")), busca, listas);
  }

  caixa.append(
    cabecalho(voltar(t("vincular_scan_other"), () => irPara({ nome: "camera" })), t("vincular_pick_team")),
    cartaoMaquina(m),
    corpo,
    el("footer", { class: "vc-rodape" },
      el("label", { for: "vc_lugar" }, t("roster_seat")), lugar, botao));
};

// --- a máquina que já tem time ----------------------------------------------------

const tirar = async (m) => {
  const nome = timeDo(m.binding);
  const ok = await confirmar({
    titulo: t("vincular_remove_title", { code: codigoDe(m) }),
    texto: t("vincular_remove_text", { team: nome }),
    acao: t("vincular_remove"),
    perigo: true,
  });
  if (!ok) return;
  try {
    await api.del(rotaVinculo(m.mac));
  } catch (e) {
    toast(e.message, true);
    return;
  }
  recentes.unshift({ mac: m.mac, codigo: codigoDe(m), rotulo: nome, antes: m.binding, outra: null, saiu: true, quando: Date.now() });
  toast(t("bind_done"));
  await aoMudar();
  irPara({ nome: "inicio" });
};

const telaMaquina = () => {
  const m = acharMaquina(tela.mac);
  if (!m) return irPara({ nome: "inicio" });
  if (!vinculada(m)) return irPara({ nome: "time", mac: m.mac });
  const b = m.binding;
  const entrada = b.user_id ? rosterPorId.get(b.user_id) : null;
  const org = (entrada && entrada.organization) || {};
  const quando = b.bound_at ? new Date(b.bound_at * 1000).toLocaleString() : "";
  const hist = el("div", { class: "muted" }, t("loading"));
  caixa.append(
    cabecalho(voltar(t("vincular_home"), () => irPara({ nome: "inicio" })), t("vincular_machine_title", { code: codigoDe(m) })),
    el("section", { class: "vc-maquina" },
      el("div", { class: "vc-junto" }, el("p", { class: "vc-codigo" }, codigoDe(m)), chips(m)),
      el("p", { class: "vc-time-atual" }, timeDo(b)),
      el("p", { class: "muted" }, [org.name || org.id, b.seat ? `${t("roster_seat")} ${b.seat}` : ""].filter(Boolean).join(" · ")),
      el("p", { class: "muted" }, t("vincular_bound_by", { source: b.source || "—", when: quando })),
      el("p", { class: "mono muted vc-mac" }, m.mac)),
    el("button", { type: "button", class: "primary vc-grande", onclick: () => irPara({ nome: "camera" }) }, t("vincular_scan_next")),
    el("button", { type: "button", class: "vc-grande", onclick: () => irPara({ nome: "time", mac: m.mac }) }, t("vincular_change")),
    el("button", { type: "button", class: "danger vc-grande", onclick: () => tirar(m) }, t("vincular_remove")),
    el("section", { class: "vc-recentes" }, el("h2", {}, t("bind_history")), hist));
  api.get(`${rotaVinculo(m.mac)}/history?n=20`).then((d) => {
    const linhas = (d.history || []).slice().reverse();
    hist.replaceChildren(...(linhas.length ? linhas.map((h) =>
      el("p", {},
        new Date((h.event === "bound" ? h.bound_at : h.at) * 1000).toLocaleTimeString(), " · ",
        h.event === "bound" ? t("vincular_hist_bound", { team: timeDo(h) }) : t("vincular_hist_unbound"),
        el("span", { class: "muted" }, ` · ${h.source || ""}`))) : ["—"]));
  }).catch(() => (hist.textContent = "—"));
};

// --- o desenho ----------------------------------------------------------------------

const TELAS = { inicio: telaInicio, camera: telaCamera, escolher: telaEscolher, time: telaTime, maquina: telaMaquina };

function desenhar() {
  if (!caixa) return;
  caixa.replaceChildren();
  (TELAS[tela.nome] || telaInicio)();
}

export function iniciarVincular({ pane, recarregar, sair }) {
  caixa = pane;
  aoMudar = recarregar;
  aoSair = sair;
}

// a lista nova de máquinas: só a primeira tela se redesenha sozinha (nas
// outras, a escolha e a busca em andamento se perderiam)
export function informarVincular(lista) {
  maquinas = lista;
  if (caixa && !caixa.closest(".hidden") && tela.nome === "inicio") desenhar();
}

export function entrarVincular() {
  tela = { nome: "inicio" };
  desenhar();
}

export function sairVincular() {
  pararCameraSeLigada();
}

// o idioma mudou: a tela atual de novo (a câmera é religada pelo irPara)
export function redesenharVincular() {
  if (caixa && !caixa.closest(".hidden")) irPara(tela);
}

// --- o botão Celular (no computador) ---------------------------------------------------

const PRAZO_CELULAR = 120;

export function abrirCelular() {
  if (!api.linkTemChave()) {
    toast(t("celular_no_key"), true);
    return;
  }
  const link = `${location.origin}/hotconfig/${location.search}#vincular`;
  let relogio = null;
  const { corpo, rodape, fechar } = abrirDialogo({
    titulo: t("celular_title"),
    aoFechar: () => clearInterval(relogio),
  });
  corpo.append(
    el("div", { class: "celular-qr" },
      el("div", { class: "celular-moldura" }, desenharQr(link, 240)),
      el("p", {}, t("celular_help"))),
    el("p", { class: "msg warn" }, t("celular_warn")));
  const conta = el("span", { class: "muted" });
  const copiar = el("button", { type: "button" }, t("celular_copy"));
  copiar.onclick = async () => {
    try {
      await navigator.clipboard.writeText(link);
      copiar.textContent = t("copied");
    } catch {
      toast(t("error"), true);
    }
  };
  const fecharB = el("button", { type: "button", class: "primary" }, t("close"));
  fecharB.onclick = fechar;
  rodape.append(conta, copiar, fecharB);
  let resta = PRAZO_CELULAR;
  const mostrar = () => {
    const mm = Math.floor(resta / 60);
    const ss = String(resta % 60).padStart(2, "0");
    conta.textContent = t("celular_closes_in", { tempo: `${mm}:${ss}` });
  };
  mostrar();
  relogio = setInterval(() => {
    resta -= 1;
    if (resta <= 0) {
      fechar();
      return;
    }
    mostrar();
  }, 1000);
}
