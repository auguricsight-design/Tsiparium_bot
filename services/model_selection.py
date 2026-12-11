"""Select available OpenAI models by task, with bounded model-only failover."""

import logging
import re
from time import monotonic

from openai import APIStatusError

from config import client, OPENAI_MODEL, OPENAI_IMAGE_MODEL


logger = logging.getLogger(__name__)
CATALOG_TTL = 3600
MAX_MODEL_ATTEMPTS = 3

# Match stable general-purpose aliases, not snapshots, previews, fine-tunes
# or specialized audio, realtime, moderation, coding and search models.
_TEXT_ALIAS = re.compile(r"gpt-(\d+(?:\.\d+)*)-(luna|mini)")
_IMAGE_ALIAS = re.compile(r"gpt-image-(\d+(?:\.\d+)*)-flare")

_catalog = None
_catalog_expires_at = 0.0
_rejected_until = {}


class ModelSelectionError(RuntimeError):
    """No compatible model could be selected or accepted."""


def rank_models(model_ids, kind):
    if kind == "text":
        pattern = _TEXT_ALIAS
    elif kind == "image":
        pattern = _IMAGE_ALIAS
    else:
        raise ValueError(f"Unknown model kind: {kind}")

    ranked = []
    for model_id in set(model_ids):
        match = pattern.fullmatch(model_id)
        if match:
            version = tuple(int(part) for part in match.group(1).split("."))
            ranked.append((version, model_id))
    return [model_id for _, model_id in sorted(ranked, reverse=True)]


async def _available_models(*, refresh=False):
    global _catalog, _catalog_expires_at
    if not refresh and _catalog is not None and monotonic() < _catalog_expires_at:
        return _catalog

    page = await client.models.list()
    # Async SDK pagination also works for a single-page models response.
    _catalog = {model.id async for model in page}
    _catalog_expires_at = monotonic() + CATALOG_TTL
    return _catalog


def _model_unavailable(exc):
    # Do not switch models for rate limits, billing, safety or network errors.
    return (
        isinstance(exc, APIStatusError)
        and exc.status_code in (400, 403, 404)
        and exc.code == "model_not_found"
    )


async def _request(kind, preference, operation, **kwargs):
    attempted = set()
    last_error = None
    refresh = False
    for _ in range(MAX_MODEL_ATTEMPTS):
        now = monotonic()
        excluded = attempted | {
            model for (model_kind, model), until in _rejected_until.items()
            if model_kind == kind and until > now
        }
        # An explicit environment setting remains an optional preference,
        # not a permanent dependency. It can be tried without a list call.
        if preference and preference.lower() != "auto" and preference not in excluded:
            model = preference
        else:
            available = await _available_models(refresh=refresh)
            candidates = rank_models(available - excluded, kind)
            if not candidates:
                raise ModelSelectionError(
                    f"No available {kind} model matches the configured class"
                ) from last_error
            model = candidates[0]

        attempted.add(model)
        logger.info("OPENAI MODEL SELECTED | kind=%s | model=%s", kind, model)
        try:
            return await operation(model=model, **kwargs)
        except APIStatusError as exc:
            if not _model_unavailable(exc):
                raise
            last_error = exc
            _rejected_until[(kind, model)] = monotonic() + CATALOG_TTL
            refresh = True
            logger.warning(
                "OPENAI MODEL UNAVAILABLE | kind=%s | model=%s | selecting replacement",
                kind, model,
            )

    raise ModelSelectionError(
        f"No usable {kind} model after {MAX_MODEL_ATTEMPTS} attempts"
    ) from last_error


async def create_text_response(**kwargs):
    return await _request("text", OPENAI_MODEL, client.responses.create, **kwargs)


async def generate_image_response(**kwargs):
    return await _request("image", OPENAI_IMAGE_MODEL, client.images.generate, **kwargs)
