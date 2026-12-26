import ast
import json

from odoo import _, api, fields, models
from odoo.exceptions import UserError

TN_DELIVERY_TYPES = [
    ('ship', 'Envío'),
    ('pickup', 'Retiro en local'),
]


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    tn_store_id = fields.Many2one(
        'tn.store', string='Tienda Nube', related='sale_id.tn_store_id', store=True, index=True)
    tn_order = fields.Boolean(
        'Pedido de Tienda Nube', compute='_compute_tn_order',
        help="La transferencia viene de una orden de venta importada de Tienda Nube.")
    tn_label_format = fields.Selection(related='tn_store_id.tn_label_format')
    tn_cancelled_in_tn = fields.Boolean(
        'Cancelada en Tienda Nube', related='sale_id.tn_cancelled_in_tn', store=True,
        help="La orden se canceló en Tienda Nube: no despachar.")
    tn_delivery_type = fields.Selection(
        TN_DELIVERY_TYPES, string='Entrega TN', compute='_compute_tn_delivery_type', store=True, index=True,
        help="Cómo se entrega el pedido de Tienda Nube: envío (lleva etiqueta) o retiro en el local.")
    tn_delivery_info = fields.Char(
        'Detalle de entrega TN', compute='_compute_tn_delivery_type', store=True,
        help="Opción de envío elegida en Tienda Nube o sucursal de retiro.")

    @api.depends('sale_id.id_tn')
    def _compute_tn_order(self):
        for picking in self:
            picking.tn_order = bool(picking.sale_id.id_tn)

    @api.depends('sale_id.id_tn', 'sale_id.shipping_tn', 'sale_id.shipping_pickup_type_tn',
                 'sale_id.shipping_option_tn', 'sale_id.shipping_store_branch_name_tn',
                 'sale_id.shipping_pickup_details_tn')
    def _compute_tn_delivery_type(self):
        for picking in self:
            order = picking.sale_id
            delivery_type, info = False, False
            if order.id_tn:
                pickup_type = (order.shipping_pickup_type_tn or '').strip().lower()
                # TN marca 'pickup' también cuando el cliente retira en un punto del transportista
                # (p. ej. Envío Nube - Andreani a sucursal): ese pedido lleva transportista
                # (shipping 'api_...') y etiqueta. Retiro en el local es solo sin transportista.
                carrier_point = pickup_type == 'pickup' and picking._tn_is_carrier_shipping(order)
                if not carrier_point and (
                        pickup_type == 'pickup' or (not pickup_type and order.shipping_store_branch_name_tn)):
                    delivery_type = 'pickup'
                    info = order.shipping_store_branch_name_tn or order.shipping_option_tn
                elif carrier_point:
                    delivery_type = 'ship'
                    info = picking._tn_pickup_point_name(order) or order.shipping_option_tn
                elif pickup_type == 'ship' or order.shipping_option_tn:
                    delivery_type = 'ship'
                    info = order.shipping_option_tn
            picking.tn_delivery_type = delivery_type
            picking.tn_delivery_info = info

    @api.model
    def _tn_is_carrier_shipping(self, order):
        return (order.shipping_tn or '').startswith('api_')

    @api.model
    def _tn_pickup_point_name(self, order):
        details = order.shipping_pickup_details_tn
        if not details:
            return False
        try:
            data = ast.literal_eval(details)
        except (ValueError, SyntaxError):
            try:
                data = json.loads(details)
            except ValueError:
                return False
        return isinstance(data, dict) and data.get('name') or False

    def _action_done(self):
        res = super()._action_done()
        # sudo: quien valida puede no ver la venta (regla "solo documentos propios").
        for picking in self.sudo().filtered(lambda p: p.state == 'done' and p.sale_id.id_tn):
            store = picking.sale_id.tn_store_id
            if not store:
                continue
            if picking.tn_delivery_type != 'pickup' and not picking.tn_cancelled_in_tn \
                    and picking.picking_type_id in store.tn_label_request_picking_type_ids:
                picking.sale_id._tn_request_labels_from_picking(picking)
            if picking.picking_type_id in store.tn_packed_picking_type_ids:
                picking.sale_id._tn_mark_packed_from_picking(picking)
        return res

    def action_tn_print_label(self):
        """Abre el PDF de la etiqueta de envío Tienda Nube de la orden (la pide si no existe)."""
        self.ensure_one()
        return self._tn_print_label(_('desde %s') % self.name)

    def _tn_print_label(self, source):
        order = self._tn_check_label_order()
        if self.tn_cancelled_in_tn:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Etiqueta Tienda Nube'),
                    'message': _('La orden de %s se canceló en Tienda Nube: no se imprime etiqueta.') % self.name,
                    'type': 'danger',
                },
            }
        if self.tn_delivery_type == 'pickup':
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Etiqueta Tienda Nube'),
                    'message': _('%s es retiro en el local (%s): no lleva etiqueta de envío.') % (
                        self.name, self.tn_delivery_info or '-'),
                    'type': 'warning',
                },
            }
        return order._tn_print_label(picking=self, source=source)

    def _tn_check_label_order(self):
        self.ensure_one()
        if not self.sale_id.id_tn:
            raise UserError(_('La transferencia %s no viene de una orden de Tienda Nube.') % self.name)
        return self.sale_id
