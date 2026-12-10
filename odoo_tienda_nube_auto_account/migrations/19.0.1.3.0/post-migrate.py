"""Multi tienda: la configuracion de facturacion automatica pasa de la compañia a cada
tienda (tn.store), y los mapeos de medios de pago quedan asociados a la tienda de su
compañia. La migracion de odoo_tienda_nube 19.0.0.4.0 (que corre antes) ya creo las
tiendas a partir de las compañias y respaldo en tn_mig_res_company los datos viejos
(Odoo 19 borra las columnas de los campos quitados antes de la post-migracion)."""
import logging

from odoo import SUPERUSER_ID, api
from odoo.tools.sql import column_exists

_logger = logging.getLogger(__name__)

TRIGGER_PARAM = "odoo_tienda_nube_auto_account.tn_auto_invoice_trigger_company_%s"


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {"active_test": False})
    params = env["ir.config_parameter"].sudo()
    cols = [c for c in ("tn_auto_validate_picking", "tn_auto_validate_without_stock", "tn_invoice_journal_id")
            if column_exists(cr, "tn_mig_res_company", c)]
    stores = env["tn.store"].search([], order="id")
    for store in stores:
        vals = {}
        trigger = params.get_param(TRIGGER_PARAM % store.company_id.id)
        if trigger in ("pick", "out"):
            vals["tn_auto_invoice_trigger"] = trigger
        if cols:
            cr.execute("SELECT %s FROM tn_mig_res_company WHERE id = %%s" % ", ".join(cols), (store.company_id.id,))
            row = cr.dictfetchone() or {}
            vals.update({c: row[c] for c in cols if row.get(c) is not None})
        if vals:
            store.write(vals)

    # Mapeos: a la tienda de su compañia, si la compañia tiene una sola
    by_company = {}
    for store in stores:
        by_company.setdefault(store.company_id.id, []).append(store.id)
    for company_id, store_ids in by_company.items():
        if len(store_ids) == 1:
            cr.execute("""
                UPDATE tn_payment_method_mapping SET tn_store_id = %s
                 WHERE company_id = %s AND tn_store_id IS NULL
            """, (store_ids[0], company_id))
            _logger.info("[TN] %s mapeos de pago asignados a la tienda %s", cr.rowcount, store_ids[0])

    for company in env["res.company"].search([]):
        params.search([("key", "=", TRIGGER_PARAM % company.id)]).unlink()
