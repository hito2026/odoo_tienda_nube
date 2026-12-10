{
    "name": "Tienda Nube - Código de barras",
    "summary": "Imprime la etiqueta de envío de Tienda Nube desde la app Código de barras "
               "(botón, código para escanear y al validar)",
    "category": "Inventory",
    "version": "17.0.1.0.0",
    "author": "Hitofusion",
    "website": "https://www.hitofusion.com",
    "license": "LGPL-3",
    "depends": [
        "odoo_tienda_nube",
        "stock_barcode",
    ],
    "data": [
        "views/res_company_views.xml",
        "report/tn_barcode_commands.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "odoo_tienda_nube_barcode/static/src/**/*",
        ],
    },
    "installable": True,
    "auto_install": True,
}
