/* Contratos de voz del asistente. El núcleo conversacional (FloatingAssistant) SOLO conoce estas interfaces:
   para cambiar de reconocedor (STT) o de sintetizador (TTS) se registra otro proveedor, sin tocar la conversación.
   Cada proveedor declara su tipo y su política de privacidad: la persona debe poder saber a dónde va su voz. */

export type ProviderKind = "navegador" | "local" | "nube";

// ───────────── Reconocimiento de voz (STT) ─────────────
export interface SttOptions { lang: string; continuous: boolean }
export interface SttEvents {
  onFinal(text: string): void;         // texto reconocido (en modo no continuo, todo lo dicho en una sola cadena)
  onError(code: string): void;         // «not-allowed» = sin permiso de micrófono; el resto, el código del proveedor
  onEnd(): void;                       // el reconocedor terminó (por sí solo, por stop o por abort)
}
export interface SttSession { stop(): void; abort(): void }
export interface SttProvider {
  id: string; label: string; kind: ProviderKind;
  privacy: string;                     // a dónde va el audio, dicho sin adornos
  available(): boolean;
  start(opts: SttOptions, ev: SttEvents): SttSession;
}

// ───────────── Síntesis de voz (TTS) ─────────────
export interface TtsOptions { lang: string; volume: number; rate?: number; voiceId?: string }
export interface TtsEvents {
  onStart?(): void;                    // empezó a sonar (sirve para medir la latencia)
  onBoundary?(): void;                 // límite de palabra: pulso REAL para animar la esfera
  onEnd(): void;                       // terminó, se cortó o falló (siempre se llama una vez)
  onError?(code: string): void;
}
export interface TtsHandle { cancel(): void }
export interface VoiceInfo { id: string; name: string; lang: string; local: boolean }
export interface TtsProvider {
  id: string; label: string; kind: ProviderKind; privacy: string;
  available(): boolean;
  voices(lang?: string): VoiceInfo[];
  speak(text: string, opts: TtsOptions, ev: TtsEvents): TtsHandle;
}

/** Texto fijo para comparar voces en igualdad de condiciones. */
export const TEST_SENTENCE = "Hola, soy el asistente de Neuroambiental. La simulación terminó: en el escenario con alerta temprana más personas llegaron a salvo.";
