"""Server-to-server client for the ELiDDI backend registration API
(ELiDDI_backend docs/registration-api.md). Browsers must never call it.

DEV_MODE=1 returns fake responses so the app can be tried without the backend.
"""
import os
import secrets
import uuid

import requests

PREFIX = "/registration/respondents"


class RegistrationError(Exception):
    pass


def _dev():
    return os.environ.get("DEV_MODE") == "1"


def _fake_code():
    return secrets.token_hex(2).upper() + "-" + secrets.token_hex(2).upper()


def _call(action, references):
    """POST one action for a list of references; returns the list of results in order."""
    path = PREFIX + ("/" + action if action else "")
    exp = os.environ["EXPERIMENT_ID"]
    r = requests.post(
        os.environ["ELIDDI_API_URL"].rstrip("/") + path,
        headers={"Authorization": "Bearer " + os.environ["ELIDDI_REGISTRATION_KEY"]},
        json={"respondents": [{"reference": ref, "experimentID": exp} for ref in references]},
        timeout=15,
    )
    r.raise_for_status()  # 400 = bad item, 401 = wrong key, 404 = key not set, 429 = rate limited
    return r.json()["results"]


def register(reference):
    """-> {'status': 'registered', 'respondentId', 'code'} or {'status': 'already registered', 'respondentId'}"""
    if _dev():
        return {"reference": reference, "status": "registered",
                "respondentId": str(uuid.uuid4()), "code": _fake_code()}
    return _call("", [reference])[0]


def reissue(reference):
    """New code for the same respondent; the old code stops working. -> {'respondentId', 'code'}"""
    if _dev():
        return {"reference": reference, "status": "reissued",
                "respondentId": str(uuid.uuid4()), "code": _fake_code()}
    res = _call("reissue", [reference])[0]
    if res.get("status") != "reissued" or not res.get("code"):
        # 'revoked' = blocked for good; 'unknown reference' = not registered
        raise RegistrationError("reissue refused: " + str(res.get("status")))
    return res


def revoke(reference):
    """Block login, keep data."""
    if _dev():
        return {"status": "revoked"}
    return _call("revoke", [reference])[0]


def erase(reference):
    """Delete the respondent and all their data at the backend. Cannot be undone."""
    if _dev():
        return {"status": "erased"}
    return _call("erase", [reference])[0]


def status(references):
    """Progress per reference (no answers): status, revoked, lastActiveAt, submittedDays, questionnaire."""
    if _dev():
        return [{"reference": r, "status": "registered", "revoked": False, "lastActiveAt": None,
                 "submittedDays": 0, "questionnaire": "not started"} for r in references]
    out = []
    for i in range(0, len(references), 500):  # the API takes at most 500 per call
        out += _call("status", references[i:i + 500])
    return out
