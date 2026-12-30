"""My Account: the pages where people manage their own account."""

from email.utils import parseaddr

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters

from . import email_change, limits
from .forms import ChangeEmailForm, ChangePasswordForm, ConfirmPasswordForm, DisplayNameForm
from .models import Profile


@sensitive_post_parameters("current_password", "new_password1", "new_password2")
@never_cache
@login_required
def my_account(request):
    """Three forms on one page. Only the one that was sent is filled in and checked."""
    action = request.POST.get("action")

    def data(name):
        return request.POST if action == name else None

    # A rejected form still changes the object it holds, so each gets its own
    # copy: request.user also feeds the page and the menu.
    name_form = DisplayNameForm(data("name"), instance=Profile.objects.get(user=request.user), auto_id="name_%s")
    email_form = ChangeEmailForm(request.user, data("email"), auto_id="email_%s")
    password_form = ChangePasswordForm(request.user, data("password"), auto_id="password_%s")
    sent_to = None

    if action == "name" and name_form.is_valid():
        name_form.save()
        messages.success(request, "Display name saved.")
        return redirect("my-account")

    if action == "password" and password_form.is_valid():
        password_form.save()
        update_session_auth_hash(request, request.user)  # stay logged in here; other devices are logged out
        messages.success(request, "Password changed. Any other devices have been logged out.")
        return redirect("my-account")

    if action == "email" and email_form.is_valid():
        new_email = email_form.cleaned_data["new_email"]
        allowed = (limits.hit(limits.EMAIL_CHANGE, "email-change", request.user.pk)
                   and limits.hit(limits.RESET_PER_EMAIL, "email-change-to", new_email))
        if not allowed:
            email_form.add_error("new_email", "Too many email changes. Please try again tomorrow.")
        elif not email_change.request_change(request.user, new_email, request):
            email_form.add_error("new_email", "The email could not be sent, so nothing has changed. Please try again later.")
        else:
            sent_to = new_email
            email_form = ChangeEmailForm(request.user, auto_id="email_%s")

    sender_name, sender_address = parseaddr(settings.DEFAULT_FROM_EMAIL)
    return render(request, "accounts/my_account.html", {
        "name_form": name_form, "email_form": email_form, "password_form": password_form, "sent_to": sent_to,
        "sender_name": sender_name, "sender_address": sender_address, "email_subject": email_change.SUBJECT,
    })


@never_cache
def confirm_email(request, token):
    """Opening the link only asks. Mail scanners open links, and must not confirm one."""
    user, new_email = email_change.read(token)
    if user and request.method == "POST":
        user = email_change.confirm(token)
        if user:
            messages.success(request, f"Your email address is now {new_email}.")
            return redirect("my-account")  # the login page first, if this browser isn't logged in
    return render(request, "accounts/confirm_email.html", {"account": user, "new_email": new_email})


@sensitive_post_parameters("current_password")
@never_cache
@login_required
def delete_account(request):
    user = request.user
    if user.is_superuser:
        messages.error(request, "The site owner's account can't be deleted here.")
        return redirect("my-account")
    form = ConfirmPasswordForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        get_user_model().objects.get(pk=user.pk).delete()
        logout(request)
        messages.success(request, "Your account has been deleted.")
        return redirect("home")
    return render(request, "accounts/delete_account.html", {"form": form})
