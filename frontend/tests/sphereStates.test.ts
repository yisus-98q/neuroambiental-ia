// Estados de la esfera del asistente (node --test): el estado se deriva de señales reales, no es decorativo.
import assert from "node:assert/strict";
import test from "node:test";
import { approach, cssFallbackState, deriveSphereState, LOOKS, OUTCOME_MS, STATE_LABEL, THINKING_AFTER_MS, type Signals, type SphereState } from "../src/components/assistant/sphereStates.ts";

const base: Signals = { phase: "inactivo", executing: false, waitingMs: 0, outcome: null };
const sig = (o: Partial<Signals>): Signals => ({ ...base, ...o });

test("cada fase real del asistente produce su estado", () => {
  assert.equal(deriveSphereState(base), "IDLE");
  assert.equal(deriveSphereState(sig({ phase: "escuchando" })), "LISTENING");
  assert.equal(deriveSphereState(sig({ phase: "respondiendo" })), "SPEAKING");
  assert.equal(deriveSphereState(sig({ phase: "confirmar" })), "CONFIRMING");
  assert.equal(deriveSphereState(sig({ phase: "procesando" })), "PROCESSING");
});

test("procesar pasa a THINKING solo cuando el servidor realmente tarda, y a EXECUTING si hay una acción autorizada", () => {
  assert.equal(deriveSphereState(sig({ phase: "procesando", waitingMs: THINKING_AFTER_MS - 1 })), "PROCESSING");
  assert.equal(deriveSphereState(sig({ phase: "procesando", waitingMs: THINKING_AFTER_MS })), "THINKING");
  assert.equal(deriveSphereState(sig({ phase: "procesando", executing: true })), "EXECUTING");
  assert.equal(deriveSphereState(sig({ phase: "procesando", executing: true, waitingMs: 9000 })), "EXECUTING");
});

test("los resultados transitorios tienen prioridad: error e interrupción ganan a la fase; éxito solo en reposo", () => {
  assert.equal(deriveSphereState(sig({ phase: "respondiendo", outcome: "error" })), "ERROR");
  assert.equal(deriveSphereState(sig({ phase: "procesando", outcome: "interrumpido" })), "INTERRUPTED");
  assert.equal(deriveSphereState(sig({ outcome: "ok" })), "SUCCESS");
  assert.equal(deriveSphereState(sig({ phase: "escuchando", outcome: "ok" })), "LISTENING");   // no tapa lo que está pasando
});

test("los 10 estados tienen aspecto, texto y equivalente CSS; los 9 pedidos son distintos entre sí", () => {
  const all = Object.keys(LOOKS) as SphereState[];
  assert.equal(all.length, 10);
  for (const s of all) {
    assert.ok(STATE_LABEL[s].length > 3, s);
    assert.ok(["inactivo", "escuchando", "procesando", "respondiendo", "confirmar"].includes(cssFallbackState(s)), s);
    const l = LOOKS[s];
    assert.ok(l.glow > 0 && l.speed > 0 && l.color.every((c) => c >= 0 && c <= 1), s);
  }
  const keys = new Set(all.map((s) => JSON.stringify(LOOKS[s])));
  assert.equal(keys.size, all.length);   // ningún estado comparte exactamente el mismo aspecto
  assert.ok(OUTCOME_MS.error > OUTCOME_MS.ok);   // un error se ve más tiempo que un éxito
});

test("approach converge sin pasarse y no depende de los fps", () => {
  let a = 0;
  for (let i = 0; i < 60; i++) a = approach(a, 1, 1 / 60);
  let b = 0;
  for (let i = 0; i < 30; i++) b = approach(b, 1, 1 / 30);
  assert.ok(Math.abs(a - b) < 1e-9 && a < 1 && a > 0.99);
  assert.equal(approach(0.5, 0.5, 1), 0.5);
  assert.equal(approach(0, 1, 0), 0);
});
