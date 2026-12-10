/** @odoo-module **/

import BarcodePickingModel from "@stock_barcode/models/barcode_picking_model";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";

// Debe coincidir con TN_LABEL_COMMAND en models/stock_picking.py
const TN_LABEL_COMMAND = "O-BTN.tn_label";
const TN_LABEL_METHOD = "action_tn_print_label_barcode";

patch(BarcodePickingModel.prototype, {
    get displayTnLabelButton() {
        return Boolean(
            this.record &&
                this.record.tn_order &&
                this.record.tn_delivery_type !== "pickup" &&
                this.record.state !== "cancel"
        );
    },

    get tnDeliveryBadge() {
        if (!this.record || !this.record.tn_order || !this.record.tn_delivery_type) {
            return false;
        }
        const pickup = this.record.tn_delivery_type === "pickup";
        return {
            label: pickup ? _t("Retiro en local") : _t("Envío"),
            info: this.record.tn_delivery_info || "",
            class: pickup ? "text-bg-warning" : "text-bg-primary",
        };
    },

    async tnPrintLabel() {
        if (!this.record || !this.record.tn_order) {
            this.notification(_t("La transferencia no viene de una orden de Tienda Nube."), { type: "warning" });
            this.trigger("playSound", "error");
            return;
        }
        await this.print(false, TN_LABEL_METHOD);
    },

    async validate() {
        if (this.record && this.record.tn_print_label_on_validate && this.canBeValidate) {
            try {
                await this.tnPrintLabel();
            } catch (error) {
                // Nunca bloquea la validación: se avisa y se sigue
                const message = (error && error.data && error.data.message) || (error && error.message) || "";
                this.notification(_t("No se pudo imprimir la etiqueta de Tienda Nube: %s", message), {
                    type: "danger",
                    sticky: true,
                });
            }
        }
        return super.validate(...arguments);
    },

    _getCommands() {
        const commands = super._getCommands(...arguments);
        commands[TN_LABEL_COMMAND] = () => this.tnPrintLabel();
        return commands;
    },
});
