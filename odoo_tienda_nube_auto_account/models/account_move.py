from odoo import models


class AccountMoveTnAutoAccount(models.Model):
    _inherit = "account.move"

    def _post(self, soft=True):
        """Al publicar la factura de un pedido TN, a mano o automatica, se concilia con el cobro
        del pedido y, si esta activado, se envia por mail."""
        posted = super()._post(soft=soft)
        for invoice in posted.filtered(lambda m: m.move_type == "out_invoice" and m.state == "posted"):
            # sudo: quien factura puede no ver la venta (regla "solo documentos propios").
            orders = invoice.sudo().invoice_line_ids.sale_line_ids.order_id.filtered("id_tn")
            for order in orders:
                if not order.payment_status_tn:
                    order._tn_refresh_payment_data_from_json()
                order._tn_collect_invoice(invoice.sudo())
            if orders:
                orders[0]._tn_send_invoice_email(invoice.sudo())
        return posted
