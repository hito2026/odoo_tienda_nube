# -*- coding: utf-8 -*-
import logging
import time

import requests

from odoo import _, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

LIGHTDATA_URL = 'https://apiexterna.lightdata.com.ar/externa'
LIGHTDATA_TIMEOUT = 40
# La etiqueta suele dar 500 al primer pedido y salir bien al siguiente: espera antes de cada reintento
LIGHTDATA_LABEL_RETRY_WAITS = (1, 2)

# tipoEtiqueta de /obtener-etiqueta. En ZPL LightData solo distingue 10x10 (0) y 10x15 (el resto)
LIGHTDATA_LABEL_TYPES = [
    ('0', '10x10'),
    ('1', '10x15'),
    ('2', 'A4'),
    ('3', '10x15 con borde'),
    ('4', '10x5'),
]


def split_ids(value):
    return {v.strip() for v in (value or '').replace(';', ',').split(',') if v.strip()}


class ResCompany(models.Model):
    _inherit = 'res.company'

    lightdata_enabled = fields.Boolean(
        'Etiquetas LightData',
        help="Las órdenes de Tienda Nube enviadas con un transporte de LightData no piden la etiqueta "
             "a Tienda Nube (falla siempre): la bajan de la API de LightData.")
    lightdata_url = fields.Char('URL API LightData', default=LIGHTDATA_URL)
    lightdata_company_token = fields.Char(
        'Token de empresa LightData', groups='base.group_system',
        help="Token que LightData da a la logística (va como Bearer en el header).")
    lightdata_client_token = fields.Char(
        'Token de cliente LightData', groups='base.group_system',
        help="Token de la tienda como cliente de la logística (va en el body de cada consulta).")
    lightdata_empresa_id = fields.Char('ID empresa LightData')
    lightdata_tn_app_ids = fields.Char(
        'Apps TN de LightData', default='5687',
        help="IDs de app de Tienda Nube del transporte (fulfillments > shipping > carrier > app_id), "
             "separados por coma.")
    lightdata_tn_carrier_ids = fields.Char(
        'Transportes TN de LightData',
        help="IDs de transporte de Tienda Nube (el número de 'api_XXXX' en Envío TN), separados por coma. "
             "Alternativa a las apps.")
    lightdata_label_type = fields.Selection(LIGHTDATA_LABEL_TYPES, 'Tamaño etiqueta LightData', default='1')
    lightdata_zpl_source = fields.Selection([
        ('convert', 'Convertir el PDF (usa los DPI y el tamaño ZPL de Envíos)'),
        ('lightdata', 'ZPL generado por LightData'),
    ], 'ZPL LightData', default='convert',
        help="El ZPL de LightData viene armado para una resolución fija; si la Zebra es de otra resolución "
             "sale de otro tamaño. Convertir el PDF respeta la configuración ZPL de la compañía.")

    def _lightdata_credentials(self):
        self.ensure_one()
        company = self.sudo()
        if not (company.lightdata_company_token and company.lightdata_client_token and company.lightdata_empresa_id):
            raise UserError(_('Falta configurar LightData en la compañía %s (tokens e ID de empresa, '
                              'solapa Tienda Nube).') % self.name)
        empresa = company.lightdata_empresa_id.strip()
        return {
            'url': (company.lightdata_url or LIGHTDATA_URL).rstrip('/'),
            'company_token': company.lightdata_company_token.strip(),
            'client_token': company.lightdata_client_token.strip(),
            'empresa': int(empresa) if empresa.isdigit() else empresa,
        }

    @staticmethod
    def _lightdata_error_text(data, response):
        if isinstance(data, dict):
            parts = [data.get('message'), data.get('error'), data.get('upstreamPreview')]
            text = ' — '.join(str(p) for p in parts if p)
            if text:
                return text
        return (response.text or response.reason or '')[:500]

    def _lightdata_request(self, path, payload=None, method='POST', client_token=True, expect_file=False):
        """Llama a la API externa de LightData.

        Agrega idEmpresa y, si client_token, el token de cliente (en el body o en la query si es GET).
        Devuelve 'data' del sobre {success, message, data}, o los bytes si expect_file."""
        creds = self._lightdata_credentials()
        values = dict(payload or {})
        values.setdefault('idEmpresa', creds['empresa'])
        if client_token:
            values.setdefault('token', creds['client_token'])
        kwargs = {'params': values} if method == 'GET' else {'json': values}
        waits = list(LIGHTDATA_LABEL_RETRY_WAITS) if expect_file else []
        while True:
            try:
                response = requests.request(
                    method, creds['url'] + path, timeout=LIGHTDATA_TIMEOUT,
                    headers={'Authorization': 'Bearer %s' % creds['company_token'], 'Accept': '*/*'}, **kwargs)
            except requests.RequestException as e:
                raise UserError(_('No se pudo conectar con LightData: %s') % e) from e
            if response.status_code < 500 or not waits:
                break
            _logger.info('LightData %s %s -> %s, se reintenta', method, path, response.status_code)
            time.sleep(waits.pop(0))
        content_type = (response.headers.get('Content-Type') or '').lower()
        if expect_file and response.ok and 'json' not in content_type:
            if not response.content:
                raise UserError(_('LightData devolvió una etiqueta vacía.'))
            return response.content
        try:
            data = response.json()
        except ValueError:
            data = None
        if not response.ok or not isinstance(data, dict) or data.get('success') is False:
            _logger.info('LightData %s %s -> %s %s', method, path, response.status_code, response.text[:500])
            raise UserError(_('LightData rechazó la consulta (%s %s): %s') % (
                response.status_code, path, self._lightdata_error_text(data, response)))
        if expect_file:
            raise UserError(_('LightData no devolvió el archivo de la etiqueta: %s') % (data.get('message') or data))
        return data.get('data', data)

    def action_lightdata_test(self):
        """Prueba las credenciales listando los servicios de la logística."""
        self.ensure_one()
        services = self._lightdata_request('/servicios-disponibles', method='GET', client_token=False) or []
        names = ', '.join(str(s.get('nombre') or s.get('didServicio')) for s in services if isinstance(s, dict))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('LightData'),
                'message': _('Conexión correcta. Servicios: %s') % (names or '-'),
                'type': 'success',
            },
        }
