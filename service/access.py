"""Доступ к кабинетам и привязка мастеров к аккаунтам Django."""

import secrets
from functools import wraps

from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect

from .catalog import ROLES
from .models import Account, Master, Order


def make_login(master):
    password = secrets.token_urlsafe(9)
    login = f"master{master.pk + 1}"
    user = User.objects.create_user(login, password=password, is_active=master.verified)
    Account.objects.create(user=user, role="master", master=master)
    return login, password


def cabinet(*allowed):
    """Проверяем права на сервере для просмотра страниц и отправки форм."""

    def decorate(view):
        @wraps(view)
        def wrapper(request, role, *args, **kwargs):
            if role not in ROLES:
                raise Http404
            if settings.WITH_LOGIN:
                if not request.user.is_authenticated:
                    return redirect("login")
                account = getattr(request.user, "account", None)
                if not account or account.role != role:
                    raise PermissionDenied
            if allowed and role not in allowed:
                raise PermissionDenied
            master = None
            if role == "master":
                active = Master.objects.filter(verified=True, dismissed=False)
                if settings.WITH_LOGIN:
                    master = active.filter(pk=account.master_id).first()
                    if not master:
                        raise PermissionDenied
                else:
                    master = active.filter(pk=request.session.get("master")).first() or active.first()
            request.master = master
            request.role = role
            return view(request, role, *args, **kwargs)

        return wrapper

    return decorate


def visible_orders(request):
    orders = Order.objects.select_related("master")
    if request.role == "master":
        return orders.filter(master=request.master, master__verified=True, master__dismissed=False)
    if request.role == "relative":
        return orders.exclude(status=Order.WAIT)
    return orders
