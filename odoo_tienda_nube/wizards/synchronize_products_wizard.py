import logging

import requests
from markupsafe import Markup

from odoo import models, fields, api, _
from odoo.exceptions import UserError
_logger = logging.getLogger('GetTnLocationWizard')

TN_TIMEOUT = 30


class SynchronizeProductsWizard(models.TransientModel):
    _name = 'synchronize.products.wizard'
    _description = 'Wizard to synchronize products with Tienda Nube'

    store_id = fields.Many2one(
        'tn.store', string='Tienda', required=True,
        default=lambda self: self.env['tn.store']._tn_default_store())
    synchronize_products_ids = fields.One2many('synchronize.products.wizard.line', 'wizard_id', 'Productos')

    # ------------------------------------------------------------------
    # Acceso a Tienda Nube y a los vinculos (se redefinen en multi tienda)
    # ------------------------------------------------------------------
    def _tn_api(self):
        """Devuelve (headers, funcion que arma la URL a partir del path)."""
        store = self.store_id
        return store.get_headers_tn(), store._tn_url

    def _tn_set_template_id(self, template, id_tn):
        self.store_id._tn_bind_template(template, {'id_tn': id_tn})

    def _tn_set_variant_id(self, variant, variant_id_tn):
        self.store_id._tn_bind_variant(variant, variant_id_tn)

    def _tn_release_variant_id(self, variant_id_tn, keep_variant):
        """Desvincula el ID de variante TN de cualquier otra variante de la tienda (archivadas incluidas)."""
        bindings = self.env['tn.product.variant.binding'].sudo().search([
            ('store_id', '=', self.store_id.id), ('variant_id_tn', '=', variant_id_tn),
            ('product_id', '!=', keep_variant.id)])
        others = bindings.mapped('product_id')
        bindings.with_context(tn_id_logged=True).unlink()  # el asistente deja su propia nota
        return others

    def _tn_release_archived_templates(self, id_tn, keep_template):
        """Las plantillas archivadas que tenian el mismo producto TN quedan sin vinculo."""
        bindings = self.env['tn.product.binding'].sudo().with_context(active_test=False).search([
            ('store_id', '=', self.store_id.id), ('id_tn', '=', id_tn),
            ('product_tmpl_id', '!=', keep_template.id)]).filtered(lambda b: not b.product_tmpl_id.active)
        others = bindings.mapped('product_tmpl_id')
        bindings.write({'id_tn': False})
        return others

    # ------------------------------------------------------------------
    # Validacion contra Tienda Nube
    # ------------------------------------------------------------------
    def _tn_get(self, headers, url):
        try:
            return requests.get(url, headers=headers, timeout=TN_TIMEOUT)
        except requests.RequestException as e:
            raise UserError(_('No se pudo consultar Tienda Nube: %s') % e)

    def _tn_fetch_product(self, template, tn_id):
        """Busca en TN el producto tn_id. Si no existe pero es el ID de una variante de un
        producto con el mismo SKU, devuelve ese producto. Devuelve (producto, id_variante_tipeado)."""
        headers, url = self._tn_api()
        response = self._tn_get(headers, url('/products/%s' % tn_id))
        if response.status_code == 200:
            return response.json(), False
        if response.status_code != 404:
            raise UserError(_('Tienda Nube respondió %(code)s al consultar el producto %(id)s de %(name)s.',
                              code=response.status_code, id=tn_id, name=template.display_name))
        skus = [c for c in ([template.default_code] + template.product_variant_ids.mapped('default_code')) if c]
        for sku in dict.fromkeys(skus):
            response = self._tn_get(headers, url('/products/sku/%s' % requests.utils.quote(sku, safe='')))
            if response.status_code != 200:
                continue
            product = response.json()
            if any(str(v.get('id')) == tn_id for v in product.get('variants') or []):
                return product, tn_id
        raise UserError(_(
            'El ID %(id)s que cargaste para %(name)s no existe como producto en Tienda Nube.\n'
            'Revisá que sea el ID del producto (el número que aparece en la URL del producto en el '
            'administrador de Tienda Nube) y no el de una variante.', id=tn_id, name=template.display_name))

    @api.model
    def _tn_match_variants(self, template, tn_product, typed_variant_id):
        """Empareja variantes TN con las de Odoo por SKU, luego por código de barras."""
        tn_variants = tn_product.get('variants') or []
        odoo_variants = template.product_variant_ids
        if len(tn_variants) == 1 and len(odoo_variants) == 1:
            return [(odoo_variants, str(tn_variants[0]['id']))]
        pairs, used = [], self.env['product.product']
        for tn_variant in tn_variants:
            variant = self.env['product.product']
            for key, field in (('sku', 'default_code'), ('barcode', 'barcode')):
                code = (tn_variant.get(key) or '').strip()
                if code:
                    variant = (odoo_variants - used).filtered(lambda v, f=field, c=code: (v[f] or '').strip() == c)[:1]
                    if variant:
                        break
            if variant:
                used |= variant
                pairs.append((variant, str(tn_variant['id'])))
        if typed_variant_id and not any(vid == typed_variant_id for _v, vid in pairs) and len(odoo_variants) == 1 \
                and not used:
            pairs.append((odoo_variants, typed_variant_id))
        return pairs

    def set_id_tn(self):
        notes = []
        for line in self.synchronize_products_ids.filtered('tn_id'):
            template = line.product_id
            tn_id = line.tn_id.strip()
            if not tn_id.isdigit():
                raise UserError(_('El ID de Tienda Nube de %(name)s debe ser numérico (se cargó "%(id)s").',
                                  name=template.display_name, id=line.tn_id))
            tn_product, typed_variant_id = self._tn_fetch_product(template, tn_id)
            product_id_tn = str(tn_product['id'])
            self._tn_set_template_id(template, product_id_tn)
            released_templates = self._tn_release_archived_templates(product_id_tn, template)

            linked, released = [], self.env['product.product']
            for variant, variant_id_tn in self._tn_match_variants(template, tn_product, typed_variant_id):
                released |= self._tn_release_variant_id(variant_id_tn, variant)
                self._tn_set_variant_id(variant, variant_id_tn)
                linked.append('%s → %s' % (variant.display_name, variant_id_tn))

            body = [_('Vinculado con el producto %s de Tienda Nube.') % product_id_tn]
            if typed_variant_id:
                body.append(_('Se cargó %(typed)s, que es el ID de una variante: se corrigió al ID del producto.',
                              typed=typed_variant_id))
            body.append(_('Variantes: %s') % (', '.join(linked) or _('ninguna coincide por SKU o código de barras')))
            if released:
                body.append(_('Se desvinculó el mismo ID de: %s') % ', '.join(released.mapped('display_name')))
            if released_templates:
                body.append(_('Se quitó el ID de las plantillas archivadas: %s')
                            % ', '.join(released_templates.mapped('display_name')))
            template.message_post(body=Markup('<br/>').join(body))
            _logger.info('[TN] %s: %s', template.display_name, ' | '.join(body))
            notes.append('%s: %s' % (template.display_name, ' '.join(body)))

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Productos vinculados con Tienda Nube'),
                'message': '\n'.join(notes) or _('No había líneas con ID de Tienda Nube.'),
                'type': 'success',
                'sticky': bool(notes),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }


class SynchronizeProductsWizardLine(models.TransientModel):
    _name = 'synchronize.products.wizard.line'
    _description = 'Linea del asistente de sincronizacion de productos'

    wizard_id = fields.Many2one('synchronize.products.wizard', 'Wizard')
    product_id = fields.Many2one('product.template', 'Producto')
    tn_id = fields.Char('ID de Producto en Tienda Nube', help="ID de Producto en Tienda Nube")
