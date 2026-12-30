# Changelog

## 18.0.1.7.0 - 2026-12-30

### Added
- Opcion `tn_auto_invoice` en la compania ("Facturar automaticamente", activa por defecto): desactivada, la factura del pedido TN se hace a mano.
- El cobro del pedido se registra al confirmarse pago en TN, sin aplicar, y queda vinculado al pedido (`tn_sale_order_id`).
- Al publicar la factura de un pedido TN, a mano o automatica, se concilia con el cobro del pedido. Si el cobro no estaba (p.ej. faltaba el diario del mapeo), se crea en ese momento.
- Antes de confirmar un pedido pago se compara su total con el de TN. Si no coincide, o si otro modulo frena la confirmacion (falta de stock), queda en presupuesto con el motivo en el pedido y en Tienda Nube > Revisiones. El cron reintenta y la revision se cierra sola al confirmarse.
- La confirmacion automatica no abre la ventana de sale_confirm_wizard.
- Aviso en el pedido cuando se cancela con un cobro sin aplicar.

### Changed
- "Enviar mail de la factura al confirmar" funciona tambien con las facturas publicadas a mano, no solo con las automaticas.

### Fixed
- El control de cobros duplicados buscaba el estado `posted`, que no existe en Odoo 18.
- El cron de pedidos pagos ya no vuelve a armar los que figuran pagos y siguen en presupuesto porque otro modulo freno la confirmacion.
- El log ya no informa como confirmada una orden que quedo en presupuesto.
- Con account_payment_pro el cobro ya no toma otras facturas abiertas del mismo cliente.

## 18.0.1.6.0 - 2026-12-29

### Changed
- Un pedido de Tienda Nube solo se confirma si figura pago (o autorizado) en TN, aunque este activa la opcion "Confirmar venta". Los pendientes (transferencia, efectivo al retirar) quedan en presupuesto y se arman y confirman solos cuando TN informa el pago.

### Added
- Accion programada "Tienda Nube: confirmar pedidos que se pagaron" (cada 30 minutos): respaldo del webhook order/paid para los presupuestos de los ultimos 30 dias.
- Opcion `tn_block_unpaid_pickings` en la compania ("No validar entregas de pedidos sin pago", activa por defecto): no deja validar PICK/PACK/OUT de un pedido TN sin pago; antes de frenar vuelve a consultar el pago en TN.

## 18.0.1.5.0 - 2026-12-25

### Added
- Opcion `tn_send_invoice_email` en la compania ("Enviar factura por mail al cliente"): al validarse la factura automatica TN se encola su envio al email del cliente con la plantilla estandar de facturas. Lo envia la accion programada "Send invoices automatically" en segundo plano; si el cliente no tiene email queda un aviso en el log TN y en la venta.

## 18.0.1.1.0 - 2026-05-29

### Added
- Configuracion de disparador de facturacion automatica TN por compania (PICK/OUT).
- Fallback automatico a OUT cuando la ruta no tiene pickings internos (one-step delivery).
- Campo de diario de facturacion TN predeterminado en compania.
- Uso del diario de facturacion TN al crear factura automatica.
- Creacion automatica de mapeos de metodo de pago TN cuando no existen.
- Vista y metadatos de Apps mejorados (icono y descripcion de modulo).

### Changed
- La configuracion de disparador TN se persiste por compania en `ir.config_parameter` para evitar dependencia de columna SQL.
- El mapeo de metodo de pago TN permite guardar sin diario para completar luego.

### Fixed
- Decorador invalido de compute (`fields.depends`) reemplazado por `api.depends`.
- Error de transaccion abortada al intentar crear mapeo TN sin diario en bases con `NOT NULL` heredado.
- Error de parseo de vista por campo faltante `tn_invoice_journal_id`.
- Error de carga por `depends('id')` no permitido en Odoo.
