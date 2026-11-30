"""Observe checkpoint loader completion without touching Forge's loading or queue behavior."""
from functools import wraps
import threading


class CheckpointStatus:
    def __init__(self):
        self.lock = threading.Lock()
        self.revision = 0
        self.target = ''
        self.phase = 'idle'
        self.error = ''

    def wrap(self, loader, selection):
        @wraps(loader)
        def load(*args, **kwargs):
            info = kwargs.get('checkpoint_info') or (args[0] if args else None)
            target = getattr(info, 'title', None) or selection()
            with self.lock:
                self.revision += 1
                ticket = self.revision
                self.target, self.phase, self.error = target, 'loading', ''
            try:
                result = loader(*args, **kwargs)
            except Exception as error:
                with self.lock:
                    if ticket == self.revision:
                        self.phase, self.error = 'error', str(error)
                raise
            with self.lock:
                if ticket == self.revision:
                    self.phase = 'ready' if result is not None else 'idle'
            return result
        load._workspace_checkpoint_status = self
        self.wrapped = load
        return load

    def snapshot(self, selected, aliases=(), loaded=False):
        with self.lock:
            phase = self.phase
            if self.target not in aliases:
                phase = 'ready' if loaded else 'idle'
            elif phase == 'ready' and not loaded:
                phase = 'idle'
            return dict(state=phase, selected=selected, aliases=list(aliases), target=self.target,
                        revision=self.revision, error=self.error if phase == 'error' else '')


def install(sd_models, selection):
    current = sd_models.load_model
    existing = getattr(current, '_workspace_checkpoint_status', None)
    if existing and getattr(existing, 'wrapped', None) is current:
        return existing
    status = CheckpointStatus()
    sd_models.load_model = status.wrap(current, selection)
    return status
