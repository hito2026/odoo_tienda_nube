import logging

from markupsafe import escape

from odoo import http
from odoo.exceptions import UserError
from odoo.http import request

_logger = logging.getLogger(__name__)


class TnHubController(http.Controller):

    @http.route('/tiendanube_hub/finish', type='http', auth='user', methods=['GET'])
    def tn_hub_finish(self, ticket=None, **kwargs):
        if not ticket:
            return self._error('Falta el ticket de la central.')
        try:
            holder = request.env['tn.hub']._hub_finish(ticket)
        except UserError as e:
            _logger.warning('TN hub finish: %s', e)
            return self._error(str(e))
        return request.redirect('/web#id=%s&model=%s&view_type=form' % (holder.id, holder._name))

    def _error(self, message):
        html = ('<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><title>Tienda Nube</title></head>'
                '<body style="font-family:sans-serif;max-width:520px;margin:80px auto;text-align:center">'
                '<h2>No se pudo conectar Tienda Nube</h2><p>%s</p><p><a href="/web">Volver a Odoo</a></p>'
                '</body></html>') % escape(message)
        return request.make_response(html, headers=[('Content-Type', 'text/html; charset=utf-8')], status=400)
