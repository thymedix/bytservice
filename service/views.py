import csv
import secrets
import sqlite3

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from . import exchange, forms
from .access import cabinet, make_login, visible_orders
from .catalog import ROLES, SERVICES, UNIVERSAL, amount_text, rub
from .models import Backup, Master, Order, Wallet


def home(request):
    if not settings.WITH_LOGIN:
        return redirect("panel", "client")
    account = getattr(request.user, "account", None)
    if not account:
        return redirect("login")
    return redirect("panel", account.role)


@never_cache
def sign_in(request):
    if not settings.WITH_LOGIN or getattr(request.user, "account", None):
        return redirect("home")
    username = request.POST.get("username", "").strip()
    if request.method == "POST":
        user = authenticate(request, username=username, password=request.POST.get("password", ""))
        if user and hasattr(user, "account"):
            login(request, user)
            return redirect("home")
        messages.error(request, "Проверьте логин и пароль. Возможно, аккаунт заблокирован.")
    return render(request, "login.html", {"username": username, "title": "Вход в кабинет"})


@require_POST
def sign_out(request):
    logout(request)
    return redirect("home")


def page(request, template, title, **data):
    return render(
        request,
        template,
        dict(
            role=request.role,
            roles=ROLES,
            title=title,
            role_name=ROLES[request.role],
            locked=settings.WITH_LOGIN,
            **data,
        ),
    )


def spent_today():
    totals = Order.objects.filter(paid_at__date=timezone.now().date()).aggregate(
        work=Sum("labor"), goods=Sum("materials")
    )
    return (totals["work"] or 0) + (totals["goods"] or 0)


@never_cache
@cabinet()
@require_GET
def panel(request, role):
    titles = dict(
        client="Мои заявки", master="Заказы клиентов", relative="Счета мастеров", admin="Все заявки"
    )
    names = dict(
        client="Панель Нины Ивановны",
        relative="Панель Анны Смирновой",
        admin="Добро пожаловать, Алексей!",
        master=f"Панель {request.master.genitive}" if request.master else "Нет доступных мастеров",
    )
    mode = request.GET.get("filter", "all")
    orders = list(visible_orders(request))
    extra = {}
    if role == "admin":
        paid = [o for o in orders if o.status == Order.PAID]
        extra["stats"] = {
            "Всего заявок": len(orders),
            "Ждут решения": sum(o.state == Order.REVIEW for o in orders),
            "Оплачено": len(paid),
            "Выручка": rub(sum(o.total for o in paid)).replace(" руб.", " ₽"),
            "Выше ориентира": sum(o.had_markup or o.total > o.master.base_price for o in orders),
        }
    if role == "relative":
        extra.update(wallet=Wallet.objects.get(pk=1), spent=spent_today())
        orders.sort(key=lambda o: o.state != Order.REVIEW)
    if role == "master":
        orders.sort(key=lambda o: not o.editable)
    if mode in ("paid", "active"):
        orders = [o for o in orders if (o.status == Order.PAID) == (mode == "paid")]
    active = Master.objects.filter(verified=True, dismissed=False)
    if role == "client":
        extra["prices"] = [
            (name, icon, price * 100, active.filter(category=name).first())
            for name, (icon, price, *_) in SERVICES.items()
        ]
        extra["universal"] = active.filter(category=UNIVERSAL).first()
    return page(
        request,
        "panel.html",
        titles[role],
        panel_name=names[role],
        orders=orders,
        mode=mode,
        masters=active,
        **extra,
    )


@require_POST
@cabinet("master")
def select_master(request, role):
    if settings.WITH_LOGIN:
        raise PermissionDenied
    master = get_object_or_404(
        Master, pk=number(request.POST.get("master")), verified=True, dismissed=False
    )
    request.session["master"] = master.pk
    return redirect("panel", role)


def number(value):
    if not value or not value.isascii() or not value.isdigit() or len(value) > 10:
        raise Http404
    return int(value)


@require_POST
@transaction.atomic
@cabinet("client")
def create(request, role):
    text = " ".join(request.POST.get("description", "").split())
    selected = request.POST.get("master")
    active = Master.objects.filter(verified=True, dismissed=False)
    master = (
        active.filter(pk=number(selected)).first()
        if selected
        else active.filter(category=UNIVERSAL).first()
    )
    if not text or len(text) > 300 or "\x00" in text:
        messages.error(request, "Опишите задачу в пределах 300 символов.")
    elif not master or (selected and master.example != text):
        messages.error(request, "Мастер недоступен. Выберите другой пример из списка.")
    else:
        o = Order.objects.create(description=text, master=master)
        messages.success(request, f"Заявка № {o.pk} создана. Мастер — {master.name}.")
    return redirect("panel", role)


def revision(o, wallet):
    """Форма из старой вкладки не должна одобрить другую смету или оплатить другой картой."""
    state = (
        o.pk,
        o.created,
        o.master_id,
        o.description,
        o.status,
        o.labor,
        o.materials,
        o.note,
        o.master.verified,
        wallet.card,
        wallet.daily_limit,
    )
    return salted_hmac("byt.form", repr(state), algorithm="sha256").hexdigest()


@never_cache
@transaction.atomic
@cabinet()
def detail(request, role, pk):
    o = get_object_or_404(visible_orders(request), pk=pk)
    wallet = Wallet.objects.get(pk=1)
    token = revision(o, wallet)
    bill = None
    if role == "master" and o.editable:
        bill = forms.Bill(
            request.POST if request.method == "POST" else None,
            initial={
                "labor": amount_text(o.labor if o.total else o.master.base_price),
                "materials": amount_text(o.materials),
                "note": o.note,
            },
        )
    can_pay = role in ("client", "relative") and o.state == Order.OK
    can_review = role == "relative" and o.state == Order.REVIEW
    if request.method == "POST":
        action = request.POST.get("action")
        if request.POST.get("revision") != token:
            messages.error(request, "Данные изменились. Проверьте сумму и статус заявки ещё раз.")
            return redirect("detail", role, pk)
        if action == "bill" and bill is not None:
            if bill.is_valid():
                o.had_markup = o.had_markup or o.total > o.master.base_price
                o.labor, o.materials, o.note = (
                    bill.cleaned_data[k] for k in ("labor", "materials", "note")
                )
                o.had_markup = o.had_markup or o.total > o.master.base_price
                o.status = Order.REVIEW
                o.save()
                messages.success(request, "Смета отправлена родственнику на проверку.")
                return redirect("panel", role)
        elif action in ("approve", "reject") and can_review:
            o.status = Order.OK if action == "approve" else Order.REJECT
            o.save()
            messages.success(
                request, "Смета одобрена." if action == "approve" else "Смета возвращена мастеру."
            )
            return redirect("detail", role, pk)
        elif action == "pay" and can_pay and wallet.card:
            o.status, o.paid_card, o.paid_at = Order.PAID, wallet.card, timezone.now()
            o.save()
            messages.success(request, "Учебная оплата прошла. Можно скачать чек.")
            return redirect("detail", role, pk)
        else:
            raise PermissionDenied
    over = (can_pay or can_review) and spent_today() + o.total > wallet.daily_limit
    return page(
        request,
        "detail.html",
        f"Заявка № {o.pk}",
        o=o,
        bill=bill,
        wallet=wallet,
        can_pay=can_pay,
        can_review=can_review,
        over=over,
        revision=token,
    )


def download(name, data, mime="application/octet-stream"):
    response = HttpResponse(data, content_type=mime)
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response


@never_cache
@cabinet()
@require_GET
def receipt(request, role, pk):
    o = get_object_or_404(visible_orders(request), pk=pk, status=Order.PAID)
    text = (
        f"БытСервис. Учебный чек № {o.pk}\n{exchange.stamp(o.paid_at)}\n"
        f"Мастер: {o.master.name}\n{o.description}\n"
        f"Работа   {rub(o.labor)}\nМатериалы   {rub(o.materials)}\n"
        f"Итого   {rub(o.total)}\nУчебная карта {o.paid_card}\n"
    )
    return download(f"check_{pk}.txt", text.encode("utf-8-sig"), "text/plain; charset=utf-8")


@never_cache
@cabinet("relative")
def card(request, role):
    w = Wallet.objects.get(pk=1)
    form = forms.Card(
        request.POST if request.method == "POST" else None,
        initial={"card": w.card, "daily_limit": amount_text(w.daily_limit)},
    )
    if form.is_valid():
        Wallet.objects.filter(pk=1).update(**form.cleaned_data)
        messages.success(request, "Карта и дневной лимит сохранены.")
        return redirect("panel", role)
    return page(request, "card.html", "Карта и лимит", form=form)


@never_cache
@transaction.atomic
@cabinet("admin")
def staff(request, role):
    action = request.POST.get("action")
    form = forms.NewMaster(request.POST if action == "add" else None)
    if request.method == "POST":
        if action == "add":
            if form.is_valid():
                data = form.cleaned_data
                m = Master.objects.create(**data, base_price=SERVICES[data["category"]][1] * 100)
                messages.success(request, f"Добавлен мастер {m.name}.")
                if settings.WITH_LOGIN:
                    login_name, password = make_login(m)
                    messages.success(
                        request, f"Логин {login_name} · Пароль {password} · Сохраните данные для входа."
                    )
                return redirect("staff", role)
        else:
            m = get_object_or_404(Master, pk=number(request.POST.get("master")), dismissed=False)
            if action in ("block", "enable"):
                m.verified = action == "enable"
            elif action == "dismiss" and not m.verified:
                m.dismissed = True
            elif action == "reset" and settings.WITH_LOGIN:
                password = secrets.token_urlsafe(9)
                user = m.account.user
                user.set_password(password)
                user.save()
                messages.success(
                    request,
                    f"Логин {user.username} · Новый пароль {password} · Сохраните данные для входа.",
                )
                return redirect("staff", role)
            else:
                raise PermissionDenied
            m.save()
            if settings.WITH_LOGIN:
                user = m.account.user
                user.is_active = m.verified
                if not m.verified:
                    # Аннулируем старые сессии даже после разблокировки.
                    from django.contrib.sessions.models import Session

                    for session in Session.objects.filter(expire_date__gt=timezone.now()):
                        if session.get_decoded().get("_auth_user_id") == str(user.pk):
                            session.delete()
                user.save()
            messages.success(request, f"Данные мастера «{m.name}» обновлены.")
            return redirect("staff", role)
    return page(
        request,
        "staff.html",
        "Мастера",
        form=form,
        masters=Master.objects.filter(dismissed=False).select_related("account__user"),
    )


@never_cache
@cabinet("admin")
def database(request, role):
    if request.method == "POST":
        upload = request.FILES.get("file")
        if not upload or not request.POST.get("confirm"):
            messages.error(request, "Выберите файл и подтвердите замену данных.")
        else:
            try:
                exchange.replace_data(exchange.parse_upload(upload))
            except (ValueError, sqlite3.Error, csv.Error, IntegrityError, OverflowError, TypeError):
                messages.error(request, "Не удалось проверить файл БытСервиса. Текущие данные сохранены.")
            else:
                messages.success(request, "База загружена. Предыдущую версию можно скачать ниже.")
            return redirect("database", role)
    return page(request, "database.html", "База данных", backup=Backup.objects.defer("data").first())


@never_cache
@cabinet("admin")
@require_GET
def export(request, role, fmt):
    if fmt == "backup":
        return download("before_import.db", bytes(get_object_or_404(Backup, pk=1).data))
    if fmt not in ("db", "sql"):
        raise Http404
    return download("BytService." + fmt, exchange.export_data(fmt))
