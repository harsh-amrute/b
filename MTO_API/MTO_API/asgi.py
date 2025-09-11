"""
ASGI config for MTO_API project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/4.1/howto/deployment/asgi/
"""

# import os

# from django.core.asgi import get_asgi_application

# os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'MTO_API.settings')

# application = get_asgi_application()

import os
from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
from scheduler.scheduler_routing import websocket_urlpatterns  # Replace 'scheduler' with your app name

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'MTO_API.settings')

# Create the ASGI application
django_asgi_app = get_asgi_application()

# Define the full ASGI application with WebSocket support
application = ProtocolTypeRouter({
    "http": django_asgi_app,
    "websocket": AuthMiddlewareStack(
        URLRouter(websocket_urlpatterns)
    ),
})
