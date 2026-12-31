from django.apps import AppConfig
from django.core.signals import got_request_exception


class InsightsConfig(AppConfig):
    name = "insights"

    def ready(self):
        from .services import count_error

        got_request_exception.connect(count_error, dispatch_uid="insights.count_error")
