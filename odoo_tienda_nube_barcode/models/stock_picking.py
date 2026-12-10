from odoo import _, api, fields, models

# Código para escanear dentro de una transferencia: imprime la etiqueta de Tienda Nube
TN_LABEL_COMMAND = 'OBTTNLB'


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    tn_print_label_on_validate = fields.Boolean(
        compute='_compute_tn_print_label_on_validate',
        help="Técnico: la app Código de barras imprime la etiqueta de Tienda Nube al validar.")

    @api.depends('tn_order', 'tn_delivery_type', 'tn_cancelled_in_tn', 'picking_type_id', 'sale_id.tn_store_id.tn_label_print_picking_type_ids')
    def _compute_tn_print_label_on_validate(self):
        for picking in self:
            store = picking.sale_id.tn_store_id
            picking.tn_print_label_on_validate = bool(
                picking.tn_order and store and picking.tn_delivery_type != 'pickup' and not picking.tn_cancelled_in_tn
                and picking.picking_type_id in store.tn_label_print_picking_type_ids)

    def _get_fields_stock_barcode(self):
        return super()._get_fields_stock_barcode() + [
            'tn_order', 'tn_delivery_type', 'tn_delivery_info', 'tn_print_label_on_validate', 'tn_cancelled_in_tn']

    def action_tn_print_label_barcode(self):
        """Lo llama la app Código de barras (botón, código escaneado o al validar)."""
        self.ensure_one()
        return self._tn_print_label(_('desde Código de barras (%s)') % self.name)
