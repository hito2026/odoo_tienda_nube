import logging

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare
from .product_pricelist_inherit import TN_SKIP_PROMO_SYNC

_logger = logging.getLogger(__name__)

# Contexto para no volver a copiar Inventario -> TN cuando las medidas vienen de Tienda Nube
TN_SKIP_DIMENSION_COPY = 'tn_skip_dimension_copy'
TN_DIMENSION_FIELDS = ('peso_tn', 'profundidad_tn', 'ancho_tn', 'alto_tn')

class TiendaNubeProductProductInherit(models.Model):
    _inherit = "product.product"

    product_id_tn = fields.Char('ID Tienda Nube', help="ID Variante Tienda Nube. Las ventas de Tienda Nube se "
                                "vinculan con la variante por este ID.", copy=False, tracking=True)
    stock_ilimitado_tn = fields.Boolean('Stock Ilimitado en Tienda Nube', help="Stock Ilimitado en Tienda Nube")
    tn_pausar_stock_producto = fields.Boolean('Pausar sincronización de stock', help="Si esta activo este producto no sincroniza su stock con Tienda Nube (el resto de los datos del producto sigue sincronizando con normalidad)")
    precio_promocional_tn = fields.Float('Precio Promocional Tienda Nube', help="Precio promocional de Tienda Nube")
    tn_promotional_price_sent = fields.Float(
        'Precio promocional enviado a TN', copy=False, readonly=True, digits='Product Price',
        help="Ultimo precio promocional enviado a (o recibido de) Tienda Nube. La actualizacion "
             "masiva de precios solo manda las promos que cambiaron respecto de este valor.")

    #Dimensiones TN
    alto_tn = fields.Float('Alto en CM', help="Alto en Tienda Nube")
    ancho_tn = fields.Float('Ancho en CM', help="Ancho en Tienda Nube")
    profundidad_tn = fields.Float('Profundidad en CM', help="Profundidad en Tienda Nube")
    peso_tn = fields.Float('Peso en Kg', help="Peso en Tienda Nube")

    #Instagram y Google Shopping
    mpn_tn = fields.Char('MPN', help="MPN (Número de pieza del fabricante) en Tienda Nube")
    rango_edad_tn = fields.Selection([
        ('newborn', '0-3 Meses'),
        ('infant', '3-12 Meses'),
        ('toddler', '1-5 Años'),
        ('kids', '5-13 Años'),
        ('adult', 'Adulto'),
    ], string='Rango de Edad', help="Rango de Edad en Tienda Nube")
    sexo_tn = fields.Selection([
        ('unisex', 'Unisex'),
        ('male', 'Masculino'),
        ('female', 'Femenino'),
    ], string='Sexo', help="Sexo en Tienda Nube", default='unisex')

    def write(self, vals):
        old_tn_ids = None
        if 'product_id_tn' in vals:
            new_id = vals['product_id_tn']
            new_id = str(new_id).strip() if new_id not in (False, None) else False
            if new_id and not new_id.isdigit():
                raise UserError(_('El ID de Tienda Nube de la variante debe ser numérico (se cargó "%s").') % new_id)
            vals = dict(vals, product_id_tn=new_id or False)
            old_tn_ids = {variant.id: variant.product_id_tn for variant in self}
        res = super().write(vals)
        if old_tn_ids is not None:
            changed = self.filtered(lambda v: (old_tn_ids[v.id] or False) != (v.product_id_tn or False))
            if not self.env.context.get('tn_id_logged'):
                changed._tn_log_variant_id_change(old_tn_ids)
            changed._tn_check_duplicate_id(old_tn_ids)
        if 'precio_promocional_tn' in vals and not self.env.context.get(TN_SKIP_PROMO_SYNC):
            self._tn_sync_promo_to_pricelist()
        if (set(vals) & set(self._tn_inventory_dimension_trigger_fields())
                and not self.env.context.get(TN_SKIP_DIMENSION_COPY)
                and self._tn_dimensions_from_inventory_enabled()):
            self._tn_copy_inventory_dimensions()
        return res

    @api.model_create_multi
    def create(self, vals_list):
        products = super().create(vals_list)
        if self._tn_dimensions_from_inventory_enabled():
            products._tn_copy_inventory_dimensions()
        return products

    # ------------------------------------------------------------------
    # Medidas de Inventario -> campos Tienda Nube
    # ------------------------------------------------------------------
    @api.model
    def _tn_inventory_dimension_trigger_fields(self):
        """Campos de Inventario cuyo cambio dispara la copia a los campos TN.
        Los modulos puente (p.ej. odoo_tienda_nube_product_dimension) agregan los suyos."""
        return ['weight']

    @api.model
    def _tn_dimensions_from_inventory_enabled(self):
        return bool(self.env['res.company'].sudo().search_count([('tn_dimensions_from_inventory', '=', True)], limit=1))

    @api.model
    def _tn_convert_uom(self, value, from_uom, to_xmlid):
        to_uom = self.env.ref(to_xmlid, raise_if_not_found=False)
        if not value or not from_uom or not to_uom or from_uom == to_uom:
            return value
        return from_uom._compute_quantity(value, to_uom, round=False)

    def _tn_inventory_dimension_vals(self):
        """Valores TN (peso en kg, medidas en cm) calculados desde los campos de Inventario.
        Solo devuelve los valores mayores a 0 para no borrar lo cargado en Tienda Nube."""
        self.ensure_one()
        weight_uom = self.product_tmpl_id._get_weight_uom_id_from_ir_config_parameter()
        weight = self._tn_convert_uom(self.weight, weight_uom, 'uom.product_uom_kgm')
        return {'peso_tn': round(weight, 3)} if weight and weight > 0 else {}

    def _tn_copy_inventory_dimensions(self):
        """Copia peso/medidas de Inventario a los campos TN. Devuelve cuantas variantes cambiaron."""
        updated = 0
        for variant in self:
            vals = {
                fname: value for fname, value in variant._tn_inventory_dimension_vals().items()
                if float_compare(value, variant[fname] or 0.0, precision_digits=3) != 0
            }
            if vals:
                super(TiendaNubeProductProductInherit, variant.sudo()).write(vals)
                updated += 1
        return updated

    # ------------------------------------------------------------------
    # Medidas de Tienda Nube -> Odoo
    # ------------------------------------------------------------------
    def _tn_inventory_vals_from_tn(self, dims, fill_inventory=False, fix_uom=False):
        """Valores de Inventario a escribir a partir de las medidas de TN (kg / cm).
        Devuelve (vals, acciones) donde acciones es un set de {'inventory_filled', 'uom_fixed'}.
        El conector solo maneja el peso; los modulos puente agregan largo/ancho/alto."""
        self.ensure_one()
        vals, actions = {}, set()
        if fill_inventory and not self.weight and dims.get('peso_tn', 0) > 0:
            weight_uom = self.product_tmpl_id._get_weight_uom_id_from_ir_config_parameter()
            kg = self.env.ref('uom.product_uom_kgm', raise_if_not_found=False)
            weight = dims['peso_tn']
            if kg and weight_uom and weight_uom != kg:
                weight = kg._compute_quantity(weight, weight_uom, round=False)
            vals['weight'] = weight
            actions.add('inventory_filled')
        return vals, actions

    def _tn_apply_tn_dimensions(self, dims, fill_inventory=False, fix_uom=False):
        """Aplica las medidas traidas de TN. dims: {peso_tn, profundidad_tn, ancho_tn, alto_tn}.
        Solo se usan valores > 0. Devuelve el set de acciones realizadas."""
        self.ensure_one()
        actions = set()
        product = self.sudo().with_context(**{TN_SKIP_DIMENSION_COPY: True})
        inv_vals, inv_actions = self._tn_inventory_vals_from_tn(dims, fill_inventory=fill_inventory, fix_uom=fix_uom)
        if inv_vals:
            product.write(inv_vals)
            actions |= inv_actions
        tn_vals = {
            fname: dims[fname] for fname in TN_DIMENSION_FIELDS
            if dims.get(fname, 0) > 0 and float_compare(dims[fname], self[fname] or 0.0, precision_digits=3) != 0
        }
        if tn_vals:
            product.write(tn_vals)
            actions.add('tn_updated')
        return actions

    def action_tn_copy_inventory_dimensions(self):
        updated = self._tn_copy_inventory_dimensions()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _("Medidas copiadas"),
                'message': _("Se actualizaron las medidas de Tienda Nube de %s variantes.", updated),
                'type': 'success',
                'sticky': False,
            },
        }

    def _tn_promo_pending(self):
        """True si la promo actual difiere de la ultima enviada a Tienda Nube."""
        self.ensure_one()
        digits = self.env['decimal.precision'].precision_get('Product Price')
        return float_compare(self.precio_promocional_tn or 0.0, self.tn_promotional_price_sent or 0.0,
                             precision_digits=digits) != 0

    def _tn_mark_promo_sent(self):
        for variant in self:
            if variant._tn_promo_pending():
                variant.sudo().with_context(**{TN_SKIP_PROMO_SYNC: True}).write({
                    'tn_promotional_price_sent': variant.precio_promocional_tn or 0.0,
                })

    def _tn_sync_promo_to_pricelist(self):
        """Variante -> regla: si la variante tiene regla de precio fijo en la Lista de Precios Tienda Nube,
        actualiza su precio promocional. Se busca primero la regla por variante; si no hay y la plantilla
        tiene una sola variante, la regla por plantilla. Sin regla no se crea nada."""
        tn_pricelists = self.env['product.pricelist']._tn_get_tn_pricelists()
        if not tn_pricelists:
            return
        Item = self.env['product.pricelist.item'].sudo()
        base_domain = Item._tn_promo_rule_domain(tn_pricelists)
        for variant in self:
            items = Item.search(base_domain + [
                ('applied_on', '=', '0_product_variant'),
                ('product_id', '=', variant.id),
            ])
            if not items and len(variant.product_tmpl_id.with_context(active_test=False).product_variant_ids) == 1:
                items = Item.search(base_domain + [
                    ('applied_on', '=', '1_product'),
                    ('product_tmpl_id', '=', variant.product_tmpl_id.id),
                ])
            items = items.filtered(lambda i: i.tn_promotional_price != variant.precio_promocional_tn)
            if items:
                items.with_context(**{TN_SKIP_PROMO_SYNC: True}).write({
                    'tn_promotional_price': variant.precio_promocional_tn,
                })

    # ------------------------------------------------------------------
    # ID de variante: editable, con registro de quién lo cambia
    # ------------------------------------------------------------------
    def _tn_variants_with_id(self, id_tn):
        """Otras variantes activas con ese ID de Tienda Nube."""
        return self.search([('product_id_tn', '=', id_tn), ('id', 'not in', self.ids)])

    @api.onchange('product_id_tn')
    def _onchange_product_id_tn(self):
        id_tn = (self.product_id_tn or '').strip()
        if not id_tn:
            return
        if not id_tn.isdigit():
            return {'warning': {'title': _('ID de Tienda Nube'),
                                'message': _('El ID de la variante en Tienda Nube es solo numérico.')}}
        others = self._origin._tn_variants_with_id(id_tn)
        if others:
            return {'warning': {'title': _('ID de Tienda Nube repetido'), 'message': _(
                'El ID %(id)s ya está en %(names)s. Las ventas de Tienda Nube con ese ID se vinculan con una '
                'sola de las variantes: quitáselo a la que no corresponde. Queda una revisión en '
                'Tienda Nube > Revisiones hasta que se corrija.',
                id=id_tn, names=', '.join(others.mapped('display_name')))}}

    def _tn_log_variant_id_change(self, old):
        """Nota en la plantilla: el cambio queda a la vista aunque se haga desde la variante."""
        for variant in self:
            body = _('ID de Tienda Nube de la variante %(variant)s: %(old)s → %(new)s (cambiado por %(user)s).',
                     variant=variant.display_name, old=old[variant.id] or _('vacío'),
                     new=variant.product_id_tn or _('vacío'), user=self.env.user.name)
            variant.product_tmpl_id.message_post(body=Markup('<p>%s</p>') % body)
            _logger.info('[TN] %s', body)

    def _tn_check_duplicate_id(self, old):
        """Abre una revisión si el ID quedó repetido; la cierra si se quitó el repetido."""
        Review = self.env['tn.review']
        for variant in self:
            if old[variant.id]:
                Review._tn_check_duplicate_variant_id(old[variant.id])
            if variant.product_id_tn:
                Review._tn_check_duplicate_variant_id(variant.product_id_tn)

    # Sobreescribimos unlink para que no se pueda borrar producto de descuento y envio de Tienda Nube
    def unlink(self):
        product_discount_tn = self.env.ref('odoo_tienda_nube.product_discount_tn')
        product_shipping_tn = self.env.ref('odoo_tienda_nube.product_shipping_tn')
        for product in self:
            if product.id == product_discount_tn.id:
                raise ValidationError(_("No se puede borrar el producto de descuento de Tienda Nube"))
            if product.id == product_shipping_tn.id:
                raise ValidationError(_("No se puede borrar el producto de envío de Tienda Nube"))
        return super(TiendaNubeProductProductInherit, self).unlink()
