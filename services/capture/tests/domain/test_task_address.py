from domain.capture import URL, Task


def test_task_url_is_derived_from_address(task: Task) -> None:
    assert task.url == URL.of("https://example.org/")
