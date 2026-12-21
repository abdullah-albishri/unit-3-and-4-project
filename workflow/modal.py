"""
Show the "new request" pages inside a window (a <dialog>) instead of a full page.

app.js loads those pages with the header "X-Modal: 1". For such requests:
- modal_template gives templates a light base without the top bar and side menu,
  through {% extends base_template|default:"base.html" %};
- ModalRedirectMiddleware turns a redirect (the request was sent) into JSON,
  so the window can open the new request's page itself.

Without JavaScript the same URLs work as normal pages.
"""

from django.http import JsonResponse


def is_modal(request):
    return request.headers.get("X-Modal") == "1"


def modal_template(request):
    return {"base_template": "modal_base.html"} if is_modal(request) else {}


class ModalRedirectMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if is_modal(request) and response.status_code in (301, 302, 303) and response.has_header("Location"):
            # The flash message stays in the session and shows on the next page
            return JsonResponse({"redirect": response["Location"]})
        return response
