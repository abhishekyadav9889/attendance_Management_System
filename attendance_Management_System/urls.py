
from django.urls import path
from attendance_Management_System import views

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('signup/', views.signup, name='signup'),
    path('my-attendance/', views.employee_attendance, name='employee_attendance'),
    path('team/', views.employee_directory, name='employee_directory'),
    path('students/', views.students, name='students'),
    path('add-student/', views.add_student, name='add_student'),
    path('mark-attendance/', views.mark_attendance, name='mark_attendance'),
    path('report/', views.report, name='report'),
]

