from dataclasses import dataclass

@dataclass
class ChannelResult:
    channel: str
    status: str
    raw: dict | str | None = None
