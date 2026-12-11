from django import template


register = template.Library()


@register.filter
def in_list(value, names):
    return value in names.split()
