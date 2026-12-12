# -*- coding: utf-8 -*-
from odoo import http
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.http import content_disposition, request


class LightdataLabelController(http.Controller):

    @http.route('/odoo_tienda_nube_lightdata/label_pdf', type='http', auth='user', methods=['GET'])
    def label_pdf(self, order_ids='', **kwargs):
        """Baja de LightData la etiqueta en PDF y la entrega como descarga, sin guardarla."""
        return self._label_file(order_ids, 'pdf', 'application/pdf')

    @http.route('/odoo_tienda_nube_lightdata/label_zpl', type='http', auth='user', methods=['GET'])
    def label_zpl(self, order_ids='', **kwargs):
        return self._label_file(order_ids, 'zpl', 'application/octet-stream')

    def _label_file(self, order_ids, fmt, content_type):
        try:
            ids = [int(i) for i in order_ids.split(',') if i.strip()]
        except ValueError:
            return request.not_found()
        orders = request.env['sale.order'].browse(ids).exists()
        if not orders:
            return request.not_found()
        try:
            orders.check_access_rights('read')
            orders.check_access_rule('read')
            name, content = orders._lightdata_label_file(fmt)
        except (AccessError, UserError, ValidationError) as e:
            return request.make_response(
                str(e), headers=[('Content-Type', 'text/plain; charset=utf-8')], status=400)
        return request.make_response(content, headers=[
            ('Content-Type', content_type),
            ('Content-Length', len(content)),
            ('Content-Disposition', content_disposition(name)),
            ('Cache-Control', 'no-store'),
        ])
