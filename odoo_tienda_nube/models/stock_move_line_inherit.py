import logging

from odoo import models, fields, api

_logger = logging.getLogger(__name__)

class stock_move_line_inherit_tn(models.Model):
    _inherit = 'stock.move.line'

    def _tn_realtime_stores(self):
        """Tiendas que sincronizan stock en tiempo real (sin pausar)."""
        return self.env['tn.store'].sudo().search([
            ('tn_config_stock_realtime', '=', True),
            ('tn_pausar_stock_tn', '=', False),
            ('tiendanube_id', '!=', False),
        ])

    # Write
    def write(self, vals):
        res = super(stock_move_line_inherit_tn, self).write(vals)
        stores = self._tn_realtime_stores()
        if stores:
            self.actualizar_stock_tn(stores)
        return res

    # Create
    @api.model_create_multi
    def create(self, vals_list):
        records = super(stock_move_line_inherit_tn, self).create(vals_list)
        stores = records._tn_realtime_stores()
        if stores:
            records.actualizar_stock_tn(stores)
        return records

    def _tn_store_locations_for_move(self, store):
        """Centros de distribucion de la tienda a actualizar por este movimiento, o vacio si
        el movimiento no toca el stock que la tienda publica."""
        self.ensure_one()
        locations = store.location_ids.filtered('warehouse_id')
        # Si hay ubicaciones de stock TN configuradas, cualquier movimiento que toque
        # esas ubicaciones (o sus ubicaciones hijas) dispara la sincronizacion,
        # sin importar a que almacen pertenezcan.
        if store.tn_stock_location_ids and self.env['stock.location'].sudo().search_count([
            ('id', 'in', (self.location_id.id, self.location_dest_id.id)),
            ('id', 'child_of', store.tn_stock_location_ids.ids),
        ]):
            return locations
        # Si no, el almacen de origen o destino tiene que estar vinculado a un centro de
        # distribucion de la tienda (el destino cuenta para las recepciones).
        warehouses = (self.location_id | self.location_dest_id).warehouse_id
        return locations.filtered(lambda l: l.warehouse_id in warehouses)

    def actualizar_stock_tn(self, stores=None):
        if self.env['tn.store']._tn_sync_disabled():
            return
        stores = stores if stores is not None else self._tn_realtime_stores()
        for rec in self:
            variant = rec.product_id
            if not variant or variant.tn_pausar_stock_producto:
                continue
            for store in stores:
                if not variant._tn_variant_binding(store):
                    continue
                locations = rec._tn_store_locations_for_move(store)
                if not locations:
                    continue
                # Actualizamos el stock en Tienda Nube
                store.update_product_stock_tn(variant.product_tmpl_id, locations)
