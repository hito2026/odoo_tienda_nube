# -*- coding: utf-8 -*-
import ast
import logging
import traceback

from odoo import _, api, fields, models
from odoo.fields import Domain
from odoo.exceptions import UserError, ValidationError
from odoo.tools import pdf

from odoo.addons.odoo_tienda_nube.tools import label_zpl

from .tn_store import split_ids

_logger = logging.getLogger(__name__)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    lightdata_shipping = fields.Boolean(
        'Envío LightData', compute='_compute_lightdata_shipping',
        help="El transporte de la orden de Tienda Nube es una logística que usa LightData: "
             "la etiqueta se baja de LightData y no se pide a Tienda Nube.")
    lightdata_envio_id = fields.Char(
        'ID envío LightData', copy=False, tracking=True,
        help="ID interno del envío en LightData. Se busca solo al imprimir; si LightData no lo encuentra "
             "se puede cargar a mano (lo muestra el panel de LightData).")
    lightdata_tracking_url = fields.Char('Seguimiento LightData', copy=False)

    @api.depends('id_tn', 'shipping_tn', 'shipping_pickup_type_tn', 'json_tn', 'tn_store_id.lightdata_enabled',
                 'tn_store_id.lightdata_tn_app_ids', 'tn_store_id.lightdata_tn_carrier_ids')
    def _compute_lightdata_shipping(self):
        for order in self:
            order.lightdata_shipping = order._lightdata_is_shipping()

    def _lightdata_store(self):
        """Tienda de la orden (la de LightData se configura por tienda)."""
        self.ensure_one()
        if self.tn_store_id:
            return self.tn_store_id
        try:
            return self._tn_store()
        except ValidationError:
            return self.env['tn.store']

    def _lightdata_is_shipping(self):
        self.ensure_one()
        if not self.id_tn:
            return False
        store = self._lightdata_store()
        if not store.lightdata_enabled:
            return False
        if (self.shipping_pickup_type_tn or '').strip().lower() == 'pickup':
            return False
        shipping = self.shipping_tn or ''
        if shipping.startswith('api_') and shipping[4:] in split_ids(store.lightdata_tn_carrier_ids):
            return True
        apps = split_ids(store.lightdata_tn_app_ids)
        if apps:
            for fo in self._lightdata_tn_payload().get('fulfillments') or []:
                if not isinstance(fo, dict):  # sin aggregates TN manda solo los IDs
                    continue
                carrier = (fo.get('shipping') or {}).get('carrier') or {}
                if str(carrier.get('app_id') or '') in apps:
                    return True
        return False

    def _lightdata_tn_payload(self):
        """Orden de Tienda Nube guardada en json_tn (es el repr de un dict, no JSON)."""
        self.ensure_one()
        try:
            payload = ast.literal_eval(self.json_tn or '{}')
        except (ValueError, SyntaxError):
            return {}
        return payload if isinstance(payload, dict) else {}

    @api.model
    def _lightdata_shipping_order_ids(self):
        """IDs de las órdenes que van por LightData, según la configuración de cada tienda.
        Preselecciona por SQL (transporte o app en el JSON de la orden) y confirma en Python."""
        domains = []
        for store in self.env['tn.store'].sudo().search([('lightdata_enabled', '=', True)]):
            parts = []
            carriers = ['api_%s' % c for c in split_ids(store.lightdata_tn_carrier_ids)]
            if carriers:
                parts.append([('shipping_tn', 'in', carriers)])
            for app in sorted(split_ids(store.lightdata_tn_app_ids)):
                parts.append([('json_tn', 'ilike', "'app_id': '%s'" % app)])
            if parts:
                domains.append(Domain.AND([
                    [('tn_store_id', '=', store.id), ('id_tn', '!=', False)], Domain.OR(parts)]))
        if not domains:
            return []
        orders = self.sudo().with_context(active_test=False).search(Domain.OR(domains))
        return orders.filtered(lambda o: o._lightdata_is_shipping()).ids

    # ------------------------------------------------------------------
    # Envío en LightData
    def _lightdata_refs(self):
        """Valores con los que LightData puede tener guardada la orden (id_venta / shipment id)."""
        self.ensure_one()
        refs = []
        for ref in (self.id_tn, self.number_tn):
            if ref and ref not in refs:
                refs.append(ref)
        return refs

    def _lightdata_find_envio(self):
        """ID interno del envío en LightData; si no está lo busca por la orden de Tienda Nube."""
        self.ensure_one()
        if self.lightdata_envio_id:
            return self.lightdata_envio_id
        store = self._lightdata_store()
        errors = []
        for ref in self._lightdata_refs():
            try:
                data = store._lightdata_request('/obtener-datos-shipment-ml-publico', {'idEnvio': ref})
            except UserError as e:
                errors.append('%s: %s' % (ref, e))
                continue
            did = data.get('did') if isinstance(data, dict) else None
            if did:
                self.write({
                    'lightdata_envio_id': str(did),
                    'lightdata_tracking_url': data.get('url_seguimiento') or self.lightdata_tracking_url,
                })
                self.env['tn.review']._tn_resolve('lightdata_envio:%s' % self.id)
                return self.lightdata_envio_id
            errors.append('%s: sin datos' % ref)
        raise UserError(_(
            'No se encontró el envío de LightData de la orden %s (Tienda Nube #%s).\n'
            'Cargá el "ID envío LightData" a mano en la solapa Tienda Nube de la venta '
            '(lo muestra el panel de LightData) y volvé a imprimir.\n\n%s') % (
            self.name, self.number_tn or self.id_tn, '\n'.join(errors)))

    def _lightdata_label_pdf(self):
        self.ensure_one()
        store = self._lightdata_store()
        did = self.lightdata_envio_id
        return store._lightdata_request('/obtener-etiqueta', {
            'idEnvio': int(did) if did.isdigit() else did,
            'tipoEtiqueta': int(store.lightdata_label_type or 1),
        }, expect_file=True)

    def _lightdata_label_zpl(self):
        self.ensure_one()
        store = self._lightdata_store()
        if store.lightdata_zpl_source == 'lightdata':
            did = self.lightdata_envio_id
            zpl = store._lightdata_request('/obtener-etiqueta', {
                'idEnvio': int(did) if did.isdigit() else did,
                'tipoEtiqueta': int(store.lightdata_label_type or 1),
                'zpl': 1,
            }, expect_file=True)
            return label_zpl.shift_zpl(
                zpl, dpi=int(store.tn_label_zpl_dpi or 203), offset_mm=store.tn_label_zpl_offset_mm or 0,
                left_mm=store.tn_label_zpl_left_mm or 0)
        try:
            zpl = label_zpl.pdf_to_zpl(
                self._lightdata_label_pdf(),
                dpi=int(store.tn_label_zpl_dpi or 203),
                width_mm=store.tn_label_zpl_width_mm or 100,
                height_mm=store.tn_label_zpl_height_mm or 150,
                offset_mm=store.tn_label_zpl_offset_mm or 0,
                left_mm=store.tn_label_zpl_left_mm or 0,
            )
        except label_zpl.ZplError as e:
            raise UserError(_('Etiqueta LightData de %s: %s') % (self.name, e)) from e
        return zpl.encode()

    def _lightdata_label_file(self, fmt):
        """(nombre, contenido) con la etiqueta de LightData de estas órdenes en PDF o ZPL."""
        orders = self.sorted('id')
        missing = orders.filtered(lambda o: not o.lightdata_envio_id)
        if missing:
            raise UserError(_('Las órdenes %s no tienen ID de envío LightData.') % ', '.join(missing.mapped('name')))
        ref = ', '.join(o.number_tn or o.name for o in orders)
        name = '%s envío %s (LightData).%s' % ('Etiqueta' if len(orders) == 1 else 'Etiquetas', ref, fmt)
        if fmt == 'zpl':
            return name, b''.join(order._lightdata_label_zpl() for order in orders)
        contents = [order._lightdata_label_pdf() for order in orders]
        return name, contents[0] if len(contents) == 1 else pdf.merge_pdf(contents)

    def _lightdata_label_format(self):
        fmt = self.env.context.get('tn_label_format') or self._lightdata_store().tn_label_format or 'pdf'
        return fmt if fmt in ('pdf', 'zpl') else 'pdf'

    def _lightdata_download_action(self):
        self.ensure_one()
        fmt = self._lightdata_label_format()
        if fmt == 'zpl' and self._lightdata_store().lightdata_zpl_source != 'lightdata' and not label_zpl.available():
            raise UserError(_('No se puede convertir la etiqueta a ZPL: falta la librería pypdfium2 en el servidor. '
                              'Usá la etiqueta en PDF.'))
        self._lightdata_find_envio()
        return {
            'type': 'ir.actions.act_url',
            'url': '/odoo_tienda_nube_lightdata/label_%s?order_ids=%s' % (fmt, self.id),
            'target': 'new',
        }

    # ------------------------------------------------------------------
    # Enganche con el flujo de etiquetas de Tienda Nube
    def _tn_request_labels(self, fulfillment_orders=None):
        # La app de LightData no le da etiquetas a Tienda Nube: pedirlas solo deja etiquetas FAILED
        if self._lightdata_is_shipping():
            return 0
        return super()._tn_request_labels(fulfillment_orders=fulfillment_orders)

    def _tn_request_labels_from_picking(self, picking):
        if not self._lightdata_is_shipping():
            return super()._tn_request_labels_from_picking(picking)
        # Deja el envío de LightData identificado para imprimir rápido. Nunca bloquea la validación.
        try:
            with self.env.cr.savepoint():
                self._lightdata_find_envio()
        except Exception as e:
            _logger.info('LightData: no se encontró el envío de %s al validar: %s', self.name, e)
            self.env['tn.log'].create_log(
                'LightData: envío no encontrado %s' % self.name, str(e),
                'sale.order', self.id, 'warning', traceback.format_exc(),
                review_key='lightdata_envio:%s' % self.id, review_type='shipping', review_rule='lightdata_envio')

    def _tn_print_label(self, picking=None, source=None, request=True):
        if not self._lightdata_is_shipping():
            return super()._tn_print_label(picking=picking, source=source, request=request)
        action = self._lightdata_download_action()
        (picking or self).message_post(body=_('Etiqueta de envío LightData (envío %s) impresa en %s%s por %s.') % (
            self.lightdata_envio_id, self._lightdata_label_format().upper(),
            (' %s' % source) if source else '', self.env.user.name))
        return action

    def action_tn_create_label(self):
        if not self._lightdata_is_shipping():
            return super().action_tn_create_label()
        did = self._lightdata_find_envio()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Etiqueta LightData'),
                'message': _('La etiqueta la genera LightData (envío %s). Usá "Imprimir etiqueta".') % did,
                'type': 'success',
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }

    def action_tn_refresh_labels(self):
        if not self._lightdata_is_shipping():
            return super().action_tn_refresh_labels()
        return self._tn_print_label(source=_('desde la orden de venta'))

    def action_lightdata_find_envio(self):
        """Botón: vuelve a buscar el envío en LightData (descarta el ID cargado)."""
        self.ensure_one()
        self.lightdata_envio_id = False
        did = self._lightdata_find_envio()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('LightData'),
                'message': _('Envío LightData encontrado: %s') % did,
                'type': 'success',
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }
