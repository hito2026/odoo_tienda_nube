from odoo import models


class StockMoveLine(models.Model):
    _inherit = 'stock.move.line'

    def _tn_realtime_stores(self):
        # Una tienda suspendida no tiene token: no debe frenar la validación de entregas.
        return super()._tn_realtime_stores().filtered(lambda s: not s.tn_hub_suspended)
