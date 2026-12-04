"""Image references and preview encoding adapted from Octop's attachment_hints.py."""

# Copyright (c) 2026 Octop. See OCTOP.LICENSE.

import mimetypes
from io import BytesIO
from pathlib import PurePosixPath

from PIL import Image, ImageOps

from .sandbox_runtime import (
    IMAGE_FORMATS, VISION_COMPRESSED_EDGE, VISION_MAX_BYTES, VISION_MAX_EDGE, VISION_MAX_SOURCE_PIXELS,
)

VISION_MAX_COUNT = 4
VISION_JPEG_QUALITY = 85
WORKSPACE_IMAGE_SCHEME = 'workspace://'


def make_image_url_block(b64_data: str, mime_type: str) -> dict:
    return {'type': 'image_url', 'image_url': {'url': f'data:{mime_type};base64,{b64_data}'}}


def make_workspace_image_ref(path: str) -> dict:
    return {
        'type': 'image_url',
        'workspace_path': path,
        'mime_type': mimetypes.guess_type(path)[0] or 'image/png',
        'image_url': {'url': f'{WORKSPACE_IMAGE_SCHEME}{path}'},
    }


def workspace_image_path(block: object) -> str | None:
    if not isinstance(block, dict) or block.get('type') != 'image_url':
        return None
    field = block.get('image_url')
    url = field.get('url') if isinstance(field, dict) else None
    if isinstance(url, str) and url.startswith(WORKSPACE_IMAGE_SCHEME):
        return url.removeprefix(WORKSPACE_IMAGE_SCHEME)
    return None


def attachment_path_hint(path: str) -> str:
    return f'图片附件的工作区路径为 /workspace/{path}。'


def _encoded_image_fits(image: Image.Image, format_name: str, **save_options) -> bytes | None:
    with BytesIO() as buffer:
        image.save(buffer, format=format_name, **save_options)
        return buffer.getvalue() if 0 < buffer.tell() <= VISION_MAX_BYTES else None


def _encode_vision_image(image: Image.Image) -> tuple[bytes, str] | None:
    has_alpha = image.mode in ('RGBA', 'LA') or 'transparency' in image.info
    if has_alpha:
        rgba = image.convert('RGBA')
        if png := _encoded_image_fits(rgba, 'PNG', optimize=True):
            return png, 'image/png'
        canvas = Image.new('RGB', rgba.size, (255, 255, 255))
        canvas.paste(rgba, mask=rgba.getchannel('A'))
        image = canvas
    elif image.mode not in ('RGB', 'L'):
        image = image.convert('RGB')
    if jpeg := _encoded_image_fits(image, 'JPEG', quality=VISION_JPEG_QUALITY, optimize=True):
        return jpeg, 'image/jpeg'
    return None


def fit_attachment_image(data: bytes, path: str) -> tuple[bytes, str] | None:
    format_name = IMAGE_FORMATS[PurePosixPath(path).suffix.lower()]
    try:
        with Image.open(BytesIO(data), formats=[format_name]) as image:
            if image.width * image.height > VISION_MAX_SOURCE_PIXELS:
                return None
            edge = max(image.size)
            if len(data) <= VISION_MAX_BYTES and edge <= VISION_MAX_EDGE:
                mime = Image.MIME[image.format]
                image.verify()
                return data, mime
            if edge > VISION_MAX_EDGE:
                image.thumbnail((VISION_MAX_EDGE, VISION_MAX_EDGE), Image.Resampling.LANCZOS)
                ImageOps.exif_transpose(image, in_place=True)
                if fitted := _encode_vision_image(image):
                    return fitted
            image.thumbnail((VISION_COMPRESSED_EDGE, VISION_COMPRESSED_EDGE), Image.Resampling.LANCZOS)
            ImageOps.exif_transpose(image, in_place=True)
            return _encode_vision_image(image)
    except (OSError, EOFError, SyntaxError, ValueError, Image.DecompressionBombError):
        return None
