"""Productos agrupados (19.0.0.12.0): varios productos de Odoo pueden quedar vinculados al mismo
producto de una tienda (en Tienda Nube son variantes de un mismo producto principal), así que se
quita la restricción única (tienda, ID de Tienda Nube) del vínculo de producto.

Las variantes siguen siendo únicas por tienda (tn_product_variant_binding)."""
import logging

_logger = logging.getLogger(__name__)

CONSTRAINT = 'tn_product_binding_store_id_tn_uniq'


def migrate(cr, version):
    if not version:
        return
    cr.execute('ALTER TABLE IF EXISTS tn_product_binding DROP CONSTRAINT IF EXISTS %s' % CONSTRAINT)
    cr.execute('DELETE FROM ir_model_constraint WHERE name = %s', (CONSTRAINT,))
    _logger.info('odoo_tienda_nube: quitada la restricción %s (productos agrupados).', CONSTRAINT)
