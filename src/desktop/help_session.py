"""One opt-in assistant exchange. Workers never access live Qt widgets."""

from dataclasses import dataclass, field
from threading import Event

from . import help_openai
from .help_retrieval import decode_answer, prepare
from .help_safety import review_answer


@dataclass
class Exchange:
    question: str
    language: str
    current: tuple
    targets: dict
    history: tuple
    hybrid: bool
    image: bytes | None = field(default=None, repr=False)
    account: bytes | None = field(default=None, repr=False)
    cancelled: Event = field(default_factory=Event)
    previous_parameters: tuple = ()
    chat: tuple | None = field(default=None, repr=False)
    private_retry: bool = False

    def build(self, embed=None):
        return prepare(self.question, self.language, self.current, targets=self.targets,
                       history=self.history, embed=embed, previous_parameters=self.previous_parameters)

    def run(self, results):
        fallback = False

        def embed(texts):
            if self.cancelled.is_set():
                raise help_openai.HelpError('cancelled')
            reserved = help_openai.HOLD + (help_openai.IMAGE_HOLD if self.image else 0)
            return help_openai.embed(texts, leave=reserved, account=self.account, chat=self.chat)

        try:
            body, sources = self.build(embed if self.hybrid else None)
        except help_openai.HelpError as exc:
            if exc.args[0] not in ('embedding_denied', 'embedding_cache'):
                raise
            fallback = True
            body, sources = self.build()
        if self.cancelled.is_set():
            return
        results.put(('generating', None))
        raw = help_openai.ask(body, self.image, account=self.account, chat=self.chat)
        answer, steps = decode_answer(raw, self.targets)
        answer, steps = review_answer(self.question, answer, steps, self.language, self.targets)
        results.put(('answer', (answer, steps, sources, fallback)))


def worker(exchange, results):
    """Only localized error IDs cross this boundary. No raw API exceptions."""
    try:
        if exchange is None:
            help_openai.ask(None)
            results.put(('ok', None))
        else:
            exchange.run(results)
    except help_openai.HelpError as exc:
        results.put(('error', exc.args[0]))
    except Exception:
        results.put(('error', 'ledger'))
