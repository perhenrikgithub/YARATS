"""What every route needs, kept on app.state.yarats by create_app(), and the
lookups that also check that the signed-in user may see what they asked for."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.templating import Jinja2Templates

from ..sheet_ids import normalise
from .auth import require_course
from .builds import Builds
from .media import Media
from .rats import Rats, RatView
from .store import Row, Store
from .uploads import Uploads


@dataclass
class Context:
    store: Store
    media: Media
    rats: Rats
    uploads: Uploads
    builds: Builds
    templates: Jinja2Templates
    data: Path                    # the data folder

    def course(self, request: Request, course_id: str, need: str = "ta") -> tuple[Row, Row]:
        """(course, user) for someone who may work on the course as `need`; else 404/403."""
        user = require_course(request, course_id, need)
        course = self.store.course(course_id)
        if course is None:
            raise HTTPException(404, "Not found")
        return course, user

    def rat_for(self, request: Request, rat_id: str, need: str = "ta") -> RatView:
        view = self.rats.get(rat_id)
        if view is None:
            raise HTTPException(404, "Not found")
        require_course(request, view.course_id, need)
        return view

    def sheet_for(self, request: Request, sid: str, need: str = "ta") -> tuple[RatView, str]:
        """A sheet's RAT and its normalised id, for someone on its course."""
        sid = normalise(sid)
        view = self.rats.of_sheet(sid)
        if view is None:
            raise HTTPException(404, "Not found")
        require_course(request, view.course_id, need)
        return view, sid


def ctx(request: Request) -> Context:
    return request.app.state.yarats
