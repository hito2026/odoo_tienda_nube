# -*- coding: utf-8 -*-
import logging

import odoo
import json
from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)
CORS = '*'
# Segundos tras los que un lock de webhook 'En uso' se considera colgado
WEBHOOK_LOCK_TIMEOUT = 300

class TiendaNubeWebHook(http.Controller):

    # https://tiendanube.github.io/api-documentation/resources/webhook#rules-for-deduplication
    # verificamos segun 3 segundos de diferencia en creacion del ultimo webhook igual
    def duplicity_check(self, data):
        webhook_received = request.env['webhook.tn.received'].sudo().search([
            ('id_event_tn','=',data['id']),('event','=',data['event']),('store_id','=',data['store_id'])
            ],limit=1, order='create_date desc')
        if webhook_received and (odoo.fields.Datetime.now() - webhook_received.create_date).seconds < 3:
            return True
        return False

    def _webhook_lock_busy(self, lock_name):
        """True si otro webhook se está procesando.

        El lock se libera en el finally, pero si el proceso muere a mitad (reinicio, deploy,
        límite de memoria) queda 'En uso' y rebotaría todos los webhooks con 429 para siempre.
        Pasado WEBHOOK_LOCK_TIMEOUT desde que se tomó se considera vencido y se vuelve a tomar."""
        param = request.env['ir.config_parameter'].sudo().search([('key', '=', lock_name)], limit=1)
        if not param or param.value != 'En uso':
            return False
        age = (odoo.fields.Datetime.now() - param.write_date).total_seconds()
        if age > WEBHOOK_LOCK_TIMEOUT:
            _logger.warning('[TN] Lock de webhooks vencido (tomado hace %d s): se vuelve a tomar', age)
            # set_param no escribe si el valor no cambia: renovamos la fecha a mano
            param.write({'value': 'En uso'})
            return False
        return True

    #Controller para descargar adjuntos
    @http.route('/webhook_tn/<string:code_event>', auth='public', cors=CORS, csrf=False)
    def TiendaNubeWebHook(self, **kw):

        # Base neutralizada (duplicado de pruebas): no procesamos webhooks de Tienda Nube
        if request.env['tn.store'].sudo()._tn_sync_disabled():
            return request.make_response(
                json.dumps({"mensaje": "Sincronización deshabilitada: base de datos neutralizada"}),
                headers={'Content-Type': 'application/json'},
                status=200
            )

        # Verificación de locking
        lock_name = 'webhook_processing'
        if self._webhook_lock_busy(lock_name):
            return request.make_response(
                json.dumps({"mensaje": "Otra solicitud está en proceso"}),
                headers={'Content-Type': 'application/json'},
                status=429
            )
        
        request.env['ir.config_parameter'].sudo().set_param(lock_name, 'En uso')
        # Como puede darse la posibilidad de que entren mas rapido webhook duplicados que la velocidad de creacion de un webhook.tn.received
        # creamos este parametro de sistema para controlar si se esta usando el endpoint webhook_tn, de estar en uso rebotamos cualquier solicitud
        # hasta que se resuelva la que esta en proceso
        request.env.cr.commit()
        try:

            data = json.loads(request.httprequest.get_data())

            # Verificacion de duplicidad
            if self.duplicity_check(data):
                return request.make_response(
                    json.dumps({"mensaje": "Operación duplicada"}),
                    headers={'Content-Type': 'application/json'},
                    status=200
                )
            else:
                # Creamos el registro webhook.tn.received
                request.env['webhook.tn.received'].sudo().create({
                    'name': 'Evento: ' + data['event'] + ' - ID: ' + str(data['id']) + ' - Store ID:' + str(data['store_id']),
                    'id_event_tn': data['id'],
                    'event': data['event'],
                    'store_id': data['store_id'],
                    'tn_store_id': request.env['tn.store'].sudo()._tn_get_store(data.get('store_id')).id,
                })
                request.env.cr.commit()

            if 'code_event' in kw:
                code_event = kw['code_event']
                # La tienda sale del store_id que manda Tienda Nube: varias tiendas pueden
                # apuntar a la misma URL de webhook.
                store = request.env['tn.store'].sudo()._tn_get_store(data.get('store_id'))
                webhook_url = request.env['ir.config_parameter'].sudo().get_param('web.base.url') + '/webhook_tn/' + code_event
                Webhook = request.env['webhook.tn'].sudo()
                webhook = Webhook.browse()
                if store:
                    webhook = Webhook.search([('url', '=', webhook_url), ('store_id', '=', store.id)], limit=1)
                if not webhook:
                    webhook = Webhook.search([('url', '=', webhook_url)], limit=1)
                    # Solo si TN no informo la tienda se usa la del webhook: un store_id que
                    # no esta configurado no se le atribuye a otra tienda.
                    if not data.get('store_id'):
                        store = webhook.store_id
                exitoso = False

                # Recordset de empresa para pasar la empresa en el contexto de creaciones
                company_id = store.company_id if store else None
                if webhook and not store:
                    _logger.warning("Webhook de Tienda Nube de una tienda no configurada (store_id %s)", data.get('store_id'))
                elif webhook:
                    Template = request.env['product.template'].sudo().with_context(tn_store_id=store.id)
                    #CATEGORIAS
                    #category/updated
                    if webhook.event == 'category/updated':
                        category = store._tn_find_categories([data['id']])[:1]
                        if category:
                            category.sudo().with_company(company_id).update_category_tn_odoo()
                        exitoso = True
                        
                    #category/created
                    elif webhook.event == 'category/created':
                        #Creamos la/s categoria/s nueva/s
                        store.get_all_categories_tn()
                        exitoso = True
                    #category/deleted
                    elif webhook.event == 'category/deleted':
                        category = store._tn_find_categories([data['id']])[:1]
                        if category:
                            category.sudo().unlink()
                        exitoso = True
                    #PRODUCTOS
                    #product/deleted
                    elif webhook.event == 'product/deleted':
                        # Puede haber varios productos Odoo agrupados en el mismo producto de TN
                        bindings = request.env['tn.product.binding'].sudo().with_context(active_test=False).search([
                            ('store_id', '=', store.id), ('id_tn', '=', str(data['id']))])
                        for product in bindings.product_tmpl_id:
                            # Se borra solo el vinculo con esta tienda. El producto se archiva
                            # recien cuando no queda publicado en ninguna otra tienda.
                            product._tn_binding(store).unlink()
                            if not product.tn_binding_ids:
                                product.sudo().write({
                                    'active': False,
                                    'name': product.name + ' #Producto eliminado desde Tienda Nube',
                                    'barcode': False,
                                    'default_code': False,
                                })
                        exitoso = True
                    #product/create
                    elif webhook.event == 'product/created':
                        try:
                            #Buscamos el producto en Odoo y si no existe lo creamos
                            product = store._tn_find_template(data['id'])
                            if not product:
                                product = Template.with_company(company_id).create({
                                    'name': 'Nuevo Producto TN id: ' + str(data['id']),
                                })
                                store._tn_bind_template(product, {'id_tn': str(data['id'])})
                            product.with_context(tn_store_id=store.id).with_company(company_id).create_update_product_from_tn()
                            exitoso = True
                        except Exception as e:
                            return request.make_response(
                                json.dumps({"mensaje": "Error al crear el producto"}),
                                headers={'Content-Type': 'application/json'},
                                status=500
                            )
                    #product/updated
                    elif webhook.event == 'product/updated':
                        product = store._tn_find_template(data['id'])
                        # Para evitar un bucle infinito verificamos si el producto fue actualizado desde Odoo hacia tienda nube
                        # con un tiempo de 2 min suponiendo que mas que esto no demorarian los webhooks.
                        # Si la tienda no recibe cambios de productos (otra tienda es la que manda), se ignora.
                        if store.tn_update_odoo_from_tn and product and (odoo.fields.Datetime.now() - product.write_date).total_seconds() > 120:
                            try:
                                product.sudo().with_context(tn_store_id=store.id).with_company(company_id).create_update_product_from_tn()
                            except Exception as e:
                                return request.make_response(
                                    json.dumps({"mensaje": "Error al actualizar el producto"}),
                                    headers={'Content-Type': 'application/json'},
                                    status=500
                                )
                        exitoso = True
                    #ORDENES
                    #order/created
                    elif webhook.event == 'order/created':
                        #Buscamos la orden en Odoo, si no existe la creamos; si esta en
                        #borrador (nueva o incompleta por una carrera con otro proceso)
                        #la (re)completamos con el JSON actual de Tienda Nube.
                        order = request.env['sale.order'].sudo()._tn_find_or_create(data['id'], store)
                        if order._tn_needs_import():
                            order.sudo().with_company(company_id).create_order_from_tn()
                        exitoso = True

                    #order/cancelled: cancela la venta en Odoo si todavía se puede, si no la marca para revisar
                    elif webhook.event == 'order/cancelled':
                        order = request.env['sale.order'].sudo().search(
                            [('id_tn', '=', str(data['id'])), ('tn_store_id', '=', store.id)], limit=1)
                        if order:
                            order.with_company(company_id)._tn_cancel_from_tn()
                        exitoso = True

                    #order/paid
                    elif webhook.event == 'order/paid':
                        #Idem order/created: crea o refresca la orden en borrador.
                        order = request.env['sale.order'].sudo()._tn_find_or_create(data['id'], store)
                        if order._tn_needs_import():
                            order.sudo().with_company(company_id).create_order_from_tn()
                        elif order.state != 'cancel':
                            # Ya confirmada (o en borrador con productos sin vincular): no se
                            # reimporta, pero hay que tomar el pago nuevo.
                            order.sudo().with_company(company_id)._tn_refresh_payment_from_tn()
                        exitoso = True

                if exitoso:
                    return request.make_response(
                        json.dumps({"mensaje": "Operación exitosa"}),
                        headers={'Content-Type': 'application/json'},
                        status=200
                    )
                else:
                    return request.make_response(
                        json.dumps({"mensaje": "Operación no encontrada"}),
                        headers={'Content-Type': 'application/json'},
                        status=404
                    )
        except Exception as e:
            # Si el error dejo la transaccion abortada, liberar el lock fallaria y quedaria
            # 'En uso' (ya commiteado), rebotando todos los webhooks siguientes con 429.
            _logger.exception("Error al procesar webhook de Tienda Nube")
            request.env.cr.rollback()
            request.env['ir.config_parameter'].sudo().set_param(lock_name, 'Disponible')
            return request.make_response(
                json.dumps({"mensaje": "Error al procesar la solicitud"}),
                headers={'Content-Type': 'application/json'},
                status=500
            )
        finally:
            request.env['ir.config_parameter'].sudo().set_param(lock_name, 'Disponible')
