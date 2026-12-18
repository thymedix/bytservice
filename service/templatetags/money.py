from django import template

from service.catalog import rub

register = template.Library()


@register.filter
def money(value):
    return rub(value).replace(" руб.", " ₽").replace(" ", "\u00a0")
