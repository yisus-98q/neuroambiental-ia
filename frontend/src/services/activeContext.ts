/** Elemento activo de la pantalla actual (p. ej. la ejecución de NEURO 3D SIMULATOR que se está viendo).
    NEUROVOICE lo envía como `context_ref` para responder con los resultados REALES de ese elemento. */
let ref: string | null = null;

export const activeContext = {
  get: (): string | null => ref,
  set: (value: string | null) => { ref = value; },
};
