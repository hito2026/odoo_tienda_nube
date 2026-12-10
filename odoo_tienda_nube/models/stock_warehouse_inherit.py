import logging

from odoo import models, fields

class StockWarehouseInherit(models.Model):
    _inherit = 'stock.warehouse'

    tn_location_ids = fields.One2many(
        'tn.store.location', 'warehouse_id', string='Centros de distribución en Tienda Nube',
        help="Centros de distribución de las tiendas de Tienda Nube que se abastecen de este almacén")
