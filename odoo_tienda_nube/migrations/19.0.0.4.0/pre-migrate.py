import logging

from odoo.tools.sql import column_exists, table_exists

_logger = logging.getLogger(__name__)

# Odoo 19 borra las columnas de los campos quitados durante la actualizacion, antes de la
# post-migracion. Lo que la post-migracion necesita se copia aca a tablas tn_mig_*, que
# quedan en la base como respaldo de la configuracion y los IDs anteriores.
BACKUP_COLUMNS = {
    'product_template': ['id', 'company_id', 'active', 'id_tn', 'canonical_url',
                         'mostrar_en_tienda_tn', 'envio_gratis_tn'],
    'product_product': ['id', 'product_tmpl_id', 'active', 'product_id_tn',
                        'precio_promocional_tn', 'tn_promotional_price_sent'],
    'stock_warehouse': ['id', 'company_id', 'active', 'name', 'location_id_tn'],
}
BACKUP_TABLES = [
    'res_company',
    'res_company_tn_stock_location_rel',
    'res_company_tn_force_tax_rel',
    'category_tn_product_template_rel',
]


def _backup_old_data(cr):
    if not column_exists(cr, 'res_company', 'tiendanube_id'):
        return
    for table in BACKUP_TABLES:
        if table_exists(cr, table):
            cr.execute('DROP TABLE IF EXISTS "tn_mig_%s"' % table)
            cr.execute('CREATE TABLE "tn_mig_%s" AS SELECT * FROM "%s"' % (table, table))
    for table, columns in BACKUP_COLUMNS.items():
        columns = [c for c in columns if column_exists(cr, table, c)]
        cr.execute('DROP TABLE IF EXISTS "tn_mig_%s"' % table)
        cr.execute('CREATE TABLE "tn_mig_%s" AS SELECT %s FROM "%s"' % (
            table, ', '.join('"%s"' % c for c in columns), table))
    _logger.info("[TN] Configuracion e IDs de Tienda Nube respaldados en las tablas tn_mig_*")


def _drop_company_tn_views(cr):
    """La configuracion de Tienda Nube deja la compañia y pasa a tn.store. Las vistas que
    heredaban la solapa Tienda Nube de la compañia (auto_account, l10n_ar u otras) apuntan a
    campos que ya no existen en res.company y harian fallar la validacion de la vista de la
    compañia al actualizar. Se borran aca; cada modulo crea la suya sobre la tienda."""
    cr.execute("""
        SELECT res_id FROM ir_model_data
         WHERE module = 'odoo_tienda_nube' AND name = 'view_company_form_tn' AND model = 'ir.ui.view'
    """)
    row = cr.fetchone()
    if not row:
        return
    cr.execute("""
        WITH RECURSIVE children AS (
            SELECT id FROM ir_ui_view WHERE inherit_id = %s
            UNION
            SELECT v.id FROM ir_ui_view v JOIN children c ON v.inherit_id = c.id
        )
        SELECT id FROM children
    """, (row[0],))
    view_ids = [r[0] for r in cr.fetchall()]
    if view_ids:
        cr.execute("DELETE FROM ir_model_data WHERE model = 'ir.ui.view' AND res_id IN %s", (tuple(view_ids),))
        cr.execute("DELETE FROM ir_ui_view WHERE id IN %s", (tuple(view_ids),))
        _logger.info("[TN] %s vistas heredadas de la solapa Tienda Nube de la compañia eliminadas", len(view_ids))


def _dedupe_orders(cr):
    """En 19.0 _sql_constraints no se aplica, asi que el unique(id_tn) de sale.order nunca
    llego a la base y pudieron quedar ordenes duplicadas. Antes de crear el constraint
    (tienda, id_tn) se libera el id_tn de los duplicados, con el mismo criterio que la
    migracion 19.0.0.0.5: se conserva 'sale' > 'draft' > 'cancel' y, entre iguales, la mas
    nueva. Al resto solo se le limpia el id_tn (no se borra la orden). Se agrupa solo por
    id_tn: los IDs de orden de Tienda Nube son globales, no se repiten entre tiendas."""
    cr.execute("""
        UPDATE sale_order SET id_tn = NULL
        WHERE id IN (
            SELECT id FROM (
                SELECT id,
                       ROW_NUMBER() OVER (
                           PARTITION BY id_tn
                           ORDER BY
                               CASE state
                                   WHEN 'sale' THEN 3
                                   WHEN 'draft' THEN 2
                                   WHEN 'cancel' THEN 1
                                   ELSE 0
                               END DESC,
                               id DESC
                       ) AS rn
                FROM sale_order
                WHERE id_tn IS NOT NULL
            ) ranked
            WHERE rn > 1
        )
    """)
    if cr.rowcount:
        _logger.warning("[TN] %s ordenes de venta con id_tn duplicado: se les limpio el id_tn", cr.rowcount)


def migrate(cr, version):
    _backup_old_data(cr)
    _drop_company_tn_views(cr)
    _dedupe_orders(cr)
