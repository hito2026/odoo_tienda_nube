import hashlib
import hmac
import json
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

from odoo.exceptions import UserError
from odoo.tests import HttpCase, new_test_user, tagged

from odoo.addons.odoo_tienda_nube_hub.models import tn_hub as hub_mod

POST = 'odoo.addons.odoo_tienda_nube_hub.models.tn_hub.requests.post'
HOLDER = hub_mod.HOLDER_MODEL


def _resp(payload, status=200):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = payload
    r.text = json.dumps(payload)
    return r


def _stores(*items):
    return _resp({'stores': [dict(store_id=s, access_token=t, name='Tienda %s' % s, scope='', active=True)
                             for s, t in items]})


@tagged('post_install', '-at_install', 'tn_hub')
class TestTnHubClient(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ICP = cls.env['ir.config_parameter'].sudo()
        ICP.set_param('odoo_tienda_nube_hub.url', 'https://central.example.com/')
        ICP.set_param('odoo_tienda_nube_hub.code', 'code-1')
        ICP.set_param('odoo_tienda_nube_hub.key', 'clave-1')
        cls.Hub = cls.env['tn.hub']

    # helpers según versión: ficha vacía y ficha con tienda/token
    def _holder(self, store_id=False, token=False):
        pricelist = self.env['product.pricelist'].create({'name': 'Lista %s' % (store_id or 'nueva'), 'company_id': False})
        vals = {'tiendanube_id': store_id, 'tiendanube_access_token': token}
        if token:
            vals['tn_pricelist_id'] = pricelist.id
        if HOLDER == 'res.company':
            company = self.env['res.company'].create({'name': 'Cia %s' % (store_id or 'nueva')})
            company.sudo().write(vals)
            return company
        return self.env['tn.store'].sudo().create(dict(vals, name='Tienda %s' % (store_id or 'nueva')))

    def test_01_connect_url_signed_and_target(self):
        holder = self._holder()
        action = self.Hub._hub_action_connect(holder)
        url = urlparse(action['url'])
        self.assertEqual(url.netloc, 'central.example.com')
        self.assertEqual(url.path, '/tiendanube/hub/connect')
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        expected = hmac.new(b'clave-1', ('connect|code-1|%s' % q['ts']).encode(), hashlib.sha256).hexdigest()
        self.assertEqual(q['sig'], expected)
        self.assertEqual(q['instance'], 'code-1')
        self.assertEqual(self.Hub._hub_pop_target(), holder)
        self.assertFalse(self.Hub._hub_pop_target())

    def test_02_finish_applies_to_target(self):
        holder = self._holder()
        self.Hub._hub_action_connect(holder)
        with patch(POST, return_value=_stores(('900', 'tok-900'))) as p:
            res = self.Hub._hub_finish('TICKET')
        self.assertEqual(res, holder)
        self.assertEqual(holder.tiendanube_id, '900')
        self.assertEqual(holder.sudo().tiendanube_access_token, 'tok-900')
        self.assertTrue(holder.tn_pricelist_id, 'se propone una lista de precios')
        # pedido firmado
        args, kwargs = p.call_args
        self.assertEqual(args[0], 'https://central.example.com/tiendanube/hub/claim')
        h = kwargs['headers']
        expected = hmac.new(b'clave-1', h['X-TN-Hub-Timestamp'].encode() + b'.' + kwargs['data'], hashlib.sha256).hexdigest()
        self.assertEqual(h['X-TN-Hub-Signature'], expected)
        self.assertEqual(json.loads(kwargs['data']), {'ticket': 'TICKET'})

    def test_03_finish_never_overwrites_other_store(self):
        holder = self._holder('111', 'tok-111')
        self.Hub._hub_action_connect(holder)
        with patch(POST, return_value=_stores(('222', 'tok-222'))), self.assertRaises(UserError):
            self.Hub._hub_finish('TICKET')
        self.assertEqual(holder.tiendanube_id, '111')
        self.assertEqual(holder.sudo().tiendanube_access_token, 'tok-111')

    def test_04_finish_matches_existing_store(self):
        existing = self._holder('333', 'tok-viejo')
        other = self._holder()
        self.Hub._hub_action_connect(other)
        with patch(POST, return_value=_stores(('333', 'tok-nuevo'))):
            res = self.Hub._hub_finish('TICKET')
        self.assertEqual(res, existing)
        self.assertEqual(existing.sudo().tiendanube_access_token, 'tok-nuevo')
        self.assertFalse(other.tiendanube_id)

    def test_05_sync_only_updates_known(self):
        a = self._holder('444', 'tok-a')
        b = self._holder('445', 'tok-b')
        count = self.env[HOLDER].with_context(active_test=False).search_count([])
        with patch(POST, return_value=_stores(('444', 'tok-a2'), ('445', 'tok-b'), ('999', 'tok-x'))):
            updated = self.Hub._hub_sync()
        self.assertEqual(updated, a)
        self.assertEqual(a.sudo().tiendanube_access_token, 'tok-a2')
        self.assertEqual(b.sudo().tiendanube_access_token, 'tok-b')
        self.assertEqual(self.env[HOLDER].with_context(active_test=False).search_count([]), count)

    def test_06_errors(self):
        with patch(POST, return_value=_resp({'error': 'unauthorized'}, 401)), self.assertRaises(UserError):
            self.Hub._hub_sync()
        user = new_test_user(self.env, login='tn_hub_vendedor', groups='base.group_user')
        with self.assertRaises(UserError):
            self.Hub.with_user(user)._hub_action_connect(self._holder())
        self.env['ir.config_parameter'].sudo().set_param('odoo_tienda_nube_hub.key', False)
        with patch(POST) as p:
            self.Hub._cron_hub_sync()
        p.assert_not_called()

    def test_08_pricelist_checked_before_connect(self):
        company = self.env['res.company'].create({'name': 'Sin listas SA'})
        self.env['product.pricelist'].search([('company_id', '=', False)]).write({'company_id': self.env.company.id})
        if HOLDER == 'res.company':
            holder = company
        else:
            holder = self.env['tn.store'].sudo().create({'name': 'Sin lista', 'company_id': company.id})
        with self.assertRaises(UserError):
            self.Hub._hub_action_connect(holder)
        self.assertFalse(self.Hub._hub_pop_target())
        self.env['product.pricelist'].create({'name': 'Lista propia', 'company_id': company.id})
        self.assertTrue(self.Hub._hub_action_connect(holder)['url'])

    def test_07_finish_route(self):
        holder = self._holder()
        self.authenticate('admin', 'admin')
        self.Hub.with_user(self.env.ref('base.user_admin'))._hub_action_connect(holder)
        with patch(POST, return_value=_stores(('777', 'tok-777'))):
            r = self.url_open('/tiendanube_hub/finish?ticket=T', allow_redirects=False)
        self.assertIn(r.status_code, (302, 303))
        self.assertIn('model=%s' % HOLDER, r.headers['Location'])
        holder.invalidate_recordset()
        self.assertEqual(holder.tiendanube_id, '777')
        with patch(POST, return_value=_resp({'error': 'invalid_ticket'}, 400)):
            r = self.url_open('/tiendanube_hub/finish?ticket=T', allow_redirects=False)
        self.assertEqual(r.status_code, 400)
        self.assertIn('invalid_ticket', r.text)

    def test_09_suspend_and_reactivate(self):
        Model = self.env[HOLDER]
        # que esta sea la única tienda conectada de la base
        Model.sudo().with_context(active_test=False).search([('tiendanube_id', '!=', False)]).write(
            {'tiendanube_id': False, 'tiendanube_access_token': False})
        holder = self._holder('950', 'tok-950')
        self.assertFalse(Model._tn_sync_disabled())
        suspended = _resp({'stores': [dict(store_id='950', access_token=False, name='Tienda 950',
                                           scope='', active=True, status='suspended')]})
        with patch(POST, return_value=suspended):
            self.Hub._hub_sync()
        holder.invalidate_recordset()
        self.assertTrue(holder.tn_hub_suspended)
        self.assertTrue(holder.tn_hub_suspended_at)
        self.assertFalse(holder.sudo().tiendanube_access_token)
        with self.assertRaisesRegex(UserError, 'suspendida'):
            holder.get_headers_tn()
        # todas las tiendas conectadas están suspendidas: se corta también lo global
        self.assertTrue(Model._tn_sync_disabled())
        self._assert_suspended_skipped(holder)
        # conectar de nuevo una tienda suspendida no trae el token
        self.Hub._hub_action_connect(holder)
        with patch(POST, return_value=suspended), self.assertRaisesRegex(UserError, 'suspendida'):
            self.Hub._hub_finish('TICKET')
        # reactivada: vuelve el token
        with patch(POST, return_value=_resp({'stores': [dict(store_id='950', access_token='tok-950', name='Tienda 950',
                                                             scope='', active=True, status='active')]})):
            updated = self.Hub._hub_sync()
        holder.invalidate_recordset()
        self.assertIn(holder, updated)
        self.assertFalse(holder.tn_hub_suspended)
        self.assertEqual(holder.sudo().tiendanube_access_token, 'tok-950')
        self.assertFalse(Model._tn_sync_disabled())

    def _assert_suspended_skipped(self, holder):
        # los crons de 17/18 recorren compañías con token
        self.assertNotIn(holder, self.env['res.company'].search([('tiendanube_access_token', '!=', False)]))
        # stock en tiempo real: no tira error (sin almacenes TN, sin suspensión sí lo haría)
        self.assertIsNone(holder.update_product_stock_tn(self.env['product.product'], []))
