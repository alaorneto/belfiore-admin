from django.core.exceptions import ValidationError
from django.contrib import messages
from django.http import HttpResponseRedirect


class ValidationErrorMiddleware:
    """Converts uncaught ValidationError exceptions into user-friendly
    messages and redirects back to the form page instead of showing the
    Django error page. Only acts on admin POST requests to avoid hiding
    unexpected exceptions in other areas.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            return self.get_response(request)
        except ValidationError as exc:
            # Only handle admin POST requests (form submissions)
            if request.method == "POST" and request.path.startswith("/admin/"):
                # exc.message_dict or exc.messages
                if hasattr(exc, "message_dict") and exc.message_dict:
                    for field, msgs in exc.message_dict.items():
                        for msg in msgs:
                            messages.error(request, f"{field}: {msg}")
                else:
                    for msg in getattr(exc, "messages", [str(exc)]):
                        messages.error(request, msg)

                # Redirect back to the same page (POST -> GET) so messages are visible
                return HttpResponseRedirect(request.get_full_path())
            # re-raise if not handled
            raise
