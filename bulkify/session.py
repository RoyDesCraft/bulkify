import asyncio

from .library import Library


class Session:
    def __init__(self, context, spotify, library, startup=None):
        self.context = context
        self.spotify = spotify
        self.library = library or Library()
        self.startup = startup
        self.catalog_lock = asyncio.Lock()
        self.catalog_cache = {}

    def report(self, message, percent=None):
        if self.startup is not None:
            self.startup.update(message, percent)
