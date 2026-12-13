from decimal import Decimal, InvalidOperation

from django.core.paginator import Paginator
from django.utils.http import url_has_allowed_host_and_scheme


def paginate(request, queryset, per_page=10):
    """Return a Page; `page.querystring` keeps the other GET filters in the links."""
    page = Paginator(queryset, per_page).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    page.querystring = params.urlencode()
    return page


def parse_decimal(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def safe_next_url(request, default):
    """Redirect target from ?next= or POST next, only if it points to this site."""
    target = request.POST.get("next") or request.GET.get("next") or request.META.get("HTTP_REFERER", "")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        return target
    return default
