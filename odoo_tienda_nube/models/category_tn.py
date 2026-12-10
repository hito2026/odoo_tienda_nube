import logging
import requests
from odoo.exceptions import UserError
from odoo import api, models, fields

_logger = logging.getLogger(__name__)

class CategoryTn(models.Model):
    _name = 'category.tn'
    _description = 'Categoria Tienda Nube'

    name = fields.Char(string='Nombre', required=True)
    tn_id = fields.Integer(string='Tienda Nube ID', copy=False, index=True)
    parent_id = fields.Many2one('category.tn', string='Categoria Padre')
    store_id = fields.Many2one(
        'tn.store', string='Tienda', index=True, ondelete='cascade',
        default=lambda self: self.env['tn.store']._tn_default_store())
    company_id = fields.Many2one('res.company', string='Compañía', default=lambda self: self.env.company, required=True, index=True)

    @api.onchange('store_id')
    def _onchange_store_id(self):
        if self.store_id:
            self.company_id = self.store_id.company_id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('store_id') and not vals.get('company_id'):
                vals['company_id'] = self.env['tn.store'].browse(vals['store_id']).company_id.id
        return super().create(vals_list)

    def _tn_get_store(self):
        self.ensure_one()
        if not self.store_id:
            raise UserError("La categoria %s no tiene tienda de Tienda Nube asignada." % self.name)
        return self.store_id

    # Metodo crear o actualizar en Tienda Nube POST /categories
    def create_or_update_tn(self):
        for rec in self:
            store = rec._tn_get_store()
            url = store._tn_url("/categories")
            headers = store.get_headers_tn()
            if rec.tn_id:
                method = "PUT"
                url = "%s/%s" % (url, rec.tn_id)
            else:
                method = "POST"
            data = {
                "name": rec.name,
                "parent": rec.parent_id.tn_id if rec.parent_id else None
            }
            response = requests.request(method, url, headers=headers, json=data)

            if response.status_code == 201:
                response_data = response.json()
                rec.tn_id = response_data['id']
            elif response.status_code == 200:
                pass
            else:
                raise UserError("Error al sincronizar con Tienda Nube") 

    # Metodo editar en Odoo desde Tienda Nube GET /categories/{id}
    def update_category_tn_odoo(self):
        for rec in self:
            if not rec.tn_id:
                raise UserError("No se puede actualizar una categoria sin ID de Tienda Nube")
            store = rec._tn_get_store()
            url = store._tn_url("/categories/%s" % rec.tn_id)
            headers = store.get_headers_tn()
            response = requests.get(url, headers=headers)
            if response.status_code == 200:
                response_data = response.json()
                rec.name = response_data['name']['es']
                parent = False
                if response_data['parent'] != 0:
                    parent = store._tn_find_categories([response_data['parent']])[:1]
                rec.parent_id = parent
            else:
                raise UserError("Error al sincronizar con Tienda Nube")


