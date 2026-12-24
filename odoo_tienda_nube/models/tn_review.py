import logging
import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

REVIEW_TYPES = [
    ('order', 'Pedido'),
    ('product', 'Producto / variante'),
    ('sync', 'Sincronización'),
    ('shipping', 'Envío / etiqueta'),
    ('config', 'Configuración'),
    ('partner', 'Contacto'),
    ('other', 'Otro'),
]

# Motivos del asistente "Variantes sin match" que se muestran como revisión resumen
UNMATCHED_REVIEW_REASONS = {
    'matchable': ('Variantes de TN para vincular', 'Tienen SKU/código que existe en Odoo y se pueden vincular '
                  'con el botón "Vincular las que tienen match".'),
    'tn_duplicated': ('SKU repetido en Tienda Nube', 'El mismo SKU está en más de una variante de TN: '
                      'corregir el SKU en TN para poder vincularlas.'),
    'not_found': ('SKU de Tienda Nube que no existe en Odoo', 'Crear el producto en Odoo o corregir el SKU '
                  'en TN o en Odoo (p. ej. distinto prefijo de ubicación o color).'),
    'duplicated': ('SKU repetido en Odoo', 'Más de un producto de Odoo tiene ese SKU/código.'),
    'tmpl_other': ('Producto de Odoo vinculado a otro producto de TN', 'La variante coincide por SKU pero su '
                   'producto de Odoo ya está vinculado a otro producto de TN.'),
    'linked_other': ('Variante de Odoo vinculada a otra variante de TN', 'El SKU coincide con una variante de '
                     'Odoo que ya está vinculada a otra variante de TN.'),
    'no_code': ('Variantes de TN sin SKU', 'Cargar el SKU en TN para poder vincularlas.'),
    'odoo_orphan': ('Vinculadas a variantes que ya no existen en TN', 'La variante de TN fue borrada: '
                    'desvincular o vincular a la nueva.'),
}


class TnReview(models.Model):
    """Cosas que el usuario tiene que revisar de la integración con Tienda Nube.

    Una revisión por problema (clave única por compañía): si el problema se repite se actualiza la
    misma (contador y fecha) y si ya estaba resuelta se reabre. Las que tienen regla se cierran solas
    cuando el problema desaparece (cron "Tienda Nube: verificar revisiones")."""
    _name = 'tn.review'
    _description = 'Revisión Tienda Nube'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'state_sequence, last_date desc, id desc'
    _rec_name = 'name'

    name = fields.Char('Revisión', required=True, tracking=True)
    review_type = fields.Selection(REVIEW_TYPES, 'Tipo', required=True, default='other', index=True)
    state = fields.Selection([
        ('open', 'Pendiente'),
        ('done', 'Resuelta'),
        ('ignored', 'Ignorada'),
    ], 'Estado', default='open', required=True, index=True, tracking=True)
    state_sequence = fields.Integer(compute='_compute_state_sequence', store=True)
    level = fields.Selection([('warning', 'Advertencia'), ('error', 'Error')], 'Gravedad', default='warning')
    key = fields.Char('Clave', required=True, index=True, readonly=True,
                      help="Identifica el problema para no repetir revisiones.")
    rule = fields.Char('Regla de cierre', readonly=True,
                       help="Cómo se verifica que el problema se resolvió. Vacío: se cierra a mano.")
    company_id = fields.Many2one('res.company', 'Compañía', required=True, index=True,
                                 default=lambda self: self.env.company)
    res_model = fields.Char('Modelo', readonly=True)
    res_id = fields.Integer('ID registro', readonly=True)
    res_name = fields.Char('Registro', readonly=True)
    message = fields.Text('Detalle')
    detail = fields.Text('Información técnica')
    count = fields.Integer('Veces', default=1, readonly=True)
    first_date = fields.Datetime('Primera vez', default=fields.Datetime.now, readonly=True)
    last_date = fields.Datetime('Última vez', default=fields.Datetime.now, readonly=True, index=True)
    solved_date = fields.Datetime('Resuelta el', readonly=True)
    user_id = fields.Many2one('res.users', 'Responsable', tracking=True)

    _sql_constraints = [
        ('key_company_uniq', 'unique(key, company_id)', 'Ya existe una revisión con esa clave.'),
    ]

    @api.depends('state')
    def _compute_state_sequence(self):
        order = {'open': 0, 'ignored': 1, 'done': 2}
        for review in self:
            review.state_sequence = order.get(review.state, 3)

    # ------------------------------------------------------------------
    # API para registrar / cerrar revisiones
    @api.model
    def _tn_raise(self, key, name, message=False, review_type='other', record=None, rule=False,
                  detail=False, level='warning', company=None):
        """Crea o actualiza la revisión 'key'. Nunca falla: un error acá no puede cortar la sincronización."""
        try:
            with self.env.cr.savepoint():
                return self.sudo()._tn_raise_unsafe(key, name, message, review_type, record, rule, detail,
                                                    level, company)
        except Exception:
            _logger.exception('TN: no se pudo registrar la revisión %s', key)
            return self.browse()

    def _tn_raise_unsafe(self, key, name, message, review_type, record, rule, detail, level, company):
        if company is None:
            company = record.company_id if record is not None and 'company_id' in record._fields \
                and record.company_id else self.env.company
        record_vals = {}
        if record is not None and record:
            record = record[:1]
            record_vals = {'res_model': record._name, 'res_id': record.id,
                           'res_name': record.display_name}
        review = self.with_context(active_test=False).search(
            [('key', '=', key), ('company_id', '=', company.id)], limit=1)
        now = fields.Datetime.now()
        vals = dict(record_vals, name=name, message=message or False, detail=detail or False,
                    last_date=now, level=level, review_type=review_type, rule=rule or False)
        if review:
            vals['count'] = review.count + 1
            reopen = review.state == 'done'
            if reopen:
                vals.update(state='open', solved_date=False)
            review.write(vals)
            if reopen:
                review._tn_notify_responsible()
            return review
        vals.update(key=key, company_id=company.id, first_date=now,
                    user_id=company.tn_review_user_id.id or False)
        review = self.create(vals)
        review._tn_notify_responsible()
        return review

    @api.model
    def _tn_resolve(self, keys, company=None, note=False):
        """Cierra las revisiones abiertas con esas claves (el problema ya no está)."""
        if isinstance(keys, str):
            keys = [keys]
        domain = [('key', 'in', list(keys)), ('state', '=', 'open')]
        if company is not None:
            domain.append(('company_id', '=', company.id))
        reviews = self.sudo().search(domain)
        reviews._tn_mark_done(note or _('Se resolvió solo.'))
        return reviews

    def _tn_mark_done(self, note=False):
        if not self:
            return
        self.write({'state': 'done', 'solved_date': fields.Datetime.now()})
        for review in self:
            review.activity_ids.action_feedback(feedback=note or _('Revisión resuelta.'))

    def _tn_notify_responsible(self):
        for review in self.filtered('user_id'):
            if review.activity_ids:
                continue
            try:
                review.activity_schedule(
                    'mail.mail_activity_data_todo', summary=_('Tienda Nube: %s') % review.name[:80],
                    note=review.message or False, user_id=review.user_id.id)
            except Exception:
                _logger.exception('TN: no se pudo crear la actividad de la revisión %s', review.key)

    @api.model
    def _tn_review_from_log(self, log, key=None, review_type=None, rule=None, company=None):
        """Revisión a partir de una advertencia/error del log de Tienda Nube."""
        record = None
        if log.model and log.model_id and log.model in self.env:
            record = self.env[log.model].sudo().browse(log.model_id).exists() or None
        if not key:
            key = 'log:%s:%s:%s' % (log.model or '', log.model_id or 0, re.sub(r'\d+', 'N', log.name or ''))
        if not review_type:
            review_type = self._tn_guess_type(log)
        return self._tn_raise(
            key[:250], log.name or _('Revisar'), log.message, review_type=review_type, record=record,
            rule=rule, detail=log.error_tn, level='error' if log.level == 'error' else 'warning',
            company=company)

    @api.model
    def _tn_guess_type(self, log):
        name = (log.name or '').lower()
        if 'etiqueta' in name or 'lightdata' in name or 'envío' in name or 'envio' in name:
            return 'shipping'
        if 'mapeo' in name or 'configur' in name:
            return 'config'
        if 'contacto' in name:
            return 'partner'
        if (log.model or '').startswith('product.'):
            return 'product'
        if log.model == 'sale.order':
            return 'order'
        if log.model == 'res.company':
            return 'sync'
        return 'other'

    # ------------------------------------------------------------------
    # Cierre automático
    def _tn_is_solved(self):
        """True si el problema ya no está. Cada módulo agrega sus reglas."""
        self.ensure_one()
        record = self._tn_record()
        if self.res_model and self.res_id and not record:
            return True  # se borró el registro
        if record is not None and record._name == 'sale.order' and record.state == 'cancel':
            return True  # venta cancelada: no queda nada que revisar
        if self.rule == 'order_missing_products':
            return record.state in ('sale', 'done', 'cancel') or not record.tn_missing_variant_ids
        if self.rule == 'order_import':
            return bool(record) and record.state != 'draft'
        if self.rule == 'variant_id_duplicate':
            id_tn = self.key.split(':', 1)[1]
            return self.env['product.product'].sudo().search_count([('product_id_tn', '=', id_tn)]) < 2
        return False

    @api.model
    def _tn_check_duplicate_variant_id(self, id_tn):
        """Revisión 'variant_id_duplicate:<id>' si hay más de una variante activa con ese ID de Tienda Nube."""
        key = 'variant_id_duplicate:%s' % id_tn
        variants = self.env['product.product'].sudo().search([('product_id_tn', '=', id_tn)])
        if len(variants) < 2:
            self._tn_resolve(key, note=_('El ID %s quedó en una sola variante.') % id_tn)
            return self.browse()
        return self._tn_raise(
            key, _('ID de variante %s repetido') % id_tn, review_type='product', record=variants[-1:],
            rule='variant_id_duplicate', company=variants[-1:].company_id or self.env.company,
            message=_('El ID de Tienda Nube %(id)s está en %(count)s variantes: %(names)s. Las ventas con ese ID '
                      'se vinculan con una sola. Dejalo solo en la variante que corresponde.',
                      id=id_tn, count=len(variants), names=', '.join(variants.mapped('display_name'))))

    def _tn_record(self):
        self.ensure_one()
        if not (self.res_model and self.res_id) or self.res_model not in self.env:
            return None
        return self.env[self.res_model].sudo().browse(self.res_id).exists()

    def _tn_check(self):
        """Verifica las revisiones abiertas con regla y cierra las resueltas."""
        solved = self.browse()
        reviews = self.filtered(lambda r: r.state == 'open' and (r.rule or r.res_model))
        # Fuera del savepoint: importar una orden hace commit (o rollback) y lo invalidaría
        reviews._tn_reimport_orders()
        for review in reviews:
            if review.state != 'open':
                continue  # la reimportación ya la cerró
            try:
                with self.env.cr.savepoint():
                    if review._tn_is_solved():
                        solved |= review
            except Exception:
                _logger.exception('TN: error al verificar la revisión %s', review.key)
        solved._tn_mark_done(_('Se resolvió solo.'))
        return solved

    def _tn_reimport_orders(self):
        """Los pedidos que quedaron sin confirmar por productos faltantes se vuelven a importar si ya
        se pueden armar completos."""
        if self.env['res.company']._tn_sync_disabled():
            return
        for review in self.filtered(lambda r: r.rule == 'order_missing_products'):
            order = review._tn_record()
            if order and order.tn_missing_variant_ids and order._tn_needs_import():
                self.env['sale.order']._tn_import_order(order.id_tn, order.company_id)

    @api.model
    def _cron_tn_review_check(self):
        self.search([('state', '=', 'open')])._tn_check()

    @api.model
    def _cron_tn_review_unmatched(self):
        """Resume en revisiones las variantes de TN sin vincular (una revisión por motivo)."""
        if self.env['res.company']._tn_sync_disabled():
            return
        companies = self.env['res.company'].search([('tiendanube_access_token', '!=', False)])
        for company in companies:
            try:
                self._tn_refresh_unmatched(company)
                self.env.cr.commit()  # pylint: disable=invalid-commit
            except Exception:
                self.env.cr.rollback()
                _logger.exception('TN: no se pudieron revisar las variantes sin vincular de %s', company.name)

    @api.model
    def _tn_refresh_unmatched(self, company):
        wizard = self.env['tn.unmatched.variants.wizard'].with_company(company).create({'company_id': company.id})
        wizard.action_analyze()
        by_reason = {}
        for line in wizard.line_ids:
            by_reason.setdefault(line.reason, self.env['tn.unmatched.variants.line'])
            by_reason[line.reason] |= line
        for reason, (title, help_text) in UNMATCHED_REVIEW_REASONS.items():
            key = 'unmatched:%s' % reason
            lines = by_reason.get(reason)
            if not lines:
                self._tn_resolve(key, company=company)
                continue
            examples = '\n'.join('- %s%s' % (
                line.tn_name or line.odoo_product_id.display_name or '',
                ' (SKU %s)' % line.tn_sku if line.tn_sku else '') for line in lines[:30])
            more = _('\n... y %s más.') % (len(lines) - 30) if len(lines) > 30 else ''
            self._tn_raise(
                key, '%s: %s' % (title, len(lines)), '%s\n\n%s%s' % (help_text, examples, more),
                review_type='product', rule='unmatched', company=company)
        wizard.unlink()

    # ------------------------------------------------------------------
    # Botones
    def action_done(self):
        self._tn_mark_done(_('Marcada como resuelta por %s.') % self.env.user.name)

    def action_ignore(self):
        self.write({'state': 'ignored', 'solved_date': fields.Datetime.now()})
        for review in self:
            review.activity_ids.action_feedback(feedback=_('Ignorada.'))

    def action_reopen(self):
        self.write({'state': 'open', 'solved_date': False})

    def action_check(self):
        solved = self._tn_check()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Revisiones Tienda Nube'),
                'message': _('%s de %s revisiones se resolvieron.') % (len(solved), len(self)),
                'type': 'success' if solved else 'info',
            },
        }

    def action_open_record(self):
        self.ensure_one()
        if self.rule == 'unmatched' or self.key.startswith('unmatched:'):
            return self.env['ir.actions.act_window']._for_xml_id(
                'odoo_tienda_nube.action_tn_unmatched_variants_wizard')
        record = self._tn_record()
        if not record:
            raise UserError(_('La revisión no tiene un registro asociado (o ya no existe).'))
        return {
            'type': 'ir.actions.act_window',
            'res_model': record._name,
            'res_id': record.id,
            'view_mode': 'form',
            'target': 'current',
        }
