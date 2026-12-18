import logging
import requests
import base64
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

class TiendaNubeProductTemplateInherit(models.Model):
    _inherit = "product.template"

    tn_binding_ids = fields.One2many(
        'tn.product.binding', 'product_tmpl_id', string='Tiendas de Tienda Nube',
        help="Tiendas de Tienda Nube en las que está (o se va a crear) el producto, con la "
             "publicación, el envío gratis y las categorías de cada una.")
    tn_grouped = fields.Boolean(
        'Agrupado en Tienda Nube', compute='_compute_tn_grouped', search='_search_tn_grouped',
        help="Este producto comparte el producto de Tienda Nube con otros productos de Odoo (en alguna tienda): "
             "en Tienda Nube son variantes de un mismo producto principal. Ahí se sincronizan el stock y el precio "
             "de sus variantes; nombre, descripción, categorías, imágenes y publicación se manejan en Tienda Nube.")
    tn_store_count = fields.Integer('Tiendas TN', compute='_compute_tn_store_count')
    #Campos de variables
    stock_ilimitado_tn = fields.Boolean('Stock Ilimitado en Tienda Nube', help="Stock Ilimitado en Tienda Nube", compute='_compute_stock_ilimitado_tn', inverse='_set_stock_ilimitado_tn')
    tn_pausar_stock_producto = fields.Boolean('Pausar sincronización de stock', help="Si esta activo este producto no sincroniza su stock con Tienda Nube (el resto de los datos del producto sigue sincronizando con normalidad)", compute='_compute_tn_pausar_stock_producto', inverse='_set_tn_pausar_stock_producto')
    precio_promocional_tn = fields.Float('Precio Promocional Tienda Nube', help="Precio promocional de Tienda Nube", compute='_compute_precio_promocional_tn', inverse='_set_precio_promocional_tn')
    #Dimensiones TN
    alto_tn = fields.Float('Alto en CM', help="Alto en Tienda Nube", compute='_compute_alto_tn', inverse='_set_alto_tn')
    ancho_tn = fields.Float('Ancho en CM', help="Ancho en Tienda Nube", compute='_compute_ancho_tn', inverse='_set_ancho_tn')
    profundidad_tn = fields.Float('Profundidad en CM', help="Profundidad en Tienda Nube", compute='_compute_profundidad_tn', inverse='_set_profundidad_tn')
    peso_tn = fields.Float('Peso en Kg', help="Peso en Tienda Nube", compute='_compute_peso_tn', inverse='_set_peso_tn')
    #Instagram y Google Shopping
    mpn_tn = fields.Char('MPN', help="MPN (Número de pieza del fabricante) en Tienda Nube", compute='_compute_mpn_tn', inverse='_set_mpn_tn')
    rango_edad_tn = fields.Selection([
        ('newborn', '0-3 Meses'),
        ('infant', '3-12 Meses'),
        ('toddler', '1-5 Años'),
        ('kids', '5-13 Años'),
        ('adult', 'Adulto'),
    ], string='Rango de Edad', help="Rango de Edad en Tienda Nube", compute='_compute_rango_edad_tn', inverse='_set_rango_edad_tn')
    sexo_tn = fields.Selection([
        ('unisex', 'Unisex'),
        ('male', 'Masculino'),
        ('female', 'Femenino'),
    ], string='Sexo', help="Sexo en Tienda Nube", default='unisex', compute='_compute_sexo_tn', inverse='_set_sexo_tn')
    contemplar_imagen_variantes_tn = fields.Boolean('Contemplar imagen de variantes en Tienda Nube', help="Indica si se debe contemplar la imagen de las variantes al crear el producto o actualizar imagenes en Tienda Nube", default=True)
    product_template_image_tn_ids = fields.One2many('product.image.tn', 'product_tmpl_tn_id', 'Imagenes de Tienda Nube', help="Imagenes del producto en Tienda Nube", copy=True)
    # stock_ilimitado_tn
    @api.depends('product_variant_ids.stock_ilimitado_tn')
    def _compute_stock_ilimitado_tn(self):
        self.stock_ilimitado_tn = False
        for template in self:
            variant_count = len(template.product_variant_ids)
            if variant_count == 1:
                template.stock_ilimitado_tn = template.product_variant_ids.stock_ilimitado_tn
            elif variant_count == 0:
                archived_variants = template.with_context(active_test=False).product_variant_ids
                if len(archived_variants) == 1:
                    template.stock_ilimitado_tn = archived_variants.stock_ilimitado_tn
    def _set_stock_ilimitado_tn(self):
        variant_count = len(self.product_variant_ids)
        if variant_count == 1:
            self.product_variant_ids.stock_ilimitado_tn = self.stock_ilimitado_tn
        elif variant_count == 0:
            archived_variants = self.with_context(active_test=False).product_variant_ids
            if len(archived_variants) == 1:
                archived_variants.stock_ilimitado_tn = self.stock_ilimitado_tn
    # tn_pausar_stock_producto
    @api.depends('product_variant_ids.tn_pausar_stock_producto')
    def _compute_tn_pausar_stock_producto(self):
        self.tn_pausar_stock_producto = False
        for template in self:
            variant_count = len(template.product_variant_ids)
            if variant_count == 1:
                template.tn_pausar_stock_producto = template.product_variant_ids.tn_pausar_stock_producto
            elif variant_count == 0:
                archived_variants = template.with_context(active_test=False).product_variant_ids
                if len(archived_variants) == 1:
                    template.tn_pausar_stock_producto = archived_variants.tn_pausar_stock_producto
    def _set_tn_pausar_stock_producto(self):
        variant_count = len(self.product_variant_ids)
        if variant_count == 1:
            self.product_variant_ids.tn_pausar_stock_producto = self.tn_pausar_stock_producto
        elif variant_count == 0:
            archived_variants = self.with_context(active_test=False).product_variant_ids
            if len(archived_variants) == 1:
                archived_variants.tn_pausar_stock_producto = self.tn_pausar_stock_producto
    # precio_promocional_tn
    @api.depends('product_variant_ids.precio_promocional_tn')
    def _compute_precio_promocional_tn(self):
        self.precio_promocional_tn = False
        for template in self:
            variant_count = len(template.product_variant_ids)
            if variant_count == 1:
                template.precio_promocional_tn = template.product_variant_ids.precio_promocional_tn
            elif variant_count == 0:
                archived_variants = template.with_context(active_test=False).product_variant_ids
                if len(archived_variants) == 1:
                    template.precio_promocional_tn = archived_variants.precio_promocional_tn
    def _set_precio_promocional_tn(self):
        variant_count = len(self.product_variant_ids)
        if variant_count == 1:
            self.product_variant_ids.precio_promocional_tn = self.precio_promocional_tn
        elif variant_count == 0:
            archived_variants = self.with_context(active_test=False).product_variant_ids
            if len(archived_variants) == 1:
                archived_variants.precio_promocional_tn = self.precio_promocional_tn
    # sexo_tn
    @api.depends('product_variant_ids.sexo_tn')
    def _compute_sexo_tn(self):
        self.sexo_tn = False
        for template in self:
            variant_count = len(template.product_variant_ids)
            if variant_count == 1:
                template.sexo_tn = template.product_variant_ids.sexo_tn
            elif variant_count == 0:
                archived_variants = template.with_context(active_test=False).product_variant_ids
                if len(archived_variants) == 1:
                    template.sexo_tn = archived_variants.sexo_tn
    def _set_sexo_tn(self):
        variant_count = len(self.product_variant_ids)
        if variant_count == 1:
            self.product_variant_ids.sexo_tn = self.sexo_tn
        elif variant_count == 0:
            archived_variants = self.with_context(active_test=False).product_variant_ids
            if len(archived_variants) == 1:
                archived_variants.sexo_tn = self.sexo_tn
    # rango_edad_tn
    @api.depends('product_variant_ids.rango_edad_tn')
    def _compute_rango_edad_tn(self):
        self.rango_edad_tn = False
        for template in self:
            variant_count = len(template.product_variant_ids)
            if variant_count == 1:
                template.rango_edad_tn = template.product_variant_ids.rango_edad_tn
            elif variant_count == 0:
                archived_variants = template.with_context(active_test=False).product_variant_ids
                if len(archived_variants) == 1:
                    template.rango_edad_tn = archived_variants.rango_edad_tn
    def _set_rango_edad_tn(self):
        variant_count = len(self.product_variant_ids)
        if variant_count == 1:
            self.product_variant_ids.rango_edad_tn = self.rango_edad_tn
        elif variant_count == 0:
            archived_variants = self.with_context(active_test=False).product_variant_ids
            if len(archived_variants) == 1:
                archived_variants.rango_edad_tn = self.rango_edad_tn
    # mpn_tn
    @api.depends('product_variant_ids.mpn_tn')
    def _compute_mpn_tn(self):
        self.mpn_tn = False
        for template in self:
            variant_count = len(template.product_variant_ids)
            if variant_count == 1:
                template.mpn_tn = template.product_variant_ids.mpn_tn
            elif variant_count == 0:
                archived_variants = template.with_context(active_test=False).product_variant_ids
                if len(archived_variants) == 1:
                    template.mpn_tn = archived_variants.mpn_tn
    def _set_mpn_tn(self):
        variant_count = len(self.product_variant_ids)
        if variant_count == 1:
            self.product_variant_ids.mpn_tn = self.mpn_tn
        elif variant_count == 0:
            archived_variants = self.with_context(active_test=False).product_variant_ids
            if len(archived_variants) == 1:
                archived_variants.mpn_tn = self.mpn_tn
    # alto_tn
    @api.depends('product_variant_ids.alto_tn')
    def _compute_alto_tn(self):
        self.alto_tn = False
        for template in self:
            variant_count = len(template.product_variant_ids)
            if variant_count == 1:
                template.alto_tn = template.product_variant_ids.alto_tn
            elif variant_count == 0:
                archived_variants = template.with_context(active_test=False).product_variant_ids
                if len(archived_variants) == 1:
                    template.alto_tn = archived_variants.alto_tn
    def _set_alto_tn(self):
        variant_count = len(self.product_variant_ids)
        if variant_count == 1:
            self.product_variant_ids.alto_tn = self.alto_tn
        elif variant_count == 0:
            archived_variants = self.with_context(active_test=False).product_variant_ids
            if len(archived_variants) == 1:
                archived_variants.alto_tn = self.alto_tn
    #ancho_tn
    @api.depends('product_variant_ids.ancho_tn')
    def _compute_ancho_tn(self):
        self.ancho_tn = False
        for template in self:
            variant_count = len(template.product_variant_ids)
            if variant_count == 1:
                template.ancho_tn = template.product_variant_ids.ancho_tn
            elif variant_count == 0:
                archived_variants = template.with_context(active_test=False).product_variant_ids
                if len(archived_variants) == 1:
                    template.ancho_tn = archived_variants.ancho_tn
    def _set_ancho_tn(self):
        variant_count = len(self.product_variant_ids)
        if variant_count == 1:
            self.product_variant_ids.ancho_tn = self.ancho_tn
        elif variant_count == 0:
            archived_variants = self.with_context(active_test=False).product_variant_ids
            if len(archived_variants) == 1:
                archived_variants.ancho_tn = self.ancho_tn
    #profundidad_tn
    @api.depends('product_variant_ids.profundidad_tn')
    def _compute_profundidad_tn(self):
        self.profundidad_tn = False
        for template in self:
            variant_count = len(template.product_variant_ids)
            if variant_count == 1:
                template.profundidad_tn = template.product_variant_ids.profundidad_tn
            elif variant_count == 0:
                archived_variants = template.with_context(active_test=False).product_variant_ids
                if len(archived_variants) == 1:
                    template.profundidad_tn = archived_variants.profundidad_tn
    def _set_profundidad_tn(self):
        variant_count = len(self.product_variant_ids)
        if variant_count == 1:
            self.product_variant_ids.profundidad_tn = self.profundidad_tn
        elif variant_count == 0:
            archived_variants = self.with_context(active_test=False).product_variant_ids
            if len(archived_variants) == 1:
                archived_variants.profundidad_tn = self.profundidad_tn
    #peso_tn
    @api.depends('product_variant_ids.peso_tn')
    def _compute_peso_tn(self):
        self.peso_tn = False
        for template in self:
            variant_count = len(template.product_variant_ids)
            if variant_count == 1:
                template.peso_tn = template.product_variant_ids.peso_tn
            elif variant_count == 0:
                archived_variants = template.with_context(active_test=False).product_variant_ids
                if len(archived_variants) == 1:
                    template.peso_tn = archived_variants.peso_tn
    def _set_peso_tn(self):
        variant_count = len(self.product_variant_ids)
        if variant_count == 1:
            self.product_variant_ids.peso_tn = self.peso_tn
        elif variant_count == 0:
            archived_variants = self.with_context(active_test=False).product_variant_ids
            if len(archived_variants) == 1:
                archived_variants.peso_tn = self.peso_tn

    # Sobreescribimos unlink para que no se pueda borrar producto de descuento de Tienda Nube
    def unlink(self):
        product_discount_tn = self.env.ref('odoo_tienda_nube.product_discount_tn_product_template')
        product_shipping_tn = self.env.ref('odoo_tienda_nube.product_shipping_tn_product_template')
        for product in self:
            if product.id == product_discount_tn.id:
                raise ValidationError(_("No se puede borrar el producto de descuento de Tienda Nube"))
            if product.id == product_shipping_tn.id:
                raise ValidationError(_("No se puede borrar el producto de envío de Tienda Nube"))
        return super(TiendaNubeProductTemplateInherit, self).unlink()

    @api.depends('tn_binding_ids.id_tn')
    def _compute_tn_store_count(self):
        for template in self:
            template.tn_store_count = len(template.tn_binding_ids.filtered('id_tn'))

    def _compute_tn_grouped(self):
        for template in self:
            template.tn_grouped = any(template.sudo().tn_binding_ids.mapped('tn_grouped'))

    def _search_tn_grouped(self, operator, value):
        if operator not in ('=', '!='):
            raise NotImplementedError(_('Operación no soportada'))
        positive = (operator == '=') == bool(value)
        return [('tn_binding_ids', 'any' if positive else 'not any', [('tn_grouped', '=', True)])]

    @api.model
    def _tn_variant_vals_from_tn(self, variant):
        """Datos de una variante de TN que se copian a la variante Odoo en productos agrupados.
        No incluye el precio (en Odoo es por producto y manda la lista de precios de TN) ni imágenes."""
        def num(value):
            try:
                return float(value or 0)
            except (TypeError, ValueError):
                return 0.0
        return {
            'precio_promocional_tn': num(variant.get('promotional_price')),
            'alto_tn': num(variant.get('height')),
            'ancho_tn': num(variant.get('width')),
            'profundidad_tn': num(variant.get('depth')),
            'peso_tn': num(variant.get('weight')),
            'mpn_tn': variant.get('mpn'),
            'rango_edad_tn': variant.get('age_group'),
            'sexo_tn': variant.get('gender'),
        }

    @api.model
    def _tn_update_grouped_from_tn(self, store, product):
        """TN → Odoo para un producto de TN agrupado: solo actualiza las variantes Odoo ya vinculadas en esa
        tienda (por ID de variante). No toca nombre, descripción, categorías, atributos ni imágenes, ni crea variantes."""
        updated = self.env['product.product']
        for variant in product.get('variants') or []:
            odoo_variant = store._tn_find_variant(variant['id'])
            if not odoo_variant:
                continue
            odoo_variant.sudo().write(self._tn_variant_vals_from_tn(variant))
            promo = float(variant.get('promotional_price') or 0)
            store._tn_bind_variant(odoo_variant, variant['id'], promo_sent=promo)
            updated |= odoo_variant
        return updated

    def _tn_binding(self, store):
        """Vinculo de la plantilla con la tienda (vacio si no esta vinculada)."""
        self.ensure_one()
        return self.sudo().with_context(active_test=False).tn_binding_ids.filtered(
            lambda b: b.store_id == store)[:1]

    def _tn_bindings_to_create(self):
        """Vinculos sin ID de TN de los productos, para "Crear en Tienda Nube".

        Si un producto no tiene ninguna tienda cargada y su compañia tiene una sola, se
        agrega esa: con una sola tienda el boton funciona como antes, sin pasos extra."""
        Store = self.env['tn.store']
        bindings = self.env['tn.product.binding']
        for product in self:
            if not product.tn_binding_ids:
                stores = Store.search([('company_id', 'in', (product.company_id or self.env.company).ids)])
                if len(stores) != 1:
                    raise ValidationError(_(
                        "El producto %s no tiene tiendas cargadas. Agregá en la solapa Tienda Nube "
                        "las tiendas en las que se tiene que publicar.") % product.display_name)
                stores._tn_bind_template(product)
            bindings |= product.tn_binding_ids.filtered(lambda b: not b.id_tn)
        return bindings

    # Metodo de actualizacion de imagenes desde Odoo a TN
    def update_product_image_tn(self):
        grouped = self.tn_binding_ids.filtered(lambda b: b.id_tn and b.tn_grouped)
        if grouped and not (self.tn_binding_ids.filtered('id_tn') - grouped):
            raise ValidationError(_(
                "%s está agrupado en Tienda Nube con otros productos de Odoo: las imágenes se manejan en "
                "Tienda Nube.") % ', '.join(grouped.product_tmpl_id.mapped('display_name')))
        for binding in self.tn_binding_ids.filtered('id_tn') - grouped:
            binding.store_id.update_product_images_tn(binding.product_tmpl_id)

    # Metodo de actualizacion desde Odoo a TN
    def update_tn(self):
        for binding in self.tn_binding_ids.filtered('id_tn'):
            binding.store_id.update_product_tn(binding.product_tmpl_id)

    # Metodo de actualizacion de precio desde Odoo a TN
    def update_price_tn(self):
        bindings = self.tn_binding_ids.filtered('id_tn')
        for store in bindings.store_id:
            store.update_product_price_tn(bindings.filtered(lambda b: b.store_id == store).product_tmpl_id)

    # Metodo de actualizacion de stock desde Odoo a TN
    def update_stock_tn(self):
        bindings = self.tn_binding_ids.filtered('id_tn')
        for store in bindings.store_id:
            if not store.location_ids.filtered('warehouse_id'):
                continue
            store.update_product_stock_tn(bindings.filtered(lambda b: b.store_id == store).product_tmpl_id)

    # Metodo para crear el producto en las tiendas TN en las que todavia no esta
    def create_tn(self):
        for binding in self._tn_bindings_to_create():
            binding.store_id.create_product_tn(binding.product_tmpl_id)

    # Metodo para desvincular producto de Tienda Nube (de todas sus tiendas)
    def unlink_tn(self):
        self.sudo().tn_binding_ids.unlink()

    def _tn_context_store(self):
        """Tienda con la que se trabaja: la del contexto (webhooks, importaciones), si no la
        unica tienda vinculada del producto, si no la tienda por defecto de la compañia."""
        Store = self.env['tn.store'].sudo()
        if self.env.context.get('tn_store_id'):
            return Store.browse(self.env.context['tn_store_id'])
        stores = self.tn_binding_ids.filtered('id_tn').store_id
        if len(stores) == 1:
            return stores
        if self.env.context.get('company_id'):
            company = self.env['res.company'].browse(self.env.context['company_id'])
        else:
            company = self.env.company
        store = Store._tn_default_store(company)
        if not store:
            raise ValidationError(_("No hay ninguna tienda de Tienda Nube configurada para %s.") % company.name)
        return store

    # Metodo para crear/actualizar producto en Odoo desde TN por medio de id GET /products/{id}
    def create_update_product_from_tn(self):
        self.ensure_one()
        store = self._tn_context_store()
        binding = self._tn_binding(store)
        if not binding.id_tn:
            raise ValidationError(_("El producto %s no está vinculado a la tienda %s.") % (self.display_name, store.name))
        # Primero creamos todas las categorias en Odoo por si tenemos alguna faltante
        store.get_all_categories_tn()

        # Creamos el producto
        headers = store.get_headers_tn()
        url = store._tn_url("/products/%s" % binding.id_tn)


        response = requests.get(url, headers=headers)
        if response.status_code == 200:
            product = response.json()

            if binding.tn_grouped:
                # Varios productos Odoo comparten este producto de TN: solo se actualizan sus variantes
                self._tn_update_grouped_from_tn(store, product)
                return

            categoria_tn_ids = store._tn_find_categories([c['id'] for c in product['categories']]).ids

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

            self.name = product['name']['es']
            self.description_sale = product['description']['es']
            binding.write({
                'free_shipping': product['free_shipping'],
                'published': product['published'],
                'category_ids': [(6, 0, categoria_tn_ids)],
                'canonical_url': product.get('canonical_url'),
            })
            self.image_1920 = image_template_base64
            self.type = 'consu' if product['requires_shipping'] else 'service'
            self.is_storable = True if product['requires_shipping'] else False
            
            #Verificamos si tiene atributos y de ser asi creamos los faltantes, asi como cada una de las variables de esos atributos
            if product['attributes']:

                index = 0 # Flag para recorrer los valores de las variantes ya que vinen ordenados segun el orden de los atributos
                for attribute in product['attributes']:
                    #Buscamos si existe el atributo
                    attribute_odoo = self.env['product.attribute'].search([('name', '=', attribute['es'])])
                    if not attribute_odoo:
                        #Creamos atributo
                        attribute_odoo = self.env['product.attribute'].create({
                            'name': attribute['es'],
                            'create_variant': 'always'
                        })
                    ids_vales = []
                    for variant in product['variants']:

                        value_attribute_odoo = self.env['product.attribute.value'].search([('name', '=', variant['values'][index]['es']),('attribute_id', '=', attribute_odoo.id)])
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
                    if not self.attribute_line_ids.filtered(lambda x: x.attribute_id.id == attribute_odoo.id):
                        self.write({
                            'attribute_line_ids': [(0, 0, {
                                'attribute_id': attribute_odoo.id,
                                'value_ids': [(6, 0, ids_vales)],
                            })]
                        })
                    else:
                        #Si existe el atributo, verificamos si existen los valores
                        attribute_line = self.attribute_line_ids.filtered(lambda x: x.attribute_id.id == attribute_odoo.id)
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

                #Filtro de self.product_variant_ids el product.product que tenga los mismo atraibutos y valores
                product_variant_odoo = False
                for product_variant in self.product_variant_ids:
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
                    
                    product_barcode_exist = self.env['product.product'].sudo().search([('barcode', '=', variant['barcode'])])
                    
                    product_variant_odoo.sudo().write({
                        'list_price': float(variant['price']) if variant['price'] else 0,
                        #'standard_price': float(variant['cost']) if variant['cost'] else 0, TODO al estar relacionado con Almacen el costo da error de permisos al actualizar
                        'precio_promocional_tn': float(variant['promotional_price']) if variant['promotional_price'] else 0,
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
                    promo = float(variant['promotional_price']) if variant['promotional_price'] else 0
                    store._tn_bind_variant(product_variant_odoo, variant['id'], promo_sent=promo)



        else:
            raise ValidationError(_("Error al crear el producto"))

