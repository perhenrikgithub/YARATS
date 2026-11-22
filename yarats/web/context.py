"""What every route needs, kept on app.state.yarats by create_app()."""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException, Request
from fastapi.templating import Jinja2Templates

from ..ratfile import Rat
from ..sheet_ids import normalise
from .media import Media
from .sheets import Sheets
from .store import Store
from .uploads import Uploads


@dataclass
class Context:
    rat: Rat
    layout: str                   # layout the sheets were printed with (from the key)
    store: Store
    media: Media
    sheets: Sheets
    templates: Jinja2Templates
    uploads: Uploads

    def known(self, sid: str) -> str:
        """The normalised sheet id, or 404 if it isn't in the answer key."""
        sid = normalise(sid)
        if sid not in self.sheets:
            raise HTTPException(404, "Unknown sheet")
        return sid


def ctx(request: Request) -> Context:
    return request.app.state.yarats
