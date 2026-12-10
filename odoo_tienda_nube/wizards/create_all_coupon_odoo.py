from odoo import models, fields, api

class CreateAllCouponWizard(models.TransientModel):
    _name = 'create.all.coupon.wizard'
    _description = 'Wizard to create all coupon'

    store_id = fields.Many2one(
        'tn.store', string='Tienda', required=True,
        default=lambda self: self.env['tn.store']._tn_default_store())
    
    def create_all_coupon(self):
        self.store_id.get_all_coupon_tn()
        # Recargamos pagina para que se visualicen los cambios
        return {
            'type': 'ir.actions.client',
            'tag': 'reload',
        }