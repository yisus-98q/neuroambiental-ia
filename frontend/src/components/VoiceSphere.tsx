/* Esfera del asistente de voz. CSS puro (sin WebGL): funciona en equipos sin aceleración gráfica.
   Estado → aspecto: inactivo respira, escuchando emite anillos, procesando gira rápido,
   respondiendo vibra, confirmar cambia a ámbar. */
export type SphereState = "inactivo" | "escuchando" | "procesando" | "respondiendo" | "confirmar";

export function VoiceSphere({ state, size = 44 }: { state: SphereState; size?: number }) {
  return (
    <span className={`vsphere vs-${state}`} style={{ width: size, height: size }} aria-hidden>
      <span className="vs-ring" /><span className="vs-ring vs-ring2" />
      <span className="vs-core" />
    </span>
  );
}
