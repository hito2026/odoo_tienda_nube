# Changelog — Tienda Nube ⇆ Odoo Connector

## [19.0.0.23.2] - 2026-12-28
### Changed
- El cron "Actualizar Stock Tienda Nube" corre cada 10 minutos (antes 5). Con muchos productos cada corrida tarda más de 2 minutos; actualizar el módulo vuelve a dejarlo en este valor.

## [19.0.0.20.0] - 2026-12-24
### Fixed
- Pedidos con productos de regalo de una promoción de Tienda Nube: el regalo se publica en TN como otro producto (otra variante, mismo SKU) y llega con precio en null, así que la línea se descartaba y el pedido quedaba incompleto. Ahora, si la variante no está vinculada en la tienda, se toma el producto de Odoo con ese SKU (si hay uno solo) y el precio nulo se toma como 0. Queda una nota en la venta con las líneas tomadas por SKU. No se crea el vínculo, para no desvincular la publicación normal del producto.
- Los pedidos que quedaron en presupuesto por esa línea se vuelven a armar y confirmar solos (revisión de pedidos incompletos).
### Added
- Tienda > Ventas: "Buscar por SKU los productos sin vincular" (activo por defecto) para apagar esa búsqueda.

## [19.0.0.14.0] - 2026-12-21
### Added
- Tienda Nube > Revisiones: panel con lo que el usuario tiene que revisar (pedidos con productos sin vincular, errores de sincronización de stock y precios, configuración de pagos, envíos y etiquetas, contactos). Una revisión por problema con contador, link al registro y actividad al "Responsable de revisiones TN" (Tienda > Ventas). Se cierran solas cuando el problema se resuelve (cron cada hora) y se reabren si vuelve a pasar. Al actualizar se cargan los avisos del log de los últimos 30 días.
### Changed
- Un pedido con productos cuya variante no está vinculada no se confirma incompleto: queda en presupuesto con una alerta. Cuando se vinculan las variantes se vuelve a armar y se confirma solo; mientras falten no se reimporta (no pisa lo que se cargue a mano).
- Un lote de stock o precios rechazado por Tienda Nube no corta los demás.
- Actualizar el módulo ya no vuelve a prender los crons de stock y precios si se apagaron a mano.
### Fixed
- Stock y precios: un producto de Tienda Nube con más de 40 variantes se reparte en varios lotes (TN rechazaba el envío entero con "Too many variants sent for update").
- Cancelar la etiqueta al cancelar la venta fallaba si el usuario no tenía permisos de Ventas.

## [19.0.0.13.0] - 2026-12-19
### Fixed
- Pedidos de Tienda Nube a punto de retiro del transportista (Envío Nube - Andreani a sucursal, "Punto de retiro") se tomaban como retiro en el local y no ofrecían imprimir etiqueta. Ahora son envío (muestran el punto de retiro) y se pide la etiqueta al validar. Retiro en el local queda solo para retiros sin transportista. Se recalculan las transferencias existentes.

## [19.0.0.12.0] - 2026-12-18
### Added
- Productos agrupados: un producto de una tienda puede agrupar como variantes a varios productos de Odoo (p. ej. tres modelos de cesto con sus colores). Cada producto de Odoo queda vinculado al mismo producto de esa tienda y se marca "Agrupado". Se sincronizan stock y precio de sus variantes (en un solo envío por producto de TN); nombre, descripción, categorías, imágenes y publicación se manejan en TN y no se pisan. Desde TN solo se actualizan las variantes vinculadas.
- Filtros de productos: "Vinculados a Tienda Nube", "Sin vincular a Tienda Nube" y "Agrupados en Tienda Nube"; "Agrupados" también en Productos por tienda.
### Changed
- Se quita la restricción única (tienda, ID de Tienda Nube) del vínculo de producto (migración). Las variantes siguen siendo únicas por tienda.

## [19.0.0.11.0] - 2026-12-16
### Added
- "Inicio de etiqueta (mm)" para papel troquelado: las etiquetas ZPL de Tienda Nube (Envío Nube / Andreani) arrancan a esa distancia del borde de arriba en vez de salir centradas, y se achican si no entran. No afecta a las de LightData. En 0 sigue como antes.

## [19.0.0.10.0] - 2026-12-15
### Added
- Transferencias: filtro "TN: Andreani" (opción de envío de Tienda Nube con Andreani), agrupar por "Opción de envío TN" y columna "Envío TN" en la lista. El módulo de LightData suma "TN: Turbo / LightData".

## [19.0.0.9.0] - 2026-12-15
### Added
- "Desplazamiento vertical (mm)" para etiquetas ZPL (Tienda → Envíos → Impresión): la etiqueta sale centrada en el papel y este valor la baja (positivo) o la sube (negativo) sin salirse del papel. También se aplica a las etiquetas de LightData (convertidas o ZPL nativo, en ese caso solo hacia abajo).

## [19.0.0.8.0] - 2026-12-10
### Added
- Etiquetas en ZPL para impresoras Zebra: Tienda Nube solo da PDF, Odoo lo convierte en el momento (cada página se rasteriza a la resolución de la impresora, se recorta al contenido, se ajusta al tamaño de etiqueta y se manda como gráfico ^GFA comprimido). No se guarda nada.
- Configuración por tienda (Tienda Nube, pestaña Envíos): "Formato de etiqueta TN" (PDF/ZPL) para el botón principal, Código de barras e impresión al validar; resolución (203/300/600 dpi) y tamaño (mm, por defecto 100x150).
- Botón del otro formato en transferencia y orden ("Etiqueta PDF" / "Etiqueta ZPL") y botones PDF/ZPL en la lista de etiquetas. Ruta `/odoo_tienda_nube/label_zpl`.
- `requirements.txt` con `pypdfium2` (rasterizado). Si falta usa PyMuPDF, pdftoppm o Ghostscript; si no hay ninguno, el botón ZPL avisa y el PDF sigue andando.

## [19.0.0.7.0] - 2026-12-10
### Added
- Cancelar etiqueta de envío en Tienda Nube desde Odoo: botón "Cancelar etiqueta" en la orden y "Cancelar" en cada etiqueta. Si el transportista la rechaza se muestra el motivo. Al cancelar la venta en Odoo se cancelan sus etiquetas (sin bloquear).
- Webhook `order/cancelled`: si la orden no tiene transferencias hechas ni facturas publicadas se cancela en Odoo; si no, se cancelan las etiquetas y queda nota y actividad "Cancelada en Tienda Nube: revisar". Marca "Cancelada en Tienda Nube" en orden y transferencia (cinta "no despachar", filtros); no se pide ni imprime etiqueta.

## [19.0.0.6.0] - 2026-12-10
### Added
- Transferencias: "Entrega TN" (Envío / Retiro en local) con el detalle (opción de envío o sucursal), según el tipo de recolección que manda Tienda Nube. En el formulario y en Código de barras, columna, filtros y agrupación. En los retiros no se ofrece ni se imprime etiqueta.
- "Generar etiqueta TN al validar" por tienda (pestaña Envíos): al validar esos tipos (p. ej. Pick) se pide la etiqueta para que esté lista al imprimir. No bloquea la validación.
### Changed
- El PDF de la etiqueta ya no se guarda en Odoo ni en el chatter: se baja de Tienda Nube en el momento de imprimir/descargar (varios envíos en un solo PDF). El cron solo actualiza el estado. Las etiquetas guardadas antes siguen sirviéndose desde su adjunto.

## [19.0.0.5.0] - 2026-12-10
### Added
- Imprimir la etiqueta de envío de Tienda Nube (PDF) desde la transferencia (botón "Etiqueta Tienda Nube") y desde la orden ("Imprimir etiqueta"). Si la orden no tiene etiqueta vigente la pide a TN (con confirmación, puede tener costo) y espera unos segundos a que el transportista la genere; si sigue en proceso o falla, avisa con el motivo. Con varios envíos arma un solo PDF. Nota en el chatter de quién la imprimió.
- Nuevo módulo `odoo_tienda_nube_barcode` (se instala solo con la app Código de barras): botón en la operación, comando para escanear `OBTTNLB` (hoja "Comandos Tienda Nube" en Imprimir de la tienda) e impresión automática al validar los tipos configurados en la tienda.
- Marcar la orden como empaquetada en Tienda Nube al validar los tipos configurados por tienda (pestaña Envíos) y botón manual en la orden (port de 17.0.6.6.0).
### Changed
- Etiquetas: los fallos de la Labels API se muestran con una explicación de qué hacer (saldo insuficiente, transportista no disponible, etc.).

## [19.0.0.4.0] - 2026-12-09
### Added
- **Multi tienda**: modelo `tn.store` con toda la configuración que antes estaba en la compañía; una compañía puede tener varias tiendas, cada una con su token, lista de precios, stock, centros de distribución, impuestos, confirmación, campos a sincronizar, prefijo de las ventas y equipo de ventas.
- Vínculos por tienda: `tn.product.binding` (producto: ID, publicación, envío gratis, categorías, URL) y `tn.product.variant.binding` (variante: ID y promo enviada). El mismo producto se puede publicar en varias tiendas.
- `tn.store.location`: centros de distribución de cada tienda ↔ almacén (reemplaza `stock.warehouse.location_id_tn`).
- Tienda en órdenes, categorías, cupones, webhooks, webhooks recibidos, logs y etiquetas de envío; los asistentes piden la tienda.
- Opción por tienda "Recibir cambios de productos" (webhook product/updated).
- La promo de la regla de la lista de precios de cada tienda manda sobre la promo de la variante, así cada tienda puede tener la suya.
- Acciones por tienda: íconos en cada fila de la solapa Tienda Nube del producto (actualizar, precio, stock, imágenes, desvincular) y menú **Productos por tienda** con acciones masivas que solo actúan en la tienda de cada vínculo.
- Opción por tienda **Sincronizar imágenes**.
- Acción **Actualizar stock en Tienda Nube** en la lista de productos.
- Campo **Tienda Nube** en entregas (`stock.picking`), con filtro y agrupación. Se agrega `sale_stock` a las dependencias (ya se instalaba solo con ventas + inventario).
### Changed
- Los webhooks identifican la tienda por el `store_id` del payload (varias tiendas pueden usar la misma URL). Un `store_id` no configurado no se procesa.
- product/deleted borra el vínculo con esa tienda y archiva el producto solo si no queda publicado en otra.
- Los crons recorren tiendas y llaman métodos de `tn.store` (`cron_update_stock_tn`, `cron_update_product_price_tn`, `cron_sync_orders_today_tn`).
- El ID de orden TN es único por tienda (`unique(tn_store_id, id_tn)`, ahora como `models.Constraint`).
- El token de la tienda solo lo ven los administradores.
### Fixed
- El stock por almacén usaba el contexto `warehouse`, que Odoo 17+ ignora (la clave es `warehouse_id`): se publicaba el stock de todos los almacenes de la compañía.
- El `unique(id_tn)` de `sale.order` estaba en `_sql_constraints`, que 19.0 no aplica: nunca se creó en la base. La migración libera los duplicados antes de crear el nuevo.
- El cron de stock pasaba variantes en vez de plantillas y mandaba cada producto una vez por variante.
- El asistente masivo por código de barras guardaba el ID del producto como ID de variante en productos de una sola variante.
- El stock en tiempo real también se dispara por el almacén de destino (recepciones).
- La diferencia de tiempo del webhook product/updated usaba `.seconds` (se reiniciaba cada día).
### Migration
- Se crea una tienda por cada compañía configurada, con la misma configuración, y se le pasan productos, variantes, almacenes, órdenes, categorías, cupones, webhooks, etiquetas y logs. Odoo 19 borra las columnas de los campos quitados antes de la post-migración: los datos anteriores se respaldan en tablas `tn_mig_*`.

## [19.0.0.3.0] - 2026-11-26
Port de 17.0.6.2.0 / 17.0.6.3.0.
### Added
- Precio promocional TN (`tn_promotional_price`) en las reglas de precio fijo de la lista de Tienda Nube, sincronizado en ambos sentidos con el precio promocional de la variante.
### Fixed
- El precio enviado a TN se calcula por variante: aplican las reglas por variante en plantillas con varias variantes (antes se consultaba la lista con la plantilla).
- Modo "Incluido": el precio que manda TN se respeta y solo se quitan los impuestos que no son "incluido en el precio"; antes el IVA no price_include se sumaba encima y duplicaba el IVA en la orden.
- El batch de precios envía la promo (PATCH /products/{id}/variants) solo para las variantes cuya promo cambió (`tn_promotional_price_sent`), y la ruta individual respeta "Actualizar Precio Promocional".
- El grupo "Tienda Nube" lo tienen los administradores y, al actualizar, los gerentes de ventas (antes el menú quedaba oculto para todos).

## [19.0.0.1.3] - 2026-09-29
### Fixed
- La importacion de ordenes (por fecha, todas y cron) procesa cada orden en su propia transaccion: un error en una orden queda en el log y no corta ni deshace las demas.
- El webhook hace rollback antes de liberar el lock ante un error; antes, con la transaccion abortada, el lock quedaba 'En uso' y rebotaba los webhooks siguientes con 429.

## [19.0.0.0.3] - 2026-02-11
### Changed
- Cambio en el name del page TN en sale.order


## [19.0.0.0.2] - 2026-02-10
### Changed
- Ajustes menores en documentación y limpieza de código previo a la migración a Odoo 19.

## [19.0.1.0.0] - 2026-01-21
### Changed
- Migración del módulo a Odoo 19.0 siguiendo las guías de OCA.
- Se agrega `_description` faltante en el modelo `category.tn`.
- Actualización de documentación (README) para reflejar compatibilidad con Odoo 19.

## [18.0.7.0.0] - 2026-01-22
### Added
- Asociación de compañía en categorías y cupones.Reglas específicas para el manejo multicompañía en ambos casos.

## [18.0.6.0.0] - 2025-12-31
### Fixed
- Se modifica algorimo de actualización de precios para evitar el límite de solicitudes de Tienda Nube al realizar actualizaciones masivas.

## [18.0.5.0.0] - 2025-12-29
### Fixed
- Se completa variant_id en sincronización masiva cuando el producto no tiene variantes.

## [18.0.4.0.0] - 2025-12-16
### Added
- Se agrega una línea de venta específica para los envíos.
- Se incorpora un producto de tipo servicio, utilizado automáticamente como concepto de envío.

## [18.0.3.0.0] - 2025-11-10
### Added
- Permite contemplar **imágenes de variantes** tanto en la creación como en la actualización de imágenes en `product.template`, **a elección**.
- **CRON** para la actualización diaria de precios de productos.
- Arreglo en la publicación con más de 8 variantes.
- Asignación automática de código de barras al publicar productos en Tienda Nube.
- Limpieza de logger.
- **Galería de imágenes**: soporte para publicación y actualización de múltiples imágenes por producto.

## [18.0.2.0.0] - 2025-10-13
### Added
- Versión base para Odoo 15/16/17/18.
- Pestaña **Tienda Nube** en `res.company` con:
  - Token/Store ID, lista de precios, tipo de impuesto (incluido/no incluido).
  - Flags de sincronización de campos (nombre, categorías, publicado, envío gratis, SKU/MPN, edad, género, costo, descripción, precio promocional, dimensiones, etc.).
  - Configuración de stock (en mano/pronosticado) y **realtime** vs **CRON**.
- Campos TN en `product.template` y `product.product` (IDs, URL pública, categorías, metadatos comerciales).
- **Wizards** de importación masiva (categorías, productos, pedidos, cupones) y sincronización masiva.
- **Webhooks** con endpoint `/webhook_tn/<code_event>`, **deduplicación ~3s** y locking de ejecución.
- **CRON** “Actualizar Stock Tienda Nube” (cada 5 minutos) y actualización **en tiempo real** opcional.
- Controlador público de **imágenes** `/ati_tn_product_template_ids/<id>`.
- **Logs** (`tn.log`) con decoraciones por nivel en vistas tree/form.

### Changed
- Ajustes en vistas para exponer campos TN en productos, variantes y almacenes (`location_id_tn`).

### Fixed
- Validaciones varias ante configuraciones incompletas (sin almacenes TN, sin token, etc.).

### Security
- …
