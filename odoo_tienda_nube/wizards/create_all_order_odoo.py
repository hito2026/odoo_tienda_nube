from odoo import models, fields, api

class CreateAllOrdersWizard(models.TransientModel):
    _name = 'create.all.orders.wizard'
    _description = 'Wizard to create all orders'

    store_id = fields.Many2one(
        'tn.store', string='Tienda', required=True,
        default=lambda self: self.env['tn.store']._tn_default_store())
    
    def create_all_orders(self):
        self.store_id.get_all_orders_tn()