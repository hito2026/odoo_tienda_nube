from odoo import _, fields, models
from odoo.exceptions import UserError

SUSPENDED_MSG = 'La tienda de %s está suspendida por Hitofusion. Comunicate con soporte@hitofusion.com.'


class ResCompany(models.Model):
    _inherit = 'res.company'

    tn_hub_suspended = fields.Boolean(
        string='Tienda Nube suspendida por Hitofusion', readonly=True, copy=False,
        help='La central suspendió la conexión (por ejemplo, por falta de pago). '
             'No se sincroniza nada con Tienda Nube hasta que se reactive.')
    tn_hub_suspended_at = fields.Datetime(string='Suspendida desde', readonly=True, copy=False)

    def action_tn_hub_connect(self):
        self.ensure_one()
        return self.env['tn.hub']._hub_action_connect(self)

    def action_tn_hub_sync(self):
        return self.env['tn.hub'].action_hub_sync()

    # ── Suspensión: corta toda llamada a Tienda Nube ────────────────────────

    def _tn_sync_disabled(self):
        if super()._tn_sync_disabled():
            return True
        # Global (crons, webhooks, stock en tiempo real): solo si todas las compañías conectadas están suspendidas.
        Company = self.sudo().with_context(active_test=False)
        return (not Company.search_count([('tiendanube_id', '!=', False), ('tn_hub_suspended', '=', False)])
                and bool(Company.search_count([('tn_hub_suspended', '=', True)])))

    def get_headers_tn(self):
        if self.sudo().tn_hub_suspended:
            raise UserError(_(SUSPENDED_MSG) % self.name)
        return super().get_headers_tn()

    def update_product_stock_tn(self, products, location_id_tn):
        # Una compañía suspendida no tiene token: no debe frenar la validación de entregas.
        if self.sudo().tn_hub_suspended:
            return
        return super().update_product_stock_tn(products, location_id_tn)
