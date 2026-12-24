import logging

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare

_logger = logging.getLogger(__name__)


class TnProductBinding(models.Model):
    """Vinculo de una plantilla de Odoo con un producto de una tienda TN.

    El mismo producto de Odoo puede estar publicado en varias tiendas, cada una con su
    propio ID y su propia publicacion, envio gratis y categorias. Un vinculo sin id_tn es
    un producto marcado para crear en esa tienda ("Crear en Tienda Nube")."""
    _name = "tn.product.binding"
    _description = "Producto en tienda de Tienda Nube"
    _order = "store_id, id"
    _rec_name = "product_tmpl_id"

    _store_template_uniq = models.Constraint(
        'unique(store_id, product_tmpl_id)', 'El producto ya está vinculado a esta tienda.')

    store_id = fields.Many2one('tn.store', string='Tienda', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='store_id.company_id', store=True)
    product_tmpl_id = fields.Many2one(
        'product.template', string='Producto', required=True, ondelete='cascade', index=True)
    id_tn = fields.Char('ID Tienda Nube', copy=False, index=True, readonly=True)
    canonical_url = fields.Char('URL Pública', readonly=True)
    published = fields.Boolean('Mostrar en la tienda', default=True)
    free_shipping = fields.Boolean('Envío gratis')
    category_ids = fields.Many2many(
        'category.tn', 'tn_product_binding_category_rel', 'binding_id', 'category_id',
        string='Categorías', domain="[('store_id', '=', store_id), ('tn_id', '!=', False)]")
    variant_binding_ids = fields.One2many('tn.product.variant.binding', 'product_binding_id', string='Variantes')

    sync_images = fields.Boolean(related='store_id.update_product_tn_images', string='Sincroniza imágenes')
    # Varios productos de Odoo pueden estar vinculados al mismo producto de la tienda: en Tienda Nube
    # son variantes de un mismo producto principal (p. ej. tres modelos de cesto con sus colores).
    tn_grouped = fields.Boolean(
        'Agrupado', compute='_compute_tn_grouped', search='_search_tn_grouped',
        help="El producto de Tienda Nube agrupa variantes de varios productos de Odoo. Se sincronizan el stock y "
             "el precio de sus variantes; nombre, descripción, categorías, imágenes y publicación se manejan en "
             "Tienda Nube.")

    @api.model
    def _tn_grouped_binding_ids(self, bindings=None):
        """IDs de los vínculos cuyo producto de TN (en su tienda) tiene más de un producto Odoo activo."""
        self.flush_model(['store_id', 'id_tn', 'product_tmpl_id'])
        self.env['product.template'].flush_model(['active'])
        query = """
            SELECT b.id FROM tn_product_binding b
              JOIN (SELECT b2.store_id, b2.id_tn FROM tn_product_binding b2
                      JOIN product_template t ON t.id = b2.product_tmpl_id
                     WHERE t.active AND b2.id_tn IS NOT NULL AND b2.id_tn != ''
                     GROUP BY b2.store_id, b2.id_tn HAVING COUNT(*) > 1) g
                ON g.store_id = b.store_id AND g.id_tn = b.id_tn"""
        params = []
        if bindings is not None:
            if not bindings.ids:
                return set()
            query += " WHERE b.id IN %s"
            params.append(tuple(bindings.ids))
        self.env.cr.execute(query, params)
        return {row[0] for row in self.env.cr.fetchall()}

    @api.depends('id_tn', 'store_id')
    def _compute_tn_grouped(self):
        grouped = self._tn_grouped_binding_ids(self.filtered('id'))
        for binding in self:
            binding.tn_grouped = binding.id in grouped

    def _search_tn_grouped(self, operator, value):
        if operator not in ('=', '!='):
            raise NotImplementedError(self.env._('Operación no soportada'))
        positive = (operator == '=') == bool(value)
        return [('id', 'in' if positive else 'not in', list(self._tn_grouped_binding_ids()))]

    def _tn_by_store(self):
        """(tienda, plantillas) de los vinculos ya publicados, agrupados por tienda."""
        published = self.filtered('id_tn')
        for store in published.store_id:
            yield store, published.filtered(lambda b: b.store_id == store).product_tmpl_id

    def action_create_tn(self):
        for binding in self.filtered(lambda b: not b.id_tn):
            binding.store_id.create_product_tn(binding.product_tmpl_id)

    def action_update_tn(self):
        for store, templates in self._tn_by_store():
            store.update_product_tn(templates)

    def action_update_price_tn(self):
        for store, templates in self._tn_by_store():
            store.update_product_price_tn(templates)

    def action_update_stock_tn(self):
        for store, templates in self._tn_by_store():
            if store.location_ids.filtered('warehouse_id'):
                store.update_product_stock_tn(templates)

    def action_update_images_tn(self):
        for store, templates in self._tn_by_store():
            store.update_product_images_tn(templates)

    def action_unlink_tn(self):
        """Desvincula el producto solo de esta tienda: en Tienda Nube el producto queda como
        esta, pero Odoo deja de sincronizarlo con esa tienda (precio, stock, ordenes)."""
        self.sudo().unlink()
        return {'type': 'ir.actions.client', 'tag': 'soft_reload'}


class TnProductVariantBinding(models.Model):
    """Vinculo de una variante de Odoo con una variante de una tienda TN."""
    _name = "tn.product.variant.binding"
    _description = "Variante en tienda de Tienda Nube"
    _order = "store_id, id"
    _rec_name = "product_id"

    _store_variant_uniq = models.Constraint(
        'unique(store_id, product_id)', 'La variante ya está vinculada a esta tienda.')
    _store_variant_id_tn_uniq = models.Constraint(
        'unique(store_id, variant_id_tn)', 'Ya hay otra variante de Odoo vinculada a ese ID de Tienda Nube en esta tienda.')

    product_binding_id = fields.Many2one(
        'tn.product.binding', string='Producto en tienda', required=True, ondelete='cascade', index=True)
    store_id = fields.Many2one(
        'tn.store', string='Tienda', required=True, ondelete='cascade', index=True)
    product_id = fields.Many2one('product.product', string='Variante', required=True, ondelete='cascade', index=True)
    variant_id_tn = fields.Char('ID Variante Tienda Nube', required=True, index=True)
    promotional_price_sent = fields.Float(
        'Precio promocional enviado', readonly=True, digits='Product Price',
        help="Ultimo precio promocional enviado a (o recibido de) esta tienda. La actualizacion "
             "masiva de precios solo manda las promos que cambiaron respecto de este valor.")

    # ------------------------------------------------------------------
    # Carga manual del ID desde la variante, con registro de quién lo cambia.
    # La sincronización pasa por tn.store._tn_bind_variant con tn_id_logged y no deja nota.
    # ------------------------------------------------------------------
    @api.model
    def _tn_clean_variant_id(self, value):
        value = str(value).strip() if value not in (False, None) else ''
        if not value.isdigit():
            raise UserError(_('El ID de Tienda Nube de la variante debe ser numérico (se cargó "%s").') % value)
        return value

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if 'variant_id_tn' in vals:
                vals['variant_id_tn'] = self._tn_clean_variant_id(vals['variant_id_tn'])
            if not vals.get('product_binding_id') and vals.get('store_id') and vals.get('product_id'):
                # Alta desde la variante: el producto tiene que estar vinculado a esa tienda (un vínculo
                # de plantilla sin ID lo marcaría para crear en Tienda Nube)
                store = self.env['tn.store'].browse(vals['store_id'])
                template = self.env['product.product'].browse(vals['product_id']).product_tmpl_id
                template_binding = template._tn_binding(store)
                if not template_binding.id_tn:
                    raise UserError(_('%(product)s no está vinculado con la tienda %(store)s. Vinculá primero el '
                                      'producto (ID de Tienda Nube del producto o Sincronizar Productos).',
                                      product=template.display_name, store=store.display_name))
                vals['product_binding_id'] = template_binding.id
        bindings = super().create(vals_list)
        if not self.env.context.get('tn_id_logged'):
            for binding in bindings:
                binding._tn_log_id_change(False, binding.variant_id_tn)
        return bindings

    def write(self, vals):
        if 'variant_id_tn' not in vals:
            return super().write(vals)
        vals = dict(vals, variant_id_tn=self._tn_clean_variant_id(vals['variant_id_tn']))
        old = {binding.id: binding.variant_id_tn for binding in self}
        res = super().write(vals)
        if not self.env.context.get('tn_id_logged'):
            for binding in self.filtered(lambda b: old[b.id] != b.variant_id_tn):
                binding._tn_log_id_change(old[binding.id], binding.variant_id_tn)
        return res

    def unlink(self):
        if not self.env.context.get('tn_id_logged'):
            for binding in self:
                binding._tn_log_id_change(binding.variant_id_tn, False)
        return super().unlink()

    def _tn_log_id_change(self, old, new):
        """Nota en la plantilla (y en la variante) con el ID anterior, el nuevo, la tienda y el usuario."""
        self.ensure_one()
        body = _('ID de Tienda Nube de la variante %(variant)s en %(store)s: %(old)s → %(new)s (cambiado por %(user)s).',
                 variant=self.product_id.display_name, store=self.store_id.display_name,
                 old=old or _('sin vincular'), new=new or _('sin vincular'), user=self.env.user.name)
        message = Markup('<p>%s</p>') % body
        self.product_id.product_tmpl_id.message_post(body=message)
        if self.product_id.product_tmpl_id.product_variant_count > 1:
            self.product_id.message_post(body=message)
        _logger.info('[TN] %s', body)

    @api.constrains('store_id', 'product_binding_id')
    def _check_store(self):
        for binding in self:
            if binding.product_binding_id.store_id != binding.store_id:
                raise ValidationError(
                    'La variante y su producto tienen que estar vinculados a la misma tienda.')

    def _tn_promo_pending(self, promo_map=None):
        """True si la promo que corresponde a la tienda difiere de la ultima enviada."""
        self.ensure_one()
        promo_map = promo_map if promo_map is not None else self.store_id._tn_promo_by_variant(self.product_id)
        digits = self.env['decimal.precision'].precision_get('Product Price')
        return float_compare(promo_map.get(self.product_id.id) or 0.0, self.promotional_price_sent or 0.0,
                             precision_digits=digits) != 0

    def _tn_mark_promo_sent(self, promo_map=None):
        for binding in self:
            current_map = promo_map if promo_map is not None else binding.store_id._tn_promo_by_variant(binding.product_id)
            if binding._tn_promo_pending(current_map):
                binding.sudo().write({'promotional_price_sent': current_map.get(binding.product_id.id) or 0.0})
