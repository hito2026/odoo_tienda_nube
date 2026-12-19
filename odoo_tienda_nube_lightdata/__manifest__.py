{
    "name": "Tienda Nube - Etiquetas LightData",
    "summary": "Baja de LightData la etiqueta de los envíos de Tienda Nube hechos con logísticas "
               "que usan LightData (Turbo / flex), que Tienda Nube no puede generar",
    "category": "Inventory",
    "version": "18.0.1.3.0",
    "author": "Hitofusion",
    "website": "https://www.hitofusion.com",
    "license": "LGPL-3",
    "depends": [
        "odoo_tienda_nube",
    ],
    "data": [
        "views/res_company_views.xml",
        "views/sale_order_views.xml",
        "views/stock_picking_views.xml",
    ],
    "installable": True,
}
