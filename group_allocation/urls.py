from django.contrib import admin
from django.urls import path

from allocations import views
from allocations.views.project_placement import place_member

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.home, name='home'),
    path('log_in/', views.log_in, name='log_in'),
    path('register/', views.register, name='register'),
    path('log_out/', views.log_out, name='log_out'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('projects/', views.project_list, name='project_list'),
    path('projects/<int:project_id>/', views.project_detail, name='project_detail'),
    path('projects/<int:project_id>/update/', views.project_update, name='project_update'),
    path(
        'projects/<int:project_id>/allocation-settings/',
        views.project_allocation_settings,
        name='project_allocation_settings',
    ),
    path(
        'projects/<int:project_id>/members/',
        views.project_update_members,
        name='project_update_members',
    ),
    path(
        'projects/<int:project_id>/members/add/',
        views.project_add_users,
        name='project_add_users',
    ),
    path(
        'projects/<int:project_id>/import/',
        views.project_import_cohort,
        name='project_import_cohort',
    ),
    path(
        'projects/<int:project_id>/members/remove_all/',
        views.project_remove_all_members,
        name='project_remove_all_members',
    ),
    path(
        'projects/<int:project_id>/teams/assign/',
        views.project_assign_teams,
        name='project_assign_teams',
    ),
    path(
        'projects/<int:project_id>/teams/export/',
        views.export_project_allocation,
        name='export_project_allocation',
    ),
    path(
        'projects/<int:project_id>/members/<int:user_id>/remove/',
        views.project_remove_member,
        name='project_remove_member',
    ),
    path(
        'projects/<int:project_id>/members/<int:user_id>/place/',
        place_member,
        name='project_place_member',
    ),
    path('projects/<int:project_id>/delete/', views.project_delete, name='project_delete'),
    path('profile/', views.profile, name='profile'),
    path('password/', views.password, name='password'),
    path('users/', views.user_list, name='user_list'),
    path('users/create/', views.user_create, name='user_create'),
    path('users/<int:user_id>/', views.user_detail, name='user_detail'),
    path('users/<int:user_id>/update/', views.user_update, name='user_update'),
    path('users/<int:user_id>/delete/', views.user_delete, name='user_delete'),
    path('users/<int:user_id>/move/', views.user_move, name='user_move'),
    path('users/<int:user_id>/auto_assign/', views.user_auto_assign, name='user_auto_assign'),
    path('export_allocation/', views.export_allocation, name='export_allocation'),
    path('cohort/upload/', views.upload_cohort, name='upload_cohort'),
    path('allocations/', views.allocations, name='allocations'),
]
