from dataclasses import dataclass

AUTH_WAIT_STATUS = "WAITING_FOR_AUTH"

AUTH_CHOICE_RENEW = "RENEW"
AUTH_CHOICE_CONTINUE = "CONTINUE"
AUTH_DECLINED_REASON = "auth_declined"


@dataclass(frozen=True)
class AuthWaitPage:
    url: str
    reason_code: str


@dataclass(frozen=True)
class AuthWait:
    archive_id: str
    seed_url: str
    auth_generation: int
    pages: tuple[AuthWaitPage, ...]
