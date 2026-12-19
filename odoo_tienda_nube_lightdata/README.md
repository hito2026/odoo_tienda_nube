# Tienda Nube - Etiquetas LightData

Las órdenes de Tienda Nube enviadas con logísticas que usan **LightData** (app de Tienda Nube 5687,
p. ej. "Llega hoy / Turbo / flex") no tienen etiqueta en Tienda Nube: la Labels API falla con
`Carrier callback labels URL is required but not provided`. Este módulo baja la etiqueta de la
API externa de LightData (`https://apiexterna.lightdata.com.ar/externa`).

## Configuración (Tienda Nube → Tiendas → Envíos → Etiquetas LightData)
- ID empresa, token de empresa (Bearer) y token de cliente que da la logística.
- Apps / transportes de Tienda Nube que son LightData (por defecto app `5687`).
- Tamaño de etiqueta (`tipoEtiqueta`) y origen del ZPL: convertir el PDF con la configuración ZPL de Impresión (DPI y tamaño) o usar el ZPL que genera LightData.

## Funcionamiento
- A esas órdenes no se les pide etiqueta a Tienda Nube (no quedan etiquetas FAILED).
- "Imprimir etiqueta" (venta, transferencia o Código de barras) busca el envío en LightData (`/obtener-datos-shipment-ml-publico` por ID y número de orden TN, con token de empresa en el header y token de cliente en el body), guarda el ID de envío y el link de seguimiento, y descarga la etiqueta (`/obtener-etiqueta`) en PDF o ZPL sin guardarla.
- Si LightData no encuentra el envío, el "ID envío LightData" se puede cargar a mano en la solapa Tienda Nube de la venta.
