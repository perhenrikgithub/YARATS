"""What every route needs, kept on app.state.yarats by create_app()."""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException, Request
from fastapi.templating import Jinja2Templates

from ..sheet_ids import normalise
from .media import Media
from .rats import Rats, RatView
from .store import Store
from .uploads import Uploads


@dataclass
class Context:
    store: Store
    media: Media
    rats: Rats
    uploads: Uploads
    templates: Jinja2Templates

    def rat(self, rat_id: str) -> RatView:
        """A RAT, or 404."""
        view = self.rats.get(rat_id)
        if view is None:
            raise HTTPException(404, "No such RAT")
        return view

    def sheet(self, sid: str) -> tuple[RatView, str]:
        """A sheet's RAT and its normalised id, or 404."""
        sid = normalise(sid)
        view = self.rats.of_sheet(sid)
        if view is None:
            raise HTTPException(404, "Unknown sheet")
        return view, sid


def ctx(request: Request) -> Context:
    return request.app.state.yarats
