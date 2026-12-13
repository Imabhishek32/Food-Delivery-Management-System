"""Email notifications. Failures are logged and never break the calling request."""
import logging

from django.conf import settings
from django.core.mail import send_mail

logger = logging.getLogger(__name__)


def _send(subject, body, recipients):
    recipients = [r for r in recipients if r]
    if not recipients:
        return False
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, recipients, fail_silently=False)
        return True
    except Exception:  # SMTP/network errors must not break checkout etc.
        logger.exception("Could not send email %r to %s", subject, recipients)
        return False


def _items_text(order):
    return "\n".join(f"  - {i.quantity} x {i.food_name}  (Rs. {i.line_total})" for i in order.items.all())


def send_registration_email(user):
    body = (
        f"Hi {user.display_name},\n\n"
        "Welcome to FoodMeal! Your account has been created successfully.\n"
        "You can now log in and start ordering your favourite food.\n\n"
        "Happy eating,\nThe FoodMeal Team"
    )
    return _send("Welcome to FoodMeal", body, [user.email])


def send_order_confirmation(order):
    body = (
        f"Hi {order.customer_name},\n\n"
        f"Thank you! We received your order {order.order_number} from {order.restaurant.name}.\n\n"
        f"{_items_text(order)}\n\n"
        f"Subtotal: Rs. {order.subtotal}\n"
        f"Delivery fee: Rs. {order.delivery_fee}\n"
        f"Discount: Rs. {order.discount}\n"
        f"Total: Rs. {order.total}\n"
        f"Payment: {order.get_payment_method_display()}\n\n"
        f"Delivery address: {order.delivery_address}\n"
    )
    return _send(f"Order confirmation - {order.order_number}", body, [order.customer_email])


def send_payment_confirmation(order, payment):
    body = (
        f"Hi {order.customer_name},\n\n"
        f"We have received your payment of Rs. {payment.amount} for order {order.order_number}.\n"
        f"Transaction ID: {payment.razorpay_payment_id}\n\nThank you!"
    )
    return _send(f"Payment received - {order.order_number}", body, [order.customer_email])


STATUS_EMAILS = {
    "confirmed": ("Order accepted", "Good news! {restaurant} has accepted your order and will start preparing it."),
    "out_for_delivery": ("Order on the way", "Your order is out for delivery and will reach you soon."),
    "delivered": ("Order delivered", "Your order has been delivered. Enjoy your meal!"),
    "cancelled": ("Order cancelled", "Your order has been cancelled. {reason}"),
}


def send_order_status_email(order):
    """Sends the email for accepted / dispatched / delivered / cancelled. Other statuses send nothing."""
    template = STATUS_EMAILS.get(order.status)
    if not template:
        return False
    title, text = template
    text = text.format(restaurant=order.restaurant.name,
                       reason=f"Reason: {order.cancellation_reason}" if order.cancellation_reason else "")
    body = f"Hi {order.customer_name},\n\n{text}\n\nOrder number: {order.order_number}\n"
    return _send(f"{title} - {order.order_number}", body, [order.customer_email])


def send_contact_message(name, email, subject, message):
    """Forwards a contact-form message to the site's own address."""
    from email.utils import parseaddr

    admin_address = parseaddr(settings.DEFAULT_FROM_EMAIL)[1]
    body = f"From: {name} <{email}>\n\n{message}"
    return _send(f"[Contact form] {subject}", body, [admin_address])
