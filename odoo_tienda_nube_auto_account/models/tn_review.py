from odoo import models


class TnReview(models.Model):
    _inherit = 'tn.review'

    def _tn_is_solved(self):
        self.ensure_one()
        if self.rule == 'payment_mapping':
            # payment_mapping:<tienda>:<metodo>:<gateway>: resuelta cuando hay un mapeo activo con diario
            _prefix, _store, method, gateway = (self.key.split(':', 3) + ['', '', ''])[:4]
            return bool(self.env['tn.payment.method.mapping'].sudo().search_count([
                ('company_id', '=', self.company_id.id),
                ('payment_method_tn', '=', method),
                ('gateway_tn', 'in', [gateway, '', '*', False]),
                ('tn_store_id', 'in', [self.tn_store_id.id, False]),
                ('active', '=', True),
                ('journal_id', '!=', False),
            ], limit=1))
        if self.rule in ('order_confirmed', 'order_delivered', 'order_invoiced', 'order_paid'):
            order = self._tn_record()
            if not order or order.state == 'cancel':
                return True
            invoices = order.invoice_ids.filtered(
                lambda m: m.move_type == 'out_invoice' and m.state == 'posted')
            if self.rule == 'order_confirmed':
                return order.state in ('sale', 'done')
            if self.rule == 'order_delivered':
                return bool(order.picking_ids) and all(
                    p.state in ('done', 'cancel') for p in order.picking_ids)
            if self.rule == 'order_invoiced':
                return bool(invoices)
            return bool(invoices) and all(m.payment_state in ('paid', 'in_payment') for m in invoices)
        return super()._tn_is_solved()
