# Arquitectura — Sistema de inteligencia territorial predictiva

Índice de la arquitectura. Los documentos detallados existentes **no se duplican**: se enlazan.

## Documentos existentes
| Tema | Documento |
|---|---|
| Capas, contrato ModuleDescriptor, decisiones | [../../ARCHITECTURE.md](../../ARCHITECTURE.md) |
| NEURO 3D (DEM, escenarios) | [../ARQUITECTURA_NEURO_3D.md](../ARQUITECTURA_NEURO_3D.md) |
| Simulador 3D de caída de rocas | [../NEURO_3D_SIMULATOR_ARQUITECTURA.md](../NEURO_3D_SIMULATOR_ARQUITECTURA.md), [limitaciones](../NEURO_3D_SIMULATOR_LIMITACIONES.md), [modelo físico](../NEURO_ROCKFALL_MODELO_FISICO.md) |
| Entrenamiento y Experiment Manager | [../ARQUITECTURA_NEURAL_TRAINING.md](../ARQUITECTURA_NEURAL_TRAINING.md) |
| Voz | [../ARQUITECTURA_NEUROVOICE.md](../ARQUITECTURA_NEUROVOICE.md) |
| Integración de módulos | [../INTEGRACION_NEUROCORE.md](../INTEGRACION_NEUROCORE.md) |
| Base de datos y API | [../DATABASE.md](../DATABASE.md), [../API.md](../API.md) |
| Perfiles de hardware | [../PERFILES_HARDWARE.md](../PERFILES_HARDWARE.md) |
| Validación científica | [../PROTOCOLO_VALIDACION_CIENTIFICA.md](../PROTOCOLO_VALIDACION_CIENTIFICA.md) |

## Integración aprobada (dic. 2026)

```
 DATOS (procedencia: medido / histórico)          IA (procedencia: predicho)
 NEURODATA · DEM · INGEMMET · clima · OSM   ──▶   neurotraining · neuroprediction
            │                                      (validación espacial)
            │                                            │ susceptibilidad, zonas de inicio,
            ▼                                            ▼ parámetros de escenario
 ┌─────────────────────── modules/neurosim (NUEVO) ───────────────────────┐
 │ Mundo por capas en sectores 32×32 (roca, suelo, material, agua,         │
 │ sedimento, vegetación, estructuras)                                     │
 │ Procesos: lluvia→infiltración→agua somera · erosión/depósito ·          │
 │ barro/huayco/aluvión · deslizamiento (talud infinito) · rocas           │
 │ (adaptador → modules/simulator) · viviendas · evacuación                │
 │ Escenarios A (sin medidas) / B (con medidas) / C (optimizado)           │
 └─────────────────────────────────┬───────────────────────────────────────┘
                                   │ fotogramas + métricas (procedencia: simulado)
                                   ▼
        Run / resultados en BD  ──▶  Experiment Manager (comparar)
                                   │
                                   ▼
        frontend/maps: renderizado vóxel por sectores (solo visual)
```

### Principios
1. **Separación física / visual**: el backend calcula; el frontend reproduce.
2. **No reemplazar lo que funciona**: `simulator/` se usa mediante adaptador; `neuro3d/hazards.py` sigue disponible.
3. **Procedencia y estado** en cada resultado (ver reglas en `AGENTS.md`).
4. **Perfiles de hardware**: dominio máx. 128² (ligero), 256² (estándar), 512² (potente); un trabajo pesado a la vez.

Detalle del motor: [../simulation-3d/README.md](../simulation-3d/README.md).
Modelos físicos y ambientales: [../environmental-models/README.md](../environmental-models/README.md).
