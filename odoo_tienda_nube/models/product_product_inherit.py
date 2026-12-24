import logging

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

class TiendaNubeProductProductInherit(models.Model):
    _inherit = "product.product"

    product_id_tn = fields.Char('ID Tienda Nube', help="ID Variante Tienda Nube. Las ventas de Tienda Nube se "
                                "vinculan con la variante por este ID.", copy=False, tracking=True)
    stock_ilimitado_tn = fields.Boolean('Stock Ilimitado en Tienda Nube', help="Stock Ilimitado en Tienda Nube")
    tn_pausar_stock_producto = fields.Boolean('Pausar sincronización de stock', help="Si esta activo este producto no sincroniza su stock con Tienda Nube (el resto de los datos del producto sigue sincronizando con normalidad)")
    precio_promocional_tn = fields.Float('Precio Promocional Tienda Nube', help="Precio promocional de Tienda Nube")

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

    def write(self, vals):
        if 'product_id_tn' not in vals:
            return super().write(vals)
        new_id = vals['product_id_tn']
        new_id = str(new_id).strip() if new_id not in (False, None) else False
        if new_id and not new_id.isdigit():
            raise UserError(_('El ID de Tienda Nube de la variante debe ser numérico (se cargó "%s").') % new_id)
        vals = dict(vals, product_id_tn=new_id or False)
        old = {variant.id: variant.product_id_tn for variant in self}
        res = super().write(vals)
        changed = self.filtered(lambda v: (old[v.id] or False) != (v.product_id_tn or False))
        if not self.env.context.get('tn_id_logged'):
            changed._tn_log_variant_id_change(old)
        changed._tn_check_duplicate_id(old)
        return res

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
