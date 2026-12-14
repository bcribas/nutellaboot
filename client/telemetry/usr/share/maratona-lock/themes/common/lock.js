// Base compartilhada pelos temas da tela de bloqueio.
//
// ATENÇÃO: script CLÁSSICO de propósito (window.NB3Lock), não módulo ES.
// Os temas são carregados de file:// dentro do WebKit; imports de módulo são
// bloqueados por CORS nesse esquema (origem "null") e a tela abriria em
// branco na máquina do competidor.
//
// Os dados chegam por query string (o maratona-wait injeta), então a tela
// funciona sem rede — requisito de sala de prova.

(function (global) {
  const MSG = {
    pt: {
      title: "Aguarde",
      dont_touch: "NÃO mexa no mouse nem no teclado",
      wait: "A prova vai começar. Aguarde a orientação da equipe.",
      seat: "Lugar",
      low_disk: "Pouco espaço em disco nesta máquina: chame a organização antes de começar.",
      code_label: "Código desta máquina",
      no_team_yet: "Ainda sem time",
      staff_scan: "Equipe da sede: leia o QR com o hotconfig no celular, ou digite o código.",
      machine: "máquina",
    },
    en: {
      title: "Please wait",
      dont_touch: "Do NOT touch the mouse or the keyboard",
      wait: "The contest is about to start. Please wait for the staff.",
      seat: "Seat",
      low_disk: "Low disk space on this machine: call the staff before starting.",
      code_label: "Code of this machine",
      no_team_yet: "No team yet",
      staff_scan: "Site staff: scan the QR code with hotconfig on a phone, or type the code.",
      machine: "machine",
    },
    es: {
      title: "Espere",
      dont_touch: "NO toque el ratón ni el teclado",
      wait: "La prueba va a comenzar. Espere las indicaciones del equipo.",
      seat: "Puesto",
      low_disk: "Poco espacio en disco en esta máquina: llame a la organización antes de empezar.",
      code_label: "Código de esta máquina",
      no_team_yet: "Todavía sin equipo",
      staff_scan: "Equipo de la sede: lea el QR con el hotconfig en el celular, o escriba el código.",
      machine: "máquina",
    },
  };

  const params = new URLSearchParams(location.search);
  const lang = MSG[params.get("lang")] ? params.get("lang") : "pt";

  // O maratona-wait codifica uma vez e o URLSearchParams já decodifica: o
  // decodeURIComponent a mais quebrava com um "%" no nome do time ("100%") e a
  // tela saía sem time. Fica como reserva para quem codificou duas vezes.
  function info() {
    const bruto = params.get("info") || "{}";
    for (const texto of [bruto, null]) {
      try {
        const v = JSON.parse(texto === null ? decodeURIComponent(bruto) : texto);
        if (v && typeof v === "object") return v;
      } catch (e) {}
    }
    return {};
  }

  // Avisa quando alguém encosta no mouse/teclado, com escalada visual.
  function watchInput(onTouch) {
    let level = 0;
    let timer = null;
    const bump = function () {
      level = Math.min(level + 1, 3);
      onTouch(level);
      clearTimeout(timer);
      timer = setTimeout(function () {
        level = 0;
        onTouch(0);
      }, 4000);
    };
    let lastMove = 0;
    addEventListener("mousemove", function () {
      const now = Date.now();
      if (now - lastMove > 400) {
        lastMove = now;
        bump();
      }
    });
    addEventListener("keydown", bump);
    addEventListener("mousedown", bump);
    addEventListener("wheel", bump);
  }

  // Trilíngue: a mensagem principal aparece nos três idiomas, com destaque no
  // idioma configurado — a sala pode ter gente de vários países.
  function allLanguages(key) {
    return ["pt", "en", "es"].map(function (l) {
      return { lang: l, text: MSG[l][key], primary: l === lang };
    });
  }

  // Preenche os elementos comuns a todos os temas.
  function fillCommon(data, t) {
    data = data || {};
    const set = function (sel, text) {
      const el = document.querySelector(sel);
      if (el) el.textContent = text;
    };
    const team = data.team || {};
    const org = data.organization || {};
    set("#teamname", team.display_name || team.name || t.title);
    set("#org", org.name || "");
    set("#seat", data.seat ? t.seat + " " + data.seat : "");
    set("#site", data.site || "");
    const logo = document.querySelector("#logo");
    if (logo && org.logo_url) {
      const img = document.createElement("img");
      img.alt = "";
      img.src = org.logo_url;
      logo.replaceChildren(img);
    }
    // home abaixo do mínimo da prova: o servidor segura o destrave da sala, e
    // o time e o fiscal precisam saber por quê
    if (data.warning === "low_disk" && !document.querySelector("#nb3-low-disk")) {
      const aviso = document.createElement("div");
      aviso.id = "nb3-low-disk";
      aviso.style.cssText =
        "position:fixed;left:0;right:0;bottom:0;padding:18px 24px;background:#b00020;" +
        "color:#fff;font:600 22px sans-serif;text-align:center;z-index:9999";
      allLanguages("low_disk").forEach(function (m) {
        const linha = document.createElement("div");
        linha.textContent = m.text;
        if (!m.primary) linha.style.opacity = "0.85";
        aviso.appendChild(linha);
      });
      document.body.appendChild(aviso);
    }
    const messages = document.querySelector("#messages");
    if (messages) {
      messages.innerHTML = allLanguages("wait")
        .map(function (m) {
          return '<div class="line' + (m.primary ? " primary" : "") + '">' + m.text + "</div>";
        })
        .join("");
    }
    const alertBox = document.querySelector("#alert");
    if (alertBox) {
      const txt = alertBox.querySelector(".txt");
      if (txt) {
        txt.innerHTML = allLanguages("dont_touch")
          .map(function (m) {
            return m.text;
          })
          .join("<br>");
      }
    }
    fillMachine(data, t);
  }

  // O código curto da máquina (bloco `machine` do lockinfo, que só vem para a
  // tela que pede `tela=2`). Sem time, o QR grande e o código tomam o lugar do
  // logo e do nome; com time, um selo pequeno no canto, para trocar o time.
  // O QR leva só o endereço /m/<código>: a leitura é no hotconfig da equipe.
  // Montado aqui e não em cada tema, para os três temas terem o mesmo.
  var ESTILO_MAQUINA =
    "#nb3-maquina{display:flex;align-items:center;gap:4vw;text-align:left}" +
    "#nb3-maquina .qr{width:min(44vh,30vw);height:min(44vh,30vw);padding:1.2vh;background:#fff;border-radius:14px;flex-shrink:0}" +
    "#nb3-maquina .qr img,#nb3-canto .qr img{width:100%;height:100%;display:block}" +
    "#nb3-maquina .txt{display:flex;flex-direction:column;gap:1.4vh;max-width:48vw}" +
    "#nb3-maquina .rot{font-size:clamp(14px,1.6vw,22px);opacity:.7}" +
    "#nb3-maquina .cod{font:800 clamp(48px,10vw,150px)/1 ui-monospace,'DejaVu Sans Mono',Menlo,monospace;letter-spacing:.1em}" +
    "#nb3-maquina .chip{align-self:flex-start;padding:4px 14px;border-radius:999px;background:#3a2f12;color:#f2c14e;font-weight:600;font-size:clamp(14px,1.4vw,20px)}" +
    "#nb3-maquina .linha{font-size:clamp(13px,1.3vw,18px);opacity:.7}" +
    "#nb3-maquina .linha.primary{font-size:clamp(15px,1.6vw,22px);opacity:1}" +
    "#nb3-canto{position:fixed;right:20px;bottom:16px;display:flex;align-items:center;gap:12px;padding:8px 14px 8px 8px;border-radius:10px;" +
    "background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.12);text-align:left}" +
    "#nb3-canto .qr{width:72px;height:72px;padding:3px;background:#fff;border-radius:6px}" +
    "#nb3-canto .rot{font-size:12px;opacity:.7}" +
    "#nb3-canto .cod{font:800 28px/1.1 ui-monospace,'DejaVu Sans Mono',Menlo,monospace;letter-spacing:3px}";

  function no(tag, classe, texto) {
    var e = document.createElement(tag);
    if (classe) e.className = classe;
    if (texto) e.textContent = texto;
    return e;
  }

  function quadroQr(src) {
    var q = no("div", "qr");
    var img = document.createElement("img");
    img.alt = "";
    img.src = src;
    q.appendChild(img);
    return q;
  }

  function fillMachine(data, t) {
    var maq = data && data.machine;
    if (!maq || !maq.code || document.querySelector("#nb3-maquina,#nb3-canto")) return;
    var estilo = document.createElement("style");
    estilo.textContent = ESTILO_MAQUINA;
    document.head.appendChild(estilo);
    if (maq.bound) {
      var canto = no("div", "");
      canto.id = "nb3-canto";
      if (maq.qr) canto.appendChild(quadroQr(maq.qr));
      var c = no("div", "");
      c.appendChild(no("div", "rot", t.machine));
      c.appendChild(no("div", "cod", maq.code));
      canto.appendChild(c);
      document.body.appendChild(canto);
      return;
    }
    ["#logo", "#teamname", "#org", "#seat"].forEach(function (sel) {
      var e = document.querySelector(sel);
      if (e) e.style.display = "none";
    });
    var bloco = no("div", "");
    bloco.id = "nb3-maquina";
    if (maq.qr) bloco.appendChild(quadroQr(maq.qr));
    var txt = no("div", "txt");
    txt.appendChild(no("div", "rot", t.code_label));
    txt.appendChild(no("div", "cod", maq.code));
    txt.appendChild(no("div", "chip", t.no_team_yet));
    allLanguages("staff_scan").forEach(function (m) {
      txt.appendChild(no("div", "linha" + (m.primary ? " primary" : ""), m.text));
    });
    bloco.appendChild(txt);
    var msgs = document.querySelector("#messages");
    if (msgs && msgs.parentNode) msgs.parentNode.insertBefore(bloco, msgs);
    else document.body.appendChild(bloco);
  }

  global.NB3Lock = {
    MSG: MSG,
    lang: lang,
    t: MSG[lang],
    info: info,
    watchInput: watchInput,
    allLanguages: allLanguages,
    fillCommon: fillCommon,
    fillMachine: fillMachine,
  };
})(window);
