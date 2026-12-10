from odoo import models, fields, api

class CreateAllProductsWizard(models.TransientModel):
    _name = 'create.all.products.wizard'
    _description = 'Wizard to create all products'

    store_id = fields.Many2one(
        'tn.store', string='Tienda', required=True,
        default=lambda self: self.env['tn.store']._tn_default_store())
    
    def create_all_products(self):
        self.store_id.create_products_in_odoo()