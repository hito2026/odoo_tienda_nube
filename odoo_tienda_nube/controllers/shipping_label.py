# -*- coding: utf-8 -*-
import logging

from odoo import http
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.http import content_disposition, request

_logger = logging.getLogger(__name__)


class TnShippingLabelController(http.Controller):

    @http.route('/odoo_tienda_nube/label_pdf', type='http', auth='user', methods=['GET'])
    def label_pdf(self, ids='', **kwargs):
        """Baja de Tienda Nube el PDF de las etiquetas y lo entrega como descarga, sin guardarlo."""
        try:
            label_ids = [int(i) for i in ids.split(',') if i.strip()]
        except ValueError:
            return request.not_found()
        labels = request.env['tn.shipping.label'].browse(label_ids).exists()
        if not labels:
            return request.not_found()
        try:
            labels.check_access_rights('read')
            labels.check_access_rule('read')
            name, content = labels._tn_pdf()
        except (AccessError, UserError, ValidationError) as e:
            return request.make_response(
                str(e), headers=[('Content-Type', 'text/plain; charset=utf-8')], status=400)
        return request.make_response(content, headers=[
            ('Content-Type', 'application/pdf'),
            ('Content-Length', len(content)),
            ('Content-Disposition', content_disposition(name)),
            ('Cache-Control', 'no-store'),
        ])
