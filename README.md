# Tienda Nube ⇆ Odoo Connector (Hitofusion)

Conector de **Tienda Nube** para **Odoo** que permite sincronizar catálogo, categorías, variantes, precios, stock, pedidos, cupones y metadatos comerciales entre ambas plataformas. Incluye **webhooks** para eventos de Tienda Nube, **wizards** de importación/sincronización masiva y un **log centralizado** de eventos.

> Compatibilidad probada en Odoo **15, 16, 17 y 18**

---

## Características principales

- **Autenticación Tienda Nube por Access Token** a nivel compañía (`res.company`):  
  - `tiendanube_access_token` (token) y `tiendanube_id` (store/user id).  
  - Panel de configuración en la ficha de compañía (pestaña **Tienda Nube**).
- **Catálogo de productos**
  - Campos de mapeo en `product.template` y `product.product` (IDs TN, URL pública, “Mostrar en tienda”, “Envío gratis”, categorías TN, precio promocional, stock ilimitado, dimensiones, MPN, grupo etario, género, etc.).
  - **Creación/actualización** de productos/variantes en Tienda Nube desde Odoo.
  - **Sincronización masiva** mediante wizard de “*Mass Synchronize Products*” con acciones para setear y propagar `id_tn` por template/variantes.
  - **Imágenes**: controlador público para servir imágenes escaladas desde Odoo:  
    `GET /ati_tn_product_template_ids/<int:id>`
- **Categorías Tienda Nube**
  - Modelo `category.tn` y asignación Many2many en productos.  
  - Wizard para **importar todas las categorías** desde Tienda Nube y crear en Odoo.
- **Stock**
  - Modo de cálculo configurable: **Stock en mano** vs **Pronosticado** (`tn_config_stock`).  
  - **Tiempo real** (al confirmar movimientos) o **planificado por CRON** (cada 5 minutos por defecto).  
  - Mapeo por almacén (`stock.warehouse.location_id_tn`) para identificar centros de distribución de Tienda Nube.
- **Precios e impuestos**
  - Lista de precios a usar (`tn_pricelist_id`).  
  - Tipo de impuesto en precio: **Incluido** / **No incluido** (`tn_type_tax`).  
  - Sincroniza **precio normal** y **precio promocional** cuando corresponda.
- **Pedidos / Eventos**
  - **Webhooks** de Tienda Nube (orders/products/categories, etc.) con **deduplicación** por ventana de 3 segundos y **locking** preventivo para evitar procesamientos en paralelo.  
  - Controlador público: `POST /webhook_tn/<string:code_event>`.
- **Cupones**
  - Modelo `coupon.tn` con tipos, fechas, usos, categorías y flags asociados.
- **Logs**
  - Modelo `tn.log` y vistas (lista/form) con decoraciones por nivel (info/warning/error/success).
- **Herramientas de administración (Wizards)**
  - Importar **productos**, **categorías**, **pedidos**, **cupones** desde Tienda Nube a Odoo.  
  - Obtener **ubicaciones (locations) TN** y enlazarlas con almacenes Odoo.  
  - **Sincronización masiva** de productos/variantes.

> Dependencias Odoo: `base`, `stock`, `sale_management`.  
> Dependencias Python: `requests`, `Pillow` (para manejo de imágenes).

---

## Arquitectura

```
odoo_tienda_nube/
├── controllers/
│   ├── get_image_product_template_ids.py   # Servir imágenes de productos
│   └── webhook_tiendanube.py               # Endpoint de Webhooks + dedupe/locking
├── models/
│   ├── res_company_inherit.py              # Configuración + métodos core de sync TN
│   ├── product_template_inherit.py         # Campos TN en template
│   ├── product_product_inherit.py          # Campos TN en variante
│   ├── category_tn.py                      # Categorías TN (M2M en productos)
│   ├── sale_order_inherit.py               # Ajustes de ventas cuando aplica
│   ├── stock_move_line_inherit.py          # Hook para stock realtime
│   ├── stock_warehouse_inherit.py          # location_id_tn por almacén
│   ├── webhook_tn.py                       # Definición/gestión de webhooks TN
│   ├── coupon_tn.py                        # Cupones TN
│   └── tn_log.py                           # Logging unificado
├── wizards/
│   ├── create_all_*_odoo.py                # Import masivo (productos/categorías/…)
│   ├── synchronize_products_wizard.py
│   └── mass_synchronize_products_wizard.py
├── views/                                  # Vistas, menús y acciones
├── data/                                   # CRON de stock, acciones técnicas
├── security/                               # Reglas y accesos
├── static/                                 # Assets backend (CSS wizard)
├── __manifest__.py
└── __init__.py
```

---

## Instalación

1. **Requisitos**  
   - Odoo 15/16/17/18 (instalar la versión del módulo correspondiente a tu versión).  
   - Python: `requests`, `Pillow`.  
   - Usuario con permisos de configuración en Odoo.

2. **Cargar el módulo** en la carpeta de addons y **actualizar lista de aplicaciones**.  
3. **Instalar** “Tienda Nube – Odoo Connector”.

---

## Configuración

1. **Compañía** → pestaña **Tienda Nube**:
   - `tiendanube_access_token`: Token de API (Bearer) provisto por Tienda Nube.  
   - `tiendanube_id`: ID de tienda/usuario.  
   - `tn_pricelist_id`: Lista de precios para sincronización.  
   - `tn_type_tax`: Tipo de impuesto en precio (**incluido** / **no incluido**).  
   - **Stock**:  
     - `tn_config_stock`: *stock* vs *stock-price* (pronosticado).  
     - `tn_config_stock_realtime`: activar si querés actualización instantánea.
   - **Campos a sincronizar** (flags por nombre/categorías/precio promocional/dimensiones/sku/mpn/age group/género/costo/descripción/publicado/envío gratis, etc.).

2. **Almacenes** (`stock.warehouse`):  
   - Completar `location_id_tn` con el **ID de Centro de Distribución** de Tienda Nube (podés obtenerlos con el wizard **Get TN Locations**).

3. **CRON de stock** (si *no* usás realtime):  
   - Job “**Actualizar Stock Tienda Nube**” corre cada **5 min** por defecto (`data/cron_update_stock_tn.xml`). Ajustar si es necesario.

4. **Webhooks (opcional pero recomendado)**:  
   - Crear en Tienda Nube los webhooks de **categories/products/orders** apuntando a:  
     `POST https://TU_DOMINIO/webhook_tn/<code_event>`  
   - El módulo implementa **deduplicación ~3s** y bloqueo de ejecución para evitar reprocesos.

---

## Conectar con la app de Tienda Nube (central Hitofusion)

Hay dos cosas distintas que se instalan en lugares distintos:

| Qué | Dónde se instala | Quién lo hace |
|---|---|---|
| **App "Odoo Hitofusion"** (App ID 30199) | En la **tienda**, desde Tienda Nube (Tienda de Aplicaciones o link de autorización) | El comerciante, con su usuario de Tienda Nube |
| **Módulos** (`odoo_tienda_nube`, `odoo_tienda_nube_hub`, …) | En el **Odoo** del cliente | Hitofusion |

Instalar la app en la tienda es lo que genera el **token** de acceso a la API. Hasta ahora ese token se copiaba a mano en Odoo. Con el módulo **`odoo_tienda_nube_hub`** llega solo, a través de la **central**: la instancia Hitofusion (`https://www.hitofusion.com`, módulos `tiendanube_connector` y `tiendanube_connector_hub` del repo `hito2025`). La central es la única URL de redirección que tiene la app en Tienda Nube, y reparte cada token al Odoo que corresponde.

### Cómo se conecta una tienda

**A. Desde Odoo (recomendado).** En la pestaña **Tienda Nube** de la compañía (Ajustes → Compañías) → **Conectar con Tienda Nube**:

1. Odoo abre la central con un link firmado, y la central manda al usuario a Tienda Nube.
2. En Tienda Nube el comerciante **instala/autoriza la app en su tienda** (si ya estaba instalada, solo confirma).
3. Tienda Nube vuelve a la central, que obtiene el token y vincula la tienda con este Odoo.
4. La central devuelve al usuario a Odoo con un ticket de un solo uso; Odoo retira el token **de servidor a servidor** y lo guarda en la compañía junto con el ID de la tienda.

**B. Desde la Tienda de Aplicaciones de Tienda Nube.** El comerciante instala la app en su tienda sin pasar por Odoo. La central guarda la tienda y su token. Cuando Hitofusion vincula esa tienda con la instancia del cliente (en la central: Tiendanube → Instancias Odoo), el Odoo del cliente la trae solo con el cron **"Tienda Nube: traer tokens de la central"** (cada 30 min) o con el botón **Traer token de la central**. La sincronización solo actualiza fichas que ya tienen ese ID de tienda: nunca crea ni pisa otras.

```
Odoo del cliente            Central Hitofusion                 Tienda Nube
[Conectar con TN] ────────► /tiendanube/hub/connect ─────────► autorizar app en la tienda
                            /tiendanube/oauth/callback ◄────── code + state
/tiendanube_hub/finish ◄─── ticket (1 uso, 5 min)
retira token ─────────────► /tiendanube/hub/claim (HMAC)
```

### Configuración en el Odoo del cliente

1. Instalar **"Tienda Nube - Conexión por la central Hitofusion"** (`odoo_tienda_nube_hub`).
2. **Ajustes → Tienda Nube → Central Hitofusion**: URL de la central (`https://www.hitofusion.com`), **código de instancia** y **clave**. Los da Hitofusion desde la central (Tiendanube → Instancias Odoo → *Ver datos de conexión*).
3. Tocar **Conectar con Tienda Nube** en la pestaña **Tienda Nube** de la compañía (Ajustes → Compañías).

### Cuidados

- **Autorizar la app de nuevo invalida el token anterior.** Al tocar *Conectar* en una tienda que ya funciona, el token viejo deja de servir y se reemplaza por el nuevo (Odoo pide confirmación). No probar el flujo en tiendas de clientes en producción: usar una tienda demo.
- Si la ficha no tiene lista de precios, se propone la primera de la compañía (el conector la exige apenas hay token); se puede cambiar después.
- Nunca se pisa una ficha que tenga otro ID de tienda.
- Los permisos (scopes) de la app se definen en el Portal de Socios: si cambian, todas las tiendas tienen que reinstalar la app.
- El token cargado a mano sigue funcionando igual: el módulo es opcional.
- **Lista de IPs permitidas:** la app tiene en el Portal de Socios una lista de IPs/rangos desde donde puede llamar a la API, con bloqueo activo. Cada Odoo.sh sale por una IP de Google Cloud que puede cambiar si mueven la instancia. Si una tienda empieza a recibir `403 Forbidden`, sacar la IP con `curl -4 https://api.ipify.org` desde el shell y agregar su rango (/16 o más chico) en el portal. El encabezado `X-Ip-Allowlist` de las respuestas dice `allowed`, `would-block` o `blocked`.

---

## Uso típico

- **Importar catálogo inicial**: wizards “Create All Categories/Products/Orders/Coupons in Odoo”.  
- **Sincronizar masivamente**: wizard **Mass Synchronize Products** (set/propaga `id_tn`, precios, flags).  
- **Actualizar stock**: automático vía **realtime** o **CRON** (según configuración).  
- **Revisiones**: menú **Tienda Nube > Revisiones** con lo que hay que resolver a mano (pedidos con productos sin vincular, variantes sin vincular, errores de sincronización, configuración, etiquetas). Se cierran solas cuando se corrige el problema.  
- **Monitoreo**: menú de **Logs** (`tn.log`) para revisar mensajes y errores.  
- **Imágenes**: `GET /ati_tn_product_template_ids/<int:id>` sirve la imagen 1920 del producto por ID de variante.

---

## Seguridad y permisos

- Reglas y accesos incluidos en `security/`. Asegurate de asignar permisos a los grupos que van a operar con el conector (administradores funcionales y operativos).

---

## Buenas prácticas y notas

- **Listas de precios**: definí correctamente tarifas e impuestos para evitar desfasajes con `tn_type_tax`.  
- **Warehouses/locations**: sin `location_id_tn` no se actualiza stock en Tienda Nube.  
- **Productos con múltiples variantes**: el wizard de sincronización gestiona **`id_tn`** por **template** y por **variante**.  
- **Webhooks**: si tu tienda TN emite múltiples eventos juntos, la deduplicación y el lock evitan procesamientos duplicados.  
- **Imágenes**: el endpoint público sirve binario con `Content-Type` dinámico detectado.

---

## Endpoints

- **Webhooks**: `POST /webhook_tn/<string:code_event>` – procesa eventos TN con deduplicación.  
- **Imágenes**: `GET /ati_tn_product_template_ids/<int:id>` – devuelve la imagen del `product.product` (`image_1920`).
- **Conexión por la central** (módulo `odoo_tienda_nube_hub`): `GET /tiendanube_hub/finish?ticket=…` – vuelta desde la central; requiere usuario administrador logueado.

---

## Troubleshooting

- **Stock no se actualiza**: revisar `location_id_tn` en cada almacén, flags de realtime/cron y permisos del token.  
- **Precios incorrectos**: confirmar `tn_pricelist_id` y `tn_type_tax`.  
- **Webhooks repetidos**: verificar que el emisor no reintente; el conector deduplica por ~3s.  
- **`403 Forbidden` en todas las llamadas**: la IP del servidor no está en la lista de IPs permitidas de la app (ver *Conectar con la app de Tienda Nube → Cuidados*).
- **Errores de API**: ver el menú de **Logs** (modelo `tn.log`) y el log del servidor Odoo.

---

## Roadmap corto

- Mig a Odoo 19
- Page en Notebook de product para unificar botones y caracteristicas para TN
- Facturacion y Pagos automaticos de ventas en TN a Odoo

---

## Créditos

- **Hitofusion** — Implementación y mantenimiento. Sitio web: https://www.hitofusion.com
- Basado en el trabajo original de Iván Arriola y Valentín Romero (LGPL-3).

