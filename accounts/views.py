from django.contrib.auth import login, logout
from django.contrib.auth.views import LoginView
from django.contrib import messages
from django.shortcuts import render, redirect
from django.db import transaction
from django.views.decorators.http import require_POST

from customers.models import CustomerProfile
from .forms import CustomerRegistrationForm, QRQLoginForm


def register(request):
    if request.user.is_authenticated:
        return redirect("core:dashboard")

    if request.method == "POST":
        form = CustomerRegistrationForm(request.POST)

        if form.is_valid():
            with transaction.atomic():
                user = form.save()
                CustomerProfile.objects.create(user=user)

            login(request, user)
            messages.success(request, "Your account has been created.")
            return redirect("core:dashboard")
    else:
        form = CustomerRegistrationForm()

    return render(request, "accounts/register.html", {"form": form})


class QRQLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = QRQLoginForm
    redirect_authenticated_user = True


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, "You have been logged out.")
    return redirect("accounts:login")