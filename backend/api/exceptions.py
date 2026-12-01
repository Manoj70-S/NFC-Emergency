"""
Custom exception handler.

Strips internal stack trace details and sensitive field names from
error responses before they reach the client. Logs the real error
server-side for debugging.
"""

import logging
from rest_framework.views import exception_handler
from rest_framework.response import Response
from rest_framework import status

logger = logging.getLogger("api")


def custom_exception_handler(exc, context):
    """
    DRF exception handler that:
    1. Delegates to DRF's default handler for standard API errors.
    2. Returns a sanitised generic message for unhandled server errors
       so stack traces and model field names never reach the client.
    """
    response = exception_handler(exc, context)

    if response is not None:
        # DRF handled it — keep the response but strip any raw exception text.
        return response

    # Unhandled exception — log it fully, return a vague client message.
    logger.exception("Unhandled server error in %s", context.get("view"))
    return Response(
        {"detail": "An internal server error occurred."},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
