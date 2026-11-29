from domain.capture import AUTH_DECLINED_REASON, AuthWait
from ports.capture import TaskRepository

from .archive_retrieval import ArchiveRetrieval

CONTINUE_WITHOUT_RENEWAL_MESSAGE = "authentication renewal was declined by the client"


class AuthWaitService:
    def __init__(self, retrieval: ArchiveRetrieval, tasks: TaskRepository) -> None:
        self.retrieval = retrieval
        self.tasks = tasks

    async def read(self, archive_id: str) -> AuthWait | None:
        return await self.retrieval.read_auth_wait(archive_id)

    async def continue_without_renewal(self, archive_id: str) -> None:
        await self.tasks.decline_waiting(
            archive_id,
            AUTH_DECLINED_REASON,
            CONTINUE_WITHOUT_RENEWAL_MESSAGE,
        )
