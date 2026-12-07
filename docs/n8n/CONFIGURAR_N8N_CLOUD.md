# Configurar n8n Cloud con NEUROAMBIENTAL IA

El código de la integración ya está completo (`backend/app/integrations/n8n/`, rutas `/api/automation/*`).
Solo falta la instancia de n8n y los workflows. Las claves **las pega usted** en el `.env`; nunca en el chat ni en Git.

## 1. Crear la instancia (usted)
1. Cree la cuenta en https://n8n.io → *Get started* (prueba gratis; luego es de pago).
2. Anote la dirección de su instancia, del tipo `https://NOMBRE.app.n8n.cloud`.

## 2. Importar los workflows
En n8n: *Create workflow* → menú `⋯` → *Import from File* y elija, uno por uno:
- `docs/n8n/neuro-prueba.json` (eco: comprueba NEURO → n8n → NEURO)
- `docs/n8n/neuro-registro-datasets.json` (acuse de recibo de un dataset; añada después el nodo de aviso que quiera: correo, Telegram…)

En cada uno pulse **Publish/Active** (activo). Solo los workflows activos responden en `/webhook/...`.

## 3. Variables en el `.env` de la raíz del proyecto (usted, sin compartirlas)
```
N8N_URL=https://NOMBRE.app.n8n.cloud
N8N_API_KEY=            # Settings > n8n API > Create API key (opcional; ver nota)
N8N_WEBHOOK_SECRET=     # cadena larga aleatoria propia
N8N_TIMEOUT_S=20
```
Reinicie el backend después de guardar.

**Nota:** la API pública de n8n solo sirve para el indicador «conectado» de `/api/automation/status`. Si su plan
no la incluye, el estado dirá «no conectado», pero los workflows **sí se ejecutan** (usan el webhook, que no
necesita clave).

## 4. Activar en NEURO
En `backend/app/integrations/n8n/workflows.json` cambie `"activo": false` a `true` en los workflows que importó.

## 5. Probar
Como analista o administrador: `POST /api/automation/execute` con
`{"workflow_id": "neuro-prueba", "parametros": {"mensaje": "hola"}}` → debe responder `{"eco": "hola", ...}`.

## Límite conocido
El sentido inverso (n8n → NEURO, `POST /api/automation/events`) **no funciona con n8n Cloud** mientras NEURO
corra solo en su computadora: la nube no puede llegar a `localhost`. Requiere publicar el backend (Railway u otro)
o un túnel. Los eventos entrantes exigen la firma HMAC con `N8N_WEBHOOK_SECRET`.
NEURO firma lo que envía (`X-Neuro-Signature`); los workflows incluidos no verifican esa firma (riesgo bajo: solo
responden un eco). No ponga datos sensibles en workflows sin verificarla.
