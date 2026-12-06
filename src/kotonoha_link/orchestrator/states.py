from enum import Enum, auto


class ConversationState(Enum):
    IDLE = auto()
    LISTENING = auto()
    PROCESSING_STT = auto()
    WAITING_AGENT = auto()
    SPEAKING = auto()
