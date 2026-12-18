from django.conf import settings
from django.db import models
from django.utils import timezone

from .catalog import ROLES, SERVICES, rub


class Wallet(models.Model):
    """В макете одна семья с общей учебной картой."""

    card = models.CharField(max_length=4, blank=True)
    daily_limit = models.PositiveIntegerField(default=250000)

    class Meta:
        db_table = "settings"


class Master(models.Model):
    category = models.CharField(max_length=60, choices=[(x, x) for x in SERVICES])
    name = models.CharField(max_length=70)
    base_price = models.PositiveIntegerField()
    verified = models.BooleanField(default=True)
    dismissed = models.BooleanField(default=False)
    genitive = models.CharField(max_length=100)

    class Meta:
        db_table = "masters"
        ordering = ["id"]

    @property
    def icon(self):
        return SERVICES[self.category][0]

    @property
    def example(self):
        return SERVICES[self.category][2]


class Account(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    role = models.CharField(max_length=12, choices=ROLES)
    master = models.OneToOneField(Master, null=True, blank=True, on_delete=models.CASCADE)


class Order(models.Model):
    WAIT, REVIEW, OK, REJECT, PAID = ("Ждём смету", "На проверке", "Одобрено", "Отклонено", "Оплачено")
    master = models.ForeignKey(Master, on_delete=models.PROTECT)
    description = models.CharField(max_length=300)
    created = models.DateTimeField(default=timezone.now)
    status = models.CharField(
        max_length=32, default=WAIT, choices=[(s, s) for s in (WAIT, REVIEW, OK, REJECT, PAID)]
    )
    labor = models.PositiveIntegerField(default=0)
    materials = models.PositiveIntegerField(default=0)
    note = models.CharField(max_length=300, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    paid_card = models.CharField(max_length=4, blank=True)
    had_markup = models.BooleanField(default=False)

    class Meta:
        db_table = "orders"
        ordering = ["-id"]

    @property
    def total(self):
        return self.labor + self.materials

    @property
    def price(self):
        return self.total or self.master.base_price

    @property
    def editable(self):
        return self.master.verified and self.status in (self.WAIT, self.REJECT)

    @property
    def state(self):
        if not self.master.verified and self.status != self.PAID:
            return "Мастер уволен" if self.master.dismissed else "Заблокировано"
        return self.status

    @property
    def color(self):
        if self.state in (self.OK, self.PAID):
            return "good"
        return "info" if self.state == self.WAIT else "warn"

    @property
    def analysis(self):
        diff = self.total - self.master.base_price
        if not self.total:
            return "Нет сметы", "info"
        if not diff:
            return "По ориентиру", "good"
        side = "Выше" if diff > 0 else "Ниже"
        return f"{side} на {rub(abs(diff))}", "warn" if diff > 0 else "good"


class Backup(models.Model):
    """Последняя копия предметных таблиц перед импортом."""

    data = models.BinaryField()
    created = models.DateTimeField(auto_now=True)
