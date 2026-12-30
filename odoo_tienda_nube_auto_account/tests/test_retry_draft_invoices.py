from datetime import timedelta
from unittest.mock import MagicMock, patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from odoo.addons.odoo_tienda_nube_auto_account.models import sale_order_inherit as mod


@tagged("post_install", "-at_install", "tn_retry")
class TestTnRetryDraftInvoices(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create({"name": "TN Retry"})
        cls.env["account.chart.template"].try_loading("generic_coa", company=cls.company, install_demo=False)
        cls.env.user.company_ids |= cls.company
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=cls.company.ids))
        cls.env["ir.config_parameter"].sudo().set_param("database.is_neutralized", False)
        pricelist = cls.env["product.pricelist"].create({"name": "TN"})
        cls.store = cls.env["tn.store"].sudo().create({
            "name": "Tienda", "tiendanube_id": "99001", "tiendanube_access_token": "x",
            "company_id": cls.company.id, "tn_pricelist_id": pricelist.id,
        })
        bank = cls.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", cls.company.id)], limit=1)
        cls.env["tn.payment.method.mapping"].sudo().create({
            "company_id": cls.company.id, "tn_store_id": cls.store.id,
            "payment_method_tn": "credit_card", "gateway_tn": "pago-nube", "journal_id": bank.id,
        })
        cls.product = cls.env["product.product"].create({
            "name": "Servicio", "type": "service", "invoice_policy": "order", "list_price": 100, "taxes_id": False})
        cls.partner = cls.env["res.partner"].create({"name": "Cliente"})
        cls.n = 0

    def _order(self):
        type(self).n += 1
        order = self.env["sale.order"].create({
            "partner_id": self.partner.id, "company_id": self.company.id,
            "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 1, "price_unit": 100})],
        })
        order.action_confirm()
        order.write({
            "id_tn": "7700%s" % self.n, "tn_store_id": self.store.id, "payment_status_tn": "paid",
            "payment_method_tn": "credit_card", "gateway_tn": "pago-nube"})
        return order

    def _failed(self):
        """Pedido cuya factura fallo al validarse, con la espera ya cumplida."""
        order = self._order()
        with self._arca_down():
            order._tn_run_auto_billing_and_payment()
        self.assertEqual(order.invoice_ids.state, "draft")
        self._elapse(order.invoice_ids)
        return order

    def _elapse(self, invoice):
        invoice.tn_invoice_last_try = fields.Datetime.now() - timedelta(hours=13)

    def _arca_down(self):
        return patch.object(type(self.env["account.move"]), "action_post", side_effect=UserError("ARCA caido"))

    def _cron(self, status="paid", order_status="open", http=200):
        response = MagicMock(status_code=http, text="")
        response.json.return_value = {"payment_status": status, "status": order_status}
        with patch.object(mod.requests, "get", return_value=response) as get:
            self.env["sale.order"]._tn_cron_retry_draft_invoices()
        return get

    def test_failure_marks_and_retry_posts_and_pays(self):
        order = self._failed()
        invoice = order.invoice_ids
        self.assertTrue(invoice.tn_invoice_retry)
        self.assertEqual(invoice.tn_invoice_retry_count, 1)
        self._cron()
        self.assertEqual(invoice.state, "posted")
        self.assertFalse(invoice.tn_invoice_retry)
        self.assertEqual(invoice.amount_residual, 0)
        self.assertEqual(len(order.invoice_ids), 1)

    def test_manual_draft_untouched(self):
        order = self._order()
        invoice = order._create_invoices()
        get = self._cron()
        self.assertEqual(invoice.state, "draft")
        get.assert_not_called()

    def test_unchecked_flag_not_retried(self):
        invoice = self._failed().invoice_ids
        invoice.tn_invoice_retry = False
        self._cron()
        self.assertEqual(invoice.state, "draft")

    def test_cancelled_or_refunded_stops(self):
        for status, order_status in (("refunded", "open"), ("paid", "cancelled"),
                                     ("voided", "open"), ("partially_refunded", "open")):
            invoice = self._failed().invoice_ids
            self._cron(status, order_status)
            self.assertEqual(invoice.state, "draft", (status, order_status))
            self.assertFalse(invoice.tn_invoice_retry, (status, order_status))

    def test_pending_or_tn_error_waits(self):
        invoice = self._failed().invoice_ids
        self._cron("pending")
        self._cron(http=500)
        self.assertEqual(invoice.state, "draft")
        self.assertTrue(invoice.tn_invoice_retry)

    def test_backoff(self):
        invoice = self._failed().invoice_ids
        now = fields.Datetime.now()
        invoice.write({"tn_invoice_retry_count": 3, "tn_invoice_last_try": now - timedelta(minutes=90)})
        self._cron().assert_not_called()
        invoice.tn_invoice_last_try = now - timedelta(minutes=120)
        self._cron()
        self.assertEqual(invoice.state, "posted")

    def test_exhausted_stops_with_one_final_notice(self):
        order = self._failed()
        invoice = order.invoice_ids

        def notices():
            return len(order.message_ids.filtered(lambda m: "quedo en borrador" in (m.body or "")))
        self.assertEqual(notices(), 1)
        for _i in range(mod.TN_INVOICE_MAX_TRIES + 2):
            self._elapse(invoice)
            with self._arca_down():
                self._cron()
        self.assertEqual(invoice.tn_invoice_retry_count, mod.TN_INVOICE_MAX_TRIES)
        self.assertFalse(invoice.tn_invoice_retry)
        self.assertEqual(notices(), 2)

    def test_arca_down_cuts_run(self):
        invoices = self.env["account.move"]
        for _i in range(5):
            invoices |= self._failed().invoice_ids
        with self._arca_down():
            self._cron()
        self.assertEqual(sorted(invoices.mapped("tn_invoice_retry_count")), [1, 1, 2, 2, 2])

    def test_other_invoice_not_duplicated(self):
        order = self._failed()
        draft = order.invoice_ids
        other = draft.copy()
        other.invoice_line_ids.sale_line_ids = order.order_line
        self.assertEqual(len(order.invoice_ids), 2)
        self._cron()
        self.assertEqual(draft.state, "draft")

    def test_store_option_off(self):
        invoice = self._failed().invoice_ids
        self.store.tn_retry_draft_invoices = False
        self._cron().assert_not_called()
        self.assertEqual(invoice.state, "draft")
