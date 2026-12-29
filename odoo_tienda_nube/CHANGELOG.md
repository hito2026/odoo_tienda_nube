# Changelog — Tienda Nube ⇆ Odoo Connector

## [18.0.7.19.3] - 2026-12-28
### Changed
- El cron "Actualizar Stock Tienda Nube" corre cada 10 minutos (antes 5). Con muchos productos cada corrida tarda más de 2 minutos; actualizar el módulo vuelve a dejarlo en este valor.

## [18.0.7.11.0] - 2026-12-21
### Added
- Tienda Nube > Revisiones: panel con lo que el usuario tiene que revisar (pedidos con productos sin vincular, errores de sincronización de stock y precios, configuración de pagos, envíos y etiquetas, contactos). Una revisión por problema con contador, link al registro y actividad al "Responsable de revisiones TN" (Compañía > Tienda Nube). Se cierran solas cuando el problema se resuelve (cron cada hora) y se reabren si vuelve a pasar. Al actualizar se cargan los avisos del log de los últimos 30 días.
### Changed
- Un pedido con productos cuya variante no está vinculada no se confirma incompleto: queda en presupuesto con una alerta. Cuando se vinculan las variantes se vuelve a armar y se confirma solo; mientras falten no se reimporta (no pisa lo que se cargue a mano).
- Un lote de stock o precios rechazado por Tienda Nube no corta los demás.
- Actualizar el módulo ya no vuelve a prender los crons de stock y precios si se apagaron a mano.
### Fixed
- Stock a Tienda Nube: el cron podía fallar siempre con "Too many variants sent for update" (422) por variantes repetidas en el envío. Se descartan las repetidas y un producto con más de 40 variantes se reparte en varios lotes.
- Antes un pedido con un producto sin vincular quedaba a medio importar (y auto_account podía confirmarlo así).
- Cancelar la etiqueta al cancelar la venta fallaba si el usuario no tenía permisos de Ventas.

## [18.0.7.10.0] - 2026-12-19
### Fixed
- Pedidos de Tienda Nube a punto de retiro del transportista (Envío Nube - Andreani a sucursal, "Punto de retiro") se tomaban como retiro en el local y no ofrecían imprimir etiqueta. Ahora son envío (muestran el punto de retiro) y se pide la etiqueta al validar. Retiro en el local queda solo para retiros sin transportista. Se recalculan las transferencias existentes.

## [18.0.7.9.0] - 2026-12-18
### Added
- Productos agrupados: un producto de Tienda Nube puede agrupar como variantes a varios productos de Odoo (p. ej. tres modelos de cesto con sus colores). Cada producto de Odoo queda vinculado al mismo producto de TN y se marca "Agrupado en Tienda Nube". Se sincronizan stock y precio de sus variantes (en un solo envío por producto de TN); nombre, descripción, categorías, imágenes y publicación se manejan en TN y no se pisan. Desde TN solo se actualizan las variantes vinculadas (no se crean variantes ni se cambia el producto).
- Filtros de productos: "Vinculados a Tienda Nube", "Sin vincular a Tienda Nube" y "Agrupados en Tienda Nube".

## [18.0.7.8.0] - 2026-12-16
### Added
- "Inicio de etiqueta (mm)" para papel troquelado: las etiquetas ZPL de Tienda Nube (Envío Nube / Andreani) arrancan a esa distancia del borde de arriba en vez de salir centradas, y se achican si no entran. No afecta a las de LightData. En 0 sigue como antes.

## [18.0.7.7.0] - 2026-12-15
### Added
- Transferencias: filtro "TN: Andreani" (opción de envío de Tienda Nube con Andreani), agrupar por "Opción de envío TN" y columna "Envío TN" en la lista. El módulo de LightData suma "TN: Turbo / LightData".

## [18.0.7.6.0] - 2026-12-15
### Added
- "Desplazamiento vertical (mm)" para etiquetas ZPL (Compañía → Tienda Nube → Envíos): la etiqueta sale centrada en el papel y este valor la baja (positivo) o la sube (negativo) sin salirse del papel. También se aplica a las etiquetas de LightData (convertidas o ZPL nativo, en ese caso solo hacia abajo).

## [18.0.7.5.0] - 2026-12-10
### Added
- Etiquetas en ZPL para impresoras Zebra: Tienda Nube solo da PDF, Odoo lo convierte en el momento (cada página se rasteriza a la resolución de la impresora, se recorta al contenido, se ajusta al tamaño de etiqueta y se manda como gráfico ^GFA comprimido). No se guarda nada.
- Configuración de compañía (pestaña Tienda Nube, Envíos): "Formato de etiqueta TN" (PDF/ZPL) para el botón principal, Código de barras e impresión al validar; resolución (203/300/600 dpi) y tamaño (mm, por defecto 100x150).
- Botón del otro formato en transferencia y orden ("Etiqueta PDF" / "Etiqueta ZPL") y botones PDF/ZPL en la lista de etiquetas. Ruta `/odoo_tienda_nube/label_zpl`.
- `requirements.txt` con `pypdfium2` (rasterizado). Si falta usa PyMuPDF, pdftoppm o Ghostscript; si no hay ninguno, el botón ZPL avisa y el PDF sigue andando.

## [18.0.7.4.0] - 2026-12-10
### Added
- Cancelar etiqueta de envío en Tienda Nube desde Odoo: botón "Cancelar etiqueta" en la orden y "Cancelar" en cada etiqueta. Si el transportista la rechaza se muestra el motivo. Al cancelar la venta en Odoo se cancelan sus etiquetas (sin bloquear).
- Webhook `order/cancelled`: si la orden no tiene transferencias hechas ni facturas publicadas se cancela en Odoo; si no, se cancelan las etiquetas y queda nota y actividad "Cancelada en Tienda Nube: revisar". Marca "Cancelada en Tienda Nube" en orden y transferencia (aviso "no despachar", filtros); no se pide ni imprime etiqueta.

## [18.0.7.3.0] - 2026-12-10
### Added
- Transferencias: "Entrega TN" (Envío / Retiro en local) con el detalle (opción de envío o sucursal), según el tipo de recolección que manda Tienda Nube. Etiqueta en el formulario y en Código de barras, columna, filtros y agrupación. En los retiros no se ofrece ni se imprime etiqueta.
- "Generar etiqueta TN al validar" (compañía, pestaña Tienda Nube): al validar esos tipos (p. ej. Pick) se pide la etiqueta para que esté lista al imprimir. No bloquea la validación.
### Changed
- El PDF de la etiqueta ya no se guarda en Odoo ni en el chatter: se baja de Tienda Nube en el momento de imprimir/descargar (varios envíos en un solo PDF). El cron solo actualiza el estado. Las etiquetas guardadas antes siguen sirviéndose desde su adjunto.

## [18.0.7.2.0] - 2026-12-10
### Added
- Imprimir la etiqueta de envío de Tienda Nube (PDF) desde la transferencia (botón "Etiqueta Tienda Nube") y desde la orden ("Imprimir etiqueta"). Si la orden no tiene etiqueta vigente la pide a TN (con confirmación, puede tener costo) y espera unos segundos a que el transportista la genere; si sigue en proceso o falla, avisa con el motivo. Con varios envíos arma un solo PDF. Nota en el chatter de quién la imprimió.
- Nuevo módulo `odoo_tienda_nube_barcode` (se instala solo con la app Código de barras): botón en la operación, comando para escanear `OBTTNLB` (hoja "Comandos Tienda Nube" en Imprimir de la compañía) e impresión automática al validar los tipos configurados.
- Transferencias: campo "Pedido de Tienda Nube" con filtros "Tienda Nube" / "Otros canales", agrupación, columna con el N° de TN y etiqueta en el formulario (port de 17.0.6.7.0).
- Marcar la orden como empaquetada en Tienda Nube al validar los tipos configurados en "Marcar empaquetado en TN al validar", y botón manual en la orden (port de 17.0.6.6.0).
### Changed
- Etiquetas: los fallos de la Labels API se muestran con una explicación de qué hacer (saldo insuficiente, transportista no disponible, etc.).
- Depende de `sale_stock`.

## [18.0.7.0.12] - 2026-07-03

### Added

- Nuevo campo de compañía `tn_stock_location_ids` (Tienda Nube > pestaña Tienda Nube) para elegir explícitamente desde qué ubicaciones de Odoo se calcula la cantidad que se sincroniza a Tienda Nube, en lugar de depender únicamente del almacén vinculado al centro de distribución de TN.
- Nueva métrica de stock "Disponible neto (a mano - reservado)" en `tn_config_stock`, calculada sobre `stock.quant` como cantidad a mano menos reservada.
- La sincronización en tiempo real (`stock_move_line_inherit`) ahora también se dispara cuando un movimiento toca alguna de las ubicaciones configuradas en `tn_stock_location_ids`, sin importar el almacén al que pertenezcan.

### Fixed

- `update_product_tn` (botón "Actualizar en Tienda Nube") y `create_product_tn` (alta de producto) calculaban el stock sin contexto de almacén, enviando la cantidad total de la compañía en lugar de la del almacén vinculado a Tienda Nube. Ahora usan el mismo cálculo centralizado que el resto de los flujos.
- Se corrige un `return` que cortaba el procesamiento de todo el lote de `stock.move.line` ante el primer movimiento sin almacén vinculado a TN; ahora se usa `continue` para no omitir el resto del lote.

## [18.0.7.0.11] - 2026-05-28

### Fixed

- En el wizard de sincronización masiva por código de barras/SKU, `variant_tn_id` ahora se completa siempre con el ID de variante de Tienda Nube (`variant.id`), evitando guardar el ID de producto/template en publicaciones de una sola variante.
- En la importación de órdenes desde Tienda Nube, se agrega un fallback de resolución de producto: si no existe coincidencia por `product.product.product_id_tn` y el `product.template.id_tn` está mapeado con una sola variante en Odoo, se usa esa variante automáticamente y se completa `product_id_tn` con el `variant_id` recibido.

## [18.0.7.0.5] - 2026-04-22

### Added

- Al crear un nuevo contacto desde la sincronización de órdenes de Tienda Nube, se asigna automáticamente el tipo de responsabilidad AFIP (`l10n_ar_afip_responsibility_type_id`) en base al campo `billing_customer_type` recibido en la orden. Solo aplica cuando la compañía es argentina y el módulo de localización argentina (`l10n_ar`) está instalado. Si el campo no viene informado, se asigna **Consumidor Final** por defecto. Los contactos ya existentes en Odoo no son modificados.

## [18.0.7.0.2] - 2026-02-12
### Fixed

- Se modifica para que tome los descuento de medio de pago que viene de TN

## [18.0.7.0.1] - 2026-02-01

### Fixed

- Se modifica el wizard de Creación masiva de productos para evitar que si una categoria no esta en odoo, no envia a la
  lista de productos, una categoria en false, y control de error para que no falle el proceso.


## [18.0.7.0.0] - 2026-01-22

### Added

- Asociación de compañía en categorías y cupones.Reglas específicas para el manejo multicompañía en ambos casos.

## [18.0.6.0.0] - 2025-12-31

### Fixed

- Se modifica algorimo de actualización de precios para evitar el límite de solicitudes de Tienda Nube al realizar
  actualizaciones masivas.

## [18.0.5.0.0] - 2025-12-29

### Fixed

- Se completa variant_id en sincronización masiva cuando el producto no tiene variantes.

## [18.0.4.0.0] - 2025-12-16

### Added

- Se agrega una línea de venta específica para los envíos.
- Se incorpora un producto de tipo servicio, utilizado automáticamente como concepto de envío.

## [18.0.3.0.0] - 2025-11-10

### Added

- Permite contemplar **imágenes de variantes** tanto en la creación como en la actualización de imágenes en
  `product.template`, **a elección**.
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
    - Flags de sincronización de campos (nombre, categorías, publicado, envío gratis, SKU/MPN, edad, género, costo,
      descripción, precio promocional, dimensiones, etc.).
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
