from odoo import fields, models


class TiendaNubeResCompanyInherit(models.Model):
    _inherit = "res.company"

    tn_store_ids = fields.One2many('tn.store', 'company_id', string='Tiendas de Tienda Nube')
