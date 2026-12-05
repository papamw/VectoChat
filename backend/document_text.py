"""Extract text without silently dropping scanned PDF pages."""
import logging
import os
import shutil
from pathlib import Path

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent.parent


def require_ocr():
    import pytesseract
    candidates = [os.environ.get('TESSERACT_CMD'), shutil.which('tesseract'),
                  ROOT / 'tools' / 'tesseract' / 'tesseract.exe',
                  Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'Tesseract-OCR' / 'tesseract.exe']
    executable = next((str(p) for p in candidates if p and Path(p).is_file()), None)
    if not executable:
        raise RuntimeError('Ce document nécessite un OCR. Tesseract est introuvable : installez Tesseract avec les langues français et anglais, puis relancez VectoChat.')
    pytesseract.pytesseract.tesseract_cmd = executable
    available = pytesseract.get_languages(config='')
    missing = [lang for lang in ('fra', 'eng') if lang not in available]
    if missing:
        raise RuntimeError('Langues OCR manquantes dans Tesseract : ' + ', '.join(missing) + '. Installez leurs fichiers .traineddata dans tessdata.')
    return pytesseract


def image_text(path):
    from PIL import Image
    ocr = require_ocr()
    with Image.open(path) as image:
        return ocr.image_to_string(image.convert('RGB'), lang='fra+eng', timeout=120)


def pdf_text(path):
    import pypdf
    reader = pypdf.PdfReader(str(path))
    texts = [page.extract_text() or '' for page in reader.pages]
    scanned = [i for i, text in enumerate(texts) if not text.strip()]
    if not scanned:
        return {'text': '\n\n'.join(texts), 'ocr': False}
    # Check dependencies before starting a potentially long 500-page job.
    ocr = require_ocr()
    from pdf2image import convert_from_path
    poppler = os.environ.get('POPPLER_PATH')
    bundled_poppler = ROOT / 'tools' / 'poppler' / 'bin'
    if not poppler and (bundled_poppler / 'pdftoppm.exe').is_file():
        poppler = str(bundled_poppler)
    if not poppler and not (shutil.which('pdftoppm') and shutil.which('pdfinfo')):
        raise RuntimeError('Ce PDF nécessite Poppler pour l’OCR. Installez Poppler et ajoutez son dossier bin au PATH, ou définissez POPPLER_PATH, puis relancez VectoChat.')
    for index in scanned:
        logger.info('OCR %s : page %s/%s', path.name, index + 1, len(texts))
        # Render only one page at a time instead of holding the entire book in RAM.
        images = convert_from_path(str(path), dpi=200, first_page=index + 1,
                                   last_page=index + 1, poppler_path=poppler, timeout=120)
        try:
            texts[index] = '\n'.join(ocr.image_to_string(image, lang='fra+eng', timeout=120) for image in images)
        finally:
            for image in images:
                image.close()
    return {'text': '\n\n'.join(texts), 'ocr': True}
