from .models import School


def list_schools():
    return School.objects.all()


def find_school(school_id):
    return School.objects.filter(pk=school_id).first()


def school_name_taken(name):
    return School.objects.filter(name__iexact=name).exists()
