import io
import zipfile

from django.db import transaction
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts import roles
from accounts.services import record_event
from schools.models import School

from . import selectors
from .models import SchoolFile

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_SCHOOL_BYTES = 100 * 1024 * 1024
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # the old .doc, .xls and .ppt container
# What each allowed extension must start with. Text files have no signature.
SIGNATURES = {
    "pdf": b"%PDF", "png": b"\x89PNG\r\n\x1a\n", "jpg": b"\xff\xd8\xff", "jpeg": b"\xff\xd8\xff",
    "doc": OLE, "xls": OLE, "ppt": OLE, "docx": b"PK\x03\x04", "xlsx": b"PK\x03\x04", "pptx": b"PK\x03\x04",
    "txt": b"", "csv": b"",
}


def _has_macros(ext, data):
    if ext in ("doc", "xls", "ppt"):
        return "_VBA_PROJECT".encode("utf-16-le") in data
    with zipfile.ZipFile(io.BytesIO(data)) as z:  # only the list of names is read, nothing is unpacked
        return any("vbaproject" in n.lower() for n in z.namelist())


def _check(name, data):
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in SIGNATURES:
        raise ValidationError({"file": "Upload a PDF, Word, Excel, PowerPoint, text, CSV, JPG or PNG file."})
    if not data.startswith(SIGNATURES[ext]) or (ext in ("txt", "csv") and b"\x00" in data):
        raise ValidationError({"file": f"This file is not a real .{ext} file."})
    if ext in ("doc", "xls", "ppt", "docx", "xlsx", "pptx"):
        try:
            macros = _has_macros(ext, data)
        except zipfile.BadZipFile:
            raise ValidationError({"file": f"This file is not a real .{ext} file."})
        if macros:
            raise ValidationError({"file": "Files with macros are not allowed."})


def _check_folder(actor, category):
    if category not in selectors.open_folders(actor):
        raise PermissionDenied(f"You cannot open the {category} folder, so you cannot put a file in it.")


@transaction.atomic
def upload_file(*, actor, upload, category):
    _check_folder(actor, category)
    name = upload.name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if len(name) > 150:
        raise ValidationError({"file": "The file name is too long. Use 150 characters or fewer."})
    if not upload.size:
        raise ValidationError({"file": "This file is empty."})
    if upload.size > MAX_FILE_BYTES:
        raise ValidationError({"file": "The file is larger than 5 MB."})
    data = upload.read()
    _check(name, data)
    School.objects.select_for_update().get(pk=actor.school_id)  # two uploads at once must not both fit under the limit
    if selectors.used_bytes(actor.school_id) + len(data) > MAX_SCHOOL_BYTES:
        raise ValidationError({"file": "Your school’s 100 MB of file space is full. Remove a file first."})
    role = actor.groups.filter(name__in=roles.STAFF_ROLES).values_list("name", flat=True).first()
    return SchoolFile.objects.create(school_id=actor.school_id, uploader=actor, uploader_name=actor.name, uploader_role=role,
                                     name=name, category=category, size=len(data), data=data)


def can_change(actor, file):
    return file.uploader_id == actor.pk or actor.groups.filter(name=roles.SCHOOL_ADMIN).exists()


@transaction.atomic
def move_file(*, actor, file, category):
    if not can_change(actor, file):
        raise PermissionDenied("You can move only the files you uploaded.")
    _check_folder(actor, category)
    if file.category != category:
        file.category = category
        file.save(update_fields=["category"])
        record_event(actor, f"Moved the file {file.name} to {category}", school=actor.school)
    return file


@transaction.atomic
def remove_file(*, actor, file):
    if not can_change(actor, file):
        raise PermissionDenied("You can remove only the files you uploaded.")
    record_event(actor, f"Removed the file {file.name}", school=actor.school)
    file.delete()
