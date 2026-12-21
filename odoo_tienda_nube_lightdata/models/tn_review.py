from odoo import models


class TnReview(models.Model):
    _inherit = 'tn.review'

    def _tn_is_solved(self):
        """lightdata_envio:<venta>: resuelta cuando la venta tiene el ID de envío de LightData."""
        self.ensure_one()
        if self.rule == 'lightdata_envio':
            order = self._tn_record()
            return not order or bool(order.lightdata_envio_id) or order.state == 'cancel'
        return super()._tn_is_solved()
