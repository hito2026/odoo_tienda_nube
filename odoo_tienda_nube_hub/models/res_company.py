from odoo import models


class ResCompany(models.Model):
    _inherit = 'res.company'

    def action_tn_hub_connect(self):
        self.ensure_one()
        return self.env['tn.hub']._hub_action_connect(self)

    def action_tn_hub_sync(self):
        return self.env['tn.hub'].action_hub_sync()
