from hmac import compare_digest
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]


def authorize(role):
    def check(request: Request, credentials: Credentials):
        expected = request.app.state.tokens.get(role)
        if not expected or not credentials or not compare_digest(credentials.credentials.encode(), expected.encode()):
            raise HTTPException(401, "Invalid access token.", headers={"WWW-Authenticate": "Bearer"})
    return check


can_ingest = authorize("ingest")
can_view = authorize("view")
can_admin = authorize("admin")
can_manage_cases = authorize("case")
can_review = authorize("review")
