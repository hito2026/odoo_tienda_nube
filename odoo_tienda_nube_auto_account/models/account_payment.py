from odoo import fields, models


class AccountPaymentTnAutoAccount(models.Model):
    _inherit = "account.payment"

    tn_sale_order_id = fields.Many2one(
        "sale.order", string="Pedido Tienda Nube", copy=False, index="btree_not_null",
        ondelete="set null", readonly=True)
