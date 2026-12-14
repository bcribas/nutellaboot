# Bibliotecas de terceiros

Copiadas sem alteração do pacote publicado no npm. As telas não usam CDN: o
que a tela carrega sai deste servidor. Nenhuma passa pelos testes de estilo de
`web/` (`tests/test_web_js.py` pula esta pasta); a conferência é o sha256
abaixo (`tests/test_vendor.py`).

| Arquivo | Pacote | Licença | Para quê |
|---|---|---|---|
| `qrcode.js` | `qrcode-generator` 2.0.4 (`dist/qrcode.mjs`), Kazuhiko Arase | MIT (`qrcode.LICENSE`) | desenhar o QR do link do hotconfig no botão Celular |
| `jsQR.js` | `jsqr` 1.4.0 (`dist/jsQR.js`), Cosmo Wolfe | Apache 2.0 (`jsQR.LICENSE`) | ler o QR da tela de bloqueio pela câmera onde o navegador não tem `BarcodeDetector` (iPhone) |

O `jsQR.js` só é baixado quando o navegador não tem leitor de QR próprio.

Para atualizar: `npm pack <pacote>@<versão>`, copie o arquivo de `dist/` e
troque o sha256 no teste.
