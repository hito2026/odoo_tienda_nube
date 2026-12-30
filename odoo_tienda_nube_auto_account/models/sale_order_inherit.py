import ast
import json
import logging
import time

import requests

from datetime import date, datetime

from odoo import Command, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class SaleOrderTnAutoAccount(models.Model):
    _inherit = "sale.order"

    payment_status_tn = fields.Selection(
        selection=[
            ("pending", "Pending"),
            ("authorized", "Authorized"),
            ("paid", "Paid"),
            ("voided", "Voided"),
            ("refunded", "Refunded"),
        ],
        string="Payment Status TN",
        copy=False,
    )
    payment_method_tn = fields.Char(string="Payment Method TN", copy=False)
    gateway_tn = fields.Char(string="Gateway TN", copy=False)
    payment_date_tn = fields.Date(string="Payment Date TN", copy=False)
    payment_id_tn = fields.Char(string="Payment ID TN", copy=False)
    tn_payment_ids = fields.One2many(
        "account.payment", "tn_sale_order_id", string="Cobros registrados TN", copy=False)

    def action_confirm(self):
        res = super().action_confirm()
        # Pedido pago: el cobro queda registrado desde ahora y se concilia al publicar la factura.
        for order in self.filtered(lambda o: o.id_tn and o.state == "sale"):
            order._tn_register_payment()
        return res

    def _action_cancel(self):
        res = super()._action_cancel()
        for order in self.filtered("id_tn"):
            payments = order._tn_open_payments()
            if payments:
                order.message_post(body=(
                    "El pedido se cancelo y tiene un cobro de Tienda Nube sin aplicar (%s). "
                    "Si se devolvio el dinero, cancelalo o registra la devolucion."
                ) % ", ".join(p.name or str(p.id) for p in payments))
        return res

    def create_order_from_tn(self):
        # sale_confirm_wizard pide confirmar en una ventana: en la importacion no hay quien la acepte.
        res = super(SaleOrderTnAutoAccount, self.with_context(skip_confirm_wizard=True)).create_order_from_tn()
        for order in self:
            order._tn_refresh_payment_data_from_json()
            order._tn_try_auto_confirm_from_payment()
        return res

    def _tn_after_payment_refresh(self):
        """Pago informado por TN sobre una orden ya confirmada: se actualiza el estado de pago
        y, si la entrega que dispara la facturacion ya se valido y la venta no tiene factura, se
        factura y cobra como se hubiera hecho al validarla."""
        res = super()._tn_after_payment_refresh()
        for order in self:
            previous = order.payment_status_tn
            order._tn_refresh_payment_data_from_json()
            if order.payment_status_tn != previous:
                order._tn_log(
                    level="info",
                    title="Pago actualizado desde Tienda Nube",
                    message="Estado de pago TN: %s -> %s." % (previous or "", order.payment_status_tn or ""),
                )
            if order.state != "sale" or not order._tn_is_paid_or_authorized():
                continue
            invoices = order.invoice_ids.filtered(
                lambda m: m.move_type == "out_invoice" and m.state != "cancel")
            if invoices:
                # Factura publicada antes de que se acredite el pago: se cobra ahora.
                for invoice in invoices.filtered(lambda m: m.state == "posted"):
                    order._tn_collect_invoice(invoice)
                continue
            # Solo cuando el pago se acredita recien ahora: si ya figuraba pago, el cobro se registro
            # al confirmar (y pudo anularse a mano); sin estado previo, el pedido es anterior a la
            # instalacion del modulo y su cobro pudo cargarse a mano.
            if previous in ("pending", "voided"):
                order._tn_register_payment()
            done = order.picking_ids.filtered(lambda p: p.state == "done")
            if any(picking._tn_should_trigger_auto_flow(order) for picking in done):
                order._tn_run_auto_billing_and_payment()
        return res

    def _tn_can_auto_confirm(self):
        """Un pedido de TN se confirma solo si figura pago (o autorizado) en Tienda Nube.

        Lo usan la confirmacion al importar (opcion "Confirmar venta") y la que dispara el
        pago. Un pedido pendiente (transferencia, efectivo al retirar) queda en presupuesto
        hasta que TN informa el pago (webhook order/paid o el cron de pedidos pagos)."""
        res = super()._tn_can_auto_confirm()
        if not res or not self.id_tn:
            return res
        self._tn_refresh_payment_data_from_json()
        return self._tn_is_paid_or_authorized() and not self._tn_total_mismatch()

    @api.model
    def _tn_cron_confirm_paid_drafts(self, days=30, limit=200):
        """Respaldo del webhook order/paid: revisa en TN los pedidos en presupuesto por falta
        de pago y vuelve a armar y confirmar los que ya figuran pagos."""
        since = fields.Datetime.subtract(fields.Datetime.now(), days=days)
        drafts = self.sudo().search([
            ("id_tn", "!=", False),
            ("state", "=", "draft"),
            ("create_date", ">=", since),
            # Si ya figuraba pago y sigue en presupuesto, algo freno la confirmacion: volver a
            # armarlo en cada pasada pisaria lo que se haya editado a mano.
            "|", ("payment_status_tn", "=", False),
            ("payment_status_tn", "not in", ("paid", "authorized")),
        ], order="id", limit=limit)
        for order in drafts:
            company = order.company_id
            if not company.tiendanube_access_token or not order._tn_needs_import():
                continue
            try:
                url = "https://api.tiendanube.com/v1/%s/orders/%s" % (company.tiendanube_id, order.id_tn)
                response = requests.get(url, headers=company.get_headers_tn(), timeout=30)
            except Exception as err:
                _logger.warning("[TN] No se pudo leer el pedido %s: %s", order.id_tn, err)
                continue
            if response.status_code == 429:
                break
            if response.status_code != 200:
                continue
            data = response.json() or {}
            status = (data.get("payment_status") or "").lower()
            if status not in ("paid", "authorized") or data.get("status") == "cancelled":
                continue
            # _tn_import_order vuelve a leer el pedido, lo arma y confirma, con commit propio.
            self._tn_import_order(order.id_tn, company)
            time.sleep(0.5)

        # Pagos que quedaron en Revisiones (falta de stock, total distinto): se reintenta la
        # confirmacion sin volver a armarlos, para no pisar lo corregido a mano.
        reviews = self.env["tn.review"].sudo().search([
            ("state", "=", "open"), ("rule", "=", "order_confirmed"), ("res_model", "=", "sale.order")])
        self.sudo().browse(reviews.mapped("res_id")).exists()._tn_try_auto_confirm_from_payment()
        return True

    def _tn_total_mismatch(self):
        """Motivo si el total armado en Odoo no es el que cobro TN (un impuesto, descuento o envio
        distinto). La factura saldria por otro importe, asi que el pedido no se confirma solo."""
        self.ensure_one()
        try:
            total = float(self._tn_get_json_payload().get("total") or 0.0)
        except (TypeError, ValueError):
            total = 0.0
        if not total or abs(total - self.amount_total) <= 1.0:
            return False
        return "El total en Odoo (%.2f) no coincide con el de Tienda Nube (%.2f)." % (self.amount_total, total)

    def _tn_blocked_confirm_reason(self, result):
        """Por que otro modulo freno la confirmacion. sale_block_no_stock devuelve una ventana con
        las lineas sin stock."""
        self.ensure_one()
        context = result.get("context") if isinstance(result, dict) else None
        rows = context.get("default_sale_line_block_ids") if isinstance(context, dict) else None
        line_ids = [row[2].get("sale_line_id") for row in rows or [] if len(row) > 2 and row[2]]
        lines = self.env["sale.order.line"].browse([i for i in line_ids if i]).exists()
        if lines:
            return "Sin stock suficiente: %s." % ", ".join(lines.product_id.mapped("display_name"))
        return "La confirmacion quedo pendiente de una validacion manual."

    def _tn_review_unconfirmed(self, reason):
        """Deja el pedido pago en Tienda Nube > Revisiones. El reintento periodico no repite el
        aviso si el motivo es el mismo."""
        self.ensure_one()
        message = "El pedido esta pago en Tienda Nube pero no se confirmo. %s" % reason
        review = self.env["tn.review"].sudo().search([
            ("key", "=", "order_confirmed:%s" % self.id), ("company_id", "=", self.company_id.id)], limit=1)
        if review.state in ("open", "ignored") and review.message == message:
            return
        self._tn_log(level="warning", title="Pedido pago sin confirmar", message=message)
        self.message_post(body=message)

    def _tn_try_auto_confirm_from_payment(self):
        for order in self:
            if order.state != "draft" or not order.id_tn or order.tn_missing_variant_ids:
                continue
            order._tn_refresh_payment_data_from_json()
            if not order._tn_is_paid_or_authorized():
                continue
            mismatch = order._tn_total_mismatch()
            if mismatch:
                order._tn_review_unconfirmed(mismatch)
                continue
            if not order._tn_can_auto_confirm():
                continue
            try:
                # Savepoint para que un error no deje la transaccion abortada; sin skip_commit, el
                # commit de ARCA (si algo factura al confirmar) lo borraria.
                with self.env.cr.savepoint():
                    result = order.with_context(
                        skip_confirm_wizard=True, l10n_ar_invoice_skip_commit=True).action_confirm()
            except Exception as err:
                order._tn_review_unconfirmed("Error: %s" % err)
                continue
            if order.state != "sale":
                order._tn_review_unconfirmed(order._tn_blocked_confirm_reason(result))
                continue
            self.env["tn.review"]._tn_resolve("order_confirmed:%s" % order.id)
            order._tn_log(
                level="success",
                title="Orden confirmada automaticamente",
                message="Orden confirmada por estado de pago TN (%s)." % (order.payment_status_tn or ""),
            )

    def _tn_is_paid_or_authorized(self):
        self.ensure_one()
        return (self.payment_status_tn or "").lower() in ("paid", "authorized")

    def _tn_get_json_payload(self):
        self.ensure_one()
        payload = self.json_tn
        if not payload:
            return {}
        if isinstance(payload, dict):
            return payload
        if isinstance(payload, str):
            try:
                decoded = json.loads(payload)
                return decoded if isinstance(decoded, dict) else {}
            except Exception:
                try:
                    decoded = ast.literal_eval(payload)
                    return decoded if isinstance(decoded, dict) else {}
                except Exception:
                    _logger.debug("No se pudo parsear json_tn para la orden %s", self.id)
                    return {}
        return {}

    def _tn_parse_date(self, raw_date):
        if not raw_date:
            return False
        if isinstance(raw_date, datetime):
            return raw_date.date()
        if isinstance(raw_date, date):
            return raw_date
        if not isinstance(raw_date, str):
            return False

        value = raw_date.strip()
        if not value:
            return False

        try:
            return fields.Date.to_date(value[:10])
        except Exception:
            return False

    def _tn_extract_payment_data(self, order_data):
        status = (order_data.get("payment_status") or order_data.get("financial_status") or "").lower()
        method = order_data.get("payment_method") or order_data.get("payment_method_name") or ""
        gateway = order_data.get("gateway") or order_data.get("gateway_name") or ""
        payment_id = str(order_data.get("payment_id") or "")
        payment_date = (
            order_data.get("payment_date")
            or order_data.get("paid_at")
            or order_data.get("processed_at")
            or False
        )

        payments = order_data.get("payments") or order_data.get("payment_details") or []
        if isinstance(payments, dict):
            payments = [payments]
        if payments and isinstance(payments[0], dict):
            first_payment = payments[0]
            status = (
                status
                or (first_payment.get("status") or first_payment.get("payment_status") or "").lower()
            )
            method = (
                method
                or first_payment.get("payment_method")
                or first_payment.get("method")
                or first_payment.get("name")
                or ""
            )
            gateway = gateway or first_payment.get("gateway") or first_payment.get("gateway_name") or ""
            payment_id = payment_id or str(
                first_payment.get("id")
                or first_payment.get("payment_id")
                or first_payment.get("transaction_id")
                or ""
            )
            payment_date = payment_date or first_payment.get("paid_at") or first_payment.get("date") or first_payment.get("created_at")

        transactions = order_data.get("transactions") or []
        if isinstance(transactions, dict):
            transactions = [transactions]
        if transactions and isinstance(transactions[0], dict):
            first_tx = transactions[0]
            status = status or (first_tx.get("status") or "").lower()
            gateway = gateway or first_tx.get("gateway") or ""
            payment_id = payment_id or str(first_tx.get("id") or first_tx.get("transaction_id") or "")
            payment_date = payment_date or first_tx.get("created_at")

        if status not in ("pending", "authorized", "paid", "voided", "refunded"):
            status = "pending" if status else False

        return {
            "payment_status_tn": status,
            "payment_method_tn": method or False,
            "gateway_tn": gateway or False,
            "payment_date_tn": self._tn_parse_date(payment_date),
            "payment_id_tn": payment_id or False,
        }

    def _tn_refresh_payment_data_from_json(self):
        for order in self:
            payload = order._tn_get_json_payload()
            if not payload:
                continue
            values = order._tn_extract_payment_data(payload)
            order.write(values)
            order._tn_ensure_payment_mapping_stub()

    def _tn_ensure_payment_mapping_stub(self):
        self.ensure_one()

        method = (self.payment_method_tn or "").strip()
        if not method:
            return False

        gateway = (self.gateway_tn or "").strip()
        Mapping = self.env["tn.payment.method.mapping"].sudo().with_company(self.company_id)

        domain_exact = [
            ("company_id", "=", self.company_id.id),
            ("payment_method_tn", "=", method),
            ("gateway_tn", "=", gateway),
            ("active", "=", True),
        ]
        mapping = Mapping.search(domain_exact, limit=1)
        if mapping:
            return mapping

        domain_fallback = [
            ("company_id", "=", self.company_id.id),
            ("payment_method_tn", "=", method),
            ("gateway_tn", "=", ""),
            ("active", "=", True),
        ]
        if gateway:
            mapping = Mapping.search(domain_fallback, limit=1)
            if mapping:
                return mapping

        def _build_mapping_log(created_with_temp_journal=False):
            if created_with_temp_journal:
                return (
                    "Se creo el mapeo para metodo '%s' y gateway '%s' con diario temporal '%s'. "
                    "Revise la configuracion para asignar el diario correcto."
                ) % (method, gateway or "*", mapping.journal_id.name)
            return (
                "Se creo el mapeo para metodo '%s' y gateway '%s'. "
                "Debe asignar un diario para habilitar el pago automatico."
            ) % (method, gateway or "*")

        created_with_temp_journal = False
        try:
            with self.env.cr.savepoint():
                mapping = Mapping.create(
                    {
                        "company_id": self.company_id.id,
                        "payment_method_tn": method,
                        "gateway_tn": gateway or "",
                        "journal_id": False,
                    }
                )
        except Exception:
            mapping = False
            journal = self.env["account.journal"].sudo().search(
                [
                    ("company_id", "=", self.company_id.id),
                    ("type", "in", ["bank", "cash"]),
                ],
                limit=1,
            )
            if journal:
                try:
                    with self.env.cr.savepoint():
                        mapping = Mapping.create(
                            {
                                "company_id": self.company_id.id,
                                "payment_method_tn": method,
                                "gateway_tn": gateway or "",
                                "journal_id": journal.id,
                            }
                        )
                        created_with_temp_journal = True
                except Exception:
                    mapping = False

            if not mapping:
                mapping = Mapping.search(domain_exact, limit=1)
                if not mapping and gateway:
                    mapping = Mapping.search(domain_fallback, limit=1)

        if mapping:
            self._tn_log(
                review_key="payment_mapping%s:%s:%s" % (
                    "_temp" if created_with_temp_journal else "", method, gateway or ""),
                review_rule=False if created_with_temp_journal else "payment_mapping",
                level="warning",
                title="Mapeo de pago TN creado automaticamente",
                message=_build_mapping_log(created_with_temp_journal=created_with_temp_journal),
            )
        else:
            self._tn_log(
                review_key="payment_mapping:%s:%s" % (method, gateway or ""),
                review_rule="payment_mapping",
                level="warning",
                title="No se pudo crear mapeo TN automaticamente",
                message=(
                    "No fue posible crear el mapeo para metodo '%s' y gateway '%s'. "
                    "Configure el mapeo manualmente en Tienda Nube > Configuracion."
                )
                % (method, gateway or "*"),
            )

        return mapping

    def _tn_get_payment_mapping(self):
        self.ensure_one()
        return self._tn_ensure_payment_mapping_stub()

    def _tn_create_invoice_if_needed(self):
        self.ensure_one()

        invoices = self.invoice_ids.filtered(lambda move: move.move_type == "out_invoice" and move.state != "cancel")
        if invoices:
            invoice = invoices.sorted(lambda mv: (mv.invoice_date or fields.Date.today(), mv.id), reverse=True)[:1]
            return invoice

        created_invoices = self._create_invoices(final=True)
        invoice = created_invoices.filtered(lambda move: move.move_type == "out_invoice")[:1] if created_invoices else False
        if not invoice:
            invoices = self.invoice_ids.filtered(lambda move: move.move_type == "out_invoice" and move.state != "cancel")
            invoice = invoices[:1] if invoices else False

        if invoice:
            if invoice.state == "draft":
                company_journal = self.company_id.tn_invoice_journal_id
                if company_journal and invoice.journal_id != company_journal:
                    invoice.journal_id = company_journal
                invoice.action_post()
            self._tn_log(
                level="success",
                title="Factura creada automaticamente",
                message="Factura %s creada/publicada para la orden %s." % (invoice.name or invoice.id, self.name),
            )

        return invoice

    def _tn_payment_ref(self):
        self.ensure_one()
        order_ref = self.number_tn or self.id_tn or self.name
        payment_ref = self.payment_id_tn or "SIN_PAYMENT_ID"
        return "TN %s / %s" % (order_ref, payment_ref)

    def _tn_order_payments(self):
        """Cobros vigentes de este pedido. Los creados por versiones anteriores del modulo no
        tienen el vinculo y se reconocen por la referencia."""
        self.ensure_one()
        return self.env["account.payment"].sudo().search([
            ("company_id", "=", self.company_id.id),
            ("payment_type", "=", "inbound"),
            ("state", "in", ("in_process", "paid")),
            "|",
            ("tn_sale_order_id", "=", self.id),
            "&",
            ("tn_sale_order_id", "=", False),
            (self._tn_payment_memo_field(), "=", self._tn_payment_ref()),
        ], order="id")

    def _tn_payment_open_lines(self, payment):
        return payment.move_id.line_ids.filtered(
            lambda line: line.account_id.account_type == "asset_receivable"
            and line.parent_state == "posted" and not line.reconciled)

    def _tn_open_payments(self):
        """Cobros del pedido con saldo sin aplicar. Un diario sin cuenta transitoria no genera
        asiento: ese cobro esta libre mientras no este vinculado a una factura."""
        return self._tn_order_payments().filtered(
            lambda p: self._tn_payment_open_lines(p) if p.move_id
            else not self.env["account.move"].sudo().search_count(
                [("matched_payment_ids", "in", p.ids)], limit=1))

    def _tn_paid_amount(self):
        """Importe cobrado en TN. Una diferencia de redondeo con el pedido de Odoo se ignora,
        para que la factura no quede con centavos pendientes."""
        self.ensure_one()
        try:
            total = float(self._tn_get_json_payload().get("total") or 0.0)
        except (TypeError, ValueError):
            total = 0.0
        if not total or abs(total - self.amount_total) <= 1.0:
            return self.amount_total
        return total

    def _tn_register_payment(self):
        """Registra el cobro de un pedido pago en TN, sin aplicarlo a ninguna factura."""
        self.ensure_one()
        if not self.id_tn or not self._tn_is_paid_or_authorized():
            return False
        if self._tn_order_payments():
            return False
        if self.invoice_ids.filtered(lambda m: m.move_type == "out_invoice" and m.state == "posted"):
            return False
        amount = self._tn_paid_amount()
        if self.currency_id.compare_amounts(amount, 0.0) <= 0:
            return False
        return self._tn_create_payment(amount, self.currency_id, self.partner_invoice_id)

    def _tn_collect_invoice(self, invoice):
        """Aplica el cobro del pedido a una factura publicada; si no estaba registrado, lo crea."""
        self.ensure_one()
        if invoice.state != "posted" or invoice.move_type != "out_invoice":
            return False
        if invoice.currency_id.is_zero(invoice.amount_residual):
            return False
        if invoice.payment_state in ("paid", "in_payment"):
            return False
        for payment in self._tn_open_payments():
            self._tn_reconcile_payment_invoice(payment, invoice)
            if invoice.currency_id.is_zero(invoice.amount_residual) or not payment.move_id:
                return True

        if not self._tn_is_paid_or_authorized():
            return False
        residual = invoice.amount_residual
        payments = self._tn_order_payments()
        if payments:
            # Ya hay cobros (p.ej. facturacion parcial): solo se completa lo que falta cobrar.
            missing = self._tn_paid_amount() - sum(payments.mapped("amount"))
            if missing <= 1.0:
                self._tn_log(
                    level="warning",
                    title="Factura TN con saldo pendiente",
                    message="La factura %s supera lo cobrado en Tienda Nube; quedan %.2f sin cobrar." % (
                        invoice.name, residual),
                )
                return False
            residual = min(residual, missing)
        payment = self._tn_create_payment(residual, invoice.currency_id, invoice.partner_id, invoice)
        return self._tn_reconcile_payment_invoice(payment, invoice) if payment else False

    def _tn_create_payment(self, amount, currency, partner, invoice=None):
        """Crea y valida el cobro en el diario del mapeo. Un error no frena la venta ni la factura."""
        self.ensure_one()
        mapping = self._tn_get_payment_mapping()
        if not mapping or not mapping.journal_id:
            self._tn_log(
                review_key="payment_mapping:%s:%s" % (self.payment_method_tn or "", self.gateway_tn or ""),
                review_rule="payment_mapping",
                level="warning",
                title="Mapeo TN sin diario configurado" if mapping else "No hay mapeo para metodo de pago TN",
                message=(
                    "Falta asignar un diario al metodo '%s' y gateway '%s': "
                    "el cobro del pedido %s no se registro."
                ) % (self.payment_method_tn or "", self.gateway_tn or "", self.name),
            )
            return False

        journal = mapping.journal_id
        payment_method_line = journal.inbound_payment_method_line_ids[:1]
        if not payment_method_line:
            self._tn_log(
                level="error",
                title="Diario sin metodo de pago inbound",
                message="El diario %s no tiene lineas de metodo de pago inbound." % journal.name,
            )
            return False

        Payment = self.env["account.payment"].sudo().with_company(self.company_id)
        payment_vals = {
            "payment_type": "inbound",
            "partner_type": "customer",
            "partner_id": partner.commercial_partner_id.id,
            "amount": amount,
            "currency_id": currency.id,
            "date": self.payment_date_tn or fields.Date.context_today(self),
            "journal_id": journal.id,
            "payment_method_line_id": payment_method_line.id,
            self._tn_payment_memo_field(): self._tn_payment_ref(),
            "company_id": self.company_id.id,
            "tn_sale_order_id": self.id,
        }
        if "to_pay_move_line_ids" in Payment._fields:
            # account_payment_pro propone toda la deuda del cliente y la concilia al validar:
            # este cobro es solo de este pedido y se aplica aparte.
            payment_vals["to_pay_move_line_ids"] = [Command.clear()]
        try:
            with self.env.cr.savepoint():
                payment = Payment.create(payment_vals)
                payment.action_post()
        except Exception as err:
            self._tn_log(
                level="error",
                title="Error al crear pago automatico",
                message="No se pudo registrar el cobro del pedido %s." % self.name,
                error_tn=str(err),
            )
            return False

        self._tn_log(
            level="success",
            title="Pago creado automaticamente",
            message="Cobro %s registrado para %s en el diario %s." % (
                payment.name, invoice.name if invoice else "el pedido %s" % self.name, journal.name),
        )
        return payment

    def _tn_reconcile_payment_invoice(self, payment, invoice):
        self.ensure_one()
        if not payment or not invoice:
            return False

        try:
            with self.env.cr.savepoint():
                invoice = invoice.sudo()
                invoice_lines = invoice.line_ids.filtered(
                    lambda line: line.account_id.account_type == "asset_receivable" and not line.reconciled
                )
                payment_lines = self._tn_payment_open_lines(payment)
                for account in payment_lines.account_id & invoice_lines.account_id:
                    (invoice_lines + payment_lines).filtered(
                        lambda line: line.account_id == account).reconcile()
                if payment.move_id and not (payment_lines.account_id & invoice_lines.account_id):
                    raise UserError("El cobro y la factura usan cuentas a cobrar distintas.")
                # Como el asistente estandar: vincula el cobro aunque el diario no genere asiento.
                invoice.matched_payment_ids = [Command.link(payment.id)]

            self._tn_log(
                level="success",
                title="Conciliacion automatica exitosa",
                message="Factura %s conciliada con pago %s." % (invoice.name or invoice.id, payment.name),
            )
            return True
        except Exception as err:
            self._tn_log(
                level="error",
                title="Error en conciliacion automatica",
                message="No se pudo conciliar factura %s con pago %s." % (invoice.name or invoice.id, payment.name),
                error_tn=str(err),
            )
            return False

    def _tn_payment_memo_field(self):
        """Campo de referencia del pago: `memo` desde Odoo 18, `ref` en versiones previas."""
        return "memo" if "memo" in self.env["account.payment"]._fields else "ref"

    def _tn_run_auto_billing_and_payment(self):
        for order in self:
            if not order.id_tn or not order._tn_invoice_mail_config().tn_auto_invoice:
                continue

            if not order._tn_is_paid_or_authorized():
                order._tn_log(
                    level="warning",
                    title="Orden TN no pagada",
                    message="Se omite facturacion automatica porque el estado de pago TN es '%s'." % (order.payment_status_tn or ""),
                )
                continue

            invoice = order._tn_create_invoice_if_needed()
            if not invoice:
                order._tn_log(
                    level="warning",
                    title="No se pudo crear factura automatica",
                    message="No se genero factura para la orden %s." % (order.name),
                )
                continue

            # Al publicarse ya se concilio y se encolo el mail (account.move._post). Esto cubre la
            # factura que estaba publicada de antes y sigue impaga.
            order._tn_collect_invoice(invoice)

    def _tn_invoice_mail_config(self):
        return self.company_id

    def _tn_queue_invoice_email(self, invoice):
        """Deja la factura en la cola de envio de Odoo (account.move.send asincronico)."""
        invoice.sudo().sending_data = {
            "author_user_id": self.env.user.id,
            "author_partner_id": self.env.user.partner_id.id,
            "sending_methods": ["email"],
        }

    def _tn_send_invoice_email(self, invoice):
        """Si esta activado, encola el envio de la factura por mail al cliente."""
        self.ensure_one()
        config = self._tn_invoice_mail_config()
        if not config.tn_send_invoice_email or invoice.state != "posted" \
                or invoice.is_move_sent or invoice.sending_data:
            return False
        if not invoice.partner_id.email:
            message = "La factura %s no se envio por mail: el cliente %s no tiene email." % (
                invoice.name, invoice.partner_id.display_name)
            self._tn_log(level="warning", title="Factura no enviada por mail", message=message)
            self.message_post(body=message)
            return False
        try:
            with self.env.cr.savepoint():
                self._tn_queue_invoice_email(invoice)
                cron = self.env.ref("account.ir_cron_account_move_send", raise_if_not_found=False)
                if cron:
                    cron.sudo()._trigger()
        except Exception as err:
            self._tn_log(
                level="warning",
                title="Factura no enviada por mail",
                message="No se pudo encolar el envio por mail de la factura %s." % invoice.name,
                error_tn=str(err),
            )
            return False
        self._tn_log(
            level="info",
            title="Factura enviada por mail",
            message="Factura %s en cola de envio a %s." % (invoice.name, invoice.partner_id.email),
        )
        return True

    # Reglas de cierre de las revisiones que generan los avisos de este módulo (por título)
    _TN_REVIEW_RULES = {
        "Pedido pago sin confirmar": "order_confirmed",
        "Remito no validado automaticamente": "order_delivered",
        "Error al validar remito automaticamente": "order_delivered",
        "Entregas pendientes de validar": "order_delivered",
        "Error al crear factura automatica": "order_invoiced",
        "Error al publicar factura automatica": "order_invoiced",
        "No se pudo crear factura automatica": "order_invoiced",
        "Error al crear pago automatico": "order_paid",
        "Error en conciliacion automatica": "order_paid",
        "Diario sin metodo de pago inbound": "order_paid",
    }

    def _tn_log(self, level, title, message, error_tn=False, review_key=None, review_rule=None):
        self.ensure_one()
        if not review_key and title in self._TN_REVIEW_RULES:
            review_rule = self._TN_REVIEW_RULES[title]
            review_key = "%s:%s" % (review_rule, self.id)
        if title == "Orden TN no pagada":
            # Informativo: el pedido se factura solo cuando TN lo marca pagado
            level = "info"
        self.env["tn.log"].sudo().create_log(
            name=title,
            message=message,
            model="sale.order",
            model_id=self.id,
            level=level,
            error_tn=error_tn,
            review_key=review_key,
            review_type="config" if (review_key or "").startswith("payment_mapping") else None,
            review_rule=review_rule,
        )
