from odoo import models


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def _action_done(self):
        res = super()._action_done()
        for picking in self.filtered(lambda p: p.state == 'done' and p.sale_id.id_tn):
            if picking.picking_type_id in picking.company_id.tn_packed_picking_type_ids:
                picking.sale_id._tn_mark_packed_from_picking(picking)
        return res
