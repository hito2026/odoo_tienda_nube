from unittest.mock import patch

from odoo import Command, fields
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestTnPaymentInvoice(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # sale_confirm_wizard devuelve una ventana al confirmar; aca se da por aceptada.
        cls.env = cls.env(context=dict(cls.env.context, skip_confirm_wizard=True))
        cls.company = cls.env.company
        cls.company.write({
            "tn_auto_invoice": False,
            "tn_send_invoice_email": False,
            "tn_block_unpaid_pickings": False,
            "tn_invoice_journal_id": False,
        })
        # Diario sin factura electronica: los tests nunca piden CAE.
        cls.sale_journal = cls.env["account.journal"].create({
            "name": "Ventas test TN", "code": "TNTST", "type": "sale", "company_id": cls.company.id,
            "restrict_mode_hash_table": False})
        if "l10n_latam_use_documents" in cls.sale_journal._fields:
            cls.sale_journal.l10n_latam_use_documents = False
        cls.bank = cls.env["account.journal"].create({
            "name": "Banco test TN", "code": "TNBK", "type": "bank", "company_id": cls.company.id})
        cls.outstanding = cls.env["account.account"].create({
            "name": "Cobros en transito test", "code": "TN.TEST.1",
            "account_type": "asset_current", "reconcile": True})
        cls.bank.inbound_payment_method_line_ids.payment_account_id = cls.outstanding
        cls.mapping = cls.env["tn.payment.method.mapping"].create({
            "company_id": cls.company.id, "payment_method_tn": "test_card",
            "gateway_tn": "test_gw", "journal_id": cls.bank.id})
        cls.partner = cls.env["res.partner"].create({"name": "Cliente TN", "email": "cliente@example.com"})
        cls.product = cls.env["product.product"].create({
            "name": "Producto TN", "type": "service", "invoice_policy": "order",
            "list_price": 1000.0, "taxes_id": [Command.clear()]})

    def _order(self, status="paid", qty=1, **vals):
        payload = {"payment_status": status, "gateway": "test_gw", "total": str(1000.0 * qty),
                   "payment_details": {"method": "test_card"}, "paid_at": "2026-12-20T10:00:00+0000"}
        order = self.env["sale.order"].create({
            "partner_id": self.partner.id, "id_tn": "999%s" % self.env["sale.order"].search_count([]),
            "number_tn": "777", "json_tn": payload,
            "order_line": [Command.create({"product_id": self.product.id, "product_uom_qty": qty,
                                           "price_unit": 1000.0, "tax_id": [Command.clear()]})],
            **vals})
        order._tn_refresh_payment_data_from_json()
        order.action_confirm()
        return order

    def _invoice(self, order, post=True):
        invoice = order._create_invoices(final=True)
        invoice.journal_id = self.sale_journal
        if post:
            invoice.action_post()
        return invoice

    def test_payment_registered_then_reconciled_on_manual_post(self):
        order = self._order()
        payment = order.tn_payment_ids
        self.assertEqual(len(payment), 1)
        self.assertEqual(payment.amount, 1000.0)
        self.assertEqual(payment.journal_id, self.bank)
        self.assertFalse(order.invoice_ids)
        invoice = self._invoice(order)
        self.assertEqual(invoice.amount_residual, 0.0)
        self.assertIn(invoice.payment_state, ("paid", "in_payment"))
        self.assertEqual(order.tn_payment_ids, payment)
        self.assertEqual(invoice.reconciled_payment_ids, payment)

    def test_payment_does_not_take_other_invoices(self):
        other = self.env["account.move"].create({
            "move_type": "out_invoice", "partner_id": self.partner.id, "journal_id": self.sale_journal.id,
            "invoice_date": fields.Date.today(),
            "invoice_line_ids": [Command.create({"name": "otra", "price_unit": 1000.0, "tax_ids": [Command.clear()]})]})
        other.action_post()
        order = self._order()
        self.assertEqual(other.amount_residual, 1000.0)
        invoice = self._invoice(order)
        self.assertEqual(other.amount_residual, 1000.0)
        self.assertEqual(invoice.amount_residual, 0.0)

    def test_unpaid_order_then_paid_after_invoice(self):
        order = self._order(status="pending")
        self.assertFalse(order.tn_payment_ids)
        invoice = self._invoice(order)
        self.assertEqual(invoice.amount_residual, 1000.0)
        order.json_tn = dict(order._tn_get_json_payload(), payment_status="paid")
        order._tn_after_payment_refresh()
        self.assertEqual(len(order.tn_payment_ids), 1)
        self.assertEqual(invoice.amount_residual, 0.0)

    def test_refresh_does_not_duplicate_nor_recreate(self):
        order = self._order(status="pending")
        order.json_tn = dict(order._tn_get_json_payload(), payment_status="paid")
        order._tn_after_payment_refresh()
        payment = order.tn_payment_ids
        self.assertEqual(len(payment), 1)
        order._tn_after_payment_refresh()
        self.assertEqual(order.tn_payment_ids, payment)
        payment.action_draft()
        payment.action_cancel()
        order._tn_after_payment_refresh()
        self.assertEqual(order.tn_payment_ids, payment)

    def test_missing_journal_collects_when_posting(self):
        self.mapping.journal_id = False
        order = self._order()
        self.assertEqual(order.state, "sale")
        self.assertFalse(order.tn_payment_ids)
        self.mapping.journal_id = self.bank
        invoice = self._invoice(order)
        self.assertEqual(len(order.tn_payment_ids), 1)
        self.assertEqual(invoice.amount_residual, 0.0)

    def test_repost_does_not_create_second_payment(self):
        order = self._order()
        invoice = self._invoice(order)
        invoice.button_draft()
        invoice.action_post()
        self.assertEqual(len(order.tn_payment_ids), 1)
        self.assertEqual(invoice.amount_residual, 0.0)

    def test_partial_invoices_share_payment(self):
        order = self._order(qty=2)
        first = self._invoice(order, post=False)
        first.invoice_line_ids.quantity = 1
        first.action_post()
        self.assertEqual(first.amount_residual, 0.0)
        second = self._invoice(order)
        self.assertEqual(second.amount_total, 1000.0)
        self.assertEqual(second.amount_residual, 0.0)
        self.assertEqual(len(order.tn_payment_ids), 1)

    def test_auto_invoice_switch(self):
        order = self._order()
        order._tn_run_auto_billing_and_payment()
        self.assertFalse(order.invoice_ids)
        self.company.write({"tn_auto_invoice": True, "tn_invoice_journal_id": self.sale_journal.id})
        order._tn_run_auto_billing_and_payment()
        self.assertEqual(order.invoice_ids.state, "posted")
        self.assertEqual(order.invoice_ids.amount_residual, 0.0)
        self.assertEqual(len(order.tn_payment_ids), 1)

    def test_mail_switch_is_independent(self):
        invoice = self._invoice(self._order())
        self.assertFalse(invoice.sending_data)
        self.company.tn_send_invoice_email = True
        invoice = self._invoice(self._order())
        self.assertEqual(invoice.sending_data["sending_methods"], ["email"])

    def test_mail_only_for_tn_orders(self):
        self.company.tn_send_invoice_email = True
        order = self._order(id_tn=False)
        self.assertFalse(order.tn_payment_ids)
        self.assertFalse(self._invoice(order).sending_data)

    def test_payment_error_does_not_block(self):
        Payment = type(self.env["account.payment"])
        with patch.object(Payment, "action_post", side_effect=ValueError("fallo de prueba")):
            order = self._order()
            invoice = self._invoice(order)
        self.assertEqual(order.state, "sale")
        self.assertEqual(invoice.state, "posted")
        self.assertFalse(order.tn_payment_ids)

    def test_journal_without_outstanding_account(self):
        self.bank.inbound_payment_method_line_ids.payment_account_id = False
        order = self._order()
        self.assertEqual(len(order.tn_payment_ids), 1)
        invoice = self._invoice(order)
        self.assertEqual(len(order.tn_payment_ids), 1)
        self.assertEqual(invoice.matched_payment_ids, order.tn_payment_ids)

    def _draft(self, id_tn, total="1000.0", status="paid"):
        order = self.env["sale.order"].create({
            "partner_id": self.partner.id, "id_tn": id_tn,
            "json_tn": {"payment_status": status, "gateway": "test_gw", "total": total,
                        "payment_details": {"method": "test_card"}},
            "order_line": [Command.create({"product_id": self.product.id, "price_unit": 1000.0,
                                           "tax_id": [Command.clear()]})]})
        return order

    def _review(self, order):
        return self.env["tn.review"].search([("key", "=", "order_confirmed:%s" % order.id)])

    def test_auto_confirm_ok(self):
        order = self._draft("888010")
        order._tn_try_auto_confirm_from_payment()
        self.assertEqual(order.state, "sale")
        self.assertEqual(len(order.tn_payment_ids), 1)
        self.assertFalse(self._review(order))

    def test_total_mismatch_goes_to_review_and_retries(self):
        order = self._draft("888011", total="1500.0")
        self.assertFalse(order._tn_can_auto_confirm())
        order._tn_try_auto_confirm_from_payment()
        order._tn_try_auto_confirm_from_payment()
        review = self._review(order)
        self.assertEqual((order.state, review.state, review.count), ("draft", "open", 1))
        self.assertIn("1500.00", review.message)
        order.order_line.price_unit = 1500.0
        self.env["sale.order"]._tn_cron_confirm_paid_drafts()
        self.assertEqual((order.state, review.state), ("sale", "done"))

    def test_missing_product_never_confirms(self):
        order = self._draft("888012")
        order.tn_missing_variant_ids = "123"
        order._tn_try_auto_confirm_from_payment()
        self.assertFalse(order._tn_can_auto_confirm())
        self.assertEqual(order.state, "draft")

    def test_blocked_confirmation_goes_to_review(self):
        order = self._draft("888001")
        action = {"type": "ir.actions.act_window", "context": {
            "default_sale_line_block_ids": [(0, 0, {"sale_line_id": order.order_line.id})]}}
        SaleOrder = type(self.env["sale.order"])
        with patch.object(SaleOrder, "action_confirm", return_value=action):
            order._tn_try_auto_confirm_from_payment()
        self.assertEqual((order.state, order.payment_status_tn), ("draft", "paid"))
        self.assertIn("Sin stock suficiente: Producto TN", self._review(order).message)
        # El cron relee en TN solo los que no figuraban pagos; este se reintenta sin rearmarlo.
        self.company.tiendanube_access_token = "test"
        pending = self.env["sale.order"].create({
            "partner_id": self.partner.id, "id_tn": "888002", "payment_status_tn": "pending"})
        searched = []
        with patch.object(SaleOrder, "_tn_needs_import", lambda o: searched.append(o.id)):
            self.env["sale.order"]._tn_cron_confirm_paid_drafts()
        self.assertIn(pending.id, searched)
        self.assertNotIn(order.id, searched)
        self.assertEqual(order.state, "sale")

    def test_error_on_confirm_goes_to_review(self):
        order = self._draft("888013")
        with patch.object(type(order), "action_confirm", side_effect=ValueError("fallo de prueba")):
            order._tn_try_auto_confirm_from_payment()
        self.assertIn("fallo de prueba", self._review(order).message)

    def test_cancel_leaves_notice(self):
        order = self._order()
        order._action_cancel()
        self.assertIn("cobro de Tienda Nube sin aplicar", order.message_ids[0].body)
