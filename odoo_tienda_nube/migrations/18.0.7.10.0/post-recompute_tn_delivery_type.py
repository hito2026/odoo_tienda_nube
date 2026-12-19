from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Los pedidos a punto de retiro del transportista (Andreani a sucursal) quedaban como
    retiro en el local: se recalcula el tipo de entrega de las transferencias con 'pickup'."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    pickings = env['stock.picking'].with_context(active_test=False).search(
        [('sale_id.shipping_pickup_type_tn', '=ilike', 'pickup')])
    pickings._compute_tn_delivery_type()
    pickings.flush_recordset(['tn_delivery_type', 'tn_delivery_info'])
