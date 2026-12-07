from django import template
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
