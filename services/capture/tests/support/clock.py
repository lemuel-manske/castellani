class SimpleClock:
    def __init__(self, now: float = 1_800_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds

    def restart(self) -> None:
        self.now = 1_800_000_000.0


class SimpleSleeper:
    def __init__(self, clock: SimpleClock) -> None:
        self.clock = clock

        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)

        self.clock.advance(delay)
