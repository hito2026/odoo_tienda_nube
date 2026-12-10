import logging

from odoo import models, fields, api
_logger = logging.getLogger('GetTnLocationWizard')

class GetTnLocationWizard(models.TransientModel):
    _name = 'get.tn.location.wizard'
    _description = 'Wizard to get location from Tienda Nube'

    store_id = fields.Many2one(
        'tn.store', string='Tienda', required=True,
        default=lambda self: self.env['tn.store']._tn_default_store())
    locations_ids = fields.One2many('get.tn.location.wizard.line', 'wizard_id', 'Ubicaciones en Tienda Nube')

    def set_location(self):
        # Reemplazamos los centros de distribucion de la tienda por los del asistente
        self.store_id.location_ids.unlink()
        Location = self.env['tn.store.location']
        for location in self.locations_ids:
            if location.location_id_tn and location.warehouse_id:
                Location.create({
                    'store_id': self.store_id.id,
                    'location_id_tn': location.location_id_tn,
                    'name': location.location_id,
                    'warehouse_id': location.warehouse_id.id,
                })

    def get_all_location(self):
        self.locations_ids.unlink()
        locations = self.store_id.get_location_tn() or []
        current = {l.location_id_tn: l.warehouse_id for l in self.store_id.location_ids}
        for location in locations:
            location_id_tn = str(location['id'])
            self.locations_ids.create({
                'wizard_id': self.id,
                'location_id': location['name']['es_AR'] + ' | ' + location['address']['city'] + ' | ID:' + location_id_tn,
                'location_id_tn': location_id_tn,
                'warehouse_id': current.get(location_id_tn, self.env['stock.warehouse']).id,
            })

        # Retorna una acción de recarga para mantener el wizard abierto
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'view_mode': 'form',
            'res_id': self.id,
            'target': 'new',
        }

class GetTnLocationWizardLine(models.TransientModel):
    _name = 'get.tn.location.wizard.line'
    _description = 'Linea del asistente de almacenes de Tienda Nube'

    wizard_id = fields.Many2one('get.tn.location.wizard', 'Wizard')
    location_id = fields.Char('ID de Almancen en Tienda Nube', help="ID de Almancen en Tienda Nube", copy=False)
    location_id_tn = fields.Char('ID en Tienda Nube')
    warehouse_id = fields.Many2one('stock.warehouse', 'Almacen')
