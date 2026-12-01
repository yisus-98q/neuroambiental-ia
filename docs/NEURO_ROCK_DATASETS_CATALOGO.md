# NEURO-ROCK · Catálogo de datasets (Fase 2)

- **Fecha:** 25 nov. 2026.
- **Estado:** verificación documental y de metadatos. **No se descargó ningún dataset.**
- **Regla:** un dataset solo entra al laboratorio si su licencia, acceso y tamaño están verificados. Lo que no se pudo verificar se marca como **[sin verificar]** y no se usa para afirmar resultados.
- **Destino previsto:** `D:\Proyectos\neuroambiental-ia\datasets\rockfall\raw\<dataset>\` (fuera de Git si el tamaño o la licencia lo exigen).

---

## 1. Tabla resumen

| # | Dataset | Rama | Muestras | Tamaño verificado | Licencia | Acceso | Veredicto |
|---|---|---|---|---|---|---|---|
| A | **MRDataset** (Mountain Rockfall) | VISION | 3.921 imágenes · 12.314 instancias | **Repositorio GitHub: 4,04 MB (105 archivos, 48 JPG)**; dataset completo: **[sin verificar]** | CC BY 4.0 para anotaciones; imágenes de terceros; **solo académico/no comercial** | Baidu Pan + código `5bks` | **Prioridad 1 condicionada** a probar la descarga |
| B | **Highway Rockfall Dataset** | VISION | 2.328 imágenes · 16.257 cajas | Repositorio: 4,31 MB (solo README y vistas previas); completo: **de pago (89 USD)** | **Sin licencia declarada** | Stripe, previo pago | **No recomendado** |
| C | **Yosemite Rockfall Database** | GEO | Eventos 1857–2024 (conteo no publicado en la ficha) | **No hay archivo descargable directo**; app ArcGIS + USGS DS-746 | Público (NPS/USGS); términos por verificar | ArcGIS Experience / USGS | **Prioridad 2**, requiere extracción |
| D | **Landslide4Sense 2022** | VISION/GEO | 3.799 train · 245 val · 800 test · 14 bandas · 128×128 | **8,37 GB** (espejo Hugging Face `ibm-nasa-geospatial`, medido por API) | Código MIT; **licencia del dataset no declarada** | IARAI Cloud / Hugging Face | **Prioridad 3**; no entrenar aquí |
| E | **Noamundi Rockfall Simulation** | SIM (sintético) | 13.140.000 filas · 500 ubicaciones · 2.484 eventos | **2,15 GB** el CSV principal; 10,27 GB de almacenamiento total | **Sin licencia declarada** | Hugging Face (público) | **Prioridad 4**, solo sintético |

**Prioridad propuesta:** A → C → E → D → B.
La B se descarta salvo que el usuario decida pagar y aclarar la licencia. La D es la más pesada y no se puede entrenar en este equipo. La E es sintética y solo sirve para probar pipelines.

---

## 2. Fichas detalladas

### A. MRDataset — Mountain Rockfall Dataset

| Campo | Valor verificado |
|---|---|
| Nombre | Mountain Rockfall Dataset (MRDataset) |
| Fuente | Repositorio de Hongbing Liu (`muranhb`) |
| URL | https://github.com/muranhb/MRDataset |
| Paper | Liu et al. (2026), *Landslides* 23(4):989–1004, DOI 10.1007/s10346-025-02683-9 |
| Tipo | Imágenes reales de montaña con anotaciones de detección |
| Muestras | **3.921 imágenes**; **12.314 instancias**; split 3.126 / 425 / 411 (8:1:1) |
| Formato | JPG + anotaciones de cajas en formato tipo YOLO; una clase: `rockfall` |
| Tamaño | El repositorio GitHub pesa **4,04 MB** y contiene 105 archivos (48 JPG, 49 TXT, 4 XML). **No es el dataset completo**: es una muestra/documentación. El tamaño real del paquete de Baidu **no se pudo verificar**. |
| Licencia | Insignia **CC BY 4.0**; el README aclara que la licencia cubre **anotaciones, estructura y documentación**, no las imágenes originales. Uso **académico y educativo**; **uso comercial no permitido** sin autorización de los titulares. GitHub no registra archivo `LICENSE` (API: `license: null`). |
| Restricciones | Descarga por **Baidu Pan** (`https://pan.baidu.com/s/1uHoCB277q8kHexxjnYLFAw`, código `5bks`). Requiere cuenta/entorno Baidu; velocidad y disponibilidad fuera de China no verificadas. No redistribuir las imágenes. |
| Calidad | Dataset curado y publicado con paper; escenas diversas (lluvia, niebla, blur, oclusión, objetos pequeños). No se inspeccionó imagen por imagen. |
| Sesgos | Imágenes tomadas de fuentes web (noticias, redes, bases públicas): **no hay garantía de representatividad geográfica ni de los Andes peruanos**. Posible duplicación entre splits; hay que verificar por SHA-256 y similitud perceptual. |
| Compatibilidad | YOLO/detección; requiere convertir a COCO o cargar con un Dataset propio. No incluye georreferenciación. |
| Uso propuesto | **NEURO-ROCK VISION**: detección de evidencias visuales de caída de rocas; línea base de un detector de una clase. |
| SHA-256 | **Pendiente** (no descargado) |

**Decisión:** es el mejor candidato para visión por contenido y tamaño, pero **la descarga no está garantizada**. Antes de autorizarla hay que probar el acceso a Baidu y confirmar el tamaño real.

---

### B. Highway Rockfall Dataset

| Campo | Valor verificado |
|---|---|
| Nombre | Highway Rockfall Dataset: 2328 images, VOC+YOLO format |
| Fuente | Repositorio de `lonlonago` |
| URL | https://github.com/lonlonago/Highway-Rockfall-Dataset-2328-imagesVOC-YOLO-format |
| Tipo | Imágenes de caída de rocas en carretera |
| Muestras | **2.328 imágenes**; **16.257 cajas**; una clase: `stone`; resolución variable (640×465, 640×360, etc.) |
| Formato | Pascal VOC (XML) + YOLO (TXT); sin split train/val/test |
| Tamaño | El repositorio pesa **4,31 MB** y contiene solo README, una imagen JPG, un GIF y un PNG de vista previa. **El dataset completo no está en GitHub.** |
| Licencia | **No hay licencia declarada.** El README no concede derechos de uso, redistribución ni uso comercial. |
| Restricciones | El paquete completo se entrega tras pagar **89 USD** por Stripe y contactar al autor. No se puede verificar el contenido antes de pagar. |
| Calidad | El README declara que **no garantiza la precisión** de los modelos entrenados con él. Sin split oficial. |
| Sesgos | Fotos de carretera, una sola clase; probable sesgo de composición y de anotación (herramienta labelImg). |
| Compatibilidad | VOC/YOLO; requiere split propio y control de duplicados. |
| Uso propuesto | **No usar** salvo decisión explícita de compra y licencia. No es un dataset abierto. |
| SHA-256 | No aplica (no se descargará) |

**Decisión:** **descartado** por falta de licencia y por ser de pago. No cumple la regla de «cero gastos» ni la de licencia verificable.

---

### C. Yosemite Rockfall Database

| Campo | Valor verificado |
|---|---|
| Nombre | Yosemite National Park Rockfall Database |
| Fuente | National Park Service (NPS), Department of the Interior |
| URL | https://catalog.data.gov/dataset/yosemite-national-park-rockfall-database |
| Ficha NPS | https://irma.nps.gov/DataStore/Reference/Profile/2309798 |
| Tipo | Inventario histórico de eventos de caída de rocas y movimientos de ladera |
| Cobertura | **1857–2024**, Parque Nacional de Yosemite |
| Contenido | Tipo de evento, localización, fecha, magnitud, consecuencias, factores desencadenantes, descripción narrativa y enlaces a fotos/videos de NPGallery |
| Muestras | **Conteo no publicado en la ficha**. No se descargó ni se contó. |
| Formato | **No hay archivo CSV/ZIP directo.** La ficha apunta a una **ArcGIS Experience** (`https://experience.arcgis.com/experience/03e5fb490eaf4bef92494923a99c4fa0/`) y a la publicación histórica **USGS Data Series 746** (`https://pubs.usgs.gov/ds/746/`). |
| Tamaño | **No aplica / desconocido**: no hay archivo de descarga. |
| Licencia | Obra del Gobierno federal de EE. UU. (NPS/USGS); **dominio público federal probable**, pero los términos de la app ArcGIS y de las fotos de NPGallery deben verificarse. Data.gov marca `accessLevel: public`. |
| Restricciones | Extracción desde un servicio ArcGIS o desde el informe USGS; no es un dataset tabular listo para usar. Las fotos y videos pueden tener derechos de terceros. |
| Calidad | Inventario de referencia, pero **la mayoría de eventos son observaciones presenciales**: sesgo espacial y temporal documentado por el propio NPS. |
| Sesgos | Concentración cerca de vías y zonas visitadas; subregistro en áreas remotas; no representa los Andes. |
| Compatibilidad | Requiere georreferenciación (lon/lat) y normalización de fechas/tipos. Encaja en NEURODATA como GeoJSON/CSV con procedencia. |
| Uso propuesto | **NEURO-ROCK GEO**: inventario comparativo, análisis de factores, pruebas metodológicas y validación externa **solo si se define un protocolo**. No para afirmar generalización a Áncash. |
| SHA-256 | No aplica hasta extraer una tabla; se calculará sobre el archivo derivado |

**Decisión:** útil y de bajo riesgo legal, pero **no es una descarga directa**. La Fase 3 debe decidir si se extrae del servicio ArcGIS o se usa el USGS DS-746 (1857–2011) como subconjunto documentado.

---

### D. Landslide4Sense 2022

| Campo | Valor verificado |
|---|---|
| Nombre | Landslide4Sense (L4S) 2022 |
| Fuente | IARAI / concurso IJCAI-ECAI 2022 |
| URL | https://github.com/iarai/Landslide4Sense-2022 |
| Espejo | https://huggingface.co/datasets/ibm-nasa-geospatial/Landslide4sense |
| Tipo | Segmentación pixel a pixel de deslizamientos con imágenes multiespectrales |
| Muestras | **3.799 train · 245 validación · 800 test**; parches de **128×128**; **14 bandas** (12 Sentinel-2 + pendiente ALOS PALSAR + DEM ALOS PALSAR); resolución ≈10 m |
| Etiquetas | Máscara binaria: 0 = no deslizamiento, 1 = deslizamiento. Solo el train tiene máscaras; el test oficial no las publica. |
| Formato | HDF5 (`.h5`) por parche |
| Tamaño | **8,37 GB** en el espejo de Hugging Face (9.695 archivos, medido por API). Los enlaces oficiales de IARAI pueden variar; verificar antes de descargar. |
| Licencia | **Código: MIT.** **Licencia del dataset: no declarada explícitamente en el README.** El espejo de IBM/NASA no declara `license` en su ficha. Antes de redistribuir o publicar derivados hay que confirmar los términos con IARAI. |
| Restricciones | El test oficial no trae etiquetas; para evaluar hay que separar un conjunto propio del train o usar el leaderboard. No mezclar parches del mismo evento entre train y test. |
| Calidad | Benchmark consolidado; baseline U-Net reportado por los autores: Precision 51,75 · Recall 65,50 · F1 57,82 en validación. **Ese resultado es de los autores, no nuestro.** |
| Sesgos | Deslizamientos, no caídas de roca individuales; cobertura global sin foco andino; posible fuga espacial si se parte aleatoriamente. |
| Compatibilidad | PyTorch + h5py; requiere adaptar el `Dataset`. 8,37 GB caben en D:, pero **el entrenamiento no es viable con 4 GB de RAM**. |
| Uso propuesto | **NEURO-ROCK VISION/GEO**: segmentación de áreas afectadas, arquitectura de visión geoespacial y comparación metodológica. **No** para detectar bloques individuales. |
| SHA-256 | **Pendiente** (no descargado) |

**Decisión:** técnicamente el más completo, pero pesado y con licencia ambigua. Se puede descargar en D: (185,8 GB libres) y procesar por parches; el entrenamiento completo se reserva para el equipo de 32 GB o GitHub Actions.

---

### E. Noamundi Rockfall Simulation Dataset

| Campo | Valor verificado |
|---|---|
| Nombre | Noamundi Rockfall Simulation Dataset (Release V1d) |
| Fuente | `Kaizen696` en Hugging Face |
| URL | https://huggingface.co/datasets/Kaizen696/noamundi-rockfall-simulation-dataset |
| Tipo | **Serie temporal sintética** de precursores y cinemática de caída de rocas |
| Cobertura | 500 ubicaciones · 3 años horarios (2021–2023) · 13.140.000 filas |
| Etiquetas | `Rockfall_Event` (2.484 eventos en la semilla 42), `post_event_window`; `Displacement_Rate_mm_h` y `Vibration_mm_s` simulados |
| Formato | CSV (`training_dataset.csv`), más `location_metadata.csv`, `spatial_metadata.csv`, `rockfall_trajectories.csv` |
| Tamaño | **2,15 GB** el CSV principal; **10,27 GB** de almacenamiento total del repositorio (medido por API). |
| Licencia | **No hay licencia declarada** en la ficha de Hugging Face (`cardData` sin `license`). Contactar al autor antes de usar o redistribuir. |
| Restricciones | **Es sintético.** El propio autor advierte que no es un registro de accidentes reales y que las etiquetas emergen de un generador matemático. No usar como evidencia de campo. |
| Calidad | Documentación detallada, validaciones internas declaradas (rain lift, leakage, etc.). Esas métricas son del generador, no del mundo real. |
| Sesgos | Terreno y clima de Noamundi (India), no Andes; 500 ubicaciones simuladas; eventos generados por reglas. |
| Compatibilidad | Tabla CSV; se puede leer por bloques con pandas. Ideal para probar pipelines tabulares y de series temporales. |
| Uso propuesto | **NEURO-ROCK SIM / GEO**: pruebas de pipeline, sensibilidad de variables, gráficos y experimentos de clasificación con etiqueta `SINTÉTICO`. **Nunca** para validar el modelo real. |
| SHA-256 | **Pendiente** (no descargado) |

**Decisión:** útil para el laboratorio, pero **debe quedar en una carpeta y un registro separados** con la etiqueta `SINTÉTICO`. Su licencia no está clara; no se publicará en GitHub.

---

## 3. Comparación para decidir

| Criterio | A · MRDataset | C · Yosemite | D · L4S | E · Noamundi |
|---|---|---|---|---|
| ¿Descarga directa? | No (Baidu) | No (ArcGIS/USGS) | Sí (IARAI/HF) | Sí (HF) |
| ¿Licencia clara? | Parcial (académico) | Probable dominio público | **No** | **No** |
| ¿Tamaño conocido? | **No** | No aplica | **8,37 GB** | **2,15 GB** |
| ¿Sirve para visión? | **Sí** | No | Sí (segmentación) | No |
| ¿Sirve para GEO? | No | **Sí** | Parcial | Parcial (sintético) |
| ¿Entrenable en 4 GB? | No | No aplica | No | Sí, por lotes |
| ¿Riesgo de fuga? | Duplicados | Sesgo de observación | Fuga espacial | Fuga temporal |

---

## 4. Plan de carga propuesto (sin ejecutar todavía)

### Paso 0 — Autorización
El usuario debe autorizar **dataset por dataset**. No se descarga nada por defecto.

### Paso 1 — Preparar destino y verificar espacio
```text
D:\Proyectos\neuroambiental-ia\datasets\rockfall\raw\mrdataset\
D:\Proyectos\neuroambiental-ia\datasets\rockfall\raw\yosemite\
D:\Proyectos\neuroambiental-ia\datasets\rockfall\raw\landslide4sense\
D:\Proyectos\neuroambiental-ia\datasets\rockfall\raw\noamundi\
```
- D: tiene **185,8 GB libres** (medido). L4S (8,37 GB) + Noamundi (2,15 GB) caben, pero no se descargan a la vez.
- Añadir `datasets/rockfall/raw/` a `.gitignore` antes de descargar.

### Paso 2 — MRDataset
1. Abrir el enlace de Baidu y verificar que el paquete es descargable sin cuenta de pago.
2. Confirmar tamaño antes de descargar.
3. Descargar a `raw\mrdataset\`.
4. Verificar integridad: contar imágenes, contar cajas, comprobar splits 3.126/425/411.
5. Calcular SHA-256 por archivo y un manifiesto global.
6. **No** subir imágenes a Git.

### Paso 3 — Yosemite
1. Decidir fuente: ArcGIS Experience (1857–2024) o USGS DS-746 (1857–2011).
2. Extraer tabla con columnas mínimas: fecha, lat, lon, tipo, magnitud, consecuencias, disparador, fuente.
3. Guardar como CSV/GeoJSON con procedencia y licencia.
4. Calcular SHA-256 del derivado.
5. Marcar sesgo de observación en el manifiesto.

### Paso 4 — Landslide4Sense
1. Confirmar términos con IARAI antes de descargar.
2. Descargar **solo train + validación** (el test no trae máscaras).
3. Verificar 3.799 + 245 parches y 14 bandas.
4. Calcular SHA-256.
5. No entrenar en este equipo; preparar el pipeline y un subconjunto de 50–100 parches para pruebas.

### Paso 5 — Noamundi
1. Contactar al autor por la licencia.
2. Descargar `training_dataset.csv` (2,15 GB) por bloques.
3. Verificar 13.140.000 filas y 18 columnas.
4. Guardar con etiqueta `SINTÉTICO` y licencia `SIN_DECLARAR`.
5. No mezclar con datasets reales en el mismo experimento.

---

## 5. Qué no se hará

- No se descargará Highway Rockfall (de pago y sin licencia).
- No se descargará el dataset completo de MRDataset sin probar antes el acceso a Baidu.
- No se usará Noamundi como evidencia real.
- No se afirmará que Landslide4Sense «valida» un detector de bloques: es segmentación de deslizamientos.
- No se publicará ningún dataset restringido en GitHub.

---

## 6. Datos que faltan por verificar

| Dato | Estado |
|---|---|
| Tamaño real del paquete MRDataset en Baidu | **Sin verificar** |
| Licencia explícita de Landslide4Sense | **Sin verificar** (contactar IARAI) |
| Licencia explícita de Noamundi | **Sin verificar** (contactar autor) |
| Conteo de eventos Yosemite | **Sin verificar** (no hay archivo) |
| Duplicados internos de MRDataset | **Sin verificar** (requiere descarga) |
| Calidad de anotaciones de MRDataset | **Sin verificar** (requiere inspección) |
| Wheels de torchvision/rasterio/geopandas para Python 3.14 | **Sin verificar** |

---

## 7. Recomendación

1. **Autorizar primero MRDataset**, pero solo después de una prueba de acceso a Baidu que no descargue el paquete completo.
2. **Autorizar Yosemite** para la rama GEO, aceptando que hay que extraerlo de ArcGIS/USGS y que su valor es comparativo, no andino.
3. **Dejar Landslide4Sense para el equipo de 32 GB** o para GitHub Actions; aquí solo se prepara el pipeline.
4. **Usar Noamundi** únicamente como banco de pruebas sintético y con etiqueta visible.
5. **Descartar Highway** salvo que el usuario decida pagar y aclarar la licencia.
