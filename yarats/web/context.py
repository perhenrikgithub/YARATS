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
from .courses import Courses
from .media import Media
from .rats import Rats, RatView
from .store import Row, Store
from .trat import Trat
from .uploads import Uploads


@dataclass
class Context:
    store: Store
    media: Media
    rats: Rats
    uploads: Uploads
    builds: Builds
    courses: Courses
    trat: Trat
    templates: Jinja2Templates
    data: Path                    # the data folder

    def course(self, request: Request, course_id: str, need: str = "ta",
               allow_archived: bool = False) -> tuple[Row, Row]:
        """(course, user) for someone who may work on the course as `need`; else 404/403.
        An archived course can be looked at, not changed (409), unless `allow_archived`."""
        user = require_course(request, course_id, need)
        course = self.store.course(course_id)
        if course is None:
            raise HTTPException(404, "Not found")
        if not allow_archived:
            self._writable(request, course_id)
        return course, user

    def _writable(self, request: Request, course_id: str) -> None:
        if request.method not in ("GET", "HEAD") and (self.store.course(course_id) or {}).get("archived_at"):
            raise HTTPException(409, "This course is archived: it can't be changed")

    def rat_for(self, request: Request, rat_id: str, need: str = "ta") -> RatView:
        view = self.rats.get(rat_id)
        if view is None:
            raise HTTPException(404, "Not found")
        require_course(request, view.course_id, need)
        self._writable(request, view.course_id)
        return view

    @staticmethod
    def not_closed(view: RatView) -> None:
        """A closed RAT's scores are final: 409 for an answer, a mark or a tRAT score changed
        by hand. (An admin can still adjust a question's scoring, with a reason.)"""
        if view.state != "printed":
            raise HTTPException(409, "This RAT is closed, so its scores are final" if view.state == "closed"
                                else "This RAT has no sheets in use")

    def sheet_for(self, request: Request, sid: str, need: str = "ta") -> tuple[RatView, str]:
        """A sheet's RAT and its normalised id, for someone on its course."""
        sid = normalise(sid)
        view = self.rats.of_sheet(sid)
        if view is None:
            raise HTTPException(404, "Not found")
        require_course(request, view.course_id, need)
        self._writable(request, view.course_id)
        return view, sid


def ctx(request: Request) -> Context:
    return request.app.state.yarats
