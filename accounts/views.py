from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.decorators import role_required
from notifications.services import send_registration_email

from .forms import AddressForm, CustomerProfileForm, EmailLoginForm, ProfileForm, RegisterForm
from .models import Address, CustomerProfile


def register_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard:panel")
    form = RegisterForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        send_registration_email(user)
        messages.success(request, "Welcome to FoodMeal! Your account has been created.")
        return redirect("dashboard:panel")
    return render(request, "public/register.html", {"form": form})


class EmailLoginView(LoginView):
    template_name = "public/login.html"
    authentication_form = EmailLoginForm
    redirect_authenticated_user = True

    def get_default_redirect_url(self):
        return reverse("dashboard:panel")


@login_required
def profile_view(request):
    profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
    is_post = request.method == "POST"
    user_form = ProfileForm(request.POST if is_post else None, instance=request.user)
    profile_form = CustomerProfileForm(request.POST if is_post else None, request.FILES if is_post else None,
                                       instance=profile)
    if is_post and user_form.is_valid() and profile_form.is_valid():
        user_form.save()
        profile_form.save()
        messages.success(request, "Profile updated successfully.")
        return redirect("accounts:profile")
    addresses = request.user.addresses.all() if request.user.is_customer else []
    return render(request, "customer/profile.html", {
        "user_form": user_form, "profile_form": profile_form, "addresses": addresses,
    })


@role_required("customer")
def address_add(request):
    form = AddressForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        address = form.save(commit=False)
        address.user = request.user
        address.save()
        messages.success(request, "Address saved.")
        if request.POST.get("next") == "checkout":
            return redirect("orders:checkout")
        return redirect("accounts:profile")
    return render(request, "customer/address_form.html", {"form": form, "title": "Add delivery address"})


@role_required("customer")
def address_edit(request, pk):
    address = get_object_or_404(Address, pk=pk, user=request.user)
    form = AddressForm(request.POST if request.method == "POST" else None, instance=address)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Address updated.")
        return redirect("accounts:profile")
    return render(request, "customer/address_form.html", {"form": form, "title": "Edit delivery address"})


@role_required("customer")
@require_POST
def address_delete(request, pk):
    address = get_object_or_404(Address, pk=pk, user=request.user)
    address.delete()
    messages.success(request, "Address removed.")
    return redirect("accounts:profile")
