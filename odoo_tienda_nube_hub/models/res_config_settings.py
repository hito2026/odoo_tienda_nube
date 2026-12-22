from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    tn_hub_url = fields.Char(
        'URL de la central', config_parameter='odoo_tienda_nube_hub.url',
        help='URL de la instancia Hitofusion que administra la app de Tienda Nube.')
    tn_hub_code = fields.Char(
        'Código de instancia', config_parameter='odoo_tienda_nube_hub.code',
        help='Lo da Hitofusion (Tiendanube → Instancias Odoo → Ver datos de conexión).')
    tn_hub_key = fields.Char(
        'Clave de la central', config_parameter='odoo_tienda_nube_hub.key',
        help='Clave compartida con la central. No la compartas.')

    def action_tn_hub_sync(self):
        return self.env['tn.hub'].action_hub_sync()
