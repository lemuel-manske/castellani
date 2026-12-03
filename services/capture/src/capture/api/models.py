from pydantic import BaseModel, ConfigDict, Field

from application.capture.browser_cookies import BrowserCookie


class BrowserAuthInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    cookies: list[BrowserCookie] = Field(min_length=1, max_length=32)


class StageBrowserAuthInput(BrowserAuthInput):
    seedUrl: str = Field(min_length=1, max_length=8192)
    idempotencyKey: str = Field(min_length=8, max_length=200)


class RefreshBrowserAuthInput(BrowserAuthInput):
    authGeneration: int = Field(ge=0)
