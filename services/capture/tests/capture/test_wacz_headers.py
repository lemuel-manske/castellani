from capture.api.wacz import wacz_headers
from domain.capture import WACZObject


def test_full_wacz_headers() -> None:
    result = WACZObject(
        content_length=10,
        fingerprint='"fingerprint"',
        partial=False,
        body=None,
        last_modified=None,
    )

    assert wacz_headers(result) == {
        "Accept-Ranges": "bytes",
        "Content-Length": "10",
        "ETag": '"fingerprint"',
    }


def test_partial_wacz_headers() -> None:
    result = WACZObject(
        content_length=10,
        fingerprint='"fingerprint"',
        partial=True,
        body=None,
        last_modified=None,
        start=2,
        end=5,
    )

    assert wacz_headers(result) == {
        "Accept-Ranges": "bytes",
        "Content-Length": "4",
        "ETag": '"fingerprint"',
        "Content-Range": "bytes 2-5/10",
    }
