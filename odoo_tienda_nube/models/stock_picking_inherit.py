from odoo import _, api, fields, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    tn_store_id = fields.Many2one(
        'tn.store', string='Tienda Nube', related='sale_id.tn_store_id', store=True, index=True)
    tn_order = fields.Boolean(
        'Pedido de Tienda Nube', compute='_compute_tn_order',
        help="La transferencia viene de una orden de venta importada de Tienda Nube.")

    @api.depends('sale_id.id_tn')
    def _compute_tn_order(self):
        for picking in self:
            picking.tn_order = bool(picking.sale_id.id_tn)

    def _action_done(self):
        res = super()._action_done()
        for picking in self.filtered(lambda p: p.state == 'done' and p.sale_id.id_tn):
            store = picking.sale_id.tn_store_id
            if store and picking.picking_type_id in store.tn_packed_picking_type_ids:
                picking.sale_id._tn_mark_packed_from_picking(picking)
        return res

    def action_tn_print_label(self):
        """Abre el PDF de la etiqueta de envío Tienda Nube de la orden (la pide si no existe)."""
        self.ensure_one()
        return self._tn_check_label_order()._tn_print_label(picking=self, source=_('desde %s') % self.name)

    def _tn_check_label_order(self):
        self.ensure_one()
        if not self.sale_id.id_tn:
            raise UserError(_('La transferencia %s no viene de una orden de Tienda Nube.') % self.name)
        return self.sale_id
