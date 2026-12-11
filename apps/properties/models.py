from django.db import models


class Property(models.Model):
    name = models.CharField(max_length=160, default='Full Business Pro Hotel')
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    email = models.EmailField(blank=True)
    currency = models.CharField(max_length=3, default='NGN')
    check_in_time = models.TimeField(null=True, blank=True)
    check_out_time = models.TimeField(null=True, blank=True)

    class Meta:
        verbose_name_plural = 'properties'

    def __str__(self):
        return self.name
