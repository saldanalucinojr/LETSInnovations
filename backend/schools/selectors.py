from .models import PlanPrice, School, SchoolLogo


def list_schools():
    return School.objects.filter(is_demo=False)


def find_school(school_id):
    return School.objects.filter(pk=school_id, is_demo=False).first()


def school_name_taken(name, product=School.Product.SIS, exclude_id=None):
    """A school in the Trash keeps its name, so it can come back."""
    return School.objects.filter(name__iexact=name, product=product).exclude(pk=exclude_id).exists()


def logo_of(school_id):
    return SchoolLogo.objects.filter(school_id=school_id).first()


def plan_prices():
    return PlanPrice.objects.all()


def find_plan_price(pk):
    return PlanPrice.objects.filter(pk=pk).first()
