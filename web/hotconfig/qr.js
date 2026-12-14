// O código curto da máquina no hotconfig: comparar o que se digita, extrair
// o código do QR lido, desenhar um QR e ler um pela câmera.
//
// O código é um apelido (services/codigo_maquina.py): 4 símbolos do base32 de
// Crockford tirados do MAC, 5 ou mais quando duas máquinas da sede colidem.
// Por isso a busca é por PREFIXO: a tela de bloqueio que mostrava "V26A"
// antes de a colisão existir continua achando a máquina.
import { qrcode } from "/vendor/qrcode.js";

// o que se digita errado no celular: O no lugar de 0, I e L no lugar de 1
export const normalizarCodigo = (s) =>
  String(s ?? "").toUpperCase().replace(/O/g, "0").replace(/[IL]/g, "1").replace(/[^0-9A-Z]/g, "");

// As máquinas cujo código começa com o texto. Com o código exato de uma, só
// ela: "V26A" não pode abrir o escolhedor por causa de um "V26AX" vizinho.
export const acharPorCodigo = (maquinas, texto) => {
  const q = normalizarCodigo(texto);
  if (q.length < 3) return [];
  const exata = maquinas.filter((m) => m.code === q);
  if (exata.length) return exata;
  return maquinas.filter((m) => (m.code || "").startsWith(q));
};

// O texto lido do QR vira código só se for o QR da tela de bloqueio (o
// endereço /m/<código>) ou um código puro. Qualquer outro QR (inclusive o do
// botão Celular, que leva a chave da sede) é ignorado.
const CODIGO_PURO = /^[0-9A-Za-z]{4,12}$/;

export const codigoDoQr = (texto) => {
  const s = String(texto ?? "").trim();
  let url = null;
  try {
    url = new URL(s);
  } catch {
    url = null;
  }
  if (url) {
    const partes = url.pathname.split("/").filter(Boolean);
    const ok = (url.protocol === "https:" || url.protocol === "http:") && partes.length === 2 && partes[0] === "m";
    return ok && /^[0-9A-Za-z]{3,12}$/.test(partes[1]) ? normalizarCodigo(partes[1]) : "";
  }
  return CODIGO_PURO.test(s) ? normalizarCodigo(s) : "";
};

const SVG = "http://www.w3.org/2000/svg";

// O QR como <svg> montado por DOM (o texto, que pode ser o link com a chave,
// nunca passa por innerHTML). Margem de 4 módulos, que o leitor exige.
export const desenharQr = (texto, lado = 240) => {
  const q = qrcode(0, "M");
  q.addData(texto);
  q.make();
  const n = q.getModuleCount();
  const total = n + 8;
  let d = "";
  for (let y = 0; y < n; y++) {
    for (let x = 0; x < n; x++) {
      if (!q.isDark(y, x)) continue;
      let fim = x;
      while (fim + 1 < n && q.isDark(y, fim + 1)) fim++;
      d += `M${x + 4} ${y + 4}h${fim - x + 1}v1h-${fim - x + 1}z`;
      x = fim;
    }
  }
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", `0 0 ${total} ${total}`);
  svg.setAttribute("width", lado);
  svg.setAttribute("height", lado);
  svg.setAttribute("shape-rendering", "crispEdges");
  svg.setAttribute("role", "img");
  const fundo = document.createElementNS(SVG, "rect");
  fundo.setAttribute("width", total);
  fundo.setAttribute("height", total);
  fundo.setAttribute("fill", "#fff");
  const caminho = document.createElementNS(SVG, "path");
  caminho.setAttribute("d", d);
  caminho.setAttribute("fill", "#000");
  svg.append(fundo, caminho);
  return svg;
};

// O jsQR (260 KB) só desce quando o navegador não tem leitor próprio: o
// Chrome do Android tem `BarcodeDetector`; o Safari do iPhone, não.
let jsQRPromessa = null;
const carregarJsQR = () => {
  if (!jsQRPromessa) {
    jsQRPromessa = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = "/vendor/jsQR.js";
      s.onload = () => (window.jsQR ? resolve(window.jsQR) : reject(new Error("jsQR")));
      s.onerror = () => {
        jsQRPromessa = null;
        reject(new Error("jsQR"));
      };
      document.head.append(s);
    });
  }
  return jsQRPromessa;
};

const detectorNativo = async () => {
  if (!("BarcodeDetector" in window)) return null;
  try {
    const formatos = await window.BarcodeDetector.getSupportedFormats();
    if (!formatos.includes("qr_code")) return null;
    return new window.BarcodeDetector({ formats: ["qr_code"] });
  } catch {
    return null;
  }
};

// Liga a câmera traseira no <video> e chama `aoLer(codigo)` no primeiro QR da
// tela de bloqueio. Devolve `parar()`, que desliga a câmera (a luz do celular
// apaga); quem chama TEM de chamar ao sair da tela. Lança se não houver câmera
// ou permissão: quem chama oferece digitar o código.
export const lerPelaCamera = async (video, aoLer) => {
  const fluxo = await navigator.mediaDevices.getUserMedia({
    video: { facingMode: { ideal: "environment" } },
    audio: false,
  });
  let ativo = true;
  const parar = () => {
    ativo = false;
    for (const trilha of fluxo.getTracks()) trilha.stop();
    video.srcObject = null;
  };
  // o iPhone só toca vídeo dentro da página com playsinline e mudo
  video.setAttribute("playsinline", "");
  video.muted = true;
  video.srcObject = fluxo;
  await video.play();

  const nativo = await detectorNativo();
  const jsQR = nativo ? null : await carregarJsQR();
  const quadro = document.createElement("canvas");
  const ctx = quadro.getContext("2d", { willReadFrequently: true });

  const ler = async () => {
    if (!ativo) return;
    let texto = "";
    try {
      if (nativo) {
        const achados = await nativo.detect(video);
        texto = achados.length ? achados[0].rawValue : "";
      } else if (video.videoWidth) {
        // o quadro reduzido: o jsQR em 1080p trava o celular
        const escala = Math.min(1, 640 / video.videoWidth);
        quadro.width = Math.round(video.videoWidth * escala);
        quadro.height = Math.round(video.videoHeight * escala);
        ctx.drawImage(video, 0, 0, quadro.width, quadro.height);
        const img = ctx.getImageData(0, 0, quadro.width, quadro.height);
        const achado = jsQR(img.data, img.width, img.height, { inversionAttempts: "dontInvert" });
        texto = achado ? achado.data : "";
      }
    } catch {
      texto = "";
    }
    const codigo = codigoDoQr(texto);
    if (codigo && ativo) {
      parar();
      aoLer(codigo);
      return;
    }
    setTimeout(ler, 180);
  };
  ler();
  return parar;
};
