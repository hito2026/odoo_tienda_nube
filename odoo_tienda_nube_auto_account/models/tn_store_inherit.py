from odoo import fields, models


class TnStoreAutoAccount(models.Model):
    _inherit = "tn.store"

    tn_auto_invoice_trigger = fields.Selection(
        selection=[
            ("pick", "Al validar PICK"),
            ("out", "Al validar OUT"),
        ],
        string="Disparador Facturacion TN",
        default="out",
        required=True,
        help=(
            "Define cuando se dispara la facturacion automatica para las ventas de esta tienda. "
            "Si se elige PICK y la ruta no tiene pickings internos, se usa OUT automaticamente."
        ),
    )

    tn_auto_invoice_pickup_at_pack = fields.Boolean(
        string="Facturar retiros en el local al validar el PACK",
        help=(
            "Solo para pedidos con retiro en el local: se factura y cobra al validar el paso "
            "anterior a la OUT (PACK, o PICK en rutas de dos pasos), mientras el paquete espera "
            "en la estanteria. Si el pedido no esta pagado en Tienda Nube no se factura ahi: "
            "sigue la regla general al validar la OUT. Los envios no cambian."
        ),
    )

    tn_block_unpaid_pickings = fields.Boolean(
        string="No validar entregas de pedidos sin pago",
        default=True,
        help=(
            "No deja validar el PICK, PACK u OUT de un pedido de Tienda Nube que no figura "
            "pago (o autorizado) en TN. Antes de frenar vuelve a consultar el pago en TN."
        ),
    )

    tn_retry_draft_invoices = fields.Boolean(
        string="Reintentar facturas que quedaron en borrador",
        default=True,
        help=(
            "Si la factura automatica no se pudo validar (ARCA caido o rechazo) queda en borrador "
            "y una accion programada la vuelve a intentar, con esperas cada vez mas largas. Antes "
            "consulta en Tienda Nube que el pedido siga pago y no este cancelado."
        ),
    )

    tn_send_invoice_email = fields.Boolean(
        string="Enviar factura por mail al cliente",
        help=(
            "Al validarse la factura automatica de un pedido TN, se envia al email del cliente "
            "con la plantilla estandar de facturas de Odoo (PDF adjunto). El envio lo hace la "
            "accion programada 'Send invoices automatically' en segundo plano: un error de mail "
            "no frena la factura ni el remito. Si el cliente no tiene email queda un aviso."
        ),
    )

    tn_auto_validate_picking = fields.Boolean(
        string="Validar remito automaticamente",
        help=(
            "Al confirmarse una orden de esta tienda, valida automaticamente el remito que "
            "dispara la facturacion (PICK u OUT segun el disparador de arriba) y, en rutas de "
            "varios pasos, toda la cadena. Al validarse se encadenan factura, pago y "
            "conciliacion. Solo se valida si Tienda Nube informa el pago como paid o authorized."
        ),
    )

    tn_auto_validate_without_stock = fields.Boolean(
        string="Validar aunque no haya stock",
        help=(
            "Si esta desactivado, el remito no se valida cuando los movimientos no estan "
            "completamente reservados: la entrega queda pendiente y se avisa en la venta para "
            "que la resuelva una persona. Si se activa, se valida igual y el stock puede quedar "
            "en negativo."
        ),
    )

    tn_invoice_journal_id = fields.Many2one(
        "account.journal",
        string="Diario de Facturacion TN",
        domain="[('type', '=', 'sale'), ('company_id', '=', company_id)]",
        help="Si se configura, las facturas automaticas de esta tienda se crean con este diario.",
    )
