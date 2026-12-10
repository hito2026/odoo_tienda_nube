from odoo import models, fields, api

class CreateAllCategoryWizard(models.TransientModel):
    _name = 'create.all.category.wizard'
    _description = 'Wizard to create all category'

    store_id = fields.Many2one(
        'tn.store', string='Tienda', required=True,
        default=lambda self: self.env['tn.store']._tn_default_store())
    
    def create_all_category(self):
        self.store_id.get_all_categories_tn()