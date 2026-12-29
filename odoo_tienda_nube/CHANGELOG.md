# Changelog — Tienda Nube ⇆ Odoo Connector

## [17.0.6.27.4] - 2026-12-28
### Changed
- El cron "Actualizar Stock Tienda Nube" corre cada 10 minutos (antes 5). Con muchos productos cada corrida tarda más de 2 minutos; actualizar el módulo vuelve a dejarlo en este valor.

## [17.0.6.19.0] - 2026-12-21
### Added
- Tienda Nube > Revisiones: panel con lo que el usuario tiene que revisar (pedidos con productos sin vincular, variantes sin vincular o con SKU repetido, errores de sincronización de stock y precios, configuración de pagos, envíos y etiquetas, contactos). Una revisión por problema con contador, link al registro y actividad al "Responsable de revisiones TN" (Compañía > Tienda Nube). Se cierran solas cuando el problema se resuelve (cron cada hora) y se reabren si vuelve a pasar. Las variantes sin vincular se resumen una vez por día. Al actualizar se cargan los avisos del log de los últimos 30 días.
### Changed
- Un pedido de Tienda Nube con productos cuya variante no está vinculada ya no se confirma incompleto: queda en presupuesto con una alerta. Cuando se vinculan las variantes se vuelve a armar y se confirma solo; mientras falten no se reimporta (no pisa lo que se cargue a mano).
- Precios: un lote rechazado por Tienda Nube no corta los demás.
- Actualizar el módulo ya no vuelve a prender los crons de stock y precios si se apagaron a mano.
### Fixed
- Cancelar la etiqueta al cancelar la venta fallaba si el usuario no tenía permisos de Ventas.

## [17.0.6.18.0] - 2026-12-21
### Fixed
- Stock a Tienda Nube: desde 17.0.6.16.0 el cron fallaba siempre con "Too many variants sent for update" (422) y no actualizaba stock. El cron pasa variantes y cada una traía todas las de su producto; al unir las entradas del mismo producto TN quedaban más de 50 variantes repetidas. Ahora se descartan las repetidas, un producto con más de 40 variantes se reparte en varios lotes, y un lote rechazado no corta los demás.

## [17.0.6.17.0] - 2026-12-18
### Fixed
- Pedidos de Tienda Nube a punto de retiro del transportista (Envío Nube - Andreani a sucursal, "Punto de retiro") se tomaban como retiro en el local y no ofrecían imprimir etiqueta. Ahora son envío (muestran el punto de retiro) y se pide la etiqueta al validar. Retiro en el local queda solo para retiros sin transportista. Se recalculan las transferencias existentes.

## [17.0.6.16.0] - 2026-12-18
### Added
- Productos agrupados: un producto de Tienda Nube puede agrupar como variantes a varios productos de Odoo (p. ej. tres modelos de cesto con sus colores). Cada producto de Odoo queda vinculado al mismo producto de TN y se marca "Agrupado en Tienda Nube". Se sincronizan stock y precio de sus variantes (en un solo envío por producto de TN); nombre, descripción, categorías, imágenes y publicación se manejan en TN y no se pisan. Desde TN solo se actualizan las variantes vinculadas (no se crean variantes ni se cambia el producto).
- Filtros de productos: "Vinculados a Tienda Nube", "Sin vincular a Tienda Nube" y "Agrupados en Tienda Nube".
### Changed
- Variantes sin match TN ↔ Odoo: el SKU/código se compara sin distinguir mayúsculas ni espacios en los extremos. Nuevos motivos: "SKU repetido en TN" (no se vincula para no elegir mal la variante) y "El producto Odoo ya está vinculado a otro producto TN". Vincula también productos agrupados.

## [17.0.6.15.0] - 2026-12-16
### Added
- "Inicio de etiqueta (mm)" para papel troquelado: las etiquetas ZPL de Tienda Nube (Envío Nube / Andreani) arrancan a esa distancia del borde de arriba en vez de salir centradas, y se achican si no entran. No afecta a las de LightData. En 0 sigue como antes.

## [17.0.6.14.0] - 2026-12-15
### Added
- Transferencias: filtro "TN: Andreani" (opción de envío de Tienda Nube con Andreani), agrupar por "Opción de envío TN" y columna "Envío TN" en la lista. El módulo de LightData suma "TN: Turbo / LightData".

## [17.0.6.13.0] - 2026-12-15
### Added
- "Desplazamiento vertical (mm)" para etiquetas ZPL (Compañía → Tienda Nube → Envíos): la etiqueta sale centrada en el papel y este valor la baja (positivo) o la sube (negativo) sin salirse del papel. También se aplica a las etiquetas de LightData (convertidas o ZPL nativo, en ese caso solo hacia abajo).

## [17.0.6.12.0] - 2026-12-10
### Added
- Etiquetas en ZPL para impresoras Zebra: Tienda Nube solo da PDF, Odoo lo convierte en el momento (cada página se rasteriza a la resolución de la impresora, se recorta al contenido, se ajusta al tamaño de etiqueta y se manda como gráfico ^GFA comprimido). No se guarda nada.
- Configuración de compañía (pestaña Tienda Nube, Envíos): "Formato de etiqueta TN" (PDF/ZPL) para el botón principal, Código de barras e impresión al validar; resolución (203/300/600 dpi) y tamaño (mm, por defecto 100x150).
- Botón del otro formato en transferencia y orden ("Etiqueta PDF" / "Etiqueta ZPL") y botones PDF/ZPL en la lista de etiquetas. Ruta `/odoo_tienda_nube/label_zpl`.
- `requirements.txt` con `pypdfium2` (rasterizado). Si falta usa PyMuPDF, pdftoppm o Ghostscript; si no hay ninguno, el botón ZPL avisa y el PDF sigue andando.

## [17.0.6.11.0] - 2026-12-10
### Added
- Webhook `order/cancelled`: si la orden no tiene transferencias hechas ni facturas publicadas se cancela en Odoo (pickings, facturas en borrador y etiquetas). Si ya tiene, no se toca: se cancelan las etiquetas, queda nota y actividad "Cancelada en Tienda Nube: revisar".
- Marca "Cancelada en Tienda Nube" en la orden (cinta y filtros) y en la transferencia (aviso "no despachar" en formulario y Código de barras, filtro). No se pide ni imprime etiqueta para esas transferencias.

## [17.0.6.10.0] - 2026-12-10
### Added
- Cancelar etiqueta de envío en Tienda Nube desde Odoo: botón "Cancelar etiqueta" en la orden y "Cancelar" en cada etiqueta (PATCH /fulfillment-orders/labels/status, estado CANCELED). Si el transportista la rechaza (p. ej. ya despachada) se muestra el motivo.
- Al cancelar la venta en Odoo se cancelan sus etiquetas vigentes en Tienda Nube. No bloquea la cancelación: los errores quedan en el chatter y en el log.

## [17.0.6.9.0] - 2026-12-10
### Added
- Transferencias: "Entrega TN" (Envío / Retiro en local) con el detalle (opción de envío o sucursal), según el tipo de recolección que manda Tienda Nube. Etiqueta en el formulario y en Código de barras, columna, filtros y agrupación. En los retiros no se ofrece ni se imprime etiqueta.
- "Generar etiqueta TN al validar" (compañía, pestaña Tienda Nube): al validar esos tipos (p. ej. Pick) se pide la etiqueta para que esté lista al imprimir. No bloquea la validación.
### Changed
- El PDF de la etiqueta ya no se guarda en Odoo ni en el chatter: se baja de Tienda Nube en el momento de imprimir/descargar (varios envíos en un solo PDF). El cron solo actualiza el estado. Las etiquetas guardadas antes siguen sirviéndose desde su adjunto.

## [17.0.6.8.0] - 2026-12-10
### Added
- Imprimir la etiqueta de envío de Tienda Nube (PDF) desde la transferencia (botón "Etiqueta Tienda Nube") y desde la orden ("Imprimir etiqueta"). Si la orden no tiene etiqueta vigente la pide a TN (puede tener costo, pide confirmación) y espera unos segundos a que el transportista la genere; si sigue en proceso o falla, avisa con el motivo. Con varios envíos arma un solo PDF. Deja nota en el chatter de quién la imprimió.
- Nuevo módulo `odoo_tienda_nube_barcode` (se instala solo con la app Código de barras): botón "Etiqueta Tienda Nube" en la operación, código para escanear `O-BTN.tn_label` (hoja "Comandos Tienda Nube" en Imprimir de la compañía) e impresión automática al validar los tipos configurados en "Imprimir etiqueta TN al validar".

## [17.0.6.7.0] - 2026-12-09
### Added
- Transferencias: campo "Pedido de Tienda Nube" con filtros "Tienda Nube" / "Otros canales", agrupación, columna con el N° de TN y etiqueta en el formulario.

## [17.0.6.6.0] - 2026-12-09
### Added
- Marcar la orden como empaquetada en Tienda Nube (fulfillment order → PACKED): automático al validar las transferencias de los tipos configurados en "Marcar empaquetado en TN al validar" (p. ej. Pick o Pack) y botón manual en la orden. Los errores no bloquean la validación: quedan en el chatter y en el log.
- La sincronización masiva TN → Odoo trae el peso y las medidas de TN a los campos TN y completa la pestaña Inventario vacía. La importación de productos nuevos también completa Inventario.
### Changed
- Etiquetas: los fallos de la Labels API (saldo insuficiente, transportista no disponible, etc.) se muestran con una explicación de qué hacer.
- Depende de `sale_stock`.

## [17.0.6.5.0] - 2026-11-27
### Added
- Asistente "Traer medidas desde Tienda Nube": guarda en Odoo el peso y las medidas de TN (sin enviar nada a TN), con opción de completar la pestaña Inventario vacía y de corregir la unidad a cm cuando los números coinciden con TN. Incluye simulación.

## [17.0.6.4.0] - 2026-11-26
### Added
- Umbral porcentual de stock (`tn_stock_threshold_percent`): se publica en TN el stock calculado según la configuración menos ese porcentaje, redondeado hacia abajo a entero.
- Asistente "Variantes sin match TN ↔ Odoo": lista las variantes de TN sin variante Odoo vinculada con el motivo (sin SKU, SKU inexistente o repetido, ya vinculada) y las variantes Odoo vinculadas a un ID que ya no existe en TN; permite vincular las que coinciden por SKU/código de barras.
- Opción "Tomar medidas de Inventario" (`tn_dimensions_from_inventory`): copia peso (kg) y, con el módulo `odoo_tienda_nube_product_dimension` (OCA `product_dimension`), largo/ancho/alto (cm) a los campos de TN. Botón para la carga inicial y acción en productos/variantes.

## [17.0.6.3.0] - 2026-11-26
Paridad con 19.0.
### Added
- Asistente "Importar Órdenes por Fecha" y cron cada 2 horas que trae las órdenes de ayer y hoy.
- Impuestos forzados por compañía para las líneas TN (`tn_force_tax_ids`).
- Búsqueda de contactos por documento normalizado y por email; el contacto se crea aunque la localización rechace el documento (queda un aviso en la venta). Hooks para la localización y módulo `odoo_tienda_nube_l10n_ar`.
- Grupo "Tienda Nube" para el menú y reglas multi-compañía en categorías, cupones y webhooks.
### Fixed
- Cada orden de la importación masiva va en su propia transacción; un producto que no está en Odoo se omite y queda en el log.
- El webhook hace rollback antes de liberar el lock (evita 429 en cadena).
- El batch de precios solo envía las promos que cambiaron (`tn_promotional_price_sent`): no pisa promos cargadas en el admin de TN ni hace un request por producto.
- Las líneas de descuento llevan impuestos y todos los importes TN se convierten con los impuestos efectivos de la línea (modo "Incluido" sin duplicar IVA).

## [17.0.6.2.0] - 2026-11-26
### Added
- Precio promocional TN en las reglas de la lista de precios de Tienda Nube, sincronizado con la variante.
### Fixed
- El precio enviado a TN se calcula por variante (aplican reglas por variante).
- Modo "Incluido": no se duplica el IVA en las órdenes cuando el impuesto no es "incluido en el precio".

## [17.0.6.0.0] - 2026-01-02
### Fixed
- Se modifica algorimo de actualización de precios para evitar el límite de solicitudes de Tienda Nube al realizar actualizaciones masivas.

## [17.0.5.0.0] - 2025-12-29
### Fixed
- Se completa variant_id en sincronización masiva cuando el producto no tiene variantes.

## [17.0.4.0.0] - 2025-12-16
### Added
- Se agrega una línea de venta específica para los envíos.
- Se incorpora un producto de tipo servicio, utilizado automáticamente como concepto de envío.

## [17.0.3.0.0] - 2025-11-10
### Added
- Permite contemplar **imágenes de variantes** tanto en la creación como en la actualización de imágenes en `product.template`, **a elección**.
- **CRON** para la actualización diaria de precios de productos.
- Arreglo en la publicación con más de 8 variantes.
- Asignación automática de código de barras al publicar productos en Tienda Nube.
- Limpieza de logger.
- **Galería de imágenes**: soporte para publicación y actualización de múltiples imágenes por producto.

## [17.0.2.0.0] - 2025-10-13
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
