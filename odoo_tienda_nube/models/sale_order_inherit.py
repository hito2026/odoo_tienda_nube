import ast
import logging
import requests
import base64
import traceback
import unicodedata

from datetime import datetime
from psycopg2 import IntegrityError
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

# Nombres de provincia que manda Tienda Nube y no coinciden con los de Odoo, por pais y
# normalizados (sin tildes, minusculas). El valor es el codigo de la provincia en Odoo.
TN_STATE_ALIASES = {
    'AR': {
        'capital federal': 'C',
        'caba': 'C',
        'ciudad de buenos aires': 'C',
        'ciudad autonoma de buenos aires': 'C',
        'provincia de buenos aires': 'B',
        'gba': 'B',
        'tierra del fuego': 'V',
        'tierra del fuego, antartida e islas del atlantico sur': 'V',
    },
}


def _tn_normalize_text(value):
    value = unicodedata.normalize('NFKD', value or '')
    value = ''.join(c for c in value if not unicodedata.combining(c))
    return ' '.join(value.lower().replace('.', ' ').split())

class SaleOrderTiendaNubeInherit(models.Model):
    _inherit = "sale.order"

    _sql_constraints = [
        ('id_tn_uniq', 'unique(id_tn)', 'Ya existe una orden de venta vinculada a este ID de Tienda Nube.'),
    ]

    id_tn = fields.Char('ID Tienda Nube', help="ID de Tienda Nube", copy=False)
    number_tn = fields.Char('Numero de orden', help="Numero de orden de Tienda Nube", copy=False)
    token_tn = fields.Char('Token Tienda Nube', help="Token de Tieanda Nube", copy=False)
    store_id_tn = fields.Char('Store ID Tienda Nube', help="Store ID de Tienda Nube", copy=False)
    contact_email_tn = fields.Char('Email de contacto', help="Email de Tienda Nube", copy=False)
    contact_name_tn = fields.Char('Nombre de contacto', help="Nombre de Tienda Nube", copy=False)
    contact_phone_tn = fields.Char('Telefono de contacto', help="Telefono de Tienda Nube", copy=False)
    contact_identification_tn = fields.Char('Identificacion de contacto', help="Identificacion de Tienda Nube", copy=False)
    shipping_min_days_tn = fields.Char('Minimo de dias de envio', help="Minimo de dias de envio de Tienda Nube", copy=False)
    shipping_max_days_tn = fields.Char('Maximo de dias de envio', help="Maximo de dias de envio de Tienda Nube", copy=False)
    billing_name_tn = fields.Char('Nombre de facturacion', help="Nombre de facturacion de Tienda Nube", copy=False)
    billing_phone_tn = fields.Char('Telefono de facturacion', help="Telefono de facturacion de Tienda Nube", copy=False)
    billing_address_tn = fields.Char('Direccion de facturacion', help="Direccion de facturacion de Tienda Nube", copy=False)
    billing_number_tn = fields.Char('Numero', help="Numero Direccion de facturacion de Tienda Nube", copy=False)
    billing_floor_tn = fields.Char('Piso', help="Piso Direccion de facturacion de Tienda Nube", copy=False)
    billing_locality_tn = fields.Char('Localidad', help="Localidad Direccion de facturacion de Tienda Nube", copy=False)
    billing_zipcode_tn = fields.Char('Codigo Postal', help="Codigo Postal Direccion de facturacion de Tienda Nube", copy=False)
    billing_city_tn = fields.Char('Ciudad', help="Ciudad Direccion de facturacion de Tienda Nube", copy=False)
    billing_province_tn = fields.Char('Provincia', help="Provincia Direccion de facturacion de Tienda Nube", copy=False)
    billing_country_tn = fields.Char('Pais', help="Pais Direccion de facturacion de Tienda Nube", copy=False)
    billing_customer_type_tn = fields.Char('Tipo de cliente', help="Tipo de cliente de Tienda Nube", copy=False)
    billing_business_name_tn = fields.Char('Razon Social', help="Razon Social de Tienda Nube", copy=False)
    billing_trade_name_tn = fields.Char('Nombre Comercial', help="Nombre Comercial de Tienda Nube", copy=False)
    billing_state_registration_tn = fields.Char('Inscripcion Estatal', help="Inscripcion Estatal de Tienda Nube", copy=False)
    billing_document_type_tn = fields.Char('Tipo de documento', help="Tipo de documento de Tienda Nube", copy=False)
    
    # Shipping
    shipping_min_days_tn = fields.Char('Minimo de dias de envio', help="Minimo de dias de envio de Tienda Nube", copy=False)
    shipping_max_days_tn = fields.Char('Maximo de dias de envio', help="Maximo de dias de envio de Tienda Nube", copy=False)
    shipping_cost_owner_tn = fields.Float('Costo de envio propietario', help="Costo de envio propietario de Tienda Nube", copy=False)
    shipping_cost_customer_tn = fields.Float('Costo de envio cliente', help="Costo de envio cliente de Tienda Nube", copy=False)
    shipping_tn = fields.Char('Envio', help="Envio de Tienda Nube", copy=False)
    shipping_option_tn = fields.Char('Opcion de envio', help="Opcion de envio de Tienda Nube", copy=False)
    shipping_option_code_tn = fields.Char('Codigo de opcion de envio', help="Codigo de opcion de envio de Tienda Nube", copy=False)
    shipping_option_reference_tn = fields.Char('Referencia de opcion de envio', help="Referencia de opcion de envio de Tienda Nube", copy=False)
    shipping_pickup_details_tn = fields.Char('Detalles de recoleccion', help="Detalles de recoleccion de Tienda Nube", copy=False)
    shipping_tracking_number_tn = fields.Char('Numero de seguimiento', help="Numero de seguimiento de Tienda Nube", copy=False)
    shipping_tracking_url_tn = fields.Char('URL de seguimiento', help="URL de seguimiento de Tienda Nube", copy=False)
    shipping_store_branch_name_tn = fields.Char('Nombre de sucursal', help="Nombre de sucursal de Tienda Nube", copy=False)
    shipping_store_branch_extra_tn = fields.Char('Extra de sucursal', help="Extra de sucursal de Tienda Nube", copy=False)
    shipping_pickup_type_tn = fields.Char('Tipo de recoleccion', help="Tipo de recoleccion de Tienda Nube", copy=False)
    tn_missing_products = fields.Text(
        'Productos de TN faltantes', copy=False, readonly=True,
        help="Productos del pedido de Tienda Nube cuya variante no está vinculada en Odoo. El pedido no se "
             "confirma solo hasta que se puedan agregar todos.")
    tn_missing_variant_ids = fields.Char('Variantes TN faltantes', copy=False, readonly=True)

    coupon_tn_ids = fields.Many2many('coupon.tn', string='Cupones Tienda Nube', help="Cupones de Tienda Nube", readonly=True)
    promotions_applied_tn = fields.Text('Promociones aplicadas', help="Promociones aplicadas de Tienda Nube", copy=False)
    discount_gateway_tn = fields.Char('Descuento por medio de pago', help="Descuento por medio de pago de Tienda Nube", copy=False, readonly=True)

    json_tn = fields.Text('JSON Tienda Nube', help="JSON de Tienda Nube", copy=False)

    def _resolve_product_from_tn_line(self, line):
        """Resolve TN line product with safe fallbacks for single-variant templates."""
        variant_id = str(line.get('variant_id') or '')
        if variant_id:
            product = self.env['product.product'].search([('product_id_tn', '=', variant_id)], limit=1)
            if product:
                return product

        # Fallback: if template is mapped and has a single variant, use it and backfill product_id_tn.
        product_tn_id = line.get('product_id')
        if product_tn_id:
            template = self.env['product.template'].search([('id_tn', '=', str(product_tn_id))], limit=1)
            if template:
                variants = template.with_context(active_test=False).product_variant_ids
                if len(variants) == 1:
                    product = variants[0]
                    if variant_id and not product.product_id_tn:
                        product.product_id_tn = variant_id
                    return product

        return self.env['product.product']

    @api.model
    def _tn_find_or_create(self, id_tn):
        """Busca la sale.order vinculada a este id_tn de Tienda Nube; si no existe la crea.
        Si dos procesos (webhook, cron, wizard) intentan crearla al mismo tiempo, el
        constraint unico de id_tn_uniq hace fallar la segunda insercion en vez de dejar
        dos ordenes duplicadas - en ese caso recuperamos el registro que gano la carrera."""
        order = self.sudo().search([('id_tn', '=', id_tn)], limit=1)
        if order:
            return order
        try:
            with self.env.cr.savepoint():
                order = self.sudo().create({
                    'id_tn': id_tn,
                    'partner_id': self.env.ref('base.public_partner').id,
                    'name': 'Orden TN id: ' + str(id_tn),
                })
        except IntegrityError:
            order = self.sudo().search([('id_tn', '=', id_tn)], limit=1)
        return order

    def _tn_can_auto_confirm(self):
        """Un pedido de TN al que le faltan productos no se confirma solo."""
        self.ensure_one()
        return not self.tn_missing_variant_ids

    def _tn_refresh_payment_from_tn(self):
        """Vuelve a leer el pedido de TN y guarda el JSON, sin tocar lineas ni estado: lo usa el
        webhook order/paid cuando la orden ya no se puede reimportar. Los modulos que leen el
        pago del JSON (p.ej. facturacion automatica) enganchan en _tn_after_payment_refresh."""
        for order in self.filtered('id_tn'):
            company = order.company_id or self.env.company
            # Con el detalle de envios, como al importar: json_tn se pisa entero y LightData/etiquetas lo usan.
            url = "https://api.tiendanube.com/v1/%s/orders/%s?aggregates=fulfillment_orders" % (company.tiendanube_id, order.id_tn)
            response = requests.get(url, headers=company.get_headers_tn(), timeout=30)
            if response.status_code != 200:
                _logger.warning('[TN] No se pudo leer el pedido %s para actualizar el pago: %s %s',
                                order.id_tn, response.status_code, response.text[:200])
                continue
            order.json_tn = response.json()
            order._tn_after_payment_refresh()

    def _tn_after_payment_refresh(self):
        """Punto de extension: el JSON de la orden se actualizo con el pago de TN."""
        return True

    def _tn_needs_import(self):
        """Si hay que (re)armar el pedido desde TN: en borrador, salvo que le falten productos que
        siguen sin vincular (reimportarlo borraría lo que el usuario haya cargado a mano)."""
        self.ensure_one()
        if self.state != 'draft':
            return False
        if not self.tn_missing_variant_ids:
            return True
        missing = self.tn_missing_variant_ids.split(',')
        try:
            order_data = ast.literal_eval(self.json_tn or '{}')
        except (ValueError, SyntaxError):
            return False
        lines = [line for line in order_data.get('products') or []
                 if str(line.get('variant_id')) in missing]
        return bool(lines) and all(self._resolve_product_from_tn_line(line) for line in lines)

    @api.model
    def _tn_import_order(self, id_tn, company):
        """Importa una orden de TN en su propia transaccion, para los procesos masivos.

        Cada orden termina en commit: la facturacion electronica ya hace commit por su
        cuenta al obtener el CAE, y asi un error en una orden (que puede dejar la
        transaccion abortada) se deshace solo a ella, queda en el log y no corta la
        importacion de las siguientes."""
        order_id = False
        try:
            order = self.with_company(company)._tn_find_or_create(id_tn)
            order_id = order.id
            if order._tn_needs_import():
                order.with_company(company).create_order_from_tn()
            self.env.cr.commit()  # pylint: disable=invalid-commit
            return True
        except Exception as err:
            self.env.cr.rollback()
            _logger.exception("Error al importar la orden TN %s", id_tn)
            self.env['tn.log'].sudo().create_log(
                'Error al importar orden de Tienda Nube',
                'Orden TN id %s: %s' % (id_tn, err),
                'sale.order',
                order_id,
                'error',
                traceback.format_exc(),
                review_key='order_import:%s' % id_tn,
                review_type='order',
                review_rule='order_import',
            )
            self.env.cr.commit()  # pylint: disable=invalid-commit
            return False

    # Metodo para crear la orden en Odoo desde TN GET /orders/{id}
    def _tn_find_state(self, country, province):
        """Provincia de Odoo para el nombre que manda TN. Compara sin tildes ni mayusculas,
        con los alias de TN_STATE_ALIASES (TN manda "Capital Federal", Odoo la llama "Ciudad
        Autonoma de Buenos Aires"). Si no hay una coincidencia clara devuelve vacio: es mejor
        sin provincia que con la equivocada, porque define la jurisdiccion."""
        State = self.env['res.country.state']
        name = _tn_normalize_text(province)
        if not country or not name:
            return State
        states = State.search([('country_id', '=', country.id)])
        code = TN_STATE_ALIASES.get(country.code, {}).get(name)
        if code:
            found = states.filtered(lambda s: s.code == code)
            if found:
                return found[:1]
        found = states.filtered(lambda s: _tn_normalize_text(s.name) == name)
        if found:
            # Mismo nombre repetido (p.ej. una "CORDOBA" creada a mano ademas de la de Odoo):
            # se usa la original, la mas antigua.
            return found.sorted('id')[:1]
        found = states.filtered(lambda s: (s.code or '').lower() == name)
        if len(found) == 1:
            return found
        _logger.info('[TN] Provincia "%s" sin equivalente claro en %s', province, country.code)
        return State

    def _tn_fill_partner_state(self, partner, order):
        """Completa la provincia (y el pais) de un contacto que ya existia y no la tenia.
        Nunca pisa una provincia cargada."""
        if partner.state_id:
            return
        country = self.env['res.country'].search([('code', '=', order.get('billing_country'))], limit=1)
        if partner.country_id and country and partner.country_id != country:
            return
        state = self._tn_find_state(country, order.get('billing_province'))
        if state:
            partner.sudo().write({'state_id': state.id, 'country_id': country.id})

    def create_order_from_tn(self):
        if self.state != 'draft':
            raise ValidationError(_("La orden de venta debe estar en estado Borrador para poder ser editada por Tienda Nube"))
        try:
            # NOTE: priorizamos la compañia propia de la orden (self.company_id) sobre el
            # contexto ambiente - en instalaciones con mas de una compañia, self.env.company
            # puede no coincidir con la compañia real de esta orden (ej. cron corriendo con
            # la compañia por defecto del usuario en vez de la compañia conectada a TN).
            if self.company_id:
                company = self.company_id
            elif self.env.context.get('company_id'):
                company = self.env['res.company'].browse(self.env.context.get('company_id'))
            else:
                company = self.env.company if self.env.company else self.env.user.company_id
            headers = company.get_headers_tn()
            url = "https://api.tiendanube.com/v1/%s/orders/%s?aggregates=fulfillment_orders" % (company.tiendanube_id, self.id_tn)
            response = requests.get(url, headers=headers)
            if response.status_code == 200:
                order = response.json()

                # Limpiamos lineas de la orden en el caso de que se este actualizando a fuerza
                if self.state == 'draft':
                    for line in self.order_line:
                        line.unlink()


                # Datos de la orden
                #verificamos por potencial error de Tienda Nube que la fecha no sea nula por ejemplo "-0001-11-30T00:00:00+0000", de ser incorrecta tomamos la fecha del dia
                if order['created_at'] == "-0001-11-30T00:00:00+0000":
                    order['created_at'] = datetime.now().strftime('%Y-%m-%dT%H:%M:%S%z')
                try:
                    created_at = datetime.strptime(order['created_at'], '%Y-%m-%dT%H:%M:%S%z')
                except ValueError:
                    created_at = datetime.strptime(order['created_at'], '%Y-%m-%dT%H:%M:%S')
                self.date_order = created_at.strftime('%Y-%m-%d %H:%M:%S')
                self.name = 'Tienda Nube #' + str(order['number']) + ' - ID: ' + str(order['id'])
                self.json_tn = order
                self.id_tn = order['id']
                self.number_tn = order['number']
                self.token_tn = order['token']
                self.store_id_tn = order['store_id']
                self.contact_email_tn = order['contact_email']
                self.contact_name_tn = order['contact_name']
                self.contact_phone_tn = order['contact_phone']
                self.contact_identification_tn = order['contact_identification']
                self.shipping_min_days_tn = order['shipping_min_days']
                self.shipping_max_days_tn = order['shipping_max_days']
                self.billing_name_tn = order['billing_name']
                self.billing_phone_tn = order['billing_phone']
                self.billing_address_tn = order['billing_address']
                self.billing_number_tn = order['billing_number']
                self.billing_floor_tn = order['billing_floor']
                self.billing_locality_tn = order['billing_locality']
                self.billing_zipcode_tn = order['billing_zipcode']
                self.billing_city_tn = order['billing_city']
                self.billing_province_tn = order['billing_province']
                self.billing_country_tn = order['billing_country']
                self.billing_customer_type_tn = order['billing_customer_type'] if order['billing_customer_type'] != "None" else False
                self.billing_business_name_tn = order['billing_business_name'] if order['billing_business_name'] != "None" else False
                self.billing_trade_name_tn = order['billing_trade_name'] if order['billing_trade_name'] != "None" else False
                self.billing_state_registration_tn = order['billing_state_registration'] if order['billing_state_registration'] != "None" else False
                self.billing_document_type_tn = order['billing_document_type'] if order['billing_document_type'] != "None" else False
                self.shipping_cost_owner_tn = float(order['shipping_cost_owner'])
                self.shipping_cost_customer_tn = float(order['shipping_cost_customer'])
                self.shipping_tn = order['shipping']
                self.shipping_min_days_tn = order['shipping_min_days']
                self.shipping_max_days_tn = order['shipping_max_days']
                self.shipping_option_tn = order['shipping_option']
                self.shipping_option_code_tn = order['shipping_option_code']
                self.shipping_option_reference_tn = order['shipping_option_reference']
                self.shipping_pickup_details_tn = order['shipping_pickup_details']
                self.shipping_tracking_number_tn = order['shipping_tracking_number']
                self.shipping_tracking_url_tn = order['shipping_tracking_url']
                self.shipping_store_branch_name_tn = order['shipping_store_branch_name']
                self.shipping_store_branch_extra_tn = order['shipping_store_branch_extra']
                self.shipping_pickup_type_tn = order['shipping_pickup_type']

                # Buscamos el cliente
                partner = self.env['res.partner']
                if order['contact_identification'] != None:
                    partner = self.env['res.partner'].search([('vat', '=', order['contact_identification'])], limit=1)
                elif order['contact_email'] != None:
                    partner = self.env['res.partner'].search([('email', '=', order['contact_email'])], limit=1)
                if not partner:
                    # Dirección
                    street_parts = [order.get('billing_address') or '']
                    if order.get('billing_number'):
                        street_parts.append(order['billing_number'])
                    street = ' '.join(filter(None, street_parts)) or False
                    country = self.env['res.country'].search([('code', '=', order.get('billing_country'))], limit=1)
                    state = self._tn_find_state(country, order.get('billing_province'))
                    # Tipo de documento
                    billing_document_type = order.get('billing_document_type') or (order.get('customer') or {}).get('document_type')
                    l10n_latam_id = False
                    if billing_document_type:
                        id_type = self.env['l10n_latam.identification.type'].search([('name', 'ilike', billing_document_type)], limit=1)
                        if id_type:
                            l10n_latam_id = id_type.id
                    elif order.get('billing_country') == 'AR':
                        identification = order.get('contact_identification') or (order.get('customer') or {}).get('identification') or ''
                        digits = ''.join(filter(str.isdigit, str(identification)))
                        if len(digits) in (7, 8):
                            doc_name = 'DNI'
                        elif len(digits) in (10, 11):
                            doc_name = 'CUIT'
                        else:
                            doc_name = None
                        if doc_name:
                            id_type = self.env['l10n_latam.identification.type'].search([('name', 'ilike', doc_name)], limit=1)
                            if id_type:
                                l10n_latam_id = id_type.id
                    # Tienda Nube puede mandar "customer": null (compras como invitado); en ese
                    # caso usamos los datos de contacto de la orden en vez de romper.
                    customer = order.get('customer') or {}
                    partner_vals = {
                        'name': customer.get('name') or order['contact_name'],
                        'email': customer.get('email') or order['contact_email'],
                        'phone': customer.get('phone') or order['contact_phone'],
                        'vat': customer.get('identification') or order['contact_identification'],
                        'company_type': 'person',
                        'street': street,
                        'street2': order.get('billing_floor') or False,
                        'zip': order.get('billing_zipcode') or False,
                        'city': order.get('billing_city') or False,
                        'state_id': state.id if state else False,
                        'country_id': country.id if country else False,
                    }
                    if l10n_latam_id:
                        partner_vals['l10n_latam_identification_type_id'] = l10n_latam_id
                    partner = self.env['res.partner'].create(partner_vals)
                    if (
                        company.country_id.code == 'AR'
                        and 'l10n_ar_afip_responsibility_type_id' in self.env['res.partner']._fields
                    ):
                        afip_type = self._get_afip_responsibility_from_tn(
                            order.get('billing_customer_type')
                        )
                        if afip_type:
                            partner.l10n_ar_afip_responsibility_type_id = afip_type
                self._tn_fill_partner_state(partner, order)
                self.partner_id = partner.id
                
                # Completamos lineas de la orden
                missing_lines = []
                missing_variant_ids = []
                for line in order['products']:
                    product = self._resolve_product_from_tn_line(line)
                    
                    if not product:
                        missing_lines.append("'%s' (TN id: %s)" % (line['name'], line['variant_id']))
                        missing_variant_ids.append(str(line['variant_id']))
                        continue
                    #Verificamos si tenemos que quitar impuestos
                    price_unit = float(line['price'])
                    if self.company_id.tn_type_tax == 'not_included':
                        value_tax = (((product.taxes_id.compute_all(price_unit)['total_included']) * 100) / (product.taxes_id.compute_all(price_unit)['total_excluded'])) / 100
                        price_unit = price_unit / value_tax
                    self.env['sale.order.line'].create({
                        'name': line['name'],
                        'order_id': self.id,
                        'product_id': product.id,
                        'product_uom_qty': float(line['quantity']),
                        'price_unit': price_unit,
                    })

                if missing_lines:
                    _logger.warning(
                        '[TN] Orden %s: productos no encontrados en Odoo: %s',
                        self.id_tn, ', '.join(missing_lines),
                    )
                    self.env['tn.log'].create_log(
                        'Productos no encontrados — %s' % self.name,
                        'Faltan productos del pedido porque su variante de Tienda Nube no está vinculada en '
                        'Odoo: %s. El pedido queda sin confirmar. Vinculá las variantes (o agregá los productos '
                        'a mano y confirmá): cuando estén vinculadas el pedido se vuelve a importar y se '
                        'confirma solo.' % ', '.join(missing_lines),
                        'sale.order',
                        self.id,
                        'error',
                        review_key='order_missing:%s' % self.id,
                        review_type='order',
                        review_rule='order_missing_products',
                    )
                self.tn_missing_products = '\n'.join(missing_lines) or False
                self.tn_missing_variant_ids = ','.join(missing_variant_ids) or False

                # DESCUENTOS
                # Tienda Nube manda "coupon"/"promotional_discount" en null cuando no aplica,
                # en vez de omitir la clave - por eso se normalizan antes de usarlos.
                order_coupons = order.get('coupon') or []
                promotions_applied = (order.get('promotional_discount') or {}).get('promotions_applied') or []
                has_coupon = len(order_coupons) > 0
                has_promotions = len(promotions_applied) > 0
                has_gateway_discount = order.get('discount_gateway') and float(order['discount_gateway']) > 0

                if has_coupon or has_promotions or has_gateway_discount:
                    product_discount_tn = self.env.ref('odoo_tienda_nube.product_discount_tn')
                    if not product_discount_tn:
                        raise ValidationError(_("Producto de descuento no encontrado en Odoo"))
                    # Agregamos seccion de descuento en Sale Order
                    self.write(
                        {'order_line':[(0, 0, {
                            'display_type': 'line_section',
                            'name': 'Descuentos Aplicados',
                            })]
                        }
                    )

                    # Verificamos por cupones de descuento
                    for coupon in order_coupons:
                        coupon_tn = self.env['coupon.tn'].search([('id_tn', '=', coupon['id'])], limit=1)
                        if not coupon_tn:
                            coupon_tn = self.env['coupon.tn'].create({
                                'id_tn': coupon['id'],
                                'name': coupon['code'],
                                'type_tn': coupon['type'],
                                'value': coupon['value'],
                                'valid': coupon['valid'],
                                'max_use': coupon['max_uses'],
                                'includes_shipping': coupon['includes_shipping'],
                                'min_price': coupon['min_price'],
                                'start_date': coupon['start_date'],
                                'end_date': coupon['end_date'],
                            })
                        self.coupon_tn_ids = [(4, coupon_tn.id)]
                        discount_coupon_amount = float(order['discount_coupon'])
                        if self.company_id.tn_type_tax == 'not_included':
                            value_tax = (((product_discount_tn.taxes_id.compute_all(discount_coupon_amount)['total_included']) * 100) / (product_discount_tn.taxes_id.compute_all(discount_coupon_amount)['total_excluded'])) / 100
                            if value_tax:
                                discount_coupon_amount = discount_coupon_amount / value_tax
                        self.env['sale.order.line'].create({
                            'name': 'Descuento por cupón (' + coupon['code'] + ')',
                            'order_id': self.id,
                            'product_id': product_discount_tn.id,
                            'product_uom_qty': -1,
                            'price_unit': discount_coupon_amount,
                        })

                    # Verificamos por promociones aplicadas
                    for promo_applied in promotions_applied:
                        if self.promotions_applied_tn:
                            self.promotions_applied_tn += "Tipo: " + promo_applied['discount_script_type'] + " - Descuento: " + promo_applied['total_discount_amount_short'] + "\n"
                        else:
                            self.promotions_applied_tn = "Tipo: " + promo_applied['discount_script_type'] + " - Descuento: " + promo_applied['total_discount_amount_short'] + "\n"
                        discount_promo_amount = float(promo_applied['total_discount_amount'])
                        if self.company_id.tn_type_tax == 'not_included':
                            value_tax = (((product_discount_tn.taxes_id.compute_all(discount_promo_amount)['total_included']) * 100) / (product_discount_tn.taxes_id.compute_all(discount_promo_amount)['total_excluded'])) / 100
                            if value_tax:
                                discount_promo_amount = discount_promo_amount / value_tax
                        self.env['sale.order.line'].create({
                            'name': 'Promoción ' + promo_applied['discount_script_type'],
                            'order_id': self.id,
                            'product_id': product_discount_tn.id,
                            'product_uom_qty': -1,
                            'price_unit': discount_promo_amount,
                        })

                    # Verificamos por descuento de medio de pago (gateway)
                    if has_gateway_discount:
                        gateway_name = order.get('gateway_name') or order.get('gateway') or 'Medio de pago'
                        self.discount_gateway_tn = gateway_name + ': $' + order['discount_gateway']
                        discount_gateway_amount = float(order['discount_gateway'])
                        if self.company_id.tn_type_tax == 'not_included':
                            value_tax = (((product_discount_tn.taxes_id.compute_all(discount_gateway_amount)['total_included']) * 100) / (product_discount_tn.taxes_id.compute_all(discount_gateway_amount)['total_excluded'])) / 100
                            if value_tax:
                                discount_gateway_amount = discount_gateway_amount / value_tax
                        self.env['sale.order.line'].create({
                            'name': 'Descuento por medio de pago (' + gateway_name + ')',
                            'order_id': self.id,
                            'product_id': product_discount_tn.id,
                            'product_uom_qty': -1,
                            'price_unit': discount_gateway_amount,
                        })
                            
                # ENVIO
                product_shipping_tn = self.env.ref('odoo_tienda_nube.product_shipping_tn')
                if not product_shipping_tn:
                    raise ValidationError(_("Producto de envio no encontrado en Odoo"))
                
                #Verificamos si tenemos que quitar impuestos
                price_shipping = float(order['shipping_cost_customer'])
                if self.company_id.tn_type_tax == 'not_included' and price_shipping > 0:
                    value_tax = (((product_shipping_tn.taxes_id.compute_all(price_shipping)['total_included']) * 100) / (product_shipping_tn.taxes_id.compute_all(price_shipping)['total_excluded'])) / 100
                    price_shipping = price_shipping / value_tax

                self.env['sale.order.line'].create({
                    'name': 'Costo de Envío (' + order['shipping_option'] + ')',
                    'order_id': self.id,
                    'product_id': product_shipping_tn.id,
                    'product_uom_qty': 1,
                    'price_unit': price_shipping,
                })

                #Verificamos si hay Almacen de salida
                # assigned_location puede venir en null (fulfillment aun sin ubicacion asignada)
                first_fulfillment = (order.get('fulfillments') or [{}])[0]
                assigned_location = (first_fulfillment.get('assigned_location') if isinstance(first_fulfillment, dict) else None) or {}
                if assigned_location.get('location_id'):
                    # Buscamos el Almacen de salida - acotado a la compañia de esta orden para
                    # no matchear por error un almacen de otra compañia con el mismo location_id_tn.
                    warehouse_id = self.env['stock.warehouse'].search([
                        ('location_id_tn', '=', assigned_location['location_id']),
                        ('company_id', '=', self.company_id.id),
                    ], limit=1)
                    if not warehouse_id:
                        raise ValidationError(_("Almacen de salida no encontrada en Odoo"))
                    self.warehouse_id = warehouse_id.id

                # Verificamos si debemos confirmar la orden
                # (nunca si le faltan productos: se armaría el picking y la factura incompletos)
                if self.company_id.tn_config_confirmation_sale and self._tn_can_auto_confirm():
                    self.action_confirm()
                if not self.tn_missing_variant_ids:
                    self.env['tn.review']._tn_resolve(['order_missing:%s' % self.id, 'order_import:%s' % self.id_tn])

                # Creamos un log
                self.env['tn.log'].create_log('Orden de venta {0} creada'.format(self.name), 'Orden de Venta creada desde Tienda Nube', 'sale.order', self.id, 'success')
            else:
                # Creamos un log
                self.env['tn.log'].create_log('No se pudo crear Orden de Venta', 'Error al obtener orden de Tienda Nube', 'sale.order', self.id, 'error', response.text, review_key='order_import:%s' % self.id_tn, review_type='order', review_rule='order_import')
        except Exception as e:
            # Creamos un log con traceback completo para poder diagnosticar sin adivinar la linea
            self.env['tn.log'].create_log('No se pudo crear Orden de Venta', str(e), 'sale.order', self.id, 'error', traceback.format_exc(), review_key='order_import:%s' % self.id_tn, review_type='order', review_rule='order_import')

    _TN_BILLING_TYPE_TO_AFIP_CODE = {
        'Consumidor Final': '5',
        'Responsable Inscripto': '1',
        'IVA Responsable Inscripto': '1',
        'Monotributo': '6',
        'Responsable Monotributo': '6',
        'IVA Exento': '4',
        'IVA Sujeto Exento': '4',
        'Exento': '4',
    }

    def _get_afip_responsibility_from_tn(self, billing_customer_type):
        code = self._TN_BILLING_TYPE_TO_AFIP_CODE.get(billing_customer_type, '5')
        result = self.env['l10n_ar.afip.responsibility.type'].search(
            [('code', '=', code)], limit=1
        )
        return result if result else False
