/* Punto único de acceso a la voz. Para añadir un proveedor (Vosk, Whisper local, Piper…), impleméntelo con las interfaces de
   types.ts y agréguelo a estas listas: el asistente no cambia. Sin proveedores de pago ni de nube: no están autorizados. */
import { createVoiceRegistry } from "./registry";
import { browserTts, webSpeechStt } from "./webSpeech";

export const voice = createVoiceRegistry([webSpeechStt], [browserTts], () => {
  try { return localStorage; } catch { return null; }
});
export { TEST_SENTENCE } from "./types";
export type { SttProvider, SttSession, TtsHandle, TtsProvider, VoiceInfo } from "./types";
