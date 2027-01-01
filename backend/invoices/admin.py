from django.contrib import admin

from .models import Patient, Provider

admin.site.register([Patient, Provider])
