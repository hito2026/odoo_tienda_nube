# Tienda Nube - Conexión por la central Hitofusion (`odoo_tienda_nube_hub`)

Conecta la tienda de Tienda Nube con este Odoo **sin copiar el token a mano**, usando la app "Odoo Hitofusion" y la central de Hitofusion. No modifica el conector: si no se usa, el token cargado a mano sigue funcionando igual.

## Qué agrega

- **Ajustes → Tienda Nube → Central Hitofusion**: URL de la central, código de instancia, clave y botón *Traer tokens de la central*.
- Botón **Conectar con Tienda Nube** y **Traer token de la central** en la ficha de la tienda (Tienda Nube → Configuración → Tiendas).
- Ruta `GET /tiendanube_hub/finish?ticket=…` (usuario administrador): retira el token de la central y lo guarda en la tienda (`tn.store`).
- Cron **Tienda Nube: traer tokens de la central** (cada 30 min): trae tokens nuevos, por ejemplo si la app se reinstaló desde la Tienda de Aplicaciones. Sin configuración no hace nada.

## Seguridad

- Este Odoo nunca ve el `client_secret` de la app: solo recibe el token de sus tiendas.
- El token no pasa por el navegador: el navegador lleva un ticket de un solo uso (5 min) y el token se retira de servidor a servidor.
- Las llamadas a la central van firmadas con HMAC-SHA256 usando la clave de la instancia (`X-TN-Hub-Instance`, `X-TN-Hub-Timestamp`, `X-TN-Hub-Signature` sobre `timestamp + "." + body`), con 5 minutos de validez.
- Nunca se pisa una ficha con otro ID de tienda; la sincronización no crea fichas.

## Suspensión desde la central

Desde la ficha de la tienda en la central (Hitofusion → Tiendanube → Tiendas) el botón
**Suspender** corta la conexión, por ejemplo por falta de pago. En la próxima consulta
(tarea programada cada 30 minutos, o el botón **Traer token de la central**) este Odoo:

- borra el token de la tienda y la marca como suspendida (aviso rojo en la ficha);
- deja de llamar a Tienda Nube: tareas programadas, webhooks y stock en tiempo real;
- no frena la validación de entregas ni borra datos.

**Reactivar** en la central devuelve el token en la próxima consulta. Mientras está
suspendida, volver a conectar la tienda tampoco trae el token.

## Cuidado

Autorizar la app otra vez en una tienda **invalida el token anterior**. Probar con una tienda demo, nunca con la de un cliente en producción.

Ver la sección *Conectar con la app de Tienda Nube* del README del repositorio para el flujo completo.
