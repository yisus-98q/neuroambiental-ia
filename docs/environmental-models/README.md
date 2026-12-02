# Modelos ambientales — fichas (entradas, salidas, unidades, supuestos, métricas)

Estado de cada modelo: `EXISTENTE` (en el código), `IMPLEMENTADO` (neurosim, con pruebas), `DISEÑADO` (aprobado, sin implementar).
Ningún modelo está **calibrado** con eventos medidos; todos los resultados de simulación llevan procedencia `simulado`.

| # | Modelo | Estado | Entradas (unidades) | Salidas (unidades) | Supuestos principales | Métrica de verificación | Referencia |
|---|---|---|---|---|---|---|---|
| 1 | Caída de rocas (masa concentrada) | EXISTENTE (`simulator/rockfall.py`) | DEM (m), masa (kg), Rn, μ (–) | trayectorias, energía (kJ), alcance (m) | sin rotación ni fragmentación | ver NEURO_ROCKFALL_VALIDACION.md | docs/NEURO_ROCKFALL_MODELO_FISICO.md |
| 2 | Escenarios sintéticos 64×64 | EXISTENTE (`neuro3d/hazards.py`) | parámetros declarados | intensidad por celda | autómata celular, «bañera», Fahrböschung | pruebas de regresión | docstring del módulo |
| 3 | Lluvia → infiltración | IMPLEMENTADO (`neurosim/hydro.py`) | intensidad (mm/h), hietograma, Ks (m/s), porosidad efectiva | lluvia efectiva (m/s), saturación (–) | tasa Ks hasta llenar el suelo (límite inferior de Green-Ampt) | balance hídrico (error ~1e-15) | USDA-NRCS TR-55; Horton (1940) |
| 4 | Agua somera local-inercial | IMPLEMENTADO (`neurosim/hydro.py`) | z (m), h (m), Manning n (s/m^1/3) | h (m), q (m²/s), v (m/s) | término convectivo despreciado | balance de masa; Ritter (1892) | Bates et al. (2010); de Almeida et al. (2012) |
| 5 | Erosión / depósito | IMPLEMENTADO (`neurosim/sediment.py`) | τ (Pa), τc (Pa), M (kg/m²/s), w_s (m/s) | Δz (m), c_sed (–) | una clase de grano en suspensión; solo con reología agua | conservación de sedimento (error ~1e-15); agua quieta no erosiona | modelos de exceso de cortante (p. ej. Partheniades, 1965) |
| 6 | Flujo de detritos (barro, huayco) | IMPLEMENTADO (`neurosim/swe.py`) | μ (–), ξ (m/s²) | h, v, llegada (s), presión ρv² (kPa) | aguas someras completas (HLL + Chen y Noelle 2017) con Voellmy, una fase | Ritter (L1 < 2 %), régimen uniforme exacto (< 4 %), detención con pendiente < μ | Voellmy (1955); RAMMS (Christen et al., 2010) |
| 7 | Aluvión (desborde de laguna) | IMPLEMENTADO (`neurosim/events.py`) | volumen (m³), reología | h, v, llegada, presión | liberación instantánea (caso desfavorable), sin modelo de brecha | volumen exacto de la laguna; balance de masa | literatura de GLOF (Cordillera Blanca) |
| 8 | Deslizamiento por saturación | IMPLEMENTADO (`neurosim/stability.py`, sin sismo) | cohesión (kPa), φ (°), γ (kN/m³), espesor (m), saturación (–) | FS (–), volumen liberado (m³) | talud infinito, flujo paralelo a la pendiente | FS = 1 en casos límite | SHALSTAB (Montgomery & Dietrich, 1994) |
| 9 | Vivienda: daño potencial | IMPLEMENTADO (`neurosim/housing.py`) | tipología (adobe, tapial, quincha, piedra con barro, albañilería confinada), h, h·v, duración (h), ρv² (kPa) | daño potencial (4 niveles) | **ilustrativo**; no estructural; las viviendas no desvían el flujo; umbrales de adobe/tapial/quincha = supuesto declarado | monotonía (más agua nunca reduce el daño); confinada ≥ resistencia que adobe | Clausen y Clark (1990); Kelman y Spence (2004); Zanchetta et al. (2004); Jakob et al. (2012); revisar con SENCICO / CENEPRED |
| 10 | Evacuación | IMPLEMENTADO (`neurosim/evacuation.py`) | h (m), h·v (m²/s), tiempos de peligro (s), pendiente | rutas, tiempos (min), estado (llega / no llega / atrapado) | Dijkstra en el tiempo; niños: h ≤ 0,5 m y h·v ≤ 0,4; adultos: h ≤ 1,2 m y h·v ≤ 0,6; detritos > 0,1 m intransitable; niños al 70 % de la velocidad; sin congestión | tiempo en llano = Tobler exacto; bloqueo por llegada del flujo; alerta temprana nunca empeora | Cox, Shand y Blacka (2010) AR&R P10; Tobler (1993) |
| 11 | Sequía / friaje | DISEÑADO (índices, sin física 3D) | precipitación, temperatura | índices | — | — | SENAMHI (por documentar) |

**Pendiente de completar en la implementación**: valores por material con su fuente, y referencias completas.
Si un parámetro no tiene fuente, se marca como **supuesto declarado**.
