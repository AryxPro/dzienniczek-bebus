from io import BytesIO
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
MAX_IMAGE_EDGE = 1600


class ImageProcessingError(ValueError):
    pass


def sanitize_image(image_bytes: bytes) -> bytes:
    if not image_bytes or len(image_bytes) > MAX_IMAGE_BYTES:
        raise ImageProcessingError("Zdjęcie jest puste lub przekracza limit 4 MB.")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(image_bytes)) as source:
                if source.format not in {"JPEG", "PNG", "WEBP"}:
                    raise ImageProcessingError(
                        "Obsługiwane formaty zdjęć to JPEG, PNG i WebP."
                    )
                width, height = source.size
                if width * height > MAX_IMAGE_PIXELS:
                    raise ImageProcessingError(
                        "Zdjęcie ma zbyt dużą rozdzielczość."
                    )
                image = ImageOps.exif_transpose(source)
                image.thumbnail(
                    (MAX_IMAGE_EDGE, MAX_IMAGE_EDGE),
                    Image.Resampling.LANCZOS,
                )
                if image.mode in {"RGBA", "LA"}:
                    rgba = image.convert("RGBA")
                    background = Image.new("RGB", rgba.size, "white")
                    background.paste(rgba, mask=rgba.getchannel("A"))
                    image = background
                else:
                    image = image.convert("RGB")

                for quality in (85, 75, 65):
                    output = BytesIO()
                    image.save(output, format="JPEG", quality=quality, optimize=True)
                    if output.tell() <= MAX_IMAGE_BYTES:
                        return output.getvalue()
    except ImageProcessingError:
        raise
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        UnidentifiedImageError,
        OSError,
        SyntaxError,
    ) as exc:
        raise ImageProcessingError(
            "Nie udało się odczytać zdjęcia. Wybierz poprawny plik obrazu."
        ) from exc

    raise ImageProcessingError(
        "Nie udało się zmniejszyć zdjęcia do bezpiecznego rozmiaru."
    )
