from odoo import fields, models


class AccountMoveTnAutoAccount(models.Model):
    _inherit = "account.move"

    tn_invoice_retry = fields.Boolean(
        string="Reintentar emision TN",
        copy=False,
        help=(
            "La factura automatica de un pedido de Tienda Nube no se pudo validar (por ejemplo, "
            "ARCA no respondio) y quedo en borrador. Una accion programada la vuelve a intentar. "
            "Desmarcar para que no se reintente."
        ),
    )
    tn_invoice_retry_count = fields.Integer(string="Intentos fallidos TN", copy=False)
    tn_invoice_last_try = fields.Datetime(string="Ultimo intento TN", copy=False)
