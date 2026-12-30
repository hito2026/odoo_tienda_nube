{
    "name": "Tienda Nube - Auto Facturacion y Pagos",
    "summary": "Automatiza confirmacion, facturacion, pago y conciliacion para ordenes TN",
    "description": """
        Automatizacion contable para ordenes de Tienda Nube en Odoo.

        Funcionalidades:
        - Confirma automaticamente la orden cuando el pago en TN esta confirmado.
        - Crea la factura al validar el picking de salida.
        - Genera el pago automatico segun el mapeo metodo TN -> diario Odoo.
        - Concilia el pago con la factura y marca la orden como completa.
        - Registra warnings cuando falta el mapeo o cuando la conciliacion requiere intervencion manual.
        - Opcionalmente valida el remito automaticamente al confirmarse la orden, lo que encadena factura y pago.
        - Reintenta las facturas que quedaron en borrador porque ARCA no respondio o las rechazo.

        Uso:
        1. Configurar el mapeo de metodos de pago en Tienda Nube > Configuracion.
        2. Asegurar que la orden llegue con payment_status TN en paid o authorized.
        3. Validar el picking de salida para disparar la facturacion y el cobro.
    """,
    "category": "Sale",
    "version": "19.0.1.9.0",
    "author": "Hitofusion",
    "website": "https://www.hitofusion.com",
    "license": "LGPL-3",
    "depends": [
        "odoo_tienda_nube",
        "sale_management",
        "stock",
        "sale_stock",
        "account",
    ],
    "data": [
        "security/ir.model.access.csv",
        "data/cron_confirm_paid_drafts.xml",
        "data/cron_retry_draft_invoices.xml",
        "views/tn_store_inherit_view.xml",
        "views/tn_payment_method_mapping_views.xml",
        "views/sale_order_inherit_view.xml",
    ],
    "images": [
        "static/description/icon.png",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}
