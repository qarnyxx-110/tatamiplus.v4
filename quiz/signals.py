from django.dispatch import Signal

# Quiz does not import gems; the rewards app subscribes to this signal.
attempt_completed = Signal()
