import logging
import datetime
import time
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
import requests
import base64
import random

_logger = logging.getLogger(__name__)

# Una variante con precio igual o menor a este se considera sin precio cargado.
TN_MIN_VALID_PRICE = 1
TN_PLACEHOLDER_PRICE = 999999

TN_API_URL = "https://api.tiendanube.com/v1/%s"


class TnStore(models.Model):
    """Una tienda de Tienda Nube conectada a Odoo.

    Una compañia puede tener varias tiendas, cada una con su propio token y su propia
    configuracion (lista de precios, stock, impuestos, confirmacion de ventas, campos que
    se sincronizan). Todo lo que antes vivia en res.company vive aca."""
    _name = "tn.store"
    _description = "Tienda de Tienda Nube"
    _order = "sequence, id"

    _tiendanube_id_uniq = models.Constraint(
        'unique(tiendanube_id)', 'Ya existe una tienda configurada con ese ID de Tienda Nube.')

    name = fields.Char('Nombre', required=True)
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one(
        'res.company', string='Compañía', required=True, index=True,
        default=lambda self: self.env.company)
    order_name_prefix = fields.Char(
        'Prefijo de las ventas', default='Tienda Nube',
        help="Las ventas importadas se nombran '<prefijo> #<número TN> - ID: <id TN>'. "
             "Usá un prefijo distinto por tienda para distinguirlas en los listados.")
    team_id = fields.Many2one(
        'crm.team', string='Equipo de ventas',
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
        help="Si se completa, las ventas de esta tienda se asignan a este equipo (sirve para "
             "separar las tiendas en los reportes de ventas).")

    tiendanube_access_token = fields.Char(
        'Tienda Nube Access Token', help="Token otorgado por Tienda Nube", groups='base.group_system')
    tiendanube_id = fields.Char('Tienda Nube User ID', help="ID de la tienda en Tienda Nube (store_id)", copy=False)
    tn_config_stock = fields.Selection([
        ('stock', 'Stock en mano'),
        ('stock-price', 'Stock pronosticado'),
        ('available', 'Disponible neto (a mano - reservado)'),
    ], string='Configuracion de Stock', default='stock', help="Si es 'Stock en mano' se actualiza el stock en base a la cantidad en mano, si es 'Stock pronosticado' se actualiza el stock en base a la cantidad pronosticada, si es 'Disponible neto' se actualiza en base a la cantidad a mano menos la reservada")
    tn_stock_location_ids = fields.Many2many(
        'stock.location',
        'tn_store_stock_location_rel',
        'store_id',
        'location_id',
        string='Ubicaciones de Stock para Tienda Nube',
        domain="[('usage', '=', 'internal')]",
        help="Ubicaciones desde donde se calcula la cantidad que se sincroniza a esta tienda. "
             "Pueden pertenecer a cualquier compañía. "
             "Si se deja vacío, se usa el almacén vinculado a cada centro de distribución de la tienda.",
    )
    location_ids = fields.One2many(
        'tn.store.location', 'store_id', string='Centros de distribución',
        help="Centros de distribución de la tienda en Tienda Nube y el almacén de Odoo que "
             "corresponde a cada uno.")
    tn_pausar_stock_tn = fields.Boolean(
        'Pausar sincronización de stock',
        help="Si esta activo no se sincroniza stock con esta tienda por ningún medio (ni tiempo real ni cron cada 5 minutos).",
    )
    tn_review_user_id = fields.Many2one(
        'res.users', 'Responsable de revisiones TN',
        help="Recibe una actividad por cada revisión nueva de Tienda Nube (Tienda Nube > Revisiones).")
    tn_match_sku = fields.Boolean(
        'Buscar por SKU los productos sin vincular', default=True,
        help="Si una línea del pedido trae una variante de Tienda Nube que no está vinculada en esta "
             "tienda (por ejemplo un producto de regalo publicado aparte), se usa el producto de Odoo "
             "con esa referencia interna, siempre que haya uno solo. Si no hay o hay varios, la línea "
             "queda como faltante.")
    tn_config_confirmation_sale = fields.Boolean('Confirmar venta', help="Si esta activo se confirma la venta al crear la orden de venta, sino se deja en estado borrador")
    tn_config_stock_realtime = fields.Boolean('Stock en tiempo real', help="Si esta activo se actualiza el stock en tiempo real, sino se actualiza cada 5 minutos")
    tn_pricelist_id = fields.Many2one('product.pricelist', string='Lista de Precios Tienda Nube', help="Lista de precios que se usara para los productos de esta tienda")
    tn_config_update_product_price_cron = fields.Boolean('Actualizar precios cada X tiempo', help="Si esta activo se actualizan los precios de los productos en esta tienda automaticamente cada dia o segun temporalidad en el cron configurado")
    tn_update_odoo_from_tn = fields.Boolean(
        'Recibir cambios de productos', default=True,
        help="Si esta activo, cuando se edita un producto en esta tienda (webhook product/updated) "
             "se actualiza el producto de Odoo: nombre, descripción, imágenes, precio de venta, "
             "medidas, SKU. Con dos tiendas que comparten productos conviene dejarlo activo en "
             "una sola, para que una no pise lo que carga la otra.")
    tn_type_tax = fields.Selection([
        ('included', 'Incluido'),
        ('not_included', 'No incluido'),
    ], string='Tipo de Impuesto Tienda Nube', default='included', help="Si es 'Incluido' el precio incluye el impuesto, si es 'No incluido' el precio no incluye el impuesto")
    tn_packed_picking_type_ids = fields.Many2many(
        'stock.picking.type', 'tn_store_packed_picking_type_rel', 'store_id', 'picking_type_id',
        string='Marcar empaquetado en TN al validar',
        help="Al validar una transferencia de estos tipos (por ejemplo Pick o Pack) de una orden de esta tienda, "
             "la orden se marca como empaquetada en Tienda Nube. Vacío: no se marca.")
    tn_label_request_picking_type_ids = fields.Many2many(
        'stock.picking.type', 'tn_store_label_request_picking_type_rel', 'store_id', 'picking_type_id',
        string='Generar etiqueta TN al validar',
        help="Al validar una transferencia de estos tipos (por ejemplo Pick) de una orden de esta tienda con envío, "
             "se pide la etiqueta a Tienda Nube (tiene costo) para que esté lista al imprimir. No aplica a retiros "
             "en el local. Los errores no bloquean la validación: quedan en el chatter. Vacío: no se genera sola.")
    tn_label_format = fields.Selection(
        [('pdf', 'PDF'), ('zpl', 'ZPL (impresora Zebra)')], string='Formato de etiqueta', default='pdf',
        help="Formato en que se bajan las etiquetas de envío de esta tienda al imprimir (botones y app Código de "
             "barras). Tienda Nube entrega PDF; en ZPL Odoo lo convierte para imprimir directo en una Zebra. "
             "Siempre se puede bajar el otro formato con su botón.")
    tn_label_zpl_dpi = fields.Selection(
        [('203', '203 dpi (8 puntos/mm)'), ('300', '300 dpi (12 puntos/mm)'), ('600', '600 dpi (24 puntos/mm)')],
        string='Resolución impresora Zebra', default='203',
        help="Resolución de la impresora: tiene que coincidir para que la etiqueta salga del tamaño justo. "
             "Ej.: ZD421 203 dpi o 300 dpi según el modelo (300 dpi dice 'ZD421 300 dpi' o '-300' en la etiqueta de la impresora).")
    tn_label_zpl_width_mm = fields.Integer('Ancho etiqueta (mm)', default=100)
    tn_label_zpl_height_mm = fields.Integer('Alto etiqueta (mm)', default=150)
    tn_label_zpl_offset_mm = fields.Integer(
        'Desplazamiento vertical (mm)', default=0,
        help="La etiqueta ZPL sale centrada en el papel. Positivo la baja, negativo la sube (en mm). "
             "Nunca se sale del papel: si no hay lugar queda pegada al borde.")
    tn_label_zpl_left_mm = fields.Integer(
        'Desplazamiento horizontal (mm)', default=0,
        help="Corre la etiqueta ZPL a la derecha (positivo) o a la izquierda (negativo), en mm, para "
             "compensar una impresora que corta un costado. Las etiquetas que ya vienen en ZPL del "
             "transportista (p. ej. LightData) solo se pueden correr a la derecha.")
    tn_label_zpl_start_mm = fields.Integer(
        'Inicio de etiqueta (mm)', default=0,
        help="Para papel troquelado: distancia en mm desde el borde de arriba hasta el troquel. Las etiquetas ZPL "
             "de Tienda Nube (p. ej. Envío Nube / Andreani) arrancan ahí en vez de salir centradas, y no usan el "
             "desplazamiento vertical. Si no entran en lo que queda de papel se achican. 0: centradas.")
    tn_force_tax_ids = fields.Many2many(
        'account.tax',
        'tn_store_force_tax_rel',
        'store_id',
        'tax_id',
        string='Impuestos a forzar en lineas TN',
        domain=[('type_tax_use', '=', 'sale')],
        help="Impuestos que se aplican a TODAS las lineas de las ordenes creadas desde esta tienda "
             "(productos, descuentos y envio), en reemplazo de los impuestos configurados "
             "en el producto. Sirve para vender por Tienda Nube con un impuesto distinto al que "
             "el producto usa en otros canales, sin tener que tocar la ficha del producto. "
             "Los impuestos que agrega la posicion fiscal (percepciones) se conservan. "
             "Si se deja vacio, cada linea usa los impuestos de su producto, como siempre."
    )

    # Conf sincronizacion de productos
    update_product_tn_images = fields.Boolean(
        'Sincronizar imágenes', default=True,
        help="Si esta activo se suben las imagenes del producto al crearlo en esta tienda y se "
             "actualizan con \"Actualizar imagen en Tienda Nube\". Si no, las imagenes de esta "
             "tienda se manejan desde Tienda Nube.")
    update_product_tn_name = fields.Boolean('Actualizar nombre', default=True, help="Si esta activo se actualiza el nombre del producto en Tienda Nube")
    update_product_tn_categories = fields.Boolean('Actualizar categorias', default=True, help="Si esta activo se actualizan las categorias del producto en Tienda Nube")
    update_product_tn_free_shipping = fields.Boolean('Actualizar Envio Gratis', default=True, help="Si esta activo se actualiza el envio gratis del producto en Tienda Nube")
    update_product_tn_promotional_price = fields.Boolean('Actualizar Precio Promocional', default=True, help="Si esta activo se actualiza el precio promocional en Tienda Nube")
    update_product_tn_dimensions = fields.Boolean('Actualizar Dimensiones', default=True, help="Si esta activo se actualizan las dimensiones del producto en Tienda Nube")
    update_product_tn_sku = fields.Boolean('Actualizar SKU', default=True, help="Si esta activo se actualiza el SKU del producto en Tienda Nube")
    update_product_tn_mpn = fields.Boolean('Actualizar MPN', default=True, help="Si esta activo se actualiza el MPN del producto en Tienda Nube")
    update_product_tn_age_group = fields.Boolean('Actualizar Rango de Edad', default=True, help="Si esta activo se actualiza el rango de edad del producto en Tienda Nube")
    update_product_tn_gender = fields.Boolean('Actualizar Sexo', default=True, help="Si esta activo se actualiza el sexo del producto en Tienda Nube")
    update_product_tn_cost = fields.Boolean('Actualizar Costo', default=True, help="Si esta activo se actualiza el costo del producto en Tienda Nube")
    update_product_tn_description = fields.Boolean('Actualizar Descripcion', default=True, help="Si esta activo se actualiza la descripcion del producto en Tienda Nube")
    update_product_tn_published = fields.Boolean('Actualizar Publicacion', default=True, help="Si esta activo se actualiza la publicacion del producto en Tienda Nube")

    @api.constrains('tn_label_zpl_start_mm', 'tn_label_zpl_height_mm')
    def _check_tn_label_zpl_start_mm(self):
        for record in self:
            height = record.tn_label_zpl_height_mm or 150
            if record.tn_label_zpl_start_mm < 0 or (
                    record.tn_label_zpl_start_mm and height - record.tn_label_zpl_start_mm < 50):
                raise ValidationError(_(
                    'El inicio de etiqueta (%s mm) tiene que ser 0 o más y dejar al menos 50 mm de papel '
                    '(alto configurado: %s mm).') % (record.tn_label_zpl_start_mm, height))

    @api.constrains('tn_force_tax_ids', 'company_id')
    def _check_tn_force_tax_ids(self):
        # Los impuestos forzados terminan en las lineas de venta de la compañia de la tienda,
        # asi que tienen que pertenecerle (o a una compañia padre, en instalaciones con sucursales).
        for store in self:
            company = store.company_id
            allowed = company
            if 'parent_ids' in company._fields:
                allowed = company.parent_ids
            wrong = store.tn_force_tax_ids.filtered(lambda t: t.company_id and t.company_id not in allowed)
            if wrong:
                raise ValidationError(_(
                    "Los impuestos %s no pertenecen a la compañía %s, por lo que no se pueden "
                    "usar en las ordenes de la tienda %s."
                ) % (', '.join(wrong.mapped('name')), company.name, store.name))
            # En Argentina la localizacion exige exactamente un impuesto del grupo IVA por
            # linea de venta: si se configuran dos, la sincronizacion de la orden falla al
            # crear las lineas. Lo avisamos aca en vez de dejar que reviente en cada orden.
            if 'l10n_ar_vat_afip_code' in self.env['account.tax.group']._fields:
                vat_taxes = store.tn_force_tax_ids.filtered(lambda t: t.tax_group_id.l10n_ar_vat_afip_code)
                if len(vat_taxes) > 1:
                    raise ValidationError(_(
                        "Se configuro mas de un impuesto de IVA (%s) para las lineas de Tienda "
                        "Nube. Debe haber uno solo; los demas impuestos pueden ser percepciones "
                        "u otros grupos."
                    ) % ', '.join(vat_taxes.mapped('name')))

    @api.constrains('tiendanube_access_token', 'tiendanube_id', 'tn_pricelist_id')
    def _check_tn_pricelist_id_required(self):
        for store in self.sudo():
            if store.tiendanube_access_token and store.tiendanube_id and not store.tn_pricelist_id:
                raise ValidationError(_(
                    "La tienda %s tiene configurado el acceso a Tienda Nube, por lo que "
                    "debe tener una Lista de Precios de Tienda Nube asignada."
                ) % store.name)

    # --- Utilidades ---------------------------------------------------------------

    @api.model
    def _tn_default_store(self, company=None):
        """Tienda por defecto de una compañia (la primera por secuencia). Se usa en los
        asistentes y en los registros que se crean sin tienda explicita."""
        company = company or self.env.company
        return self.search([('company_id', '=', company.id)], limit=1)

    @api.model
    def _tn_get_store(self, store_id_tn):
        """Tienda a partir del store_id que manda Tienda Nube (webhooks, ordenes)."""
        if not store_id_tn:
            return self.browse()
        return self.sudo().with_context(active_test=False).search(
            [('tiendanube_id', '=', str(store_id_tn))], limit=1)

    @api.model
    def _tn_sync_disabled(self):
        """True si la base esta neutralizada (duplicado de pruebas de Odoo.sh), en cuyo caso
        no debe hacerse ninguna sincronizacion real con Tienda Nube."""
        val = self.env['ir.config_parameter'].sudo().get_param('database.is_neutralized', 'False')
        return str(val).strip().lower() in ('true', '1', 'yes')

    def _tn_url(self, path=''):
        self.ensure_one()
        return TN_API_URL % self.tiendanube_id + path

    def _tn_log(self, name, message, model, model_id, level='info', error_tn=False):
        self.ensure_one()
        return self.env['tn.log'].create_log(name, message, model, model_id, level, error_tn, store=self)

    def get_headers_tn(self):
        self.ensure_one()

        if self._tn_sync_disabled():
            _logger.info('Sincronizacion con Tienda Nube omitida: base de datos neutralizada.')
            raise ValidationError(_('Sincronización con Tienda Nube deshabilitada: la base de datos está neutralizada.'))

        token = self.sudo().tiendanube_access_token
        if not token:
            raise ValidationError(_('Falta configurar el Access Token de la tienda %s.') % self.name)
        if not self.tiendanube_id:
            raise ValidationError(_('Falta configurar el ID de Tienda Nube de la tienda %s.') % self.name)

        return {
            "Authentication": "bearer %s" % token,
            "Content-Type": "application/json",
            "User-Agent": "Odoo by Hitofusion",
        }

    def _tn_labels_request(self, method, path, **kwargs):
        """Llamada a la API de etiquetas de envío (Labels API) de Tienda Nube.

        En una base neutralizada (staging) las etiquetas se pueden habilitar solas con
        el parámetro odoo_tienda_nube.labels_allow_neutralized = True, sin reactivar
        el resto de la sincronización (stock, precios). OJO: igual operan sobre la
        tienda real.
        """
        self.ensure_one()
        if self._tn_sync_disabled():
            allow = self.env['ir.config_parameter'].sudo().get_param(
                'odoo_tienda_nube.labels_allow_neutralized', 'False')
            if str(allow).strip().lower() not in ('true', '1', 'yes'):
                raise ValidationError(_(
                    'Etiquetas y empaquetado de Tienda Nube deshabilitados: la base de datos está neutralizada. '
                    'Para probarlos, crear el parámetro del sistema '
                    'odoo_tienda_nube.labels_allow_neutralized = True.'))
        token = (self.sudo().tiendanube_access_token or '').strip()
        if not token or not self.tiendanube_id:
            raise ValidationError(_('La tienda %s no tiene configurado el ID o el token de Tienda Nube.') % self.name)

        headers = {
            # La Labels API documenta Authorization; el resto de la API usa Authentication
            "Authorization": "Bearer " + token,
            "Authentication": "bearer " + token,
            "Content-Type": "application/json",
            "User-Agent": "Odoo Hitofusion (soporte@hitofusion.com)",
        }
        url = self._tn_url(path)
        response = requests.request(method, url, headers=headers, timeout=60, **kwargs)
        if response.status_code == 403:
            raise ValidationError(_(
                'Tienda Nube rechazó la operación (403): la tienda no tiene habilitada la API de '
                'etiquetas (solo Tiendanube Next) o la app no tiene el permiso de fulfillment orders '
                '(write_fulfillment_orders). Respuesta: %s') % response.text[:300])
        if response.status_code >= 400:
            from .tn_shipping_label import tn_label_reason_text
            try:
                body = response.json()
            except ValueError:
                body = None
            reason = body.get('reason') if isinstance(body, dict) else None
            if reason:
                raise ValidationError(_('Tienda Nube rechazó la operación: %s') % tn_label_reason_text(reason))
            raise ValidationError(_('Tienda Nube respondió %s en %s %s: %s') % (
                response.status_code, method, path, response.text[:500]))
        return response.json() if response.content else None

    # --- Vinculos de productos ----------------------------------------------------

    def _tn_find_template(self, id_tn):
        """Plantilla de Odoo vinculada en esta tienda al producto id_tn de Tienda Nube."""
        self.ensure_one()
        binding = self.env['tn.product.binding'].sudo().with_context(active_test=False).search([
            ('store_id', '=', self.id), ('id_tn', '=', str(id_tn)),
        ], limit=1)
        return binding.product_tmpl_id

    def _tn_find_variant(self, variant_id_tn):
        """Variante de Odoo vinculada en esta tienda a la variante variant_id_tn de TN."""
        self.ensure_one()
        binding = self.env['tn.product.variant.binding'].sudo().search([
            ('store_id', '=', self.id), ('variant_id_tn', '=', str(variant_id_tn)),
        ], limit=1)
        return binding.product_id

    def _tn_find_by_sku(self, sku):
        """Producto de Odoo con referencia interna sku en la compañía de la tienda, si hay uno solo."""
        self.ensure_one()
        sku = (sku or '').strip()
        if not sku or not self.tn_match_sku:
            return self.env['product.product']
        products = self.env['product.product'].sudo().search([
            ('default_code', '=', sku),
            ('company_id', 'in', [self.company_id.id, False]),
        ], limit=2)
        return products if len(products) == 1 else self.env['product.product']

    def _tn_find_order_line_product(self, line):
        """Producto de Odoo para una línea de pedido de TN: la variante vinculada en esta tienda y,
        si no hay vínculo, el producto con el mismo SKU (ver tn_match_sku).

        Devuelve (producto, por_sku). No crea el vínculo: la variante de TN puede ser otra
        publicación del mismo artículo (p. ej. el regalo de una promo) y el producto ya puede
        estar vinculado a su publicación normal, que es única por tienda."""
        self.ensure_one()
        product = self._tn_find_variant(line.get('variant_id'))
        if product:
            return product, False
        product = self._tn_find_by_sku(line.get('sku'))
        return product, bool(product)

    def _tn_find_categories(self, tn_ids):
        self.ensure_one()
        if not tn_ids:
            return self.env['category.tn']
        return self.env['category.tn'].sudo().search([
            ('store_id', '=', self.id), ('tn_id', 'in', [int(i) for i in tn_ids]),
        ])

    def _tn_bind_template(self, template, vals=None):
        """Crea o actualiza el vinculo de la plantilla con esta tienda."""
        self.ensure_one()
        binding = template._tn_binding(self)
        if binding:
            if vals:
                binding.write(vals)
        else:
            binding = self.env['tn.product.binding'].sudo().create(dict(
                vals or {}, store_id=self.id, product_tmpl_id=template.id))
        return binding

    def _tn_bind_variant(self, variant, variant_id_tn, promo_sent=None):
        """Vincula la variante de Odoo con la variante variant_id_tn de esta tienda."""
        self.ensure_one()
        template_binding = self._tn_bind_template(variant.product_tmpl_id)
        binding = variant._tn_variant_binding(self).with_context(tn_id_logged=True)
        vals = {'variant_id_tn': str(variant_id_tn)}
        if promo_sent is not None:
            vals['promotional_price_sent'] = promo_sent
        if binding:
            binding.write(vals)
        else:
            vals.update(store_id=self.id, product_id=variant.id, product_binding_id=template_binding.id)
            binding = self.env['tn.product.variant.binding'].sudo().with_context(tn_id_logged=True).create(vals)
        return binding

    def _tn_bound_variants(self, template):
        """Variantes de la plantilla vinculadas a esta tienda."""
        self.ensure_one()
        return template.product_variant_ids.filtered(lambda v: v._tn_variant_binding(self))

    def update_product_images_tn(self, products):
        self.ensure_one()
        if not self.update_product_tn_images:
            return
        headers = self.get_headers_tn()
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url')
        for product in products:
            binding = product._tn_binding(self)
            # Los agrupados comparten producto (e imágenes) en TN con otros productos Odoo: no se tocan
            if not binding.id_tn or binding.tn_grouped:
                continue
            product_url = self._tn_url("/products/%s" % binding.id_tn)
            response_product = requests.get(product_url, headers=headers)
            if response_product.status_code == 200:
                data_products = response_product.json()
                for variant in data_products['variants']:
                    product_variant_odoo = product.product_variant_ids.filtered(
                        lambda x: x._tn_variant_id(self) == str(variant['id']))
                    if product_variant_odoo:
                        #Reemplazamos imagen en TN por la actual - PUT /products/{product_id}/images/{id}
                        if product_variant_odoo.image_1920:
                            image_src = base_url + '/ati_tn_product_template_ids/' + str(product_variant_odoo.id)
                            response_image_variant = requests.put(
                                product_url + "/images/%s" % variant['image_id'], headers=headers, json={"src": image_src})
                            # Si obtenemos un 404 es porque la imagen no existe, por lo que la creamos
                            if response_image_variant.status_code == 404:
                                requests.post(product_url + "/images", headers=headers, json={"src": image_src})
                        # Si no se contemplan las variantes breake al ciclo para que solo cargue una imagen principal
                        if not product.contemplar_imagen_variantes_tn:
                            # Borramos todas las demas imagenes que no corresponden a la variante principal
                            for imagen in data_products['variants']:
                                if imagen['image_id'] != variant['image_id']:
                                    requests.delete(product_url + "/images/%s" % imagen['image_id'], headers=headers)
                            break
                # Recorremos ['images'] y eliminamos las que no corresponden a ninguna variante
                for image in data_products['images']:
                    existe = False
                    for variant in data_products['variants']:
                        if image['id'] == variant['image_id']:
                            existe = True
                            break
                    if not existe:
                        requests.delete(product_url + "/images/%s" % image['id'], headers=headers)

                # Publicamos imagenes de galeria si existen
                for image in product.product_template_image_tn_ids:
                    requests.post(product_url + "/images", headers=headers, json={
                        "src": base_url + '/ati_tn_product_template_galery_ids/' + str(image.id),
                    })

    def get_all_products_tn(self):

        # Tenemos en cuenta paginacion con 30 por pagina, por lo que obtenemos todos los productos hasta encontrarnos con un code 404
        headers = self.get_headers_tn()
        products = []
        for page in range(1, 1000):
            url = self._tn_url("/products?page=%s&per_page=30" % page)
            response = requests.get(url, headers=headers)
            if response.status_code == 200:
                data = response.json()
                if page == 1:
                    products = data
                else:
                    products += data
            elif response.status_code == 404:
                break
            else:
                raise ValidationError('Error al obtener productos de Tienda Nube: %s' % response.text)
        return products

    #Creamos productos de TN en Odoo
    def create_products_in_odoo(self):
        self.ensure_one()
        #Primero creamos todas las categorias en Odoo
        self.get_all_categories_tn()
        products = self.get_all_products_tn()
        for product in products:
            #Verificamos si existe el product_template vinculado en esta tienda
            product_template_odoo = self._tn_find_template(product['id'])
            if product_template_odoo and product_template_odoo._tn_binding(self).tn_grouped:
                # Producto de TN agrupado (varios productos Odoo): solo se actualizan las variantes vinculadas
                product_template_odoo._tn_update_grouped_from_tn(self, product)
                continue

            categoria_tn_ids = self._tn_find_categories([c['id'] for c in product['categories']]).ids

            if not product_template_odoo:

                #Asignamos la primer imagen al producto
                #Buscamos imagen la cual se encuentra en list images con el id que tenemos en variant['image_id']
                if product['images']:
                    url_imagen = product['images'][0]['src']
                else:
                    url_imagen = False
                image_template_base64 = False
                if url_imagen:
                    response = requests.get(url_imagen)
                    if response.status_code == 200:
                        image_template_base64 = base64.b64encode(response.content)

                #Creamos product_template
                product_template_odoo = self.env['product.template'].create({
                    'name': product['name']['es'],
                    'type': 'consu' if product['requires_shipping'] else 'service',
                    'is_storable': True if product['requires_shipping'] else False,
                    'image_1920': image_template_base64,
                    'description_sale': product['description']['es'],
                })

            self._tn_bind_template(product_template_odoo, {
                'id_tn': str(product['id']),
                'free_shipping': product['free_shipping'],
                'published': product['published'],
                'category_ids': [(6, 0, categoria_tn_ids)],
                'canonical_url': product.get('canonical_url'),
            })

            #Verificamos si tiene atributos y de ser asi creamos los faltantes, asi como cada una de las variables de esos atributos
            if product['attributes']:

                index = 0 # Flag para recorrer los valores de las variantes ya que vinen ordenados segun el orden de los atributos
                for attribute in product['attributes']:
                    #Buscamos si existe el atributo
                    attribute_odoo = self.env['product.attribute'].search([('name', '=', attribute['es'])], limit=1)
                    if not attribute_odoo:
                        #Creamos atributo
                        attribute_odoo = self.env['product.attribute'].create({
                            'name': attribute['es'],
                            'create_variant': 'always'
                        })
                    ids_vales = []
                    for variant in product['variants']:

                        value_attribute_odoo = self.env['product.attribute.value'].search([('name', '=', variant['values'][index]['es']),('attribute_id', '=', attribute_odoo.id)], limit=1)
                        if not value_attribute_odoo:
                            #Creamos valor
                            value_attribute_odoo = self.env['product.attribute.value'].create({
                                'name': variant['values'][index]['es'],
                                'attribute_id': attribute_odoo.id,
                            })
                        ids_vales.append(value_attribute_odoo.id)

                    index += 1
                    #Agregamos al product.template el atributo y variantes del mismo
                    #Verificamos si ya existe el atributo en el product.template
                    if not product_template_odoo.attribute_line_ids.filtered(lambda x: x.attribute_id.id == attribute_odoo.id):
                        product_template_odoo.write({
                            'attribute_line_ids': [(0, 0, {
                                'attribute_id': attribute_odoo.id,
                                'value_ids': [(6, 0, ids_vales)],
                            })]
                        })
                    else:
                        #Si existe el atributo, verificamos si existen los valores
                        attribute_line = product_template_odoo.attribute_line_ids.filtered(lambda x: x.attribute_id.id == attribute_odoo.id)
                        for value_id in ids_vales:
                            if not attribute_line.value_ids.filtered(lambda x: x.id == value_id):
                                attribute_line.write({
                                    'value_ids': [(4, value_id)]
                                })
            #Recorremos variantes
            for variant in product['variants']:

                #Creo una lista para lugo usarla para buscar el product.product que tenga los atributos y valores guardados
                atributos = []
                index = 0
                for value in variant['values']:
                    atributos.append({
                        'atributo':product['attributes'][index]['es'], #Nombre del atributo
                        'valor':value['es'],
                    })
                    index += 1

                #Filtro de product_template_odoo.product_variant_ids el product.product que tenga los mismo atraibutos y valores
                product_variant_odoo = False
                for product_variant in product_template_odoo.product_variant_ids:
                    atributos_variant = []
                    for value in product_variant.product_template_attribute_value_ids:
                        atributos_variant.append({
                            'atributo':value.attribute_id.name, #Nombre del atributo
                            'valor':value.name,
                        })
                    if atributos == atributos_variant:
                        product_variant_odoo = product_variant
                        break

                if product_variant_odoo:
                    #Buscamos imagen la cual se encuentra en list images con el id que tenemos en variant['image_id']
                    url_imagen = False
                    for image in product['images']:
                        if image['id'] == variant['image_id']:
                            url_imagen = image['src']
                            break
                    #Obtenida la url converitmos la imagen a base64 y guardamos
                    if url_imagen:
                        response = requests.get(url_imagen)
                        if response.status_code == 200:
                            image_base64 = base64.b64encode(response.content)
                            product_variant_odoo.image_1920 = image_base64


                    #Verificamos si podemos usar el barcode
                    product_barcode_exist = self.env['product.product'].search([('barcode', '=', variant['barcode'])])
                    promo = float(variant['promotional_price']) if variant['promotional_price'] else 0
                    product_variant_odoo.write({
                        'list_price': float(variant['price']) if variant['price'] else 0,
                        'standard_price': float(variant['cost']) if variant['cost'] else 0,
                        'precio_promocional_tn': promo,
                        'alto_tn': float(variant['height']),
                        'ancho_tn': float(variant['width']),
                        'profundidad_tn': float(variant['depth']),
                        'peso_tn': float(variant['weight']),
                        'mpn_tn': variant['mpn'],
                        'rango_edad_tn': variant['age_group'],
                        'sexo_tn': variant['gender'],
                        'barcode': variant['barcode'] if not product_barcode_exist else False,
                        'default_code': variant['sku'],
                    })
                    self._tn_bind_variant(product_variant_odoo, variant['id'], promo_sent=promo)

    # --- Stock --------------------------------------------------------------------

    def _tn_get_net_available_qty(self, variant, location_ids):
        """Cantidad a mano menos reservada, calculada directamente sobre stock.quant.
        Si location_ids esta vacio, se restringe a ubicaciones internas de la compañia."""
        self.ensure_one()
        domain = [('product_id', '=', variant.id)]
        if location_ids:
            domain.append(('location_id', 'child_of', location_ids))
        else:
            domain += [
                ('location_id.usage', '=', 'internal'),
                ('location_id.company_id', 'in', (False, self.company_id.id)),
            ]
        quants = self.env['stock.quant'].sudo().search(domain)
        return sum(quants.mapped('quantity')) - sum(quants.mapped('reserved_quantity'))

    def _tn_compute_variant_stock(self, variant, warehouse=False):
        """Calcula la cantidad a sincronizar con la tienda para una variante segun tn_config_stock.
        Si la tienda tiene tn_stock_location_ids configurado, se usa esa selección de ubicaciones
        para las 3 metricas, sin importar el almacen que dispare la sincronizacion.
        Si no, por almacen vinculado al centro de distribucion de la tienda."""
        self.ensure_one()

        if self.tn_stock_location_ids:
            location_ids = self.tn_stock_location_ids.ids
            if self.tn_config_stock == 'available':
                stock_variant = self._tn_get_net_available_qty(variant, location_ids)
            else:
                # sudo() porque las ubicaciones seleccionadas pueden pertenecer a otra compañía
                # sin acceso directo para el usuario/cron que dispara la sincronizacion.
                variant_ctx = variant.sudo().with_context(location=location_ids)
                stock_variant = variant_ctx.qty_available if self.tn_config_stock == 'stock' else variant_ctx.virtual_available
        else:
            target_warehouse = warehouse or self.location_ids.warehouse_id[:1]
            if self.tn_config_stock == 'available':
                location_ids = target_warehouse.view_location_id.ids if target_warehouse else []
                stock_variant = self._tn_get_net_available_qty(variant, location_ids)
            else:
                # Desde Odoo 17 la clave de contexto es warehouse_id: con 'warehouse' se
                # ignoraba y se publicaba el stock de todos los almacenes.
                variant_ctx = variant.sudo().with_context(warehouse_id=target_warehouse.ids) if target_warehouse else variant
                stock_variant = variant_ctx.qty_available if self.tn_config_stock == 'stock' else variant_ctx.virtual_available

        if stock_variant < 0:
            stock_variant = 0
        return int(stock_variant)

    def _tn_check_locations(self):
        self.ensure_one()
        if not self.location_ids.filtered('warehouse_id'):
            raise ValidationError(_(
                'La tienda %s no tiene centros de distribución vinculados a un almacén. '
                'Usá "Sincronizar Almacenes de TN en Odoo".') % self.name)

    # --- Precios ------------------------------------------------------------------

    def _tn_get_variant_price(self, variant):
        """Precio de la variante para la tienda. Se consulta la lista con la variante (no con
        la plantilla) para que apliquen las reglas por variante en plantillas con varias variantes."""
        self.ensure_one()
        if self.tn_pricelist_id:
            price_tn = self.tn_pricelist_id._get_product_price(variant, quantity=1)
        else:
            price_tn = variant.lst_price
        if self.tn_type_tax == 'not_included':
            price_tn = variant.taxes_id._filter_taxes_by_company(self.company_id).compute_all(price_tn)['total_included']
        if price_tn <= TN_MIN_VALID_PRICE:
            # Sin precio cargado (precio de venta 1 y sin regla en la lista TN): no se publica
            # a $1, se manda un precio que no se puede comprar hasta que carguen el real.
            _logger.warning('[TN] %s sin precio (%s): se envía %s', variant.display_name, price_tn,
                            TN_PLACEHOLDER_PRICE)
            price_tn = TN_PLACEHOLDER_PRICE
        return price_tn

    def _tn_promo_by_variant(self, variants):
        """Precio promocional de cada variante para esta tienda: {variant_id: promo}.

        Si la lista de precios de la tienda tiene regla de precio fijo para la variante (o
        para la plantilla), manda el precio promocional de la regla: asi cada tienda puede
        tener su propia promo. Si no hay regla, el precio promocional de la variante."""
        self.ensure_one()
        result = {variant.id: variant.precio_promocional_tn or 0.0 for variant in variants}
        if not self.tn_pricelist_id or not variants:
            return result
        Item = self.env['product.pricelist.item'].sudo()
        domain = Item._tn_promo_rule_domain(self.tn_pricelist_id)
        by_template = {}
        for item in Item.search(domain + [
            ('applied_on', '=', '1_product'),
            ('product_tmpl_id', 'in', variants.product_tmpl_id.ids),
        ], order='id'):
            by_template.setdefault(item.product_tmpl_id.id, item.tn_promotional_price)
        by_variant = {}
        for item in Item.search(domain + [
            ('applied_on', '=', '0_product_variant'),
            ('product_id', 'in', variants.ids),
        ], order='id'):
            by_variant.setdefault(item.product_id.id, item.tn_promotional_price)
        for variant in variants:
            if variant.id in by_variant:
                result[variant.id] = by_variant[variant.id] or 0.0
            elif variant.product_tmpl_id.id in by_template:
                result[variant.id] = by_template[variant.product_tmpl_id.id] or 0.0
        return result

    def _tn_get_variant_promotional_price(self, variant, promo_map=None):
        """Precio promocional para TN. Sin promo se manda "": TN ignora null y deja la promo anterior."""
        promo_map = promo_map if promo_map is not None else self._tn_promo_by_variant(variant)
        return promo_map.get(variant.id) or ''

    # Metodo de actualizacion desde Odoo a TN
    def update_product_tn(self, products):
        self.ensure_one()
        self._tn_check_locations()
        headers = self.get_headers_tn()
        for product in products:
            binding = product._tn_binding(self)
            if not binding.id_tn:
                continue
            # Agrupado: el producto de TN es compartido con otros productos Odoo, así que nombre, descripción,
            # categorías, publicación y envío gratis se manejan en TN; solo se mandan los datos de sus variantes
            grouped = binding.tn_grouped
            url = self._tn_url("/products/%s" % binding.id_tn)
            data = {
                "categories" : binding.category_ids.mapped('tn_id') if self.update_product_tn_categories else None,
                "published": binding.published if self.update_product_tn_published else None,
                "free_shipping": binding.free_shipping if self.update_product_tn_free_shipping else None,
                "description": product.description_sale if self.update_product_tn_description else None,
                "name": product.name if self.update_product_tn_name else None,
            }
            # Eliminar claves con valor None segun confirguracion de la tienda
            data = {k: v for k, v in data.items() if v is not None}

            response = requests.put(url, headers=headers, json=data) if not grouped else None
            if response is not None and response.status_code != 200:
                raise ValidationError('Error al actualizar producto %s%s en Tienda Nube: %s' % (product.id, product.name, response.text))
            variants = self._tn_bound_variants(product)
            promo_map = self._tn_promo_by_variant(variants)
            for variant in variants:
                variant_binding = variant._tn_variant_binding(self)
                url = self._tn_url("/products/%s/variants/%s" % (binding.id_tn, variant_binding.variant_id_tn))

                price_tn = self._tn_get_variant_price(variant)
                # No se sincroniza el stock si esta pausado a nivel tienda o a nivel producto
                stock_paused = self.tn_pausar_stock_tn or variant.tn_pausar_stock_producto
                stock_variant = self._tn_compute_variant_stock(variant) if not stock_paused else None
                data = {
                    "weight": variant.peso_tn if self.update_product_tn_dimensions else None,
                    "width": variant.ancho_tn if self.update_product_tn_dimensions else None,
                    "height": variant.alto_tn if self.update_product_tn_dimensions else None,
                    "depth": variant.profundidad_tn if self.update_product_tn_dimensions else None,
                    "sku": variant.default_code if self.update_product_tn_sku else None,
                    "barcode": variant.barcode,
                    "mpn": variant.mpn_tn if self.update_product_tn_mpn else None,
                    "age_group": variant.rango_edad_tn if variant.rango_edad_tn and self.update_product_tn_age_group else None,
                    "gender": variant.sexo_tn if variant.sexo_tn and self.update_product_tn_gender else None,
                    "cost": variant.standard_price if variant.standard_price > 0 and self.update_product_tn_cost else None,
                    "description": variant.product_tmpl_id.description_sale if self.update_product_tn_description and not grouped else None,
                    "published": binding.published if self.update_product_tn_published and not grouped else None,
                    "free_shipping": binding.free_shipping if self.update_product_tn_free_shipping and not grouped else None,
                    "price": price_tn,
                    "stock": stock_variant,
                }
                # Eliminar claves con valor None segun confirguracion de la tienda
                data = {k: v for k, v in data.items() if v is not None}
                # La promo se agrega despues del filtro: None debe viajar como null para quitarla en TN
                if self.update_product_tn_promotional_price:
                    data["promotional_price"] = self._tn_get_variant_promotional_price(variant, promo_map)
                response = requests.put(url, headers=headers, json=data)
                if response.status_code != 200:
                    raise ValidationError('Error al actualizar stock de Tienda Nube: %s' % response.text)
                if 'promotional_price' in data:
                    variant_binding._tn_mark_promo_sent(promo_map)
            # Hacemos un commit y procedemos a actulizar stock por centro de distribucion
            self.env.cr.commit()
            self.update_product_stock_tn(product)

    def _tn_send_stock_price_batches(self, url, headers, batches, kind, label):
        """Manda los lotes a PATCH /products/stock-price. Un lote rechazado no corta los demás.

        En la corrida masiva (cron, tn_full_sync) los errores quedan en la revisión y en el log del
        servidor: no se levanta una excepción porque desharía la revisión. En el resto se informan al
        usuario al final."""
        errors = []
        for batch in batches:
            error = None
            try:
                response = requests.patch(url, headers=headers, json=batch)
                if response.status_code != 200:
                    error = '%s %s' % (response.status_code, response.text[:500])
            except requests.RequestException as e:
                error = str(e)
            if error is not None:
                errors.append('Productos TN %s: %s' % (', '.join(str(p['id']) for p in batch), error))
        self._tn_review_sync_result(kind, label, errors, len(batches))
        if not errors:
            return
        message = _('%s: error al actualizar en Tienda Nube (%s de %s lotes):\n%s') % (
            label, len(errors), len(batches), '\n'.join(errors))
        if self.env.context.get('tn_full_sync'):
            _logger.error('[TN] %s', message)
            return
        raise ValidationError(message)

    def _tn_review_sync_result(self, kind, label, errors, total):
        """Revisión de la sincronización masiva (cron): se abre si falló algún lote y se cierra sola en
        la próxima corrida completa sin errores."""
        if not self.env.context.get('tn_full_sync'):
            return
        Review = self.env['tn.review']
        key = 'sync:%s:%s' % (kind, self.id)
        if errors:
            Review._tn_raise(
                key, _('%s: Tienda Nube rechazó %s de %s envíos') % (label, len(errors), total),
                _('La última sincronización de %s a Tienda Nube tuvo errores; los productos de esos '
                  'envíos no se actualizaron. Se cierra sola cuando una corrida termina sin errores.\n\n%s')
                % (label.lower(), '\n'.join(errors)),
                review_type='sync', level='error', record=self, store=self)
        else:
            Review._tn_resolve(key)

    @api.model
    def _tn_merge_products_payload(self, data_products):
        """Une en una sola entrada los productos con el mismo ID de TN (productos Odoo agrupados en un
        mismo producto de TN), para no mandar el mismo producto dos veces en un PATCH.
        Descarta variantes repetidas (misma variante y mismas ubicaciones): el cron de stock pasa
        variantes y cada una trae a todas las de su producto."""
        merged = {}
        seen = set()
        for item in data_products:
            entry = merged.setdefault(item['id'], {'id': item['id'], 'variants': []})
            for variant in item['variants']:
                key = (item['id'], variant['id'], tuple(sorted(
                    str(level.get('location_id')) for level in variant.get('inventory_levels') or [])))
                if key in seen:
                    continue
                seen.add(key)
                entry['variants'].append(variant)
        return list(merged.values())

    # Dividir en lotes de hasta max_variants variantes
    def _split_batches(self, products, max_variants):
        """Arma lotes de hasta max_variants variantes. Un producto con más variantes que el máximo se
        reparte en varias entradas (cada una en su lote), porque TN rechaza el PATCH entero con
        'Too many variants sent for update'."""
        batches = []
        current_batch = []
        current_variants_count = 0

        for product in products:
            variants = product["variants"]
            chunks = [variants[i:i + max_variants] for i in range(0, len(variants), max_variants)] or [[]]
            for chunk in chunks:
                if current_batch and current_variants_count + len(chunk) > max_variants:
                    batches.append(current_batch)
                    current_batch = []
                    current_variants_count = 0
                current_batch.append(dict(product, variants=chunk))
                current_variants_count += len(chunk)

        if current_batch:
            batches.append(current_batch)

        return batches

    # Metodo de actualizacion de precio desde Odoo a TN
    def update_product_price_tn(self, products):
        self.ensure_one()
        # Contar total de variantes
        total_variants = 0
        for product in products:
            total_variants += len(self._tn_bound_variants(product))

        # Si tiene 5 o menos variantes el total de productos, usar ruta individual (PUT)
        if total_variants <= 5:
            self._update_product_price_tn_individual(products)
        else:
            # Si tiene más de 5, usar ruta batch (PATCH) para evitar un limit requests
            self._update_product_price_tn_batch(products)

    def _update_product_price_tn_individual(self, products):
        """Actualiza precios usando PUT individual por variante (para ≤ 5 variantes)"""
        headers = self.get_headers_tn()
        for product in products:
            binding = product._tn_binding(self)
            if not binding.id_tn:
                continue
            variants = self._tn_bound_variants(product)
            promo_map = self._tn_promo_by_variant(variants)
            for variant in variants:
                variant_binding = variant._tn_variant_binding(self)
                url = self._tn_url("/products/%s/variants/%s" % (binding.id_tn, variant_binding.variant_id_tn))

                price_tn = self._tn_get_variant_price(variant)
                data = {
                    "cost": variant.standard_price if variant.standard_price > 0 else None,
                    "price": price_tn,
                }
                if self.update_product_tn_promotional_price:
                    data["promotional_price"] = self._tn_get_variant_promotional_price(variant, promo_map)
                response = requests.put(url, headers=headers, json=data)
                if response.status_code != 200:
                    raise ValidationError('Error al actualizar precio de Tienda Nube: %s' % response.text)
                if 'promotional_price' in data:
                    variant_binding._tn_mark_promo_sent(promo_map)

    def _update_product_price_tn_batch(self, products):
        """Actualiza precios usando PATCH batch (para > 5 variantes)"""
        url = self._tn_url("/products/stock-price")
        headers = self.get_headers_tn()

        data_products = []

        for product in products:
            binding = product._tn_binding(self)
            if not binding.id_tn:
                continue
            data_variants = []
            for variant in self._tn_bound_variants(product):
                price_tn = self._tn_get_variant_price(variant)

                data_variants.append({
                    'id': int(variant._tn_variant_id(self)),
                    "price": price_tn,
                })

            if data_variants:
                data_products.append({
                    'id': int(binding.id_tn),
                    'variants': data_variants
                })

        # Dividir en lotes de hasta 40 variantes
        batches = self._split_batches(self._tn_merge_products_payload(data_products), 40)

        self._tn_send_stock_price_batches(url, headers, batches, 'price', _('Precios'))

        # PATCH /products/stock-price no acepta promotional_price: la promo se envia por producto
        # con PATCH /products/{id}/variants, que solo actualiza las variantes enviadas (no crea ni borra).
        if self.update_product_tn_promotional_price:
            self._update_product_promotional_price_tn_batch(products)

    def _update_product_promotional_price_tn_batch(self, products, chunk_size=50, max_retries=4):
        """Envia la promo por producto con PATCH /products/{id}/variants (stock-price no la acepta).

        Solo viajan las variantes cuya promo cambio desde el ultimo envio a esta tienda
        (promotional_price_sent del vinculo). Asi:
        - quien no usa la promo en Odoo no genera ningun request extra ni pisa las promos que
          carga directamente en el admin de Tienda Nube;
        - el cron diario de precios no hace un request por producto para todo el catalogo.
        Un error en un producto queda en el log y no corta el resto."""
        headers = self.get_headers_tn()
        for product in products:
            binding = product._tn_binding(self)
            if not binding.id_tn:
                continue
            variants = self._tn_bound_variants(product)
            promo_map = self._tn_promo_by_variant(variants)
            pending = binding.variant_binding_ids.filtered(
                lambda vb: vb.product_id in variants and vb._tn_promo_pending(promo_map))
            if not pending:
                continue
            url = self._tn_url("/products/%s/variants" % binding.id_tn)
            for start in range(0, len(pending), chunk_size):
                chunk = pending[start:start + chunk_size]
                data_variants = [{
                    'id': int(vb.variant_id_tn),
                    'promotional_price': self._tn_get_variant_promotional_price(vb.product_id, promo_map),
                } for vb in chunk]
                for attempt in range(max_retries + 1):
                    response = requests.patch(url, headers=headers, json=data_variants)
                    if response.status_code != 429 or attempt == max_retries:
                        break
                    # Rate limit de TN: esperamos y reintentamos
                    time.sleep(2 ** attempt)
                if response.status_code == 200:
                    chunk._tn_mark_promo_sent(promo_map)
                else:
                    _logger.warning('[TN] Error al actualizar precio promocional de %s en %s: %s',
                                    product.display_name, self.name, response.text)
                    self._tn_log(
                        'Error al actualizar precio promocional en Tienda Nube',
                        'Producto %s' % product.display_name,
                        'product.template',
                        product.id,
                        'error',
                        response.text,
                    )

    #Actualizamos stock de productos en TN con PATCH /products/stock-price
    def update_product_stock_tn(self, products, locations=None):
        """Sincroniza el stock de las variantes vinculadas a esta tienda.

        locations: tn.store.location a actualizar (por defecto todos los centros de
        distribucion de la tienda)."""
        self.ensure_one()
        # Si la sincronizacion de stock esta pausada a nivel tienda, no hacemos nada
        if self.tn_pausar_stock_tn:
            return
        self._tn_check_locations()
        locations = (locations if locations is not None else self.location_ids).filtered('warehouse_id')
        if not locations:
            return

        url = self._tn_url("/products/stock-price")
        headers = self.get_headers_tn()

        # Preparar datos de productos
        data_products = []

        for product in products:
            binding = product._tn_binding(self)
            if not binding.id_tn:
                continue
            data_variants = []
            for variant in self._tn_bound_variants(product).filtered(lambda x: not x.tn_pausar_stock_producto):
                variant_id_tn = int(variant._tn_variant_id(self))
                for location in locations:
                    # Stock de la ubicacion para el producto (tn_stock_location_ids si esta
                    # configurado, sino el almacen vinculado a este centro de distribucion de TN)
                    if not variant.stock_ilimitado_tn:
                        stock_variant = self._tn_compute_variant_stock(variant, warehouse=location.warehouse_id)
                    else:
                        stock_variant = ""
                    data_variants.append({
                        'id': variant_id_tn,
                        "inventory_levels": [{
                            "location_id": location.location_id_tn,
                            "stock": stock_variant,
                        }]
                    })

            if not data_variants:
                continue
            data_products.append({
                'id': int(binding.id_tn),
                'variants': data_variants
            })

        if not data_products:
            return
        batches = self._split_batches(self._tn_merge_products_payload(data_products), 40)

        self._tn_send_stock_price_batches(url, headers, batches, 'stock', _('Stock'))

    # --- Categorias ---------------------------------------------------------------

    # Obtnenemos todas las categorias de Tienda Nube GET /categories
    def get_all_categories_tn(self):
        self.ensure_one()
        url = self._tn_url("/categories")
        headers = self.get_headers_tn()
        response = requests.get(url, headers=headers)
        if response.status_code == 200:
            data = response.json()
            Category = self.env['category.tn'].sudo()
            # Segun respuesta crearmos categorias en nuestro modelo category.tn
            for category in data:
                category_odoo = self._tn_find_categories([category['id']])[:1]
                parent = False
                # Verificamos si tiene categoria padre, de tener verificamos si existe
                if category['parent'] != 0:
                    parent_category_odoo = self._tn_find_categories([category['parent']])[:1]
                    if parent_category_odoo:
                        parent = parent_category_odoo.id

                if not category_odoo:
                    Category.create({
                        'name': category['name']['es'],
                        'tn_id': category['id'],
                        'parent_id': parent,
                        'store_id': self.id,
                        'company_id': self.company_id.id,
                    })
                else:
                    category_odoo.write({
                        'name': category['name']['es'],
                        'parent_id': parent,
                    })
            return data
        else:
            raise ValidationError('Error al obtener categorias de Tienda Nube: %s' % response.text)

    # --- Alta de productos en TN --------------------------------------------------

    # Metodo para crear el producto en TN POST /products
    def create_product_tn(self, product):
        self.ensure_one()
        self._tn_check_locations()
        headers = self.get_headers_tn()
        binding = self._tn_bind_template(product)
        if binding.id_tn:
            raise ValidationError(_('El producto %s ya está publicado en la tienda %s.') % (product.display_name, self.name))
        url = self._tn_url("/products")

        # Obtenemos url de Odoo desde los parametros de sistema
        url_odoo = self.env['ir.config_parameter'].sudo().get_param('web.base.url')
        images = []
        send_images = self.update_product_tn_images
        if send_images and product.contemplar_imagen_variantes_tn:
            cant_images = 1 # Contador de imagenes, como maximo se pueden subir 9 imagenes a TN
            for variant in product.product_variant_ids:
                if variant.image_1920:
                    images.append({
                        "src": url_odoo + '/ati_tn_product_template_ids/' + str(variant.id),
                    })
                cant_images += 1
                if cant_images == 9:
                    break
        elif send_images:
            images.append({
                "src": url_odoo + '/ati_tn_product_template_ids/' + str(product.product_variant_ids[0].id),
            })

        #Agregamos imagenes de galeria si existen
        for image_galery in (product.product_template_image_tn_ids if send_images else []):
            images.append({
                "src": url_odoo + '/ati_tn_product_template_galery_ids/' + str(image_galery.id),
            })

        categorias = binding.category_ids.mapped('tn_id')
        variants = []
        attributes = []
        for attribute in product.attribute_line_ids:
            for value in attribute.value_ids:
                if attribute.attribute_id.name in attributes:
                    continue
                attributes.append(attribute.attribute_id.name)
        promo_map = self._tn_promo_by_variant(product.product_variant_ids)
        for variant in product.product_variant_ids:
            if not variant.barcode:
                # Si no tiene codigo de barras le asginamos un EAN-13 temporal verificando que ningun otro producto lo tenga
                temp_barcode = random.randint(2000000000000, 2999999999999)
                while self.env['product.product'].search([('barcode', '=', str(temp_barcode))]):
                    temp_barcode = random.randint(2000000000000, 2999999999999)
                variant.barcode = str(temp_barcode)
            values = []
            for value in variant.product_template_attribute_value_ids:
                values.append(value.name)
            price_tn = self._tn_get_variant_price(variant)
            stock_variant = self._tn_compute_variant_stock(variant)
            variants.append({
                "values": values,
                "price": price_tn,
                "promotional_price": self._tn_get_variant_promotional_price(variant, promo_map) or None,
                "weight": variant.peso_tn,
                "width": variant.ancho_tn,
                "height": variant.alto_tn,
                "depth": variant.profundidad_tn,
                "sku": variant.default_code,
                "barcode": variant.barcode,
                "mpn": variant.mpn_tn,
                "age_group": variant.rango_edad_tn if variant.rango_edad_tn else None,
                "gender": variant.sexo_tn if variant.sexo_tn else None,
                "cost": variant.standard_price if variant.standard_price > 0 else None,
                "stock_management": True,
                "stock": stock_variant,
            })
        data = {
            "name": product.name,
            "description": product.description_sale,
            "variants": variants,
            "published": binding.published,
            "free_shipping": binding.free_shipping,
            "categories": categorias,
            "attributes": attributes,
            "images": images,
        }
        response = requests.post(url, headers=headers, json=data)
        if response.status_code == 201:
            data = response.json()
            binding.write({'id_tn': str(data['id']), 'canonical_url': data.get('canonical_url')})
            #asignamos el id de Tienda Nube a cada variante
            # Variable position para utilizar como bandera e identificar la posicion de las imagenes en el arreglo image devuelto
            position = 0
            for v in data['variants']:
                variant = product.product_variant_ids.filtered(lambda x: x.barcode.replace(' ', '') == v['barcode'])
                for matched in variant:
                    self._tn_bind_variant(matched, v['id'], promo_sent=promo_map.get(matched.id) or 0.0)
                # Si se contemplan imagenes por variantes, asignamos la imagen correspondiente a la variante
                if product.contemplar_imagen_variantes_tn and 'images' in data and len(data['images']) > 0:
                    #Modificamos la imagenes de la variante en tienda nube
                    url_put_image = self._tn_url("/products/%s/variants/%s" % (v['product_id'], v['id']))
                    data_variant_image = {
                        "image_id": data['images'][position]['id'],
                    }
                    requests.put(url_put_image, headers=headers, json=data_variant_image)
                position += 1
                # [images] siempre trae como maximo 8 imagenes, por lo que si hay mas variantes no se asignan imagenes y debemos hacer un break para evitar un "list index out of range"
                if position >= 8:
                    break

        else:
            raise ValidationError('Error al crear producto en Tienda Nube: %s' % response.text)
        # Hacemos un commit y procedemos a actulizar stock por centro de distribucion
        self.env.cr.commit()
        self.update_product_stock_tn(product)

    # --- Webhooks, cupones, ordenes -----------------------------------------------

    # Metodo para obtener webooks de Tienda Nube
    def get_webhooks_tn(self):
        self.ensure_one()
        url = self._tn_url("/webhooks")
        headers = self.get_headers_tn()
        response = requests.get(url, headers=headers)
        if response.status_code == 200:
            data = response.json()
            Webhook = self.env['webhook.tn'].sudo()
            # Segun respuesta crearmos webhooks en nuestro modelo webhook.tn
            for webhook in data:
                webhook_odoo = Webhook.search([('store_id', '=', self.id), ('id_webhook_tn', '=', webhook['id'])])
                vals = {
                    'url': webhook['url'],
                    'event': webhook['event'],
                    'created_at_tn': datetime.datetime.strptime(webhook['created_at'], '%Y-%m-%dT%H:%M:%S%z').replace(tzinfo=None),
                    'updated_at_tn': datetime.datetime.strptime(webhook['updated_at'], '%Y-%m-%dT%H:%M:%S%z').replace(tzinfo=None),
                }
                if not webhook_odoo:
                    Webhook.create(dict(
                        vals, name=webhook['event'], id_webhook_tn=webhook['id'],
                        store_id=self.id, company_id=self.company_id.id))
                else:
                    webhook_odoo.write(vals)
        else:
            raise ValidationError('Error al obtener webhooks de Tienda Nube: %s' % response.text)

    # Metodo para obtener cupones de Tienda Nube
    def get_all_coupon_tn(self):
        self.ensure_one()
        url = self._tn_url("/coupons")
        headers = self.get_headers_tn()
        response = requests.get(url, headers=headers)
        if response.status_code == 200:
            data = response.json()
            # Segun respuesta crearmos cupones en nuestro modelo coupon.tn
            for coupon in data:
                coupon_odoo = self.env['coupon.tn']._tn_create_or_update_from_tn(self, coupon)
                # Creamos log de TN
                self._tn_log(
                    name='Cupon creado/actualizado en Odoo desde TN con id %s' % coupon['id'],
                    message=coupon,
                    model='coupon.tn',
                    model_id=coupon_odoo.id,
                    level='success',
                )

    # Metodo para traer ordenes de Tienda Nube a Odoo
    def get_all_orders_tn(self):
        self.ensure_one()
        url = self._tn_url("/orders?fields=id")
        headers = self.get_headers_tn()
        response = requests.get(url, headers=headers)
        if response.status_code == 200:
            data = response.json()
            # Segun respuesta crearmos ordenes en nuestro modelo sale.order
            for order in data:
                self.env['sale.order']._tn_import_order(order['id'], self)
        else:
            # Creamos log de TN
            self._tn_log(
                name='Error al obtener ordenes de Tienda Nube',
                message='Error desde la tienda %s' % self.name,
                model='tn.store',
                model_id=self.id,
                level='error',
                error_tn=response.text,
            )
            raise ValidationError('Error al obtener ordenes de Tienda Nube: %s' % response.text)

    # Metodo para traer ordenes de Tienda Nube a Odoo filtradas por rango de fechas
    def get_orders_by_date_tn(self, date_from, date_to):
        self.ensure_one()
        headers = self.get_headers_tn()
        date_from_str = str(date_from) + 'T00:00:00'
        date_to_str = str(date_to) + 'T23:59:59'
        page = 1
        while True:
            url = self._tn_url(
                "/orders?fields=id&created_at_min=%s&created_at_max=%s&page=%s&per_page=200"
                % (date_from_str, date_to_str, page))
            response = requests.get(url, headers=headers)
            if response.status_code == 200:
                data = response.json()
                if not data:
                    break
                for order in data:
                    self.env['sale.order']._tn_import_order(order['id'], self)
                if len(data) < 200:
                    break
                page += 1
            elif response.status_code == 404:
                break
            else:
                self._tn_log(
                    name='Error al obtener órdenes por fecha de Tienda Nube',
                    message='Rango: %s - %s' % (date_from_str, date_to_str),
                    model='tn.store',
                    model_id=self.id,
                    level='error',
                    error_tn=response.text,
                )
                raise ValidationError('Error al obtener órdenes de Tienda Nube: %s' % response.text)

    # --- Crons --------------------------------------------------------------------

    @api.model
    def _tn_cron_stores(self):
        """Tiendas activas con credenciales, o ninguna si la base esta neutralizada."""
        if self._tn_sync_disabled():
            return self.browse()
        return self.sudo().search([('tiendanube_id', '!=', False)]).filtered('tiendanube_access_token')

    @api.model
    def cron_sync_orders_today_tn(self):
        """Trae las ordenes del dia actual de todas las tiendas configuradas."""
        today = fields.Date.context_today(self)
        for store in self._tn_cron_stores():
            store.get_orders_by_date_tn(today, today)

    @api.model
    def cron_update_stock_tn(self):
        """Sincroniza el stock de las tiendas que no lo hacen en tiempo real."""
        for store in self._tn_cron_stores():
            if store.tn_pausar_stock_tn or store.tn_config_stock_realtime:
                continue
            if not store.location_ids.filtered('warehouse_id'):
                continue
            templates = self.env['product.template'].search([('tn_binding_ids.store_id', '=', store.id)])
            store.with_context(tn_full_sync=True).update_product_stock_tn(templates)

    @api.model
    def cron_update_product_price_tn(self):
        """Actualiza los precios de las tiendas que lo tienen habilitado."""
        for store in self._tn_cron_stores():
            if not store.tn_config_update_product_price_cron:
                continue
            templates = self.env['product.template'].search([
                ('tn_binding_ids.store_id', '=', store.id),
                ('tn_binding_ids.id_tn', '!=', False),
            ])
            if templates:
                store.with_context(tn_full_sync=True).update_product_price_tn(templates)

    # --- Conexion -----------------------------------------------------------------

    # Metodo para abrir el wizard de prueba de conexión
    def action_test_connection_tn(self):
        """Abre un wizard que prueba la conexión con Tienda Nube"""
        self.ensure_one()
        result = self.test_connection_tn()

        # Crear el registro del wizard con el resultado
        wizard = self.env['test.connection.tn.wizard'].create({
            'success': result['success'],
            'message': result['message'],
        })

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'test.connection.tn.wizard',
            'view_mode': 'form',
            'res_id': wizard.id,
            'target': 'new',
        }

    # Metodo para probar la conexión con Tienda Nube
    def test_connection_tn(self):
        """Prueba la conexión con la API de Tienda Nube y retorna el resultado"""
        self.ensure_one()
        try:
            if not self.tiendanube_id:
                message = 'ID de Tienda Nube no configurado'
                _logger.warning(message)
                return {
                    'success': False,
                    'message': message,
                }

            headers = self.get_headers_tn()
            _logger.info('Probando conexión con Tienda Nube para la tienda %s (ID: %s)', self.name, self.tiendanube_id)

            # Intentamos obtener las categorías como prueba
            response = requests.get(self._tn_url("/categories"), headers=headers, timeout=10)

            if response.status_code == 200:
                _logger.info('Conexión exitosa con Tienda Nube para la tienda %s', self.name)
                return {
                    'success': True,
                    'message': 'Conexión exitosa con Tienda Nube API',
                }
            elif response.status_code == 401:
                message = 'Token de acceso inválido o expirado. Respuesta: %s' % response.text
                _logger.error(message)
                return {
                    'success': False,
                    'message': message,
                }
            elif response.status_code == 404:
                message = 'ID de Tienda Nube no válido (404). Respuesta: %s' % response.text
                _logger.error(message)
                return {
                    'success': False,
                    'message': message,
                }
            else:
                message = 'Error en la conexión (HTTP %s). Respuesta: %s' % (response.status_code, response.text)
                _logger.error(message)
                return {
                    'success': False,
                    'message': message,
                }
        except requests.exceptions.Timeout:
            message = 'La conexión a Tienda Nube tardó demasiado (timeout)'
            _logger.error(message)
            return {
                'success': False,
                'message': message,
            }
        except requests.exceptions.ConnectionError as e:
            message = 'Error de conexión a Tienda Nube: %s' % str(e)
            _logger.error(message)
            return {
                'success': False,
                'message': message,
            }
        except ValidationError as e:
            _logger.error('Error de validación en prueba de conexión: %s', str(e))
            return {
                'success': False,
                'message': str(e),
            }
        except Exception as e:
            message = 'Error inesperado: %s' % str(e)
            _logger.error(message)
            return {
                'success': False,
                'message': message,
            }

    # Metodo para traer Almacenes y Ubicaciones de Tienda Nube a Odoo
    def get_location_tn(self):
        self.ensure_one()
        headers = self.get_headers_tn()
        response = requests.get(self._tn_url("/locations"), headers=headers)
        if response.status_code == 200:
            return response.json()
        return False


class TnStoreLocation(models.Model):
    """Centro de distribucion de una tienda TN y el almacen de Odoo que lo abastece.
    Reemplaza a stock.warehouse.location_id_tn, que no admitia mas de una tienda."""
    _name = "tn.store.location"
    _description = "Centro de distribución de Tienda Nube"
    _order = "store_id, id"

    _store_location_uniq = models.Constraint(
        'unique(store_id, location_id_tn)',
        'El centro de distribución ya está vinculado en esta tienda.')

    store_id = fields.Many2one('tn.store', string='Tienda', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='store_id.company_id', store=True)
    name = fields.Char('Centro de distribución')
    location_id_tn = fields.Char('ID en Tienda Nube', required=True)
    warehouse_id = fields.Many2one('stock.warehouse', string='Almacén', ondelete='cascade', index=True)
