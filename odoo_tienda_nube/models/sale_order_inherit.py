import ast
import logging
import re
import requests
import base64
import traceback
import unicodedata

from datetime import datetime
from markupsafe import Markup
from psycopg2 import IntegrityError
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import email_normalize

# Valores que Tienda Nube manda en vez de omitir el dato ("None" llega como string).
TN_EMPTY_VALUES = ('', 'none', 'null')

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

    # El ID de orden de TN es unico dentro de cada tienda. Ojo: en 19.0 _sql_constraints ya
    # no se aplica, asi que el constraint anterior (unique(id_tn)) nunca llego a la base.
    _id_tn_store_uniq = models.Constraint(
        'unique(tn_store_id, id_tn)', 'Ya existe una orden de venta vinculada a este ID de Tienda Nube en esta tienda.')

    tn_store_id = fields.Many2one(
        'tn.store', string='Tienda Nube', copy=False, index=True,
        help="Tienda de Tienda Nube de la que vino la orden")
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

    @api.model
    def _tn_find_or_create(self, id_tn, store):
        """Busca la sale.order vinculada a este id_tn de la tienda; si no existe la crea.
        Si dos procesos (webhook, cron, wizard) intentan crearla al mismo tiempo, el
        constraint unico (tienda, id_tn) hace fallar la segunda insercion en vez de dejar
        dos ordenes duplicadas - en ese caso recuperamos el registro que gano la carrera."""
        domain = [('tn_store_id', '=', store.id), ('id_tn', '=', str(id_tn))]
        order = self.sudo().search(domain, limit=1)
        if order:
            return order
        try:
            with self.env.cr.savepoint():
                order = self.sudo().with_company(store.company_id).create({
                    'id_tn': str(id_tn),
                    'tn_store_id': store.id,
                    'company_id': store.company_id.id,
                    'partner_id': self.env.ref('base.public_partner').id,
                    'name': 'Orden TN id: ' + str(id_tn),
                })
        except IntegrityError:
            order = self.sudo().search(domain, limit=1)
        return order

    def _tn_store(self):
        """Tienda de la orden: la guardada, si no la del store_id que mando TN, si no la
        tienda por defecto de la compañia de la orden."""
        self.ensure_one()
        Store = self.env['tn.store'].sudo()
        store = self.tn_store_id or Store._tn_get_store(self.store_id_tn)
        if not store:
            store = Store._tn_default_store(self.company_id or self.env.company)
        if not store:
            raise ValidationError(_('No se encontró la tienda de Tienda Nube de la orden %s.') % self.name)
        return store

    def _tn_effective_taxes(self, product):
        """Impuestos con los que va a quedar la linea: los forzados en la compañia si hay,
        si no los del producto. Se usa para desarmar el precio que manda Tienda Nube, que
        siempre viene con impuestos incluidos."""
        self.ensure_one()
        forced = self._tn_store().tn_force_tax_ids
        if forced:
            return forced
        return product.taxes_id._filter_taxes_by_company(self.company_id)

    def _tn_price_unit_without_taxes(self, price_unit, taxes, product=None):
        """Lleva el precio que manda Tienda Nube (siempre precio final, con impuestos) al
        price_unit de la linea, usando los impuestos que la linea va a llevar en Odoo (si se
        fuerza un IVA distinto al del producto, desarmar con el del producto daria un neto
        equivocado).

        - 'No incluido': se quitan todos los impuestos.
        - 'Incluido': el precio final se respeta; solo se quitan los impuestos que NO son
          'incluido en el precio', porque Odoo los sumaria encima y duplicaria el IVA. Si los
          impuestos son price_include el precio queda igual."""
        self.ensure_one()
        if not price_unit or not taxes:
            return price_unit
        if self._tn_store().tn_type_tax == 'not_included':
            totals = taxes.compute_all(price_unit, product=product)
            if not totals['total_included']:
                return price_unit
            return price_unit * totals['total_excluded'] / totals['total_included']
        taxes_to_strip = taxes.filtered(lambda t: not t.price_include)
        if not taxes_to_strip:
            return price_unit
        return taxes_to_strip.with_context(force_price_include=True).compute_all(
            price_unit, product=product)['total_excluded']

    def _tn_apply_forced_taxes(self, order_line):
        """Reemplaza en la linea los impuestos que aporto el producto por los configurados
        en la compañia, conservando los que agrego la posicion fiscal (percepciones).

        Se hace despues de crear la linea a proposito: si se pasaran los impuestos en el
        create, el compute de tax_ids no correria y se perderian esas percepciones."""
        self.ensure_one()
        forced = self._tn_store().tn_force_tax_ids
        if not forced or not order_line or order_line.display_type:
            return
        product_taxes = order_line.order_id.fiscal_position_id.map_tax(order_line.product_id.taxes_id)
        extra_taxes = order_line.tax_ids - product_taxes
        order_line.tax_ids = [fields.Command.set((forced | extra_taxes).ids)]

    # --- Contacto de la orden -------------------------------------------------------

    def _tn_normalize_identification(self, value):
        """Documento sin separadores: '30.123.456' -> '30123456', '20-30123456-7' ->
        '20301234567'. Se conservan las letras para no romper pasaportes. Devuelve '' si
        Tienda Nube no mando el dato (null, vacio o "None" como string)."""
        value = str(value).strip() if value else ''
        if value.lower() in TN_EMPTY_VALUES:
            return ''
        return re.sub(r'[\s.\-/]', '', value)

    def _tn_get_identification(self, order):
        """Documento del comprador, normalizado. Es la unica fuente tanto para buscar como
        para crear el contacto: antes la busqueda miraba solo contact_identification y la
        creacion tambien customer.identification, y el DNI se perdia cuando venia solo en
        este ultimo."""
        customer = order.get('customer') or {}
        for value in (customer.get('identification'), order.get('contact_identification')):
            identification = self._tn_normalize_identification(value)
            if identification:
                return identification
        return ''

    def _tn_get_email(self, order):
        customer = order.get('customer') or {}
        for value in (customer.get('email'), order.get('contact_email')):
            email = str(value).strip() if value else ''
            if email.lower() not in TN_EMPTY_VALUES:
                return email
        return ''

    def _tn_identification_variants(self, identification):
        """Formas en que el documento puede estar guardado en Odoo. La localizacion
        agrega los formatos con puntos y guiones de su pais."""
        return {identification}

    def _tn_get_identification_type(self, order, identification):
        """Tipo de documento (l10n_latam) a partir del payload. Devuelve False si
        l10n_latam no esta instalado."""
        if 'l10n_latam.identification.type' not in self.env:
            return False
        IdType = self.env['l10n_latam.identification.type']
        billing_document_type = order.get('billing_document_type') or (order.get('customer') or {}).get('document_type')
        if billing_document_type and str(billing_document_type).lower() not in TN_EMPTY_VALUES:
            return IdType.search([('name', 'ilike', billing_document_type)], limit=1)
        if order.get('billing_country') == 'AR':
            digits = ''.join(filter(str.isdigit, identification))
            if len(digits) in (7, 8):
                return IdType.search([('name', 'ilike', 'DNI')], limit=1)
            if len(digits) in (10, 11):
                return IdType.search([('name', 'ilike', 'CUIT')], limit=1)
        return IdType

    def _tn_prepare_partner_vals(self, order):
        """Arma los valores del contacto a crear a partir del payload de la orden TN."""
        # Direccion
        street_parts = [order.get('billing_address') or '']
        if order.get('billing_number'):
            street_parts.append(order['billing_number'])
        street = ' '.join(filter(None, street_parts)) or False
        country = self.env['res.country'].search([('code', '=', order.get('billing_country'))], limit=1)
        state = self._tn_find_state(country, order.get('billing_province'))
        identification = self._tn_get_identification(order)
        # Tienda Nube puede mandar "customer": null (compras como invitado); en ese
        # caso usamos los datos de contacto de la orden en vez de romper.
        customer = order.get('customer') or {}
        partner_vals = {
            'name': customer.get('name') or order['contact_name'],
            'email': self._tn_get_email(order) or False,
            'phone': customer.get('phone') or order['contact_phone'],
            'vat': identification or False,
            'company_type': 'person',
            'street': street,
            'street2': order.get('billing_floor') or False,
            'zip': order.get('billing_zipcode') or False,
            'city': order.get('billing_city') or False,
            'state_id': state.id if state else False,
            'country_id': country.id if country else False,
        }
        if identification:
            id_type = self._tn_get_identification_type(order, identification)
            if id_type:
                partner_vals['l10n_latam_identification_type_id'] = id_type.id
        return partner_vals

    def _tn_search_partner_by_identification(self, identification):
        partners = self.env['res.partner'].search([
            ('vat', 'in', list(self._tn_identification_variants(identification))),
        ])
        # vat es un campo comercial: una empresa y sus contactos hijos lo comparten.
        # Nos quedamos con el contacto comercial para no venderle a una direccion.
        return partners.commercial_partner_id[:1]

    def _tn_search_partners_by_email(self, email):
        Partner = self.env['res.partner']
        normalized = email_normalize(email) if email else False
        if not normalized:
            return Partner
        if 'email_normalized' in Partner._fields:
            partners = Partner.search([('email_normalized', '=', normalized)])
        else:
            # =ilike sin escapar trataria '_' y '%' del email como comodines
            escaped = normalized.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
            partners = Partner.search([('email', '=ilike', escaped)])
        return partners.commercial_partner_id

    def _tn_find_or_create_partner(self, order):
        """Busca el contacto de la orden TN; si no existe lo crea.

        1. Por documento, en cualquiera de los formatos en que pueda estar guardado.
        2. Si no, por email (sin distinguir mayusculas). Si el contacto encontrado no
           tiene documento se le completa el que mando TN. Si tiene OTRO documento, es
           otra persona que comparte el email (familia, pareja) y se crea uno nuevo.
        3. Si no, se crea.

        Punto de extension: los modulos de localizacion enganchan en
        _tn_post_create_partner para completar datos fiscales del contacto creado."""
        identification = self._tn_get_identification(order)
        if identification:
            partner = self._tn_search_partner_by_identification(identification)
            if partner:
                self._tn_post_find_partner(partner, order)
                return partner

        email_partners = self._tn_search_partners_by_email(self._tn_get_email(order))
        if email_partners:
            if not identification:
                partner = email_partners[:1]
                self._tn_post_find_partner(partner, order)
                return partner
            same_person = email_partners.filtered(
                lambda p: self._tn_normalize_identification(p.vat) == identification)[:1]
            if same_person:
                self._tn_post_find_partner(same_person, order)
                return same_person
            without_identification = email_partners.filtered(lambda p: not p.vat)[:1]
            if without_identification:
                self._tn_fill_partner_identification(without_identification, order, identification)
                self._tn_post_find_partner(without_identification, order)
                return without_identification
            # Todos los contactos con ese email tienen otro documento: no se pisa nada.

        partner = self._tn_create_partner(order)
        self._tn_post_create_partner(partner, order)
        return partner

    def _tn_fill_partner_identification(self, partner, order, identification):
        """Completa el documento de un contacto existente que no lo tenia (compra anterior
        como invitado, otro canal de venta, alta manual). Si la localizacion lo rechaza, el
        contacto queda como estaba y se avisa en la venta."""
        vals = {'vat': identification}
        id_type = self._tn_get_identification_type(order, identification)
        if id_type:
            vals['l10n_latam_identification_type_id'] = id_type.id
        try:
            with self.env.cr.savepoint():
                partner.write(vals)
        except ValidationError as err:
            self._tn_notify_partner_issue(partner, _(
                "El contacto %(partner)s ya existía sin documento y no se le pudo cargar el que "
                "envió Tienda Nube (%(identification)s) porque no pasó la validación. "
                "Verificá el documento del contacto antes de facturar.",
                partner=partner.display_name,
                identification=identification,
            ), err)

    def _tn_create_partner(self, order):
        """Crea el contacto de la orden. Si la localizacion rechaza el documento (largo o
        digito verificador invalido, tipo que no corresponde al numero), se crea igual sin
        documento y se avisa en la venta: un dato mal cargado en TN no puede frenar la orden.

        El create va dentro de un savepoint porque la validacion corre despues del INSERT."""
        Partner = self.env['res.partner']
        vals = self._tn_prepare_partner_vals(order)
        try:
            with self.env.cr.savepoint():
                return Partner.create(vals)
        except ValidationError as err:
            if not vals.get('vat'):
                raise
            identification = vals.pop('vat')
            vals.pop('l10n_latam_identification_type_id', None)
            partner = Partner.create(vals)
            self._tn_notify_partner_issue(partner, _(
                "El documento que envió Tienda Nube para %(partner)s (%(identification)s) no pasó "
                "la validación, así que el contacto se creó sin documento. Cargalo a mano antes "
                "de facturar.",
                partner=partner.display_name,
                identification=identification,
            ), err)
            return partner

    def _tn_post_create_partner(self, partner, order):
        """Hook post creacion del contacto. Vacio en el conector generico."""
        return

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

    def _tn_post_find_partner(self, partner, order):
        """Hook sobre un contacto que YA existia y se reusa para esta orden.

        Los datos fiscales que la localizacion completa al crear un contacto (en Argentina,
        la responsabilidad frente a ARCA) no se completaban nunca en los contactos reusados,
        porque el unico enganche era el alta. Aca se completa lo que falte.

        En el conector generico completa la provincia si falta. Solo debe rellenar campos
        vacios, nunca pisar datos ya cargados a mano."""
        self._tn_fill_partner_state(partner, order)

    def _tn_get_order_payload(self):
        """Payload de Tienda Nube guardado en la orden. Ojo: json_tn no es JSON, es el repr
        del dict de Python, asi que se lee con literal_eval y no con json.loads."""
        self.ensure_one()
        if not self.json_tn:
            return {}
        try:
            payload = ast.literal_eval(self.json_tn)
        except (ValueError, SyntaxError):
            _logger.warning('[TN] Orden %s: no se pudo leer json_tn.', self.id_tn)
            return {}
        return payload if isinstance(payload, dict) else {}

    def action_tn_update_partner_data(self):
        """Boton de la solapa Tienda Nube: completa los datos fiscales del contacto de la
        orden sin tocar lineas ni precios.

        El boton de sincronizacion completa solo esta disponible en borrador porque borra y
        rearma las lineas, cosa que en una orden confirmada, con entregas y factura, es
        destructiva. Este en cambio es seguro en cualquier estado."""
        public_partner = self.env.ref('base.public_partner', raise_if_not_found=False)
        for order in self:
            if not order.partner_id or order.partner_id == public_partner:
                continue
            order._tn_post_find_partner(order.partner_id, order._tn_get_order_payload())
        return True

    def _tn_notify_partner_issue(self, partner, message, error=None):
        """Nota en la venta + log TN sobre un dato del contacto que hay que revisar a mano."""
        self.ensure_one()
        _logger.warning('[TN] Orden %s, contacto %s: %s (%s)', self.id_tn, partner.id, message, error)
        body = Markup('%s<br/><br/>%s') % (message, str(error)) if error else message
        self.message_post(body=body)
        self.env['tn.log'].create_log(
            _('Revisar contacto — %s') % (self.name or ''),
            message,
            'sale.order',
            self.id,
            'warning',
            str(error) if error else False,
        )

    def _tn_can_auto_confirm(self):
        """Un pedido de TN al que le faltan productos no se confirma solo."""
        self.ensure_one()
        return not self.tn_missing_variant_ids

    def _tn_refresh_payment_from_tn(self):
        """Vuelve a leer el pedido de TN y guarda el JSON, sin tocar lineas ni estado: lo usa el
        webhook order/paid cuando la orden ya no se puede reimportar. Los modulos que leen el
        pago del JSON (p.ej. facturacion automatica) enganchan en _tn_after_payment_refresh."""
        for order in self.filtered('id_tn'):
            store = order._tn_store()
            response = requests.get(store._tn_url("/orders/%s?aggregates=fulfillment_orders" % order.id_tn), headers=store.get_headers_tn(), timeout=30)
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
        store = self._tn_store()
        lines = {
            str(line.get('variant_id')): line
            for line in self._tn_get_order_payload().get('products') or []
        }
        return all(
            store._tn_find_order_line_product(lines.get(variant_id) or {'variant_id': variant_id})[0]
            for variant_id in self.tn_missing_variant_ids.split(',')
        )

    @api.model
    def _tn_import_order(self, id_tn, store):
        """Importa una orden de TN en su propia transaccion, para los procesos masivos.

        Cada orden termina en commit: la facturacion electronica ya hace commit por su
        cuenta al obtener el CAE, y asi un error en una orden (que puede dejar la
        transaccion abortada) se deshace solo a ella, queda en el log y no corta la
        importacion de las siguientes."""
        order_id = False
        try:
            order = self._tn_find_or_create(id_tn, store)
            order_id = order.id
            if order._tn_needs_import():
                order.with_company(store.company_id).create_order_from_tn()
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
                store=store,
                review_key='order_import:%s:%s' % (store.id, id_tn),
                review_type='order',
                review_rule='order_import',
            )
            self.env.cr.commit()  # pylint: disable=invalid-commit
            return False

    # Metodo para crear la orden en Odoo desde TN GET /orders/{id}
    def create_order_from_tn(self):
        if self.state != 'draft':
            raise ValidationError(_("La orden de venta debe estar en estado Borrador para poder ser editada por Tienda Nube"))
        try:
            # La tienda define el token y toda la configuracion (impuestos, confirmacion,
            # almacenes); la compañia de la orden es la de la tienda.
            store = self._tn_store()
            if not self.tn_store_id:
                self.tn_store_id = store
            if self.company_id != store.company_id:
                self.company_id = store.company_id
            headers = store.get_headers_tn()
            url = store._tn_url("/orders/%s?aggregates=fulfillment_orders" % self.id_tn)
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
                self.name = '%s #%s - ID: %s' % (store.order_name_prefix or 'Tienda Nube', order['number'], order['id'])
                if store.team_id:
                    self.team_id = store.team_id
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
                partner = self._tn_find_or_create_partner(order)
                self.partner_id = partner.id
                
                # Completamos lineas de la orden
                missing_lines = []
                missing_variant_ids = []
                sku_lines = []
                for line in order['products']:
                    product, by_sku = store._tn_find_order_line_product(line)

                    if not product:
                        missing_lines.append("'%s' (TN id: %s)" % (line['name'], line['variant_id']))
                        missing_variant_ids.append(str(line['variant_id']))
                        continue
                    if by_sku:
                        sku_lines.append("'%s' (TN id: %s) → %s" % (
                            line['name'], line['variant_id'], product.display_name))
                    #Verificamos si tenemos que quitar impuestos
                    # (los regalos de promociones llegan con price en null)
                    price_unit = self._tn_price_unit_without_taxes(
                        float(line.get('price') or 0.0), self._tn_effective_taxes(product), product)
                    order_line = self.env['sale.order.line'].create({
                        'name': line['name'],
                        'order_id': self.id,
                        'product_id': product.id,
                        'product_uom_qty': float(line['quantity']),
                        'price_unit': price_unit,
                    })
                    self._tn_apply_forced_taxes(order_line)
                if sku_lines:
                    _logger.info('[TN] Orden %s: productos tomados por SKU: %s', self.id_tn, ', '.join(sku_lines))
                    self.message_post(body=Markup('%s<br/>%s') % (
                        _('Productos de Tienda Nube sin vincular, tomados por SKU:'),
                        Markup('<br/>').join(sku_lines)))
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
                promotions_applied_list = (order.get('promotional_discount') or {}).get('promotions_applied') or []
                has_gateway_discount = order.get('discount_gateway') and float(order['discount_gateway']) > 0
                if order_coupons or promotions_applied_list or has_gateway_discount:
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
                        coupon_tn = self.env['coupon.tn']._tn_create_or_update_from_tn(store, coupon, update=False)
                        self.coupon_tn_ids = [(4, coupon_tn.id)]
                        discount_coupon_amount = self._tn_price_unit_without_taxes(
                            float(order['discount_coupon']), self._tn_effective_taxes(product_discount_tn), product_discount_tn)
                        order_line = self.env['sale.order.line'].create({
                            'name': 'Descuento por cupón (' + coupon['code'] + ')',
                            'order_id': self.id,
                            'product_id': product_discount_tn.id,
                            'product_uom_qty': -1,
                            'price_unit': discount_coupon_amount,
                        })
                        self._tn_apply_forced_taxes(order_line)
                    # Verificamos por promociones aplicadas
                    for promotions_applied in promotions_applied_list:
                        if self.promotions_applied_tn:
                            self.promotions_applied_tn += "Tipo: " + promotions_applied['discount_script_type'] + " - Descuento: " + promotions_applied['total_discount_amount_short'] + "\n"
                        else:
                            self.promotions_applied_tn = "Tipo: " + promotions_applied['discount_script_type'] + " - Descuento: " + promotions_applied['total_discount_amount_short'] + "\n"
                        discount_promo_amount = self._tn_price_unit_without_taxes(
                            float(promotions_applied['total_discount_amount']), self._tn_effective_taxes(product_discount_tn), product_discount_tn)
                        order_line = self.env['sale.order.line'].create({
                            'name': 'Promoción ' + promotions_applied['discount_script_type'],
                            'order_id': self.id,
                            'product_id': product_discount_tn.id,
                            'product_uom_qty': -1,
                            'price_unit': discount_promo_amount,
                        })
                        self._tn_apply_forced_taxes(order_line)

                    # Verificamos por descuento de medio de pago (gateway)
                    if has_gateway_discount:
                        gateway_name = order.get('gateway_name') or order.get('gateway') or 'Medio de pago'
                        self.discount_gateway_tn = gateway_name + ': $' + order['discount_gateway']
                        discount_gateway_amount = self._tn_price_unit_without_taxes(
                            float(order['discount_gateway']), self._tn_effective_taxes(product_discount_tn), product_discount_tn)
                        order_line = self.env['sale.order.line'].create({
                            'name': 'Descuento por medio de pago (' + gateway_name + ')',
                            'order_id': self.id,
                            'product_id': product_discount_tn.id,
                            'product_uom_qty': -1,
                            'price_unit': discount_gateway_amount,
                        })
                        self._tn_apply_forced_taxes(order_line)

                # ENVIO
                product_shipping_tn = self.env.ref('odoo_tienda_nube.product_shipping_tn')
                if not product_shipping_tn:
                    raise ValidationError(_("Producto de envio no encontrado en Odoo"))
                
                #Verificamos si tenemos que quitar impuestos
                price_shipping = self._tn_price_unit_without_taxes(
                    float(order['shipping_cost_customer']), self._tn_effective_taxes(product_shipping_tn), product_shipping_tn)

                order_line = self.env['sale.order.line'].create({
                    'name': 'Costo de Envío (' + order['shipping_option'] + ')',
                    'order_id': self.id,
                    'product_id': product_shipping_tn.id,
                    'product_uom_qty': 1,
                    'price_unit': price_shipping,
                })
                self._tn_apply_forced_taxes(order_line)

                #Verificamos si hay Almacen de salida
                # assigned_location puede venir en null (fulfillment aun sin ubicacion asignada)
                first_fulfillment = (order.get('fulfillments') or [{}])[0]
                assigned_location = (first_fulfillment.get('assigned_location') if isinstance(first_fulfillment, dict) else None) or {}
                if assigned_location.get('location_id'):
                    # Buscamos el Almacen de salida entre los centros de distribucion de la tienda
                    warehouse_id = store.location_ids.filtered(
                        lambda l: l.location_id_tn == str(assigned_location['location_id'])
                        and l.warehouse_id.company_id == self.company_id
                    ).warehouse_id[:1]
                    if not warehouse_id:
                        raise ValidationError(_("Almacen de salida no encontrada en Odoo"))
                    self.warehouse_id = warehouse_id.id

                # Verificamos si debemos confirmar la orden
                # (nunca si le faltan productos: se armaría el picking y la factura incompletos)
                if store.tn_config_confirmation_sale and self._tn_can_auto_confirm():
                    self.action_confirm()
                if not self.tn_missing_variant_ids:
                    self.env['tn.review']._tn_resolve(['order_missing:%s' % self.id, 'order_import:%s:%s' % (store.id, self.id_tn)])

                # Creamos un log
                store._tn_log('Orden de venta {0} creada'.format(self.name), 'Orden de Venta creada desde Tienda Nube', 'sale.order', self.id, 'success')
            else:
                # Creamos un log
                self.env['tn.log'].create_log('No se pudo crear Orden de Venta', 'Error al obtener orden de Tienda Nube', 'sale.order', self.id, 'error', response.text, store=store, review_key='order_import:%s:%s' % (store.id, self.id_tn), review_type='order', review_rule='order_import')
        except Exception as e:
            # Creamos un log con traceback completo para poder diagnosticar sin adivinar la linea
            self.env['tn.log'].create_log('No se pudo crear Orden de Venta', str(e), 'sale.order', self.id, 'error', traceback.format_exc(), store=self.tn_store_id, review_key='order_import:%s:%s' % (self.tn_store_id.id, self.id_tn), review_type='order', review_rule='order_import')
