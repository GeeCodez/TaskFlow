from django.shortcuts import get_object_or_404

from .models import Organization


def get_organization(pk) -> Organization:
    return get_object_or_404(Organization, pk=pk, is_active=True)
