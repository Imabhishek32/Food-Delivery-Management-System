from django import forms, template

register = template.Library()


@register.filter
def bs(field):
    """Render a form field with the right Bootstrap 5 CSS class: {{ form.name|bs }}."""
    widget = field.field.widget
    input_type = getattr(widget, "input_type", "")
    if input_type in ("checkbox", "radio"):
        css = "form-check-input"
    elif isinstance(widget, (forms.Select, forms.SelectMultiple)) and input_type != "radio":
        css = "form-select"
    else:
        css = "form-control"
    classes = f"{widget.attrs.get('class', '')} {css}".strip()
    if field.errors:
        classes += " is-invalid"
    return field.as_widget(attrs={"class": classes})


@register.filter
def get_item(mapping, key):
    try:
        return mapping.get(key, [])
    except AttributeError:
        return []


BADGES = {
    "pending": "warning text-dark", "confirmed": "info text-dark", "preparing": "primary",
    "ready_for_pickup": "primary", "out_for_delivery": "info text-dark", "delivered": "success",
    "cancelled": "danger", "paid": "success", "failed": "danger", "refunded": "secondary",
    "created": "secondary", "refund_pending": "warning text-dark", "approved": "success", "rejected": "danger",
    "in_stock": "success", "low_stock": "warning text-dark", "out_of_stock": "danger",
}


@register.filter
def badge(value):
    return BADGES.get(str(value), "secondary")
