from rest_framework_simplejwt.authentication import JWTAuthentication


class QueryOrHeaderJWTAuthentication(JWTAuthentication):
    """
    Extends SimpleJWT's JWTAuthentication to accept token via URL query parameter
    (`?token=<jwt>` or `?auth_token=<jwt>`) in addition to standard `Authorization: Bearer <jwt>`.
    This allows secure direct-streaming endpoints (e.g. document download or media view in new tab)
    to be accessed via native browser navigation without dropping authentication.
    """

    def authenticate(self, request):
        header = self.get_header(request)
        if header is not None:
            return super().authenticate(request)

        # Fall back to query parameter for browser direct navigation / downloads
        raw_token = request.query_params.get("token") or request.query_params.get("auth_token")
        if not raw_token:
            return None

        try:
            validated_token = self.get_validated_token(raw_token)
            return self.get_user(validated_token), validated_token
        except Exception:
            return None
