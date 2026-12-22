# -*- coding: utf-8 -*-
import base64
import logging
import time
import traceback
from datetime import timedelta

import requests

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import pdf

from ..tools import label_zpl

_logger = logging.getLogger(__name__)

LABEL_STATUS = [
    ('STARTED', 'Solicitada'),
    ('IN_PROGRESS', 'En proceso'),
    ('READY_TO_DOWNLOAD', 'Preparando documento'),
    ('READY_TO_USE', 'Lista'),
    ('DOWNLOADED', 'Descargada'),
    ('SUSPENDED', 'Suspendida'),
    ('FAILED', 'Fallida'),
    ('CANCELED', 'Cancelada'),
]
# Tienda Nube permite descargar el documento en estos estados
LABEL_READY = ('READY_TO_USE', 'DOWNLOADED')
# Etiquetas que ya no sirven: el fulfillment order admite pedir otra
LABEL_DEAD = ('FAILED', 'CANCELED')
# El carrier todavía la está generando (pasan solas a FAILED a los 30 min)
LABEL_PENDING = ('STARTED', 'IN_PROGRESS', 'READY_TO_DOWNLOAD')
# Se pueden cancelar (TN no permite cancelar en READY_TO_DOWNLOAD ni desde estados finales de fallo)
LABEL_CANCELABLE = ('STARTED', 'IN_PROGRESS', 'READY_TO_USE', 'DOWNLOADED')
# Al imprimir una etiqueta recién pedida se espera hasta TRIES x SECONDS a que esté lista
LABEL_WAIT_TRIES = 4
LABEL_WAIT_SECONDS = 2
# Fulfillment orders a los que no tiene sentido pedirles etiqueta
FO_CLOSED = ('DELIVERED', 'CANCELED', 'CANCELLED')
# Fulfillment orders que todavía se pueden marcar como empaquetados
FO_PACKABLE = ('UNPACKED', 'IN_PREPARATION')

# Motivos de fallo de la Labels API, con qué hacer en cada caso
LABEL_REASON_HELP = {
    'INSUFFICIENT_FUND_ERROR': 'Saldo insuficiente en la cuenta del transportista con la que Tienda Nube genera '
                               'la etiqueta (Envío Nube / cuenta de envíos de la tienda; no es el saldo de ventas '
                               'de Pago Nube). Cargá saldo en esa cuenta y volvé a generar la etiqueta.',
    'BALANCE_ERROR': 'Saldo insuficiente en la cuenta del transportista. Cargá saldo y volvé a generar la etiqueta.',
    'AUTHORIZATION_ERROR': 'El transportista rechazó la autorización de la cuenta de envíos de la tienda.',
    'CARRIER_UNAVAILABLE_ERROR': 'El método de envío de la orden no admite etiquetas por API '
                                 '(solo transportistas nativos o de apps).',
    'CARRIER_NOT_FOUND': 'Tienda Nube no encontró el transportista del envío.',
    'CARRIER_DOCUMENT_ERROR': 'El transportista no pudo generar el documento de la etiqueta.',
    'CARRIER_ERROR': 'Error del transportista al generar la etiqueta.',
    'LIMIT_ERROR': 'Se alcanzó el límite de etiquetas para el envío.',
}


def tn_label_reason_text(reason):
    """Texto legible para el objeto reason {type, message} de la Labels API."""
    if not reason:
        return ''
    if isinstance(reason, str):
        return reason
    kind = reason.get('type') or ''
    message = reason.get('message') or ''
    text = ('%s: %s' % (kind, message)).strip(': ')
    help_text = LABEL_REASON_HELP.get(kind)
    return '%s — %s' % (help_text, text) if help_text else text


class TnShippingLabel(models.Model):
    _name = 'tn.shipping.label'
    _description = 'Etiqueta de envío Tienda Nube'
    _order = 'create_date desc'
    _rec_name = 'label_id'

    _sql_constraints = [
        ('label_id_uniq', 'unique(label_id)', 'La etiqueta de Tienda Nube ya está registrada.'),
    ]

    sale_order_id = fields.Many2one('sale.order', 'Orden de venta', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='sale_order_id.company_id', store=True)
    fulfillment_order_id = fields.Char('Fulfillment Order TN', required=True)
    label_id = fields.Char('ID etiqueta TN', required=True, index=True)
    status = fields.Selection(LABEL_STATUS, string='Estado', default='STARTED')
    tracking_code = fields.Char('Código de seguimiento')
    tracking_url = fields.Char('URL de seguimiento')
    reason = fields.Text('Motivo', help='Motivo informado por Tienda Nube o el transportista (fallo, cancelación)')
    attachment_id = fields.Many2one('ir.attachment', 'PDF', ondelete='set null')

    def _tn_company(self):
        return self.sale_order_id._tn_company()

    def _update_from_tn(self, data):
        """Actualiza la etiqueta con el objeto FulfillmentOrderLabel de la API."""
        tracking = data.get('tracking_info') or {}
        history = data.get('status_history') or []
        last_reason = next((h.get('reason') for h in reversed(history) if h.get('reason')), None)
        reason = data.get('reason') or last_reason or {}
        vals = {
            'status': data.get('status') or self.status,
            'tracking_code': tracking.get('code') or self.tracking_code,
            'tracking_url': tracking.get('url') or self.tracking_url,
        }
        if reason:
            vals['reason'] = tn_label_reason_text(reason)
        self.write(vals)

    def action_download(self):
        """Descarga el PDF de la etiqueta (o de varias en un solo PDF) sin guardarlo en Odoo."""
        return self._tn_download_action('pdf')

    def action_download_zpl(self):
        """Descarga la etiqueta convertida a ZPL para impresoras Zebra, sin guardarla en Odoo."""
        return self._tn_download_action('zpl')

    def _tn_cancel(self, message=None):
        """Cancela en Tienda Nube las etiquetas cancelables (PATCH /fulfillment-orders/labels/status).
        El transportista puede rechazarla (p. ej. ya despachada). Devuelve (canceladas, [(etiqueta, error)])."""
        labels = self.filtered(lambda l: l.status in LABEL_CANCELABLE)
        canceled, errors = self.browse(), []
        for order in labels.mapped('sale_order_id'):
            order_labels = labels.filtered(lambda l: l.sale_order_id == order)
            body = []
            for fo in sorted(set(order_labels.mapped('fulfillment_order_id'))):
                body.append({'id': fo, 'labels': [{
                    'id': l.label_id,
                    'status': 'CANCELED',
                    'reason': {'type': 'OTHER_ERROR', 'message': message or 'Cancelada desde Odoo'},
                } for l in order_labels.filtered(lambda l: l.fulfillment_order_id == fo)]})
            result = order._tn_company()._tn_labels_request(
                'PATCH', '/fulfillment-orders/labels/status', json=body) or []
            for fo in result:
                for data in fo.get('labels') or []:
                    label = order_labels.filtered(lambda l: l.label_id == data.get('id'))
                    if not label:
                        continue
                    error = data.get('error')
                    if error:
                        errors.append((label, ('%s: %s' % (error.get('code') or '', error.get('message') or '')).strip(': ')))
                        data = dict(data)
                        data.pop('reason', None)
                    label._update_from_tn(data)
                    if label.status == 'CANCELED':
                        canceled |= label
            # Lo que TN no devolvió explícitamente se refresca leyendo la orden
            answered = canceled | self.browse([l.id for l, _e in errors])
            if order_labels - answered:
                order._tn_refresh_labels()
                canceled |= order_labels.filtered(lambda l: l.status == 'CANCELED')
        if canceled:
            for order in canceled.mapped('sale_order_id'):
                order.message_post(body=_('Etiqueta de envío cancelada en Tienda Nube: %s.') % ', '.join(
                    canceled.filtered(lambda l: l.sale_order_id == order).mapped('label_id')))
        return canceled, errors

    def _tn_cancel_notification(self, canceled, errors):
        if errors:
            message = _('No se pudo cancelar: %s') % '; '.join('%s (%s)' % (l.label_id, e) for l, e in errors)
            kind = 'danger'
        elif canceled:
            message, kind = _('Etiqueta cancelada en Tienda Nube (%s).') % len(canceled), 'success'
        else:
            message, kind = _('No hay etiquetas para cancelar (solo se pueden cancelar las solicitadas, en proceso, '
                              'listas o descargadas).'), 'warning'
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': _('Cancelar etiqueta Tienda Nube'), 'message': message, 'type': kind,
                       'sticky': kind == 'danger',
                       'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'}},
        }

    def action_tn_cancel(self):
        """Cancela estas etiquetas en Tienda Nube (botón en la lista de etiquetas)."""
        for order in self.mapped('sale_order_id'):
            order._tn_refresh_labels()
        return self._tn_cancel_notification(*self._tn_cancel())

    def _tn_check_ready(self):
        for label in self:
            if label.status not in LABEL_READY:
                raise ValidationError(_(
                    'La etiqueta %s todavía no está lista para descargar (estado: %s). '
                    'Usá "Actualizar etiquetas" en unos minutos.') % (
                    label.label_id, dict(LABEL_STATUS).get(label.status, label.status)))

    def _tn_label_format(self, fmt=None):
        """Formato a bajar: el pedido explícito (botón PDF/ZPL), el del contexto o el de la compañía."""
        fmt = fmt or self.env.context.get('tn_label_format') or self[:1]._tn_company().tn_label_format or 'pdf'
        return fmt if fmt in ('pdf', 'zpl') else 'pdf'

    def _tn_download_action(self, fmt=None):
        """URL que baja la etiqueta en el momento desde Tienda Nube (no se guarda adjunto)."""
        self._tn_check_ready()
        fmt = self._tn_label_format(fmt)
        if fmt == 'zpl' and not label_zpl.available():
            raise UserError(_(
                'No se puede convertir la etiqueta a ZPL: falta instalar la librería pypdfium2 en el servidor '
                '(está en el requirements.txt del módulo). Mientras tanto usá la etiqueta en PDF.'))
        return {
            'type': 'ir.actions.act_url',
            'url': '/odoo_tienda_nube/label_%s?ids=%s' % (fmt, ','.join(str(i) for i in self.sorted('id').ids)),
            'target': 'new',
        }

    def _tn_pdf_bytes(self):
        """PDF de una etiqueta. Usa el adjunto si quedó guardado de versiones anteriores;
        si no, lo pide a Tienda Nube (la URL de descarga que devuelve TN es temporal)."""
        self.ensure_one()
        self._tn_check_ready()
        if self.attachment_id:
            return base64.b64decode(self.attachment_id.datas)
        docs = self._tn_company()._tn_labels_request(
            'POST',
            '/fulfillment-orders/%s/labels/%s/download' % (self.fulfillment_order_id, self.label_id),
            params={'format': 'PDF', 'types': 'LABEL'},
        ) or []
        doc = next((d for d in docs if d.get('type') == 'LABEL'), docs[0] if docs else None)
        if not doc or not doc.get('url'):
            raise ValidationError(_('Tienda Nube no devolvió el documento de la etiqueta %s.') % self.label_id)
        response = requests.get(doc['url'], timeout=60)
        response.raise_for_status()
        if self.status != 'DOWNLOADED':
            self.status = 'DOWNLOADED'
        return response.content

    def _tn_pdf(self):
        """(nombre de archivo, contenido) con todas las etiquetas en un solo PDF."""
        labels = self.sorted('id')
        contents = [label._tn_pdf_bytes() for label in labels]
        content = contents[0] if len(contents) == 1 else pdf.merge_pdf(contents)
        return self._tn_file_name(labels, 'pdf'), content

    def _tn_file_name(self, labels, extension):
        ref = ', '.join(o.number_tn or o.name for o in labels.mapped('sale_order_id'))
        if len(labels) == 1:
            return 'Etiqueta envío %s (%s).%s' % (ref, labels.label_id[-6:], extension)
        return 'Etiquetas envío %s.%s' % (ref, extension)

    def _tn_zpl(self):
        """(nombre de archivo, contenido) en ZPL para Zebra: una etiqueta por página de cada PDF."""
        labels = self.sorted('id')
        company = labels[:1]._tn_company()
        parts = []
        for label in labels:
            try:
                parts.append(label_zpl.pdf_to_zpl(
                    label._tn_pdf_bytes(),
                    dpi=int(company.tn_label_zpl_dpi or 203),
                    width_mm=company.tn_label_zpl_width_mm or 100,
                    height_mm=company.tn_label_zpl_height_mm or 150,
                    offset_mm=company.tn_label_zpl_offset_mm or 0,
                    start_mm=company.tn_label_zpl_start_mm or 0,
                    left_mm=company.tn_label_zpl_left_mm or 0,
                ))
            except label_zpl.ZplError as e:
                raise UserError(_('Etiqueta %s: %s') % (label.label_id, e)) from e
        return self._tn_file_name(labels, 'zpl'), ''.join(parts).encode()

    @api.model
    def cron_refresh_labels(self):
        """Actualiza el estado de las etiquetas en curso (el PDF no se guarda: se baja al imprimir)."""
        since = fields.Datetime.now() - timedelta(days=3)
        labels = self.search([('create_date', '>=', since), ('status', 'in', LABEL_PENDING)])
        for order in labels.mapped('sale_order_id'):
            try:
                with self.env.cr.savepoint():
                    order._tn_refresh_labels()
            except Exception as e:
                _logger.warning('Etiquetas TN: no se pudo actualizar %s: %s', order.name, e)
                self.env['tn.log'].create_log(
                    'Etiquetas TN: error al actualizar %s' % order.name, str(e),
                    'sale.order', order.id, 'error', traceback.format_exc())


class SaleOrderTnLabel(models.Model):
    _inherit = 'sale.order'

    tn_label_ids = fields.One2many('tn.shipping.label', 'sale_order_id', string='Etiquetas de envío TN')
    tn_cancelled_in_tn = fields.Boolean(
        'Cancelada en Tienda Nube', copy=False, readonly=True, index=True,
        help="Tienda Nube avisó (webhook order/cancelled) que la orden se canceló allá.")
    tn_label_count = fields.Integer(compute='_compute_tn_label_count')
    tn_label_format = fields.Selection(related='company_id.tn_label_format')

    @api.depends('tn_label_ids')
    def _compute_tn_label_count(self):
        for order in self:
            order.tn_label_count = len(order.tn_label_ids)

    def _tn_company(self):
        self.ensure_one()
        if self.company_id.tiendanube_id:
            return self.company_id
        company = self.env['res.company'].sudo().search([('tiendanube_id', '=', self.store_id_tn)], limit=1) \
            if self.store_id_tn else False
        if not company:
            raise ValidationError(_('No se encontró la empresa de Tienda Nube de la orden %s.') % self.name)
        return company

    def _tn_fulfillment_orders(self):
        self.ensure_one()
        if not self.id_tn:
            raise ValidationError(_('La orden %s no está vinculada a Tienda Nube.') % self.name)
        return self._tn_company()._tn_labels_request(
            'GET', '/orders/%s/fulfillment-orders' % self.id_tn) or []

    def _tn_sync_labels(self, fulfillment_orders):
        """Crea/actualiza tn.shipping.label a partir de una lista de {id, labels: [...]}."""
        self.ensure_one()
        Label = self.env['tn.shipping.label']
        for fo in fulfillment_orders:
            for data in fo.get('labels') or []:
                label = Label.search([('label_id', '=', data['id'])], limit=1)
                if not label:
                    label = Label.create({
                        'sale_order_id': self.id,
                        'fulfillment_order_id': fo['id'],
                        'label_id': data['id'],
                    })
                label._update_from_tn(data)

    def _tn_refresh_labels(self):
        self.ensure_one()
        self._tn_sync_labels(self._tn_fulfillment_orders())

    def _tn_request_labels(self, fulfillment_orders=None):
        """Pide etiqueta para los fulfillment orders abiertos sin etiqueta vigente.
        Devuelve la cantidad pedida (0 si no había nada para pedir)."""
        self.ensure_one()
        company = self._tn_company()
        if fulfillment_orders is None:
            fulfillment_orders = self._tn_fulfillment_orders()
            self._tn_sync_labels(fulfillment_orders)

        with_label = self.tn_label_ids.filtered(lambda l: l.status not in LABEL_DEAD).mapped('fulfillment_order_id')
        to_request = [
            fo for fo in fulfillment_orders
            if fo.get('status') not in FO_CLOSED and fo['id'] not in with_label
        ]
        if not to_request:
            return 0

        result = company._tn_labels_request(
            'POST', '/fulfillment-orders/labels', json=[{'id': fo['id']} for fo in to_request])
        self._tn_sync_labels(result or [])
        self.message_post(body=_(
            'Etiqueta de envío solicitada a Tienda Nube (%s envío/s). Se descarga sola cuando '
            'el transportista la genera, o con "Actualizar etiquetas".') % len(to_request))
        self.env['tn.log'].create_log(
            'Etiqueta solicitada %s' % self.name, 'Fulfillment orders: %s' % ', '.join(fo['id'] for fo in to_request),
            'sale.order', self.id, 'success')
        return len(to_request)

    def action_tn_create_label(self):
        """Pide a Tienda Nube la etiqueta de envío de cada fulfillment order abierto."""
        self.ensure_one()
        if not self._tn_request_labels():
            raise ValidationError(_(
                'No hay envíos para etiquetar en la orden %s: ya tienen etiqueta vigente '
                'o están entregados/cancelados.') % self.name)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Etiqueta solicitada'),
                'message': _('Tienda Nube está generando la etiqueta. Suele tardar unos segundos.'),
                'type': 'success',
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }

    def action_tn_refresh_labels(self):
        """Trae el estado de las etiquetas y descarga las listas."""
        self.ensure_one()
        self._tn_refresh_labels()
        ready = self._tn_labels_to_print()
        if ready:
            return ready._tn_download_action()
        pending = self.tn_label_ids.filtered(lambda l: l.status in LABEL_PENDING)
        failed = self.tn_label_ids.filtered(lambda l: l.status in LABEL_DEAD)
        if pending:
            message, kind = _('La etiqueta todavía se está generando. Probá de nuevo en un momento.'), 'info'
        elif failed:
            message, kind = _('La etiqueta falló: %s') % (failed[0].reason or failed[0].status), 'danger'
        else:
            message, kind = _('La orden no tiene etiquetas en Tienda Nube.'), 'warning'
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': _('Etiquetas Tienda Nube'), 'message': message, 'type': kind},
        }

    # ------------------------------------------------------------------
    # Impresión
    def _tn_labels_to_print(self):
        """Última etiqueta lista de cada envío (fulfillment order)."""
        self.ensure_one()
        labels = self.env['tn.shipping.label']
        seen = set()
        for label in self.tn_label_ids.filtered(lambda l: l.status in LABEL_READY).sorted('id', reverse=True):
            if label.fulfillment_order_id not in seen:
                seen.add(label.fulfillment_order_id)
                labels |= label
        return labels

    def _tn_wait_labels(self):
        """Espera unos segundos a que el transportista genere la etiqueta recién pedida."""
        for _attempt in range(LABEL_WAIT_TRIES):
            if not self.tn_label_ids.filtered(lambda l: l.status in LABEL_PENDING):
                return
            time.sleep(LABEL_WAIT_SECONDS)
            self._tn_refresh_labels()

    def _tn_print_label(self, picking=None, source=None, request=True):
        """Devuelve la acción que abre el PDF de la etiqueta de la orden.

        Si no tiene etiqueta vigente y request=True la pide a Tienda Nube (puede tener costo)
        y espera unos segundos a que esté. Si sigue sin estar, devuelve un aviso."""
        self.ensure_one()
        fulfillment_orders = self._tn_fulfillment_orders()
        self._tn_sync_labels(fulfillment_orders)
        requested = 0
        if request and not self.tn_label_ids.filtered(lambda l: l.status in LABEL_PENDING):
            requested = self._tn_request_labels(fulfillment_orders)
        if requested or self.tn_label_ids.filtered(lambda l: l.status in LABEL_PENDING):
            self._tn_wait_labels()

        labels = self._tn_labels_to_print()
        if not labels:
            return self._tn_print_label_notice()
        action = labels._tn_download_action()
        record = picking or self
        record.message_post(body=_('Etiqueta de envío Tienda Nube impresa en %s%s por %s.') % (
            labels._tn_label_format().upper(), (' %s' % source) if source else '', self.env.user.name))
        return action

    def _tn_print_label_notice(self):
        pending = self.tn_label_ids.filtered(lambda l: l.status in LABEL_PENDING)
        failed = self.tn_label_ids.filtered(lambda l: l.status in LABEL_DEAD)
        if pending:
            message, kind = _('La etiqueta todavía se está generando. Volvé a imprimir en unos segundos.'), 'warning'
        elif failed:
            message, kind = _('La etiqueta falló: %s') % (failed[0].reason or failed[0].status), 'danger'
        else:
            message, kind = _('La orden %s no tiene etiqueta de envío en Tienda Nube.') % self.name, 'warning'
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': _('Etiqueta Tienda Nube'), 'message': message, 'type': kind, 'sticky': kind == 'danger'},
        }

    def action_tn_print_label(self):
        return self._tn_print_label(source=_('desde la orden de venta'))

    def action_tn_cancel_labels(self):
        """Cancela en Tienda Nube las etiquetas vigentes de la orden."""
        self.ensure_one()
        self._tn_refresh_labels()
        return self.tn_label_ids._tn_cancel_notification(*self.tn_label_ids._tn_cancel())

    def _action_cancel(self):
        res = super()._action_cancel()
        for order in self.filtered(lambda o: o.id_tn and o.tn_label_ids):
            order._tn_cancel_labels_on_order_cancel()
        return res

    def _tn_cancel_from_tn(self):
        """La orden se canceló en Tienda Nube (webhook order/cancelled).

        Si no tiene nada entregado ni facturado se cancela en Odoo (pickings, facturas en borrador
        y etiquetas). Si ya tiene movimientos hechos o facturas publicadas no se toca: se cancelan
        las etiquetas y se deja una actividad para revisarla a mano."""
        self.ensure_one()
        first_time = not self.tn_cancelled_in_tn
        self.tn_cancelled_in_tn = True
        if self.state == 'cancel':
            return 'already'
        done = self.picking_ids.filtered(lambda p: p.state == 'done')
        posted = self.invoice_ids.filtered(lambda m: m.state == 'posted')
        if not done and not posted and not self.locked:
            self._action_cancel()
            self.message_post(body=_('Venta cancelada automáticamente: se canceló en Tienda Nube.'))
            return 'cancelled'
        if not first_time:
            return 'review'
        if self.tn_label_ids:
            self._tn_cancel_labels_on_order_cancel()
        reasons = []
        if done:
            reasons.append(_('transferencias hechas: %s') % ', '.join(done.mapped('name')))
        if posted:
            reasons.append(_('facturas publicadas: %s') % ', '.join(posted.mapped('name')))
        if self.locked:
            reasons.append(_('la orden está bloqueada'))
        note = _('La orden se canceló en Tienda Nube pero no se canceló en Odoo (%s). Revisar devolución, '
                 'nota de crédito o reintegro.') % '; '.join(reasons)
        self.message_post(body=note)
        self.activity_schedule(
            'mail.mail_activity_data_todo', summary=_('Cancelada en Tienda Nube: revisar'), note=note,
            user_id=self.user_id.id or self.env.ref('base.user_admin').id)
        return 'review'

    def _tn_cancel_labels_on_order_cancel(self):
        """Al cancelar la venta en Odoo cancela sus etiquetas en TN. Nunca bloquea la cancelación."""
        self.ensure_one()
        try:
            # sudo: quien cancela la venta puede no tener acceso a las líneas de venta ni a las etiquetas
            order = self.sudo()
            with self.env.cr.savepoint():
                order._tn_refresh_labels()
                canceled, errors = order.tn_label_ids._tn_cancel(message='Venta cancelada en Odoo')
        except Exception as e:
            _logger.warning('TN: no se pudieron cancelar las etiquetas de %s: %s', self.name, e)
            self.env['tn.log'].create_log(
                'Etiqueta TN: error al cancelar %s' % self.name, str(e),
                'sale.order', self.id, 'error', traceback.format_exc())
            self.message_post(body=_('No se pudo cancelar la etiqueta de envío en Tienda Nube: %s') % e)
            return
        for label, error in errors:
            self.message_post(body=_('Tienda Nube no canceló la etiqueta %s: %s') % (label.label_id, error))

    def _tn_request_labels_from_picking(self, picking):
        """Pide la etiqueta al validar una transferencia, para que esté lista al imprimir.
        Nunca bloquea la validación: los errores quedan en el chatter y en el log."""
        self.ensure_one()
        try:
            with self.env.cr.savepoint():
                requested = self._tn_request_labels()
        except Exception as e:
            _logger.warning('TN: no se pudo pedir la etiqueta de %s: %s', self.name, e)
            self.env['tn.log'].create_log(
                'Etiqueta TN: error al pedir %s' % self.name, str(e),
                'sale.order', self.id, 'error', traceback.format_exc())
            picking.message_post(body=_('No se pudo pedir la etiqueta de envío a Tienda Nube al validar %s: %s')
                                 % (picking.name, e))
            return
        if requested:
            picking.message_post(body=_('Etiqueta de envío pedida a Tienda Nube al validar %s.') % picking.name)

    # ------------------------------------------------------------------
    # Empaquetado
    def _tn_mark_packed(self):
        """Pasa a PACKED los fulfillment orders de la orden que todavía no se empaquetaron.
        Devuelve (ids marcados, fulfillment orders leídos)."""
        self.ensure_one()
        company = self._tn_company()
        fulfillment_orders = self._tn_fulfillment_orders()
        packed = []
        for fo in fulfillment_orders:
            if fo.get('status') in FO_PACKABLE:
                company._tn_labels_request(
                    'PATCH', '/orders/%s/fulfillment-orders/%s' % (self.id_tn, fo['id']),
                    json={'status': 'PACKED'})
                packed.append(fo['id'])
        if packed:
            self.env['tn.log'].create_log(
                'Empaquetado en TN %s' % self.name, 'Fulfillment orders: %s' % ', '.join(packed),
                'sale.order', self.id, 'success')
        return packed, fulfillment_orders

    def _tn_mark_packed_from_picking(self, picking):
        """Marca la orden como empaquetada en TN al validar una transferencia.
        Nunca bloquea la validación: los errores quedan en el chatter y en el log."""
        self.ensure_one()
        try:
            with self.env.cr.savepoint():
                packed, _fos = self._tn_mark_packed()
        except Exception as e:
            _logger.warning('TN: no se pudo marcar empaquetada %s: %s', self.name, e)
            self.env['tn.log'].create_log(
                'Empaquetado en TN: error en %s' % self.name, str(e),
                'sale.order', self.id, 'error', traceback.format_exc())
            self.message_post(body=_('No se pudo marcar la orden como empaquetada en Tienda Nube al validar %s: %s')
                              % (picking.name, e))
            return
        if packed:
            self.message_post(body=_('Orden marcada como empaquetada en Tienda Nube al validar %s.') % picking.name)

    def action_tn_mark_packed(self):
        self.ensure_one()
        packed, fulfillment_orders = self._tn_mark_packed()
        if not packed:
            states = ', '.join(sorted({fo.get('status') or '?' for fo in fulfillment_orders})) or '-'
            raise ValidationError(_(
                'No hay envíos para marcar como empaquetados en la orden %s (estado en Tienda Nube: %s).')
                % (self.name, states))
        self.message_post(body=_('Orden marcada como empaquetada en Tienda Nube (%s envío/s).') % len(packed))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Tienda Nube'),
                'message': _('Orden marcada como empaquetada.'),
                'type': 'success',
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }
