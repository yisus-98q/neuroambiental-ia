/* Punto único de acceso a la voz. Para añadir un proveedor (Vosk, Whisper local, Piper…), impleméntelo con las interfaces de
   types.ts y agréguelo a estas listas: el asistente no cambia. Sin proveedores de pago ni de nube: no están autorizados. */
import { createVoiceRegistry } from "./registry";
import { piperTts } from "./piper";
import { browserTts, webSpeechStt } from "./webSpeech";

export const voice = createVoiceRegistry([webSpeechStt], [piperTts, browserTts],   // Piper si el backend lo tiene; si no, el navegador
  () => {
  try { return localStorage; } catch { return null; }
});
export { TEST_SENTENCE } from "./types";
export { probePiper } from "./piper";
export type { SttProvider, SttSession, TtsHandle, TtsProvider, VoiceInfo } from "./types";
