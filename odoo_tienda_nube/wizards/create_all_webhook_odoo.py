from odoo import models, fields, api

class CreateAllWebhookWizard(models.TransientModel):
    _name = 'create.all.webhook.wizard'
    _description = 'Wizard to create all webhook'

    store_id = fields.Many2one(
        'tn.store', string='Tienda', required=True,
        default=lambda self: self.env['tn.store']._tn_default_store())
    
    def create_all_webhook(self):
        self.store_id.get_webhooks_tn()