# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    lightdata_shipping = fields.Boolean(
        'Envío LightData', compute='_compute_lightdata_shipping', search='_search_lightdata_shipping',
        help="La orden de Tienda Nube va por una logística de LightData (Turbo / flex).")

    def _compute_lightdata_shipping(self):
        for picking in self:
            picking.lightdata_shipping = bool(picking.sale_id) and picking.sale_id._lightdata_is_shipping()

    def _search_lightdata_shipping(self, operator, value):
        if operator not in ('=', '!='):
            raise UserError(_('Operación no soportada para "Envío LightData".'))
        order_ids = self.env['sale.order']._lightdata_shipping_order_ids()
        if (operator == '=') == bool(value):
            return [('sale_id', 'in', order_ids)]
        return ['|', ('sale_id', '=', False), ('sale_id', 'not in', order_ids)]
