from odoo import _, api, fields, models
from odoo.exceptions import UserError

SUSPENDED_MSG = 'La tienda %s está suspendida por Hitofusion. Comunicate con soporte@hitofusion.com.'


class TnStore(models.Model):
    _inherit = 'tn.store'

    tn_hub_suspended = fields.Boolean(
        string='Suspendida por Hitofusion', readonly=True, copy=False,
        help='La central suspendió la conexión (por ejemplo, por falta de pago). '
             'No se sincroniza nada con Tienda Nube hasta que se reactive.')
    tn_hub_suspended_at = fields.Datetime(string='Suspendida desde', readonly=True, copy=False)

    def action_tn_hub_connect(self):
        self.ensure_one()
        return self.env['tn.hub']._hub_action_connect(self)

    def action_tn_hub_sync(self):
        return self.env['tn.hub'].action_hub_sync()

    # ── Suspensión: corta toda llamada a Tienda Nube ────────────────────────

    @api.model
    def _tn_sync_disabled(self):
        if super()._tn_sync_disabled():
            return True
        # Global (webhooks, stock en tiempo real): solo si todas las tiendas están suspendidas.
        Store = self.sudo().with_context(active_test=False)
        return (not Store.search_count([('tiendanube_id', '!=', False), ('tn_hub_suspended', '=', False)])
                and bool(Store.search_count([('tn_hub_suspended', '=', True)])))

    def get_headers_tn(self):
        self.ensure_one()
        if self.sudo().tn_hub_suspended:
            raise UserError(_(SUSPENDED_MSG) % self.name)
        return super().get_headers_tn()

    @api.model
    def _tn_cron_stores(self):
        return super()._tn_cron_stores().filtered(lambda s: not s.tn_hub_suspended)
