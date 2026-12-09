from odoo import api, fields, models


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    tn_order = fields.Boolean(
        'Pedido de Tienda Nube', compute='_compute_tn_order', store=True, index=True,
        help="La transferencia viene de una orden de venta importada de Tienda Nube.")
    tn_order_number = fields.Char('N° Tienda Nube', related='sale_id.number_tn')

    @api.depends('sale_id.id_tn')
    def _compute_tn_order(self):
        for picking in self:
            picking.tn_order = bool(picking.sale_id.id_tn)

    def _action_done(self):
        res = super()._action_done()
        for picking in self.filtered(lambda p: p.state == 'done' and p.sale_id.id_tn):
            if picking.picking_type_id in picking.company_id.tn_packed_picking_type_ids:
                picking.sale_id._tn_mark_packed_from_picking(picking)
        return res
