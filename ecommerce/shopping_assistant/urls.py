from django.urls import path

from . import views

app_name = 'assistant'

urlpatterns = [
    path('chats/', views.chats, name='chats'),
    path('chats/<uuid:chat_id>/', views.chat, name='chat'),
    path('chats/<uuid:chat_id>/messages/', views.send, name='send'),
    path('chats/<uuid:chat_id>/regenerate/', views.regenerate, name='regenerate'),
    path('messages/<int:message_id>/feedback/', views.feedback, name='feedback'),
    path('messages/<int:message_id>/actions/', views.propose, name='propose'),
    path('actions/<uuid:action_id>/confirm/', views.confirm, name='confirm'),
]
