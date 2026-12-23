import hashlib
import hmac
import json
import logging
import time
from urllib.parse import urlencode

import requests

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

PARAM_URL = 'odoo_tienda_nube_hub.url'
PARAM_CODE = 'odoo_tienda_nube_hub.code'
PARAM_KEY = 'odoo_tienda_nube_hub.key'
PARAM_TARGET = 'odoo_tienda_nube_hub.target.%s'
TARGET_TTL = 30 * 60

# Dónde guarda el conector el token de cada tienda en esta versión
HOLDER_MODEL = 'res.company'


class TnHub(models.AbstractModel):
    """Conexión con la central Hitofusion: pide la autorización OAuth y retira el token.

    La central (instancia Hitofusion, módulo tiendanube_connector_hub) es la URL de
    redirección de la app en Tienda Nube. Este Odoo nunca ve el client_secret: recibe
    solo el token de sus tiendas, por servidor y con una firma HMAC."""

    _name = 'tn.hub'
    _description = 'Tienda Nube – conexión con la central'

    # ── Configuración y firma ───────────────────────────────────────────────

    @api.model
    def _hub_config(self, raise_if_missing=True):
        ICP = self.env['ir.config_parameter'].sudo()
        url = (ICP.get_param(PARAM_URL) or '').strip().rstrip('/')
        code = (ICP.get_param(PARAM_CODE) or '').strip()
        key = (ICP.get_param(PARAM_KEY) or '').strip()
        if raise_if_missing and not (url and code and key):
            raise UserError(_('Falta configurar la central de Tienda Nube (Ajustes → Tienda Nube: '
                              'URL de la central, código de instancia y clave).'))
        return url, code, key

    @api.model
    def _hub_sign(self, key, message):
        if isinstance(message, str):
            message = message.encode()
        return hmac.new(key.encode(), message, hashlib.sha256).hexdigest()

    # ── Conexión (navegador) ────────────────────────────────────────────────

    @api.model
    def _hub_connect_url(self):
        url, code, key = self._hub_config()
        ts = str(int(time.time()))
        sig = self._hub_sign(key, 'connect|%s|%s' % (code, ts))
        return url + '/tiendanube/hub/connect?' + urlencode({'instance': code, 'ts': ts, 'sig': sig})

    @api.model
    def _hub_action_connect(self, holder):
        """Recuerda qué registro inició la conexión y abre la autorización."""
        self._check_admin()
        holder.ensure_one()
        if not holder.sudo().tn_pricelist_id:
            # Se valida antes de ir a Tienda Nube: después ya no hay vuelta atrás sin re-autorizar.
            self._hub_default_pricelist(holder)
        connect_url = self._hub_connect_url()
        self.env['ir.config_parameter'].sudo().set_param(
            PARAM_TARGET % self.env.uid, '%s|%s' % (holder.id, int(time.time())))
        return {'type': 'ir.actions.act_url', 'url': connect_url, 'target': 'self'}

    @api.model
    def _hub_pop_target(self):
        ICP = self.env['ir.config_parameter'].sudo()
        key = PARAM_TARGET % self.env.uid
        raw = ICP.get_param(key)
        if raw:
            ICP.set_param(key, False)
        try:
            holder_id, ts = (int(x) for x in (raw or '').split('|'))
        except ValueError:
            return self.env[HOLDER_MODEL]
        if time.time() - ts > TARGET_TTL:
            return self.env[HOLDER_MODEL]
        return self.env[HOLDER_MODEL].sudo().with_context(active_test=False).browse(holder_id).exists()

    # ── Retiro del token (servidor a servidor) ──────────────────────────────

    @api.model
    def _hub_claim(self, payload):
        url, code, key = self._hub_config()
        body = json.dumps(payload).encode()
        ts = str(int(time.time()))
        headers = {
            'Content-Type': 'application/json',
            'X-TN-Hub-Instance': code,
            'X-TN-Hub-Timestamp': ts,
            'X-TN-Hub-Signature': self._hub_sign(key, ts.encode() + b'.' + body),
        }
        try:
            resp = requests.post(url + '/tiendanube/hub/claim', data=body, headers=headers, timeout=20)
        except requests.RequestException as e:
            raise UserError(_('No se pudo conectar con la central de Tienda Nube: %s') % e)
        try:
            data = resp.json()
        except ValueError:
            data = {}
        if resp.status_code != 200:
            raise UserError(_('La central de Tienda Nube rechazó el pedido (%(status)s): %(error)s') % {
                'status': resp.status_code, 'error': data.get('error') or resp.text[:200]})
        return data.get('stores') or []

    # ── Aplicar tokens ──────────────────────────────────────────────────────

    @api.model
    def _hub_find_holder(self, store_id):
        return self.env[HOLDER_MODEL].sudo().with_context(active_test=False).search(
            [('tiendanube_id', '=', str(store_id))], limit=1)

    @api.model
    def _hub_default_name(self, data):
        name = data.get('name')
        if isinstance(name, str) and name and not name.startswith('{'):
            return name
        return _('Tienda Nube %s') % data['store_id']

    @api.model
    def _hub_new_holder(self, data):
        """Sin compañía que haya iniciado la conexión: la compañía activa, si no tiene otra tienda."""
        company = self.env.company
        if company.tiendanube_id and str(company.tiendanube_id) != str(data['store_id']):
            raise UserError(_(
                'La compañía %(company)s ya está conectada a la tienda %(old)s. '
                'No se cambió nada.') % {'company': company.name, 'old': company.tiendanube_id})
        return company

    @api.model
    def _hub_holder_company(self, holder):
        return holder if holder._name == 'res.company' else holder.company_id

    @api.model
    def _hub_default_pricelist(self, holder):
        company = self._hub_holder_company(holder)
        pricelist = self.env['product.pricelist'].sudo().search(
            [('company_id', 'in', [company.id, False])], order='company_id, sequence, id', limit=1)
        if not pricelist:
            raise UserError(_('Creá una lista de precios para %s antes de conectar Tienda Nube.') % company.name)
        return pricelist

    @api.model
    def _hub_apply(self, data, target=None, allow_create=False):
        """Guarda el token de una tienda. Nunca pisa una ficha de otra tienda.

        Devuelve (ficha, cambió)."""
        store_id = str(data.get('store_id') or '')
        token = data.get('access_token')
        if store_id and data.get('status') == 'suspended':
            holder = self._hub_find_holder(store_id)
            return holder, bool(holder) and self._hub_suspend(holder)
        if not store_id or not token:
            return self.env[HOLDER_MODEL], False
        holder = self._hub_find_holder(store_id)
        if not holder and target:
            if target.tiendanube_id and str(target.tiendanube_id) != store_id:
                raise UserError(_(
                    'Autorizaste la tienda %(new)s, pero esta ficha es de la tienda %(old)s. '
                    'No se cambió nada.') % {'new': store_id, 'old': target.tiendanube_id})
            holder = target
        if not holder:
            if not allow_create:
                _logger.info('TN hub: tienda %s sin ficha en este Odoo, se ignora', store_id)
                return holder, False
            holder = self._hub_new_holder(data)
        holder = holder.sudo()
        changed = (holder.tiendanube_id != store_id or holder.tiendanube_access_token != token
                   or holder.tn_hub_suspended)
        if changed:
            vals = {'tiendanube_id': store_id, 'tiendanube_access_token': token, 'tn_hub_suspended': False}
            if not holder.tn_pricelist_id:
                # El conector exige lista de precios apenas hay token: se propone una y se puede cambiar.
                vals['tn_pricelist_id'] = self._hub_default_pricelist(holder).id
            holder.write(vals)
            _logger.info('TN hub: token de la tienda %s actualizado en %s %s', store_id, holder._name, holder.id)
        return holder, changed

    @api.model
    def _hub_suspend(self, holder):
        """Suspensión pedida por la central (falta de pago): se borra el token y se corta la sincronización."""
        holder = holder.sudo()
        if holder.tn_hub_suspended and not holder.tiendanube_access_token:
            return False
        holder.write({
            'tn_hub_suspended': True,
            'tn_hub_suspended_at': fields.Datetime.now(),
            'tiendanube_access_token': False,
        })
        _logger.warning('TN hub: tienda %s suspendida por la central (%s %s)', holder.tiendanube_id, holder._name, holder.id)
        if hasattr(holder, 'message_post'):
            holder.message_post(body=_('Hitofusion suspendió la conexión con Tienda Nube. '
                                       'La sincronización queda frenada hasta que se reactive.'))
        return True

    @api.model
    def _hub_finish(self, ticket):
        self._check_admin()
        target = self._hub_pop_target()
        stores = self._hub_claim({'ticket': ticket})
        if not stores:
            raise UserError(_('La central no devolvió ninguna tienda.'))
        if stores[0].get('status') == 'suspended':
            raise UserError(_('La tienda %s está suspendida por Hitofusion. Comunicate con soporte@hitofusion.com.')
                            % stores[0].get('name', stores[0].get('store_id')))
        holder, _changed = self._hub_apply(stores[0], target=target, allow_create=True)
        return holder

    @api.model
    def _hub_sync(self):
        """Trae de la central los tokens de las tiendas de esta instancia (p. ej. tras reinstalar la app)."""
        stores = self._hub_claim({'sync': True})
        updated = self.env[HOLDER_MODEL]
        for data in stores:
            holder, changed = self._hub_apply(data)
            if changed:
                updated |= holder
        return updated

    @api.model
    def _cron_hub_sync(self):
        if not all(self._hub_config(raise_if_missing=False)):
            return
        try:
            self._hub_sync()
        except UserError as e:
            _logger.warning('TN hub sync: %s', e)

    @api.model
    def action_hub_sync(self):
        self._check_admin()
        updated = self._hub_sync()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Central de Tienda Nube'),
                'message': _('Tiendas actualizadas: %s') % (', '.join(updated.mapped('display_name')) or _('ninguno')),
                'type': 'success' if updated else 'info',
                'sticky': False,
            },
        }

    @api.model
    def _check_admin(self):
        if not self.env.user.has_group('base.group_system'):
            raise UserError(_('Solo un administrador puede conectar Tienda Nube.'))
