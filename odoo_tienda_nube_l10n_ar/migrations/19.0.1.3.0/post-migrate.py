"""Multi tienda: la responsabilidad ARCA por defecto y la consulta al padron pasan de la
compañia a cada tienda (tn.store). Las tiendas las crea antes la migracion de
odoo_tienda_nube 19.0.0.4.0, que respalda en tn_mig_res_company los datos viejos
(Odoo 19 borra las columnas de los campos quitados antes de la post-migracion)."""
from odoo import SUPERUSER_ID, api
from odoo.tools.sql import column_exists


def migrate(cr, version):
    cols = [c for c in ("tn_default_afip_responsibility_id", "tn_update_partner_from_padron")
            if column_exists(cr, "tn_mig_res_company", c)]
    if not cols:
        return
    env = api.Environment(cr, SUPERUSER_ID, {"active_test": False})
    for store in env["tn.store"].search([]):
        cr.execute("SELECT %s FROM tn_mig_res_company WHERE id = %%s" % ", ".join(cols), (store.company_id.id,))
        row = cr.dictfetchone() or {}
        vals = {c: row[c] for c in cols if row.get(c) is not None}
        if vals:
            store.write(vals)
