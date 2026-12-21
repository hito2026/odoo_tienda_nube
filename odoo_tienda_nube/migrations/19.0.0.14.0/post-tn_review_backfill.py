import logging
import re

from odoo import SUPERUSER_ID, api, fields

_logger = logging.getLogger(__name__)

PAYMENT_RE = re.compile(r"metodo '([^']*)' y gateway '([^']*)'")
TN_ID_RE = re.compile(r'TN id: (\d+)')
ORDER_TN_RE = re.compile(r'Orden TN id (\d+)')


def migrate(cr, version):
    """Carga en Tienda Nube > Revisiones los avisos y errores de los últimos 30 días del log, y
    verifica cuáles ya se resolvieron."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    Review = env['tn.review']
    Order = env['sale.order']
    since = fields.Datetime.subtract(fields.Datetime.now(), days=30)
    logs = env['tn.log'].search([('level', 'in', ('warning', 'error')), ('date', '>=', since)], order='date asc')
    for log in logs:
        name = log.name or ''
        message = log.message or ''
        key = rule = review_type = None
        prefix = ''
        order = Order.browse(log.model_id).exists() if log.model == 'sale.order' and log.model_id else Order
        if name.startswith('Productos no encontrados') and order:
            key, review_type = 'order_missing:%s' % order.id, 'order'
            if order.state in ('draft', 'sent'):
                rule = 'order_missing_products'
                order.write({
                    'tn_missing_products': message,
                    'tn_missing_variant_ids': ','.join(TN_ID_RE.findall(message)) or False,
                })
            else:
                # Ya se confirmó (antes no se frenaba): hay que revisar entrega y factura a mano
                prefix = ('El pedido se confirmó SIN estos productos: revisar si se entregaron y '
                          'facturaron.\n\n')
        elif name.startswith('LightData: envío no encontrado') and order:
            key, rule, review_type = 'lightdata_envio:%s' % order.id, 'lightdata_envio', 'shipping'
        elif name in ('Mapeo TN sin diario configurado', 'No hay mapeo para metodo de pago TN',
                      'Mapeo de pago TN creado automaticamente', 'No se pudo crear mapeo TN automaticamente'):
            match = PAYMENT_RE.search(message)
            if match:
                gateway = '' if match.group(2) == '*' else match.group(2)
                key, rule, review_type = 'payment_mapping:%s:%s:%s' % (
                    order.tn_store_id.id, match.group(1), gateway), \
                    'payment_mapping', 'config'
        elif name == 'Orden TN no pagada':
            continue
        elif name == 'No se pudo crear Orden de Venta' and order.id_tn:
            key, rule, review_type = 'order_import:%s:%s' % (order.tn_store_id.id, order.id_tn), 'order_import', 'order'
        elif name == 'Error al importar orden de Tienda Nube':
            match = ORDER_TN_RE.search(message)
            if match:
                key, rule, review_type = 'order_import:%s:%s' % (
                    log.tn_store_id.id, match.group(1)), 'order_import', 'order'
        elif hasattr(Order, '_TN_REVIEW_RULES') and name in Order._TN_REVIEW_RULES and order:
            rule = Order._TN_REVIEW_RULES[name]
            key = '%s:%s' % (rule, order.id)
        review = Review._tn_review_from_log(log, key=key, review_type=review_type, rule=rule,
                                           store=log.tn_store_id or None)
        if review:
            vals = {'first_date': min(review.first_date, log.date), 'last_date': log.date}
            if prefix:
                vals['message'] = prefix + message
            review.write(vals)
    reviews = Review.search([('state', '=', 'open')])
    solved = reviews._tn_check()
    _logger.info('TN revisiones: %s cargadas desde el log, %s ya resueltas', len(reviews), len(solved))
