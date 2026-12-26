from odoo import models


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
        return (order.company_id.tn_auto_invoice_pickup_at_pack
                and "pickup" in order.picking_ids.mapped("tn_delivery_type")
                and self._tn_is_step_before_out())

    def _tn_should_trigger_auto_flow(self, order):
        self.ensure_one()
        if self._tn_pickup_invoice_at_pack(order):
            return True

        mode = order.company_id.tn_auto_invoice_trigger or "out"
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

    def button_validate(self):
        result = super().button_validate()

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
