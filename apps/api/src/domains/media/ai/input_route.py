"""Old or malformed clients cannot bypass the durable gesture contract."""

from fastapi import Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.core.private_input_route import PrivateApplicationInputRoute
from src.domains.media.ai.errors import MEDIA_AI_REQUEST_REQUIRED


class MediaAIInputRoute(PrivateApplicationInputRoute):
    """Translate the reload instruction without reflecting any submitted private words."""

    def validation_response(self, error: RequestValidationError) -> Response:
        """An absent or invalid gesture is refused before any model or source work."""
        if any(item.get("loc") == ("body", "request_id") for item in error.errors()):
            return JSONResponse(
                status_code=422, content={"detail": {"code": MEDIA_AI_REQUEST_REQUIRED}}
            )
        return super().validation_response(error)
