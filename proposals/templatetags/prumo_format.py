from django import template
from core.models import format_user_label
from proposals.services import format_brl, format_decimal_ptbr

register = template.Library()


@register.filter(name='brl')
def brl_filter(value):
    return format_brl(value)


@register.filter(name='dec_ptbr')
def dec_ptbr_filter(value, places=2):
    if value is None or value == '':
        return ''
    return format_decimal_ptbr(value, int(places))


@register.filter(name='user_label')
def user_label_filter(user):
    return format_user_label(user)
