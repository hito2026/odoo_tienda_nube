from odoo import _, models
from odoo.exceptions import UserError
from odoo.tools import float_compare


class StockPickingTnAutoAccount(models.Model):
    _inherit = "stock.picking"

    def _tn_is_step_before_out(self):
        """Paso interno cuyo destino es la OUT (el PACK en 3 pasos, el PICK en 2)."""
        self.ensure_one()
        return self.picking_type_id.code == "internal" and any(
            dest.picking_id.picking_type_id.code == "outgoing"
            for dest in self.move_ids.move_dest_ids)

    def _tn_pickup_invoice_at_pack(self, order):
        """Retiro en el local con la opcion activa: se factura al validar el paso previo a la OUT."""
        self.ensure_one()
        return (order.tn_store_id.tn_auto_invoice_pickup_at_pack
                and "pickup" in order.picking_ids.mapped("tn_delivery_type")
                and self._tn_is_step_before_out())

    def _tn_should_trigger_auto_flow(self, order):
        self.ensure_one()
        if self._tn_pickup_invoice_at_pack(order):
            return True

        mode = order.tn_store_id.tn_auto_invoice_trigger or "out"
        is_outgoing = self.picking_type_id.code == "outgoing"
        is_internal = self.picking_type_id.code == "internal"

        if mode == "out":
            if not is_outgoing:
                return False
            pending_out_pickings = order.picking_ids.filtered(
                lambda current: current.picking_type_id.code == "outgoing"
                and current.state not in ("done", "cancel")
            )
            return not pending_out_pickings

        internal_pickings = order.picking_ids.filtered(
            lambda current: current.picking_type_id.code == "internal"
            and current.state != "cancel"
        )
        if internal_pickings:
            if not is_internal:
                return False
            pending_internal_pickings = internal_pickings.filtered(
                lambda current: current.state not in ("done", "cancel")
            )
            return not pending_internal_pickings

        if not is_outgoing:
            return False

        pending_out_pickings = order.picking_ids.filtered(
            lambda current: current.picking_type_id.code == "outgoing"
            and current.state not in ("done", "cancel")
        )
        return not pending_out_pickings

    def _tn_is_fully_reserved(self):
        """True si todos los movimientos pendientes tienen reservada la cantidad pedida."""
        self.ensure_one()
        moves = self.move_ids.filtered(lambda move: move.state not in ("done", "cancel"))
        if not moves:
            return False
        if "quantity" not in self.env["stock.move"]._fields:
            return self.state == "assigned"
        return all(
            float_compare(
                move.quantity, move.product_uom_qty, precision_rounding=move.product_uom.rounding
            )
            >= 0
            for move in moves
        )

    def _tn_try_auto_validate(self, force_without_stock=False):
        """Valida el remito para encadenar la facturacion automatica TN.

        button_validate completa con la demanda las cantidades que estan en cero, asi que
        sin chequear disponibilidad antes entregaria mercaderia que no esta y dejaria el
        stock en negativo. Por eso, salvo que la compañia pida lo contrario, solo se valida
        lo que esta completamente reservado.

        Devuelve True unicamente si el remito quedo en done: button_validate puede devolver
        una accion (un wizard) en vez de validar, con lo cual el valor de retorno no alcanza
        como confirmacion."""
        self.ensure_one()
        if self.state in ("done", "cancel"):
            return False
        if self.state == "draft":
            self.action_confirm()
        self.action_assign()

        if not force_without_stock and not self._tn_is_fully_reserved():
            return False

        # Marcamos los movimientos como pickeados, que es lo que hace el usuario en la
        # interfaz al cargar las cantidades; sin eso _action_done los puede dejar afuera.
        self.move_ids.filtered(lambda move: move.state not in ("done", "cancel")).picked = True

        # skip_backorder evita que _pre_action_done_hook devuelva el wizard de backorder en
        # vez de validar, y picking_ids_not_to_backorder evita que quede un remanente
        # pendiente cuando se valida sin stock completo.
        self.with_context(
            skip_backorder=True,
            picking_ids_not_to_backorder=self.ids,
            skip_sms=True,
        ).button_validate()

        return self.state == "done"

    def _tn_check_paid_before_validate(self):
        """Con la opcion activa, no se valida una entrega (PICK/PACK/OUT) de un pedido TN que
        no figura pago en Tienda Nube. Antes de frenar se vuelve a leer el pago en TN, por si
        el webhook no llego. Las devoluciones (recepciones) no se controlan."""
        pickings = self.sudo().filtered(
            lambda p: p.state not in ("done", "cancel")
            and p.picking_type_id.code != "incoming"
            and p.sale_id.id_tn
            and p.sale_id.state == "sale"
            and p.sale_id._tn_invoice_mail_config().tn_block_unpaid_pickings)
        orders = pickings.sale_id.filtered(lambda o: not o._tn_is_paid_or_authorized())
        if not orders:
            return
        orders._tn_refresh_payment_from_tn()
        unpaid = orders.filtered(lambda o: not o._tn_is_paid_or_authorized())
        if unpaid:
            raise UserError(_(
                "No se puede validar: %(orders)s no figura pago en Tienda Nube (estado de pago: "
                "%(status)s). Esperá a que se acredite o marcalo como pago en Tienda Nube y volvé a validar.",
                orders=", ".join(unpaid.mapped("name")),
                status=", ".join(sorted(set(o.payment_status_tn or "sin dato" for o in unpaid))),
            ))

    def button_validate(self):
        if not self.env.context.get("tn_skip_payment_check"):
            self._tn_check_paid_before_validate()
        result = super().button_validate()
        # Validacion automatica TN: factura _tn_auto_validate_pickings, fuera del savepoint.
        if self.env.context.get("tn_skip_auto_billing"):
            return result

        # sudo: quien valida puede no ver la venta (regla "solo documentos propios").
        for picking in self.sudo():
            if picking.state != "done":
                continue
            if not picking.sale_id:
                continue

            order = picking.sale_id
            if not order.id_tn:
                continue

            if not picking._tn_should_trigger_auto_flow(order):
                continue

            order._tn_run_auto_billing_and_payment()

        return result
