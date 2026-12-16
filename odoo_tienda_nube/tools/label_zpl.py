# -*- coding: utf-8 -*-
"""Conversión del PDF de etiquetas de Tienda Nube a ZPL (impresoras Zebra).

Tienda Nube solo entrega PDF. Cada página se rasteriza a la resolución de la impresora,
se recorta al contenido, se ajusta al tamaño de la etiqueta y se manda como gráfico ^GFA
con compresión ASCII (la que entiende cualquier Zebra).

Para rasterizar usa lo primero que encuentre: pypdfium2, PyMuPDF, pdftoppm (poppler) o
Ghostscript. En Odoo.sh pypdfium2 se instala desde el requirements.txt del repo.
"""
import io
import logging
import os
import re
import shutil
import subprocess
import tempfile

from PIL import Image, ImageOps

_logger = logging.getLogger(__name__)

# Gris por debajo del cual el punto se imprime negro
BLACK_THRESHOLD = 160
# Margen blanco (mm) que se deja al recortar el contenido de la página
CROP_MARGIN_MM = 1


class ZplError(Exception):
    pass


# ----------------------------------------------------------------------
# Rasterizado
def _render_pypdfium2(content, scale):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(content)
    try:
        return [doc[i].render(scale=scale, grayscale=True).to_pil().convert('L') for i in range(len(doc))]
    finally:
        doc.close()


def _render_fitz(content, scale):
    import fitz
    images = []
    with fitz.open(stream=content, filetype='pdf') as doc:
        for page in doc:
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY, alpha=False)
            images.append(Image.open(io.BytesIO(pix.tobytes('png'))).convert('L'))
    return images


def _render_binary(content, scale, command):
    dpi = max(int(round(72 * scale)), 1)
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, 'in.pdf')
        with open(src, 'wb') as f:
            f.write(content)
        if command == 'pdftoppm':
            args = ['pdftoppm', '-r', str(dpi), '-gray', '-png', src, os.path.join(tmp, 'p')]
        else:
            args = ['gs', '-q', '-dNOPAUSE', '-dBATCH', '-dSAFER', '-sDEVICE=pnggray', '-r%s' % dpi,
                    '-dTextAlphaBits=4', '-dGraphicsAlphaBits=4',
                    '-sOutputFile=%s' % os.path.join(tmp, 'p-%04d.png'), src]
        subprocess.run(args, check=True, capture_output=True, timeout=60)
        names = sorted(n for n in os.listdir(tmp) if n.endswith('.png'))
        images = []
        for name in names:
            with Image.open(os.path.join(tmp, name)) as img:
                images.append(img.convert('L'))
        return images


def _renderers():
    renderers = []
    try:
        import pypdfium2  # noqa: F401
        renderers.append(('pypdfium2', _render_pypdfium2))
    except ImportError:
        pass
    try:
        import fitz  # noqa: F401
        renderers.append(('pymupdf', _render_fitz))
    except ImportError:
        pass
    for command in ('pdftoppm', 'gs'):
        if shutil.which(command):
            renderers.append((command, lambda content, scale, c=command: _render_binary(content, scale, c)))
    return renderers


def available():
    """Nombre del rasterizador que se va a usar, o False si no hay ninguno."""
    renderers = _renderers()
    return renderers[0][0] if renderers else False


def _render(content, scale):
    renderers = _renderers()
    if not renderers:
        raise ZplError(
            'No hay con qué convertir el PDF a ZPL en este servidor: falta la librería pypdfium2 '
            '(se instala con el requirements.txt del módulo) o poppler/ghostscript.')
    errors = []
    for name, render in renderers:
        try:
            images = render(content, scale)
            if images:
                return images
        except Exception as e:  # pylint: disable=broad-except
            _logger.warning('Etiqueta ZPL: falló el rasterizado con %s: %s', name, e)
            errors.append('%s: %s' % (name, e))
    raise ZplError('No se pudo convertir el PDF de la etiqueta: %s' % '; '.join(errors))


# ----------------------------------------------------------------------
# Imagen -> etiqueta
def _content_box(image, margin):
    """Caja del contenido no blanco con margen, o None si la página está vacía."""
    mask = image.point(lambda p: 255 if p < BLACK_THRESHOLD else 0)
    box = mask.getbbox()
    if not box:
        return None
    left, top, right, bottom = box
    return (max(left - margin, 0), max(top - margin, 0),
            min(right + margin, image.width), min(bottom + margin, image.height))


# Las Zebra trabajan en puntos por mm: "203 dpi" = 8 pt/mm, "300 dpi" = 12 pt/mm, "600 dpi" = 24 pt/mm
DOTS_PER_MM = {203: 8, 300: 12, 600: 24}


def _dots_per_mm(dpi):
    return DOTS_PER_MM.get(int(dpi), int(dpi) / 25.4)


def _fit_pages(content, dpi, width_dots, height_dots, landscape):
    """Imágenes en gris de cada página, recortadas al contenido y del tamaño justo para la etiqueta.

    Se rasteriza a la resolución de la impresora; si el contenido no entra, se vuelve a
    rasterizar más chico (sin reescalar el bitmap, para que el código de barras quede nítido)."""
    dpmm = _dots_per_mm(dpi)
    base_scale = dpmm * 25.4 / 72.0
    margin = int(round(CROP_MARGIN_MM * dpmm))
    pages = _render(content, base_scale)
    result = []
    for index, image in enumerate(pages):
        box = _content_box(image, margin)
        if not box:
            continue
        crop = image.crop(box)
        rotate = (crop.width > crop.height) != landscape and crop.width != crop.height
        w, h = (crop.height, crop.width) if rotate else (crop.width, crop.height)
        factor = min(width_dots / w, height_dots / h, 1.0)
        if factor < 0.999:
            # Re-rasterizar esta página a la escala exacta
            small = _render(content, base_scale * factor)[index]
            small_box = _content_box(small, margin)
            crop = small.crop(small_box) if small_box else small
            if (crop.width > crop.height) != landscape and crop.width != crop.height:
                rotate = True
        if rotate:
            crop = crop.rotate(90, expand=True)
        if crop.width > width_dots or crop.height > height_dots:
            crop = ImageOps.contain(crop, (width_dots, height_dots), Image.LANCZOS)
        result.append(crop)
    if not result:
        raise ZplError('El PDF de la etiqueta no tiene contenido para imprimir.')
    return result


# ----------------------------------------------------------------------
# Codificación ^GFA (hex con compresión ASCII de Zebra)
def _repeat_code(count):
    """Código de repetición ZPL: G..Y = 1..19, g..z = 20..400 (de a 20)."""
    code = ''
    while count > 400:
        code += 'z'
        count -= 400
    if count >= 20:
        code += chr(ord('g') + count // 20 - 1)
        count %= 20
    if count:
        code += chr(ord('G') + count - 1)
    return code


def _compress_row(row_hex):
    if not row_hex.strip('0'):
        return ','
    if not row_hex.strip('F'):
        return '!'
    trimmed = row_hex.rstrip('0')
    suffix = ',' if len(trimmed) < len(row_hex) else ''
    out = []
    i = 0
    while i < len(trimmed):
        char = trimmed[i]
        j = i
        while j < len(trimmed) and trimmed[j] == char:
            j += 1
        run = j - i
        out.append((_repeat_code(run) + char) if run > 1 else char)
        i = j
    return ''.join(out) + suffix


def image_to_gfa(image):
    """^GFA de una imagen en gris (negro = imprimir)."""
    bw = image.point(lambda p: 255 if p < BLACK_THRESHOLD else 0).convert('1', dither=Image.NONE)
    bytes_per_row = (bw.width + 7) // 8
    raw = bw.tobytes()  # modo '1': bit 1 = 255 = punto negro
    total = bytes_per_row * bw.height
    rows = []
    previous = None
    for y in range(bw.height):
        row_hex = raw[y * bytes_per_row:(y + 1) * bytes_per_row].hex().upper()
        rows.append(':' if row_hex == previous else _compress_row(row_hex))
        previous = row_hex
    return '^GFA,%d,%d,%d,%s' % (total, total, bytes_per_row, ''.join(rows))


def pdf_to_zpl(content, dpi=203, width_mm=100, height_mm=150, offset_mm=0, start_mm=0):
    """ZPL (texto) con una etiqueta por página del PDF.

    La etiqueta va centrada; offset_mm la corre hacia abajo (positivo) o hacia arriba (negativo)
    sin salirse del papel. Con start_mm (papel troquelado) no se centra: arranca a esa distancia del
    borde de arriba y, si no entra en lo que queda de papel, se achica."""
    dpmm = _dots_per_mm(dpi)
    width_dots = int(round(width_mm * dpmm))
    height_dots = int(round(height_mm * dpmm))
    offset_dots = int(round((offset_mm or 0) * dpmm))
    start_dots = max(int(round((start_mm or 0) * dpmm)), 0)
    if start_dots >= height_dots:
        raise ZplError('El inicio de la etiqueta queda fuera del papel.')
    labels = []
    for image in _fit_pages(content, dpi, width_dots, height_dots - start_dots, width_dots > height_dots):
        x = max((width_dots - image.width) // 2, 0)
        room = max(height_dots - image.height, 0)
        y = start_dots or min(max(room // 2 + offset_dots, 0), room)
        labels.append('^XA^PW%d^LL%d^LH0,0^FO%d,%d%s^FS^XZ' % (
            width_dots, height_dots, x, y, image_to_gfa(image)))
    return '\n'.join(labels) + '\n'


def shift_zpl(zpl, dpi=203, offset_mm=0):
    """Corre hacia abajo un ZPL ya armado (p. ej. el de un transportista): agrega ^LH al principio
    de cada etiqueta y alarga ^LL lo mismo. Solo hacia abajo (^LH no admite negativos)."""
    offset_dots = int(round((offset_mm or 0) * _dots_per_mm(dpi)))
    if offset_dots <= 0:
        return zpl
    text = zpl.decode() if isinstance(zpl, bytes) else zpl
    text = re.sub(r'\^LL(\d+)', lambda m: '^LL%d' % (int(m.group(1)) + offset_dots), text)
    text = text.replace('^XA', '^XA^LH0,%d' % offset_dots)
    return text.encode() if isinstance(zpl, bytes) else text
