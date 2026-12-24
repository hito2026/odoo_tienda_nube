"""Migracion a multi tienda (19.0.0.4.0).

La configuracion de Tienda Nube pasa de res.company a tn.store y los IDs de un solo valor
(producto, variante, almacen) pasan a vinculos por tienda. Cada compañia configurada se
convierte en una tienda con exactamente la misma configuracion, asi que una instalacion
de una sola tienda sigue funcionando igual sin tocar nada.

Odoo 19 borra las columnas de los campos quitados antes de esta post-migracion, asi que
los datos viejos se leen de las tablas tn_mig_* que copio la pre-migracion (y que quedan
como respaldo)."""
import logging

from odoo import SUPERUSER_ID, api
from odoo.tools.sql import column_exists, table_exists

_logger = logging.getLogger(__name__)

# Campos simples que se copian tal cual de res.company a tn.store
STORE_FIELDS = [
    'tiendanube_id',
    'tn_config_stock',
    'tn_pausar_stock_tn',
    'tn_config_confirmation_sale',
    'tn_config_stock_realtime',
    'tn_pricelist_id',
    'tn_config_update_product_price_cron',
    'tn_type_tax',
    'update_product_tn_name',
    'update_product_tn_categories',
    'update_product_tn_free_shipping',
    'update_product_tn_promotional_price',
    'update_product_tn_dimensions',
    'update_product_tn_sku',
    'update_product_tn_mpn',
    'update_product_tn_age_group',
    'update_product_tn_gender',
    'update_product_tn_cost',
    'update_product_tn_description',
    'update_product_tn_published',
]


def _m2m_ids(cr, table, owner_col, owner_id, target_col):
    if not table_exists(cr, table):
        return []
    cr.execute('SELECT "%s" FROM "%s" WHERE "%s" = %%s' % (target_col, table, owner_col), (owner_id,))
    return [r[0] for r in cr.fetchall()]


def _create_stores(env):
    """Una tienda por cada compañia que tenia Tienda Nube configurado."""
    cr = env.cr
    Store = env['tn.store'].with_context(active_test=False)
    if not column_exists(cr, 'tn_mig_res_company', 'tiendanube_id'):
        return
    cols = [c for c in STORE_FIELDS if column_exists(cr, 'tn_mig_res_company', c)]
    cr.execute("""
        SELECT id, name, tiendanube_access_token, %s
          FROM tn_mig_res_company
         WHERE COALESCE(tiendanube_id, '') != '' OR COALESCE(tiendanube_access_token, '') != ''
         ORDER BY id
    """ % ', '.join(cols))
    rows = cr.dictfetchall()
    used_ids = set(Store.search([]).mapped('tiendanube_id'))
    for row in rows:
        if Store.search_count([('company_id', '=', row['id'])]):
            continue
        vals = {c: row[c] for c in cols if row[c] is not None}
        if vals.get('tiendanube_id') and vals['tiendanube_id'] in used_ids:
            _logger.warning("[TN] La compañia %s repite el ID de tienda %s: se crea su tienda sin ID",
                            row['name'], vals['tiendanube_id'])
            vals.pop('tiendanube_id')
        vals.update({
            'name': row['name'],
            'company_id': row['id'],
            'tn_stock_location_ids': [(6, 0, _m2m_ids(cr, 'tn_mig_res_company_tn_stock_location_rel', 'company_id', row['id'], 'location_id'))],
            'tn_force_tax_ids': [(6, 0, _m2m_ids(cr, 'tn_mig_res_company_tn_force_tax_rel', 'company_id', row['id'], 'tax_id'))],
        })
        # El token se escribe aparte por SQL: si la compañia tenia token sin lista de
        # precios, el constraint de la tienda impediria crearla y cortaria la migracion.
        store = Store.create(vals)
        if row['tiendanube_access_token']:
            cr.execute("UPDATE tn_store SET tiendanube_access_token = %s WHERE id = %s",
                       (row['tiendanube_access_token'], store.id))
        used_ids.add(vals.get('tiendanube_id'))
        _logger.info("[TN] Tienda '%s' creada a partir de la configuracion de la compañia", row['name'])
    Store.invalidate_model()


class _StoreResolver:
    """Tienda que corresponde a un registro viejo segun su compañia."""

    def __init__(self, env):
        stores = env['tn.store'].with_context(active_test=False).search([], order='id')
        self.by_company = {}
        for store in stores:
            self.by_company.setdefault(store.company_id.id, store.id)
        self.default = stores[:1].id or False
        self.ambiguous = len(stores) > 1

    def get(self, company_id):
        return self.by_company.get(company_id) or self.default


def _bind_products(env, resolver):
    cr = env.cr
    if not column_exists(cr, 'tn_mig_product_template', 'id_tn'):
        return {}
    has_categories = table_exists(cr, 'tn_mig_category_tn_product_template_rel')
    # Plantillas con ID de TN, o con alguna variante con ID (el asistente masivo podia
    # vincular solo la variante).
    cr.execute("""
        SELECT pt.id, pt.company_id, NULLIF(pt.id_tn, '') AS id_tn, pt.canonical_url,
               pt.mostrar_en_tienda_tn, pt.envio_gratis_tn, pt.active
          FROM tn_mig_product_template pt
         WHERE COALESCE(pt.id_tn, '') != ''
            OR EXISTS (SELECT 1 FROM tn_mig_product_product pp
                        WHERE pp.product_tmpl_id = pt.id AND COALESCE(pp.product_id_tn, '') != '')
         ORDER BY pt.active DESC, pt.id DESC
    """)
    rows = cr.dictfetchall()
    seen_id_tn = set()
    vals_list = []
    for row in rows:
        store_id = resolver.get(row['company_id'])
        if not store_id:
            continue
        id_tn = row['id_tn']
        if id_tn and (store_id, id_tn) in seen_id_tn:
            # Dos plantillas con el mismo ID (tipicamente una archivada): queda vinculada la
            # activa y mas nueva. La otra no se vincula: un vinculo sin ID la marcaria para
            # crearse de nuevo en la tienda. El ID viejo queda en tn_mig_product_template.
            _logger.warning("[TN] Producto %s repite el ID de Tienda Nube %s: no se vincula", row['id'], id_tn)
            continue
        if id_tn:
            seen_id_tn.add((store_id, id_tn))
        categories = []
        if has_categories:
            cr.execute("""SELECT category_tn_id FROM tn_mig_category_tn_product_template_rel
                          WHERE product_template_id = %s""", (row['id'],))
            categories = [r[0] for r in cr.fetchall()]
        vals_list.append({
            'store_id': store_id,
            'product_tmpl_id': row['id'],
            'id_tn': id_tn or False,
            'canonical_url': row['canonical_url'] or False,
            'published': bool(row['mostrar_en_tienda_tn']),
            'free_shipping': bool(row['envio_gratis_tn']),
            'category_ids': [(6, 0, categories)],
        })
    bindings = env['tn.product.binding'].create(vals_list)
    _logger.info("[TN] %s productos vinculados a su tienda", len(bindings))
    return {(b.store_id.id, b.product_tmpl_id.id): b.id for b in bindings}


def _bind_variants(env, template_bindings):
    cr = env.cr
    if not column_exists(cr, 'tn_mig_product_product', 'product_id_tn') or not template_bindings:
        return
    if column_exists(cr, 'tn_mig_product_product', 'tn_promotional_price_sent'):
        promo_sent = "COALESCE(pp.tn_promotional_price_sent, 0)"
    else:
        # Sin el campo de 0.3.0 se asume que la promo actual ya esta en Tienda Nube, para
        # que la primera actualizacion masiva no mande la promo de todo el catalogo.
        promo_sent = "COALESCE(pp.precio_promocional_tn, 0)"
    cr.execute("""
        SELECT pp.id, pp.product_tmpl_id, pp.product_id_tn, %s AS promo_sent
          FROM tn_mig_product_product pp
         WHERE COALESCE(pp.product_id_tn, '') != ''
         ORDER BY pp.active DESC, pp.id DESC
    """ % promo_sent)
    by_template = {}
    for (store_id, template_id), binding_id in template_bindings.items():
        by_template.setdefault(template_id, (store_id, binding_id))
    seen = set()
    vals_list = []
    for row in cr.dictfetchall():
        if row['product_tmpl_id'] not in by_template:
            continue
        store_id, binding_id = by_template[row['product_tmpl_id']]
        key = (store_id, row['product_id_tn'])
        if key in seen:
            _logger.warning("[TN] Variante %s repite el ID de Tienda Nube %s: queda sin vincular",
                            row['id'], row['product_id_tn'])
            continue
        seen.add(key)
        vals_list.append({
            'store_id': store_id,
            'product_binding_id': binding_id,
            'product_id': row['id'],
            'variant_id_tn': row['product_id_tn'],
            'promotional_price_sent': row['promo_sent'],
        })
    env['tn.product.variant.binding'].with_context(tn_id_logged=True).create(vals_list)
    _logger.info("[TN] %s variantes vinculadas a su tienda", len(vals_list))


def _bind_warehouses(env, resolver):
    cr = env.cr
    if not column_exists(cr, 'tn_mig_stock_warehouse', 'location_id_tn'):
        return
    cr.execute("""
        SELECT id, company_id, name, location_id_tn FROM tn_mig_stock_warehouse
         WHERE COALESCE(location_id_tn, '') != '' ORDER BY active DESC, id
    """)
    seen = set()
    vals_list = []
    for row in cr.dictfetchall():
        store_id = resolver.get(row['company_id'])
        if not store_id or (store_id, row['location_id_tn']) in seen:
            continue
        seen.add((store_id, row['location_id_tn']))
        vals_list.append({
            'store_id': store_id,
            'name': row['name'],
            'location_id_tn': row['location_id_tn'],
            'warehouse_id': row['id'],
        })
    env['tn.store.location'].create(vals_list)
    _logger.info("[TN] %s centros de distribucion vinculados a su tienda", len(vals_list))


def _assign_store(env, resolver):
    """Tienda de ordenes, categorias, cupones, webhooks, etiquetas y logs."""
    cr = env.cr
    # Ordenes: primero por el store_id que mando TN, despues por compañia
    cr.execute("""
        UPDATE sale_order so SET tn_store_id = s.id
          FROM tn_store s
         WHERE so.id_tn IS NOT NULL AND so.tn_store_id IS NULL
           AND so.store_id_tn IS NOT NULL AND so.store_id_tn = s.tiendanube_id
    """)
    for table, where in (
        ('sale_order', 'id_tn IS NOT NULL AND tn_store_id IS NULL'),
        ('category_tn', 'store_id IS NULL'),
        ('coupon_tn', 'store_id IS NULL'),
        ('webhook_tn', 'store_id IS NULL'),
    ):
        column = 'tn_store_id' if table == 'sale_order' else 'store_id'
        for company_id, store_id in resolver.by_company.items():
            cr.execute('UPDATE "%s" SET "%s" = %%s WHERE %s AND company_id = %%s' % (table, column, where),
                       (store_id, company_id))
        if resolver.default and not resolver.ambiguous:
            cr.execute('UPDATE "%s" SET "%s" = %%s WHERE %s' % (table, column, where), (resolver.default,))
    cr.execute("""
        UPDATE webhook_tn_received r SET tn_store_id = s.id
          FROM tn_store s WHERE r.tn_store_id IS NULL AND r.store_id = s.tiendanube_id
    """)
    cr.execute("""
        UPDATE tn_shipping_label l SET tn_store_id = so.tn_store_id
          FROM sale_order so WHERE so.id = l.sale_order_id AND l.tn_store_id IS NULL
    """)
    cr.execute("""
        UPDATE tn_log l SET tn_store_id = so.tn_store_id
          FROM sale_order so
         WHERE l.model = 'sale.order' AND l.model_id = so.id AND l.tn_store_id IS NULL
    """)
    env.invalidate_all()


def _update_noupdate_cron(env):
    """El cron de ordenes del dia esta en noupdate: su codigo viejo recorre compañias con
    campos que ya no existen. Se lo apunta al metodo de tn.store."""
    cron = env.ref('odoo_tienda_nube.cron_sync_orders_today_tn', raise_if_not_found=False)
    if cron:
        cron.write({
            'model_id': env.ref('odoo_tienda_nube.model_tn_store').id,
            'code': 'model.cron_sync_orders_today_tn()',
        })


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {'active_test': False, 'tracking_disable': True})
    _create_stores(env)
    resolver = _StoreResolver(env)
    if resolver.ambiguous:
        _logger.warning(
            "[TN] Hay mas de una tienda: los productos sin compañia se vinculan a la primera (id %s). "
            "Revisar la solapa Tienda Nube de los productos.", resolver.default)
    template_bindings = _bind_products(env, resolver)
    _bind_variants(env, template_bindings)
    _bind_warehouses(env, resolver)
    _assign_store(env, resolver)
    _update_noupdate_cron(env)
