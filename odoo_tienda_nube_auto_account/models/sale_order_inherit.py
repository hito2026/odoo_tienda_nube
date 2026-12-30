import ast
import json
import logging
import time

import requests

from datetime import date, datetime

from odoo import api, fields, models, modules
from odoo.tools import float_is_zero

_logger = logging.getLogger(__name__)

# Con las esperas de _tn_cron_retry_draft_invoices, 10 intentos cubren unos tres dias.
TN_INVOICE_MAX_TRIES = 10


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

    def create_order_from_tn(self):
        res = super().create_order_from_tn()
        for order in self:
            order._tn_refresh_payment_data_from_json()
            order._tn_try_auto_confirm_from_payment()
            order._tn_auto_validate_pickings()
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
            if order.invoice_ids.filtered(lambda m: m.move_type == "out_invoice" and m.state != "cancel"):
                continue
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
        return self._tn_is_paid_or_authorized()

    @api.model
    def _tn_cron_confirm_paid_drafts(self, days=30, limit=200):
        """Respaldo del webhook order/paid: revisa en TN los pedidos en presupuesto por falta
        de pago y vuelve a armar y confirmar los que ya figuran pagos."""
        since = fields.Datetime.subtract(fields.Datetime.now(), days=days)
        drafts = self.sudo().search([
            ("id_tn", "!=", False),
            ("state", "=", "draft"),
            ("create_date", ">=", since),
        ], order="id", limit=limit)
        for order in drafts:
            store = order._tn_store()
            if not store or not store.tiendanube_access_token or not order._tn_needs_import():
                continue
            try:
                response = requests.get(store._tn_url("/orders/%s" % order.id_tn),
                                        headers=store.get_headers_tn(), timeout=30)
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
            self._tn_import_order(order.id_tn, store)
            time.sleep(0.5)
        return True

    def _tn_try_auto_confirm_from_payment(self):
        for order in self:
            if order.state != "draft" or not order.id_tn:
                continue
            if not order._tn_can_auto_confirm():
                continue
            if not order._tn_is_paid_or_authorized():
                continue
            try:
                # Savepoint para que un error en la confirmacion no deje la transaccion
                # abortada (el log de abajo no podria escribirse). Si algo factura al
                # confirmar (ej. automatizacion por tipo de venta), sin skip_commit el
                # commit de ARCA borraria el savepoint.
                with self.env.cr.savepoint():
                    order.with_context(l10n_ar_invoice_skip_commit=True).action_confirm()
                order._tn_log(
                    level="success",
                    title="Orden confirmada automaticamente",
                    message="Orden confirmada por estado de pago TN (%s)." % (order.payment_status_tn or ""),
                )
            except Exception as err:
                order._tn_log(
                    level="error",
                    title="Error al confirmar orden automaticamente",
                    message=str(err),
                )

    def _tn_auto_validate_pickings(self):
        """Valida los remitos de la orden TN para que se encadenen factura, pago y
        conciliacion sin intervencion manual.

        Corre despues de la confirmacion (la de la compañia y la que dispara el estado de
        pago TN), que es cuando existen los remitos."""
        self.ensure_one()
        if not self.id_tn or not self.tn_store_id.tn_auto_validate_picking:
            return False
        if self.state not in ("sale", "done"):
            return False
        if not self._tn_is_paid_or_authorized():
            self._tn_log(
                level="warning",
                title="Remito no validado automaticamente",
                message=(
                    "La orden no figura paga en Tienda Nube (estado de pago '%s'), "
                    "asi que la entrega no se valida sola."
                )
                % (self.payment_status_tn or ""),
            )
            return False

        force_without_stock = self.tn_store_id.tn_auto_validate_without_stock
        validated = self.env["stock.picking"]
        # En rutas de varios pasos hay que validar en cadena: el OUT recien se puede
        # reservar cuando el picking interno esta hecho. Cada vuelta valida lo que ya se
        # pueda; si una vuelta no avanza, insistir no cambia nada.
        for _attempt in range(5):
            pending = self.picking_ids.filtered(lambda picking: picking.state not in ("done", "cancel"))
            if not pending:
                break
            progress = self.env["stock.picking"]
            for picking in pending.sorted(key=lambda p: (p.picking_type_id.code != "internal", p.id)):
                if self._tn_auto_validate_picking(picking, force_without_stock):
                    progress |= picking
            validated |= progress
            if not progress:
                break

        # La facturacion va recien ahora, fuera de los savepoints de los remitos: al
        # publicar la factura ARCA hace commit, y con un savepoint abierto el RELEASE
        # falla y deja la transaccion abortada.
        if any(picking._tn_should_trigger_auto_flow(self) for picking in validated):
            self._tn_run_auto_billing_and_payment()

        self._tn_log_pending_pickings()
        return validated

    def _tn_auto_validate_picking(self, picking, force_without_stock):
        """Valida un remito dentro de un savepoint, sin facturar.

        La facturacion la dispara _tn_auto_validate_pickings despues, fuera del savepoint:
        una factura con CAE no se puede deshacer (ARCA ya la tiene) y ademas ARCA hace
        commit al publicarla, lo que invalida cualquier savepoint abierto. skip_commit es
        por si otro modulo factura igual dentro de la validacion."""
        self.ensure_one()
        picking_name = picking.name
        try:
            with self.env.cr.savepoint():
                validated = picking.with_context(
                    tn_skip_auto_billing=True,
                    l10n_ar_invoice_skip_commit=True,
                )._tn_try_auto_validate(force_without_stock)
        except Exception as err:
            self._tn_log(
                level="error",
                title="Error al validar remito automaticamente",
                message="No se pudo validar %s." % picking_name,
                error_tn=str(err),
            )
            return False

        if validated:
            self._tn_log(
                level="success",
                title="Remito validado automaticamente",
                message="Se valido %s." % picking_name,
            )
        return validated

    def _tn_log_pending_pickings(self):
        """Avisa en la venta que quedaron entregas sin validar (lo habitual: falta stock)."""
        self.ensure_one()
        pending = self.picking_ids.filtered(lambda picking: picking.state not in ("done", "cancel"))
        if not pending:
            return False
        message = (
            "Quedaron entregas sin validar automaticamente: %s. "
            "Lo habitual es que no haya stock reservado suficiente. "
            "Validalas a mano para que se genere la factura."
        ) % ", ".join(pending.mapped("name"))
        self._tn_log(
            level="warning",
            title="Entregas pendientes de validar",
            message=message,
        )
        self.message_post(body=message)
        return True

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
        store = self.tn_store_id

        # Primero el mapeo de la tienda de la orden; si no hay, uno general de la compañia
        # (sin tienda). En cada nivel, metodo+gateway exacto y despues metodo con gateway '*'.
        def _domain(store_value, gateway_value):
            return [
                ("company_id", "=", self.company_id.id),
                ("tn_store_id", "=", store_value),
                ("payment_method_tn", "=", method),
                ("gateway_tn", "=", gateway_value),
                ("active", "=", True),
            ]

        candidates = [_domain(store.id, gateway)]
        if gateway:
            candidates.append(_domain(store.id, ""))
        if store:
            candidates.append(_domain(False, gateway))
            if gateway:
                candidates.append(_domain(False, ""))
        for domain in candidates:
            mapping = Mapping.search(domain, limit=1)
            if mapping:
                return mapping
        domain_exact, domain_fallback = candidates[0], _domain(store.id, "")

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
                        "tn_store_id": store.id,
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
                                "tn_store_id": store.id,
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
                review_key="payment_mapping%s:%s:%s:%s" % (
                    "_temp" if created_with_temp_journal else "", self.tn_store_id.id, method, gateway or ""),
                review_rule=False if created_with_temp_journal else "payment_mapping",
                level="warning",
                title="Mapeo de pago TN creado automaticamente",
                message=_build_mapping_log(created_with_temp_journal=created_with_temp_journal),
            )
        else:
            self._tn_log(
                review_key="payment_mapping:%s:%s:%s" % (self.tn_store_id.id, method, gateway or ""),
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
        """Devuelve la factura de la orden, creandola y publicandola si hace falta.

        Si ya hay una en borrador (ej. ARCA la rechazo en un intento anterior) se vuelve a
        intentar publicarla. Devuelve la factura aunque haya quedado en borrador; el pago
        solo se genera sobre facturas publicadas."""
        self.ensure_one()

        invoices = self.invoice_ids.filtered(lambda move: move.move_type == "out_invoice" and move.state != "cancel")
        if invoices:
            invoice = invoices.sorted(lambda mv: (mv.invoice_date or fields.Date.today(), mv.id), reverse=True)[:1]
        else:
            try:
                with self.env.cr.savepoint():
                    created_invoices = self._create_invoices(final=True)
            except Exception as err:
                self._tn_log(
                    level="error",
                    title="Error al crear factura automatica",
                    message="No se pudo crear la factura de la orden %s." % self.name,
                    error_tn=str(err),
                )
                return False
            invoice = created_invoices.filtered(lambda move: move.move_type == "out_invoice")[:1]
            if not invoice:
                return False

        if invoice.state == "draft":
            store_journal = self.tn_store_id.tn_invoice_journal_id
            if store_journal and invoice.journal_id != store_journal:
                invoice.journal_id = store_journal
            if not self._tn_post_invoice(invoice):
                return invoice
            self._tn_log(
                level="success",
                title="Factura creada automaticamente",
                message="Factura %s creada/publicada para la orden %s." % (invoice.name or invoice.id, self.name),
            )

        return invoice

    def _tn_post_invoice(self, invoice):
        """Publica la factura sin dejar la transaccion rota si ARCA la rechaza.

        l10n_ar_edi hace commit al recibir el CAE y rollback + commit si ARCA rechaza, lo
        que invalida cualquier savepoint abierto y, en el rechazo, deshace toda la orden
        importada. Con skip_commit publicamos dentro de un savepoint: un rechazo solo
        deshace la publicacion (la factura queda en borrador) y, si hay CAE, hacemos el
        commit nosotros para que quede guardado, como haria l10n_ar_edi."""
        self.ensure_one()
        try:
            with self.env.cr.savepoint():
                invoice.with_context(l10n_ar_invoice_skip_commit=True).action_post()
        except Exception as err:
            message = "No se pudo publicar la factura de la orden %s; quedo en borrador." % self.name
            self._tn_log(
                level="error",
                title="Error al publicar factura automatica",
                message=message,
                error_tn=str(err),
            )
            self._tn_mark_invoice_retry(invoice, message, err)
            return False

        if invoice.state == "posted" and invoice.tn_invoice_retry:
            invoice.tn_invoice_retry = False

        # Si quien nos llama pidio skip_commit (ej. esta dentro de su propio savepoint), el
        # commit queda a su cargo.
        if (
            invoice.state == "posted"
            and not self.env.context.get("l10n_ar_invoice_skip_commit")
            and not modules.module.current_test
        ):
            self.env.cr.commit()  # pylint: disable=invalid-commit
        return invoice.state == "posted"

    def _tn_mark_invoice_retry(self, invoice, message, err):
        """Anota el intento fallido para que _tn_cron_retry_draft_invoices vuelva a probar.

        En la venta se avisa solo la primera vez y cuando se deja de insistir; los intentos
        intermedios quedan en el log TN."""
        self.ensure_one()
        count = invoice.tn_invoice_retry_count + 1
        exhausted = count >= TN_INVOICE_MAX_TRIES
        invoice.write({
            "tn_invoice_retry": not exhausted,
            "tn_invoice_retry_count": count,
            "tn_invoice_last_try": fields.Datetime.now(),
        })
        if exhausted:
            message = "%s Van %s intentos: no se vuelve a intentar sola, hay que revisarla." % (message, count)
        if exhausted or count == 1:
            self.message_post(body="%s Detalle: %s" % (message, err))

    @api.model
    def _tn_cron_retry_draft_invoices(self, days=30, limit=20):
        """Reintenta las facturas automaticas TN que quedaron en borrador por un error al validar.

        Solo toca las marcadas por _tn_post_invoice: un borrador hecho a mano no se publica. Cada
        una se confirma en TN antes de emitir y se guarda por separado, porque el CAE no se puede
        deshacer. Tres fallas seguidas cortan la corrida: ARCA esta caido."""
        stores = self.env["tn.store"].sudo()._tn_cron_stores().filtered("tn_retry_draft_invoices")
        now = fields.Datetime.now()
        invoices = self.env["account.move"].sudo().search([
            ("tn_invoice_retry", "=", True),
            ("state", "=", "draft"),
            ("move_type", "=", "out_invoice"),
            ("create_date", ">=", fields.Datetime.subtract(now, days=days)),
        ], order="tn_invoice_last_try, id")
        failures = done = 0
        for invoice in invoices:
            if done >= limit or failures >= 3:
                break
            wait = min(30 * 2 ** max(invoice.tn_invoice_retry_count - 1, 0), 12 * 60)
            # Un minuto de tolerancia: si no, el cron de 30 minutos se saltea la primera vuelta.
            if invoice.tn_invoice_last_try and (now - invoice.tn_invoice_last_try).total_seconds() < wait * 60 - 60:
                continue
            order = invoice.line_ids.sale_line_ids.order_id
            if len(order) != 1 or not order.id_tn or order.tn_store_id not in stores:
                continue
            done += 1
            try:
                posted = order.with_company(order.company_id)._tn_retry_draft_invoice(invoice)
            except Exception as err:
                _logger.exception("[TN] Error al reintentar la factura %s", invoice.id)
                if not modules.module.current_test:
                    self.env.cr.rollback()
                posted = None
            if not modules.module.current_test:
                self.env.cr.commit()  # pylint: disable=invalid-commit
            if posted is False:
                failures += 1
            elif posted:
                failures = 0
        return True

    def _tn_retry_draft_invoice(self, invoice):
        """True si la factura quedo validada, False si volvio a fallar, None si no correspondia."""
        self.ensure_one()
        self.env.cr.execute(
            "SELECT id FROM account_move WHERE id = %s AND state = 'draft' FOR UPDATE SKIP LOCKED", [invoice.id])
        if not self.env.cr.fetchone():
            return None
        others = self.invoice_ids.filtered(
            lambda m: m.move_type == "out_invoice" and m.state != "cancel") - invoice
        if self.state != "sale" or others:
            return None

        store = self.tn_store_id
        response = requests.get(
            store._tn_url("/orders/%s" % self.id_tn), headers=store.get_headers_tn(), timeout=30)
        if response.status_code != 200:
            _logger.warning("[TN] No se pudo leer el pedido %s: %s", self.id_tn, response.status_code)
            return None
        data = response.json() or {}
        status = (data.get("payment_status") or "").lower()
        if data.get("status") == "cancelled" or status in ("refunded", "partially_refunded", "voided"):
            invoice.tn_invoice_retry = False
            self.message_post(body=(
                "La factura en borrador no se vuelve a intentar: en Tienda Nube el pedido figura "
                "%s (pago: %s). Revisarla a mano.") % (data.get("status") or "", status))
            return None
        if status not in ("paid", "authorized"):
            return None
        if not self._tn_is_paid_or_authorized():
            self._tn_refresh_payment_from_tn()
        self._tn_run_auto_billing_and_payment()
        return invoice.state == "posted"

    def _tn_payment_memo_field(self):
        """Campo de referencia del pago: `memo` desde Odoo 18, `ref` en versiones previas."""
        return "memo" if "memo" in self.env["account.payment"]._fields else "ref"

    def _tn_payment_ref(self):
        self.ensure_one()
        order_ref = self.number_tn or self.id_tn or self.name
        payment_ref = self.payment_id_tn or "SIN_PAYMENT_ID"
        return "TN %s / %s" % (order_ref, payment_ref)

    def _tn_find_existing_payment(self, invoice, journal, ref):
        self.ensure_one()
        candidates = self.env["account.payment"].search(
            [
                ("state", "=", "posted"),
                ("partner_id", "=", invoice.partner_id.id),
                ("journal_id", "=", journal.id),
                ("payment_type", "=", "inbound"),
                (self._tn_payment_memo_field(), "=", ref),
            ]
        )
        for payment in candidates:
            if float_is_zero(
                payment.amount - invoice.amount_residual,
                precision_rounding=invoice.currency_id.rounding,
            ):
                return payment
        return False

    def _tn_create_payment_for_invoice(self, invoice):
        self.ensure_one()

        if not invoice or invoice.state != "posted":
            return False

        if float_is_zero(invoice.amount_residual, precision_rounding=invoice.currency_id.rounding):
            return False

        mapping = self._tn_get_payment_mapping()
        if not mapping:
            self._tn_log(
                review_key="payment_mapping:%s:%s:%s" % (self.tn_store_id.id, self.payment_method_tn or "", self.gateway_tn or ""),
                review_rule="payment_mapping",
                level="warning",
                title="No hay mapeo para metodo de pago TN",
                message=(
                    "No se encontro mapeo para metodo '%s' y gateway '%s'. "
                    "La factura %s se creo sin pago automatico."
                )
                % (self.payment_method_tn or "", self.gateway_tn or "", invoice.name or invoice.id),
            )
            return False

        if not mapping.journal_id:
            self._tn_log(
                review_key="payment_mapping:%s:%s:%s" % (self.tn_store_id.id, self.payment_method_tn or "", self.gateway_tn or ""),
                review_rule="payment_mapping",
                level="warning",
                title="Mapeo TN sin diario configurado",
                message=(
                    "Existe mapeo para metodo '%s' y gateway '%s', "
                    "pero falta asignar diario para crear el pago automatico."
                )
                % (self.payment_method_tn or "", self.gateway_tn or ""),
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

        ref = self._tn_payment_ref()
        existing_payment = self._tn_find_existing_payment(invoice, journal, ref)
        if existing_payment:
            return existing_payment

        payment_vals = {
            "payment_type": "inbound",
            "partner_type": "customer",
            "partner_id": invoice.partner_id.id,
            "amount": invoice.amount_residual,
            "currency_id": invoice.currency_id.id,
            "date": self.payment_date_tn or fields.Date.context_today(self),
            "journal_id": journal.id,
            "payment_method_line_id": payment_method_line.id,
            self._tn_payment_memo_field(): ref,
            "company_id": self.company_id.id,
        }

        try:
            with self.env.cr.savepoint():
                payment = self.env["account.payment"].create(payment_vals)
                payment.action_post()
        except Exception as err:
            self._tn_log(
                level="error",
                title="Error al crear pago automatico",
                message="No se pudo crear el pago de la factura %s." % (invoice.name or invoice.id),
                error_tn=str(err),
            )
            return False

        self._tn_log(
            level="success",
            title="Pago creado automaticamente",
            message="Pago %s creado para factura %s en diario %s." % (payment.name, invoice.name or invoice.id, journal.name),
        )

        return payment

    def _tn_reconcile_payment_invoice(self, payment, invoice):
        self.ensure_one()
        if not payment or not invoice:
            return False

        try:
            with self.env.cr.savepoint():
                invoice_lines = invoice.line_ids.filtered(
                    lambda line: line.account_id.account_type == "asset_receivable" and not line.reconciled
                )
                payment_lines = payment.move_id.line_ids.filtered(
                    lambda line: line.account_id.account_type == "asset_receivable" and not line.reconciled
                )

                for account in invoice_lines.mapped("account_id"):
                    lines_to_reconcile = (invoice_lines + payment_lines).filtered(lambda line: line.account_id == account)
                    if lines_to_reconcile:
                        lines_to_reconcile.reconcile()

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

    def _tn_run_auto_billing_and_payment(self):
        for order in self:
            if not order.id_tn:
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
            if invoice.state != "posted":
                continue

            payment = order._tn_create_payment_for_invoice(invoice)
            if payment:
                order._tn_reconcile_payment_invoice(payment, invoice)

            order._tn_send_invoice_email(invoice)

    def _tn_invoice_mail_config(self):
        return self.tn_store_id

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
        if not config.tn_send_invoice_email or invoice.state != "posted" or invoice.is_move_sent:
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
        "Error al confirmar orden automaticamente": "order_confirmed",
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
