from .models import School, SchoolLogo


def list_schools():
    return School.objects.all()


def find_school(school_id):
    return School.objects.filter(pk=school_id).first()


def school_name_taken(name, product=School.Product.SIS):
    return School.objects.filter(name__iexact=name, product=product).exists()


def logo_of(school_id):
    return SchoolLogo.objects.filter(school_id=school_id).first()
