{
    "name": "Tienda Nube - Conexión por la central Hitofusion",
    "summary": "Conecta la tienda con la app de Hitofusion (OAuth) sin pegar el token a mano",
    "category": "Sale",
    "version": "18.0.1.0.0",
    "author": "Hitofusion",
    "website": "https://www.hitofusion.com",
    "license": "LGPL-3",
    "depends": [
        "odoo_tienda_nube",
    ],
    "data": [
        "data/ir_cron.xml",
        "views/res_config_settings_views.xml",
        "views/res_company_views.xml",
    ],
    "installable": True,
}
