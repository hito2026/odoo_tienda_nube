from odoo import fields, models


class ResCompanyTnAutoAccount(models.Model):
    _inherit = "res.company"

    def _tn_auto_invoice_trigger_param_key(self):
        self.ensure_one()
        return "odoo_tienda_nube_auto_account.tn_auto_invoice_trigger_company_%s" % self.id

    tn_auto_invoice_trigger = fields.Selection(
        selection=[
            ("pick", "Al validar PICK"),
            ("out", "Al validar OUT"),
        ],
        string="Disparador Facturacion TN",
        compute="_compute_tn_auto_invoice_trigger",
        inverse="_inverse_tn_auto_invoice_trigger",
        help=(
            "Define cuando se dispara la facturacion automatica para ventas TN. "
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
            "Al confirmarse una orden de Tienda Nube, valida automaticamente el remito que "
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
        domain="[('type', '=', 'sale'), ('company_id', '=', id)]",
        help="Si se configura, las facturas automaticas TN se crean con este diario.",
    )

    def _compute_tn_auto_invoice_trigger(self):
        params = self.env["ir.config_parameter"].sudo()
        for company in self:
            value = params.get_param(company._tn_auto_invoice_trigger_param_key())
            company.tn_auto_invoice_trigger = value if value in ("pick", "out") else "out"

    def _inverse_tn_auto_invoice_trigger(self):
        params = self.env["ir.config_parameter"].sudo()
        for company in self:
            value = company.tn_auto_invoice_trigger if company.tn_auto_invoice_trigger in ("pick", "out") else "out"
            params.set_param(company._tn_auto_invoice_trigger_param_key(), value)
