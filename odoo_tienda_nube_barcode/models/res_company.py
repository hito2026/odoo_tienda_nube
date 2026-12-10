from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    tn_label_print_picking_type_ids = fields.Many2many(
        'stock.picking.type', 'res_company_tn_label_print_picking_type_rel', 'company_id', 'picking_type_id',
        string='Imprimir etiqueta TN al validar (Código de barras)',
        help="Al validar desde la app Código de barras una transferencia de estos tipos (por ejemplo Pack) "
             "de una orden de Tienda Nube, se imprime la etiqueta de envío. Si la orden no tiene etiqueta "
             "se solicita a Tienda Nube (puede tener costo). Vacío: no se imprime sola.")
