from odoo.exceptions import ValidationError

from odoo import models, fields, api

class MassSynchronizeProductsWizard(models.TransientModel):
    _name = 'mass.synchronize.products.wizard'
    _description = 'Wizard to synchronize products with Tienda Nube'

    synchronize_products_ids = fields.One2many('mass.synchronize.products.wizard.line', 'wizard_id', 'Productos')
    store_id = fields.Many2one(
        'tn.store', string='Tienda', required=True,
        default=lambda self: self.env['tn.store']._tn_default_store())
    company_id = fields.Many2one(related='store_id.company_id')

    def set_id_tn(self):
        for product in self.synchronize_products_ids:
            if product.tn_id and product.variant_tn_id:
                template = product.product_id.product_tmpl_id
                binding = template._tn_binding(self.store_id)
                # El id del producto en TN es el mismo para todas las variantes: solo se
                # asigna si la plantilla todavia no tiene uno en esta tienda.
                if not binding.id_tn:
                    self.store_id._tn_bind_template(template, {'id_tn': product.tn_id})
                self.store_id._tn_bind_variant(product.product_id, product.variant_tn_id)

    def _tn_unbound_variant_domain(self):
        """Variantes que todavia no estan vinculadas a esta tienda (pueden estarlo a otra)."""
        return [('tn_variant_binding_ids', 'not any', [('store_id', '=', self.store_id.id)])]

    def _tn_get_products(self, key, label):
        self.synchronize_products_ids = False
        #Obtenemos todos los productos de tienda nube
        #Primero creamos todas las categorias en Odoo
        self.store_id.get_all_categories_tn()
        products = self.store_id.get_all_products_tn()

        if products:
            lines = []
            field = 'barcode' if key == 'barcode' else 'default_code'
            for product in products:
                if 'variants' in product and product['variants']:
                    for variant in product['variants']:
                        if not variant.get(key):
                            continue  # Skip variants without Barcode / SKU
                        product_tmp = self.env['product.product'].search(
                            [(field, '=', variant[key])] + self._tn_unbound_variant_domain(), limit=1)
                        if product_tmp:
                            line = {
                                'product_id': product_tmp.id,
                                'tn_id': str(product['id']),
                                'variant_tn_id': str(variant['id']),
                                'product_tn_name': product['name']['es'] + " SKU: " + variant[key] if 'name' in product else '',
                            }
                            lines.append((0, 0, line))
            if not lines:
                raise ValidationError(
                    "No se encontraron productos con %s en la tienda %s que no estén sincronizados con Odoo."
                    % (label, self.store_id.name))
            self.synchronize_products_ids = lines

        # Refrescamos el wizard para mostrar los productos obtenidos
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'mass.synchronize.products.wizard',
            'view_mode': 'form',
            'view_id': self.env.ref('odoo_tienda_nube.view_mass_synchronize_products_wizard_form').id,
            'target': 'new',
            'res_id': self.id,
        }

    def get_products_barcode_tn(self):
        return self._tn_get_products('barcode', 'código de barras')

    def get_products_sku_tn(self):
        return self._tn_get_products('sku', 'referencia interna (SKU)')



class MassSynchronizeProductsWizardLine(models.TransientModel):
    _name = 'mass.synchronize.products.wizard.line'
    _description = 'Linea del asistente de sincronizacion masiva de productos'

    wizard_id = fields.Many2one('mass.synchronize.products.wizard', 'Wizard')
    product_id = fields.Many2one('product.product', 'Producto')
    barcode = fields.Char('Código de Barras', help="Código de Barras del Producto", related='product_id.barcode')
    tn_id = fields.Char('ID de Producto en Tienda Nube', help="ID de Producto en Tienda Nube")
    variant_tn_id = fields.Char('ID de Variante en Tienda Nube', help="ID de Variante en Tienda Nube")
    product_tn_name = fields.Char('Producto en Tienda Nube', readonly=True)
