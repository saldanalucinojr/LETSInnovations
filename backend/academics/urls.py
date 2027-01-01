from django.urls import path

from . import views

urlpatterns = [
    path("school/academics/slots/", views.SlotsView.as_view(), name="academics-slots"),
    path("school/academics/slots/<int:pk>/", views.SlotDetailView.as_view(), name="academics-slot"),
    path("portal/teacher/timetable/", views.TeacherTimetableView.as_view(), name="portal-teacher-timetable"),
    path("portal/teacher/my-classes/", views.TeacherMyClassesView.as_view(), name="portal-teacher-my-classes"),
    path("portal/teacher/classes/", views.TeacherClassesView.as_view(), name="portal-teacher-classes"),
    path("portal/teacher/honors/", views.TeacherHonorsView.as_view(), name="portal-teacher-honors"),
    path("portal/teacher/grades/", views.TeacherGradesView.as_view(), name="portal-teacher-grades"),
    path("portal/student/subjects/", views.StudentSubjectsView.as_view(), name="portal-student-subjects"),
    path("portal/student/grades/", views.StudentGradesView.as_view(), name="portal-student-grades"),
    path("portal/student/timetable/", views.StudentTimetableView.as_view(), name="portal-student-timetable"),
    path("portal/children/timetable/", views.ChildrenTimetableView.as_view(), name="portal-children-timetable"),
    path("school/reports/grades/", views.GradeReportView.as_view(), name="school-grade-report"),
    path("school/academics/", views.AcademicsView.as_view(), name="academics"),
    path("school/academics/years/", views.YearsView.as_view(), name="academics-years"),
    path("school/academics/years/<int:pk>/", views.YearDetailView.as_view(), name="academics-year"),
    path("school/academics/years/<int:pk>/close/", views.YearCloseView.as_view(), name="academics-year-close"),
    path("school/academics/years/<int:pk>/copy/", views.YearCopyView.as_view(), name="academics-year-copy"),
    path("school/academics/sections/", views.SectionsView.as_view(), name="academics-sections"),
    path("school/academics/sections/<int:pk>/", views.SectionDetailView.as_view(), name="academics-section"),
    path("school/academics/sections/<int:pk>/students/", views.SectionStudentsView.as_view(), name="academics-section-students"),
    path("school/academics/subjects/", views.SubjectsView.as_view(), name="academics-subjects"),
    path("school/academics/subjects/<int:pk>/", views.SubjectDetailView.as_view(), name="academics-subject"),
    path("school/academics/section-subjects/", views.SectionSubjectsView.as_view(), name="academics-section-subjects"),
    path("school/academics/section-subjects/<int:pk>/", views.SectionSubjectDetailView.as_view(), name="academics-section-subject"),
]
