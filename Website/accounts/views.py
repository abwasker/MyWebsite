from email.utils import parseaddr
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from . import invitations, limits
from .forms import InviteForm, JoinForm
from .models import Invitation, normalize_email
from .signals import email_taken


class PasswordResetView(auth_views.PasswordResetView):
    """Limits requests, so nobody can fill an inbox or use up Gmail's daily quota.

    Both limits apply whether or not the address has an account, so being
    refused says nothing about who has one.
    """

    def form_valid(self, form):
        by_visitor = limits.hit(limits.RESET_PER_VISITOR, "reset-visitor", limits.visitor(self.request))
        by_email = by_visitor and limits.hit(
            limits.RESET_PER_EMAIL, "reset-email", normalize_email(form.cleaned_data["email"]))
        if not by_email:
            form.add_error("email", "Too many reset requests. Please wait an hour and try again.")
            return self.form_invalid(form)
        return super().form_valid(form)


class PasswordResetDoneView(auth_views.PasswordResetDoneView):
    """Says exactly which email to look for, since it may be in spam."""

    def get_context_data(self, **kwargs):
        name, address = parseaddr(settings.DEFAULT_FROM_EMAIL)
        return super().get_context_data(
            sender_name=name, sender_address=address,
            email_subject=render_to_string("registration/password_reset_subject.txt").strip(), **kwargs)


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    def form_valid(self, form):
        response = super().form_valid(form)
        # Someone locked out by wrong guesses can log in with the new password now.
        limits.clear(*limits.login_parts(self.request, self.user.get_username()))
        return response


def owner_only(view):
    """Superusers only, not a permission: inviting people hands out access (Scope §4.8.5)."""

    @wraps(view)
    @login_required
    def wrapped(request, *args, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapped


def _send(request, invitation):
    if invitations.send(invitation, request):
        messages.success(request, f"Invitation sent to {invitation.email}.")
    else:
        messages.error(request, f"The email to {invitation.email} could not be sent. Try sending it again below.")


@owner_only
def invitation_list(request):
    form = InviteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        _send(request, form.save(commit=False))
        return redirect("invitations")
    pending = list(Invitation.objects.pending().order_by("-created_at"))
    for invitation in pending:
        invitation.text_message = invitations.text_message(invitation)
    joined = Invitation.objects.exclude(accepted_at=None).select_related("user__profile").order_by("-accepted_at")
    return render(request, "accounts/invitations.html", {"form": form, "pending": pending, "joined": joined})


@owner_only
@require_POST
def invitation_resend(request, pk):
    _send(request, get_object_or_404(Invitation.objects.pending(), pk=pk))
    return redirect("invitations")


@owner_only
@require_POST
def invitation_cancel(request, pk):
    invitation = get_object_or_404(Invitation.objects.pending(), pk=pk)
    invitation.delete()
    messages.success(request, f"Invitation to {invitation.email} canceled. Its link no longer works.")
    return redirect("invitations")


@sensitive_post_parameters("password1", "password2")
@never_cache
def join(request, token):
    """Registration, for someone holding an invitation link."""
    invitation = Invitation.objects.usable(token).first()
    if invitation is None or request.user.is_authenticated or email_taken(invitation.email):
        return render(request, "accounts/join_unavailable.html", {"working": invitation is not None})

    form = JoinForm(request.POST or None, email=invitation.email)
    if request.method == "POST" and form.is_valid():
        user = invitations.accept(token, form)
        if user is None:
            return render(request, "accounts/join_unavailable.html", {"working": False})
        login(request, user)
        messages.success(request, f"Welcome, {user.profile.public_name}! Your account is ready.")
        return redirect("home")
    return render(request, "accounts/join.html", {"form": form, "invitation": invitation})
