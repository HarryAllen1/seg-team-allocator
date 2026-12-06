"""Send people back to the page they came from, given as "next" in the address."""

from django.utils.http import url_has_allowed_host_and_scheme


def page_to_return_to(request, fallback):
    """Return the "next" page, or else the fallback."""
    url = request.GET.get('next', '')
    # Only pages of this site, so a link cannot send anyone elsewhere. Addresses
    # ending like these only accept forms, so they cannot be returned to.
    allowed = url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()})
    if allowed and not url.endswith(('/update/', '/members/')):
        return url
    return fallback
