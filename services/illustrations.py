"""Shared image-generation and visual style for Cipa illustrations."""

import asyncio
import base64
import logging
from io import BytesIO

from config import (
    OPENAI_IMAGE_SIZE, OPENAI_IMAGE_QUALITY,
)
from core.telegram_helpers import human_log_time
from services.model_selection import generate_image_response, ModelSelectionError


logger = logging.getLogger(__name__)

CIPA_STYLE = (
    "Створи цілісну ілюстрацію у стилі деталізованого кольорового скетчу. "
    "Вона має виглядати як ручна ілюстрація з тонкими природними контурами, легким штрихуванням та виразними фактурами. "
    "Використовуй глибокі, природні, помірно насичені кольори, зберігаючи баланс теплих і холодних відтінків.\n\n"
    "Освітлення м’яке, затишне, помірно тепле. "
    "Локальні джерела освітлення створюють виразне тепле золотаве сяйво, м’які світлові ореоли та делікатні відблиски на навколишніх предметах і персонажах. "
    "Теплі освітлені ділянки природно поєднуються з нейтральними та прохолодними тінями, створюючи відчуття глибини й домашнього затишку. "
    "Теплота освітлення має відчуватися локально, не змінюючи загального колірного балансу ілюстрації. "
    "Зберігай власні кольори предметів і персонажів. "
    "Уникай загального жовтого або помаранчевого тонування, ефекту сепії, неонових кольорів та надмірної насиченості.\n\n"
    "Атмосфера затишна, камерна, доброзичлива, з легким гумором. "
    "Приділяй увагу дрібним деталям, природному об’єму та глибині сцени. "
    "Усі елементи повинні утворювати одну природну сцену, а не колаж. "
    "Не додавай текст у зображення."
)


async def generate_cipa_style_image(
    prompt, *, filename, retry_delays=(), log_label="Cipa", log=None,
):
    """Return a named, rewound image stream; propagate generation errors.

    Retry delays are caller-specific, so Daily Cipa keeps its existing
    retry behavior while scheduled game announcements can fall back promptly.
    """
    log = log if log is not None else logger
    max_attempts = len(retry_delays) + 1
    for attempt in range(1, max_attempts + 1):
        try:
            result = await generate_image_response(
                prompt=prompt,
                size=OPENAI_IMAGE_SIZE,
                quality=OPENAI_IMAGE_QUALITY,
            )
            break
        except ModelSelectionError:
            raise
        except Exception:
            log.exception(
                "[%s] %s image generation failed | attempt=%s/%s",
                human_log_time(), log_label, attempt, max_attempts,
            )
            if attempt >= max_attempts:
                raise
            await asyncio.sleep(retry_delays[attempt - 1])

    image_bytes = base64.b64decode(result.data[0].b64_json, validate=True)
    if not image_bytes:
        raise ValueError(f"{log_label} image is empty")

    image_file = BytesIO(image_bytes)
    image_file.name = filename
    image_file.seek(0)
    return image_file
