from odoo import fields, models


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    tn_store_id = fields.Many2one(
        'tn.store', string='Tienda Nube', related='sale_id.tn_store_id', store=True, index=True)
