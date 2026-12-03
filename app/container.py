"""Raiz de composição (ADR 0002): único lugar que liga portas a adaptadores concretos.

API e CLI pedem um ``Container`` pronto e nunca instanciam repositórios nem clientes por conta própria.
"""

from dataclasses import dataclass

from app.adapters.llm.factory import build_llm_client
from app.adapters.storage.event_log import JsonLinesEventLog
from app.adapters.storage.json_files import (
    JsonCacheStore,
    JsonComparisonRepo,
    JsonProfileRepo,
    JsonRunRepo,
    JsonTicketRepo,
)
from app.adapters.storage.prompt_files import FilePromptStore
from app.config import Settings, get_settings
from app.domain.prompting.engine import PromptBuilder
from app.domain.prompting.registry import PromptRegistry
from app.ports.llm import LLMClient
from app.ports.repositories import ComparisonRepo, EditablePromptStore, ProfileStore, RunRepo, TicketStore
from app.services.comparison import ComparisonContext
from app.services.generators import GenerationConfig, GenerationContext


@dataclass(frozen=True)
class Container:
    """Dependências já ligadas, entregues às camadas de entrada.

    Os campos são só o que API e CLI usam diretamente. Três portas ficam embutidas nos serviços, de propósito:
    ``LLMClient`` e ``CacheStore`` dentro de ``generation``, e ``EventLog`` dentro de ``generation`` e
    ``comparison``. Assim as entradas só chegam a elas pelos serviços, sem pular a regra de negócio.
    """

    settings: Settings
    profiles: ProfileStore
    tickets: TicketStore
    prompts: PromptRegistry
    prompt_store: EditablePromptStore
    runs: RunRepo
    generation: GenerationContext
    comparison: ComparisonContext
    comparisons: ComparisonRepo


def build_container(settings: Settings | None = None, *, llm: LLMClient | None = None) -> Container:
    """Monta o ``Container`` a partir do ``Settings`` (ou do padrão do processo).

    ``llm`` permite injetar outro cliente (os testes usam um que falha ou devolve saídas roteirizadas); sem ele,
    a fábrica escolhe ``fake`` ou ``openrouter`` conforme ``LLM_PROVIDER``.
    """
    # Carrega configurações e cria os repositórios de catálogo, prompts e execuções.
    settings = settings or get_settings()
    profiles = JsonProfileRepo(settings.catalog_dir)
    tickets = JsonTicketRepo(settings.catalog_dir)
    prompt_store = FilePromptStore(settings.prompts_dir)
    registry = PromptRegistry(prompt_store)
    runs = JsonRunRepo(settings.data_dir)
    # Um único log de eventos para geração, avaliação e comparação (ADR 0043).
    events = JsonLinesEventLog(settings.log_file, settings.app_timezone)
    # Monta o contexto principal de geração com cliente LLM, cache e parâmetros.
    generation = GenerationContext(
        llm=llm or build_llm_client(settings),
        prompts=PromptBuilder(registry),
        registry=registry,
        runs=runs,
        cache=JsonCacheStore(settings.data_dir),
        profiles=profiles,
        tickets=tickets,
        config=GenerationConfig(
            provider=settings.llm_provider,
            model=settings.llm_model,
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,
            structured_mode=settings.llm_structured_mode,
            reasoning=settings.llm_reasoning,
            max_ticket_chars=settings.max_ticket_chars,
            save_prompt_messages=settings.save_prompt_messages,
            timezone=settings.app_timezone,
        ),
        events=events,
    )
    # Liga o repositório de comparações ao serviço de comparação.
    comparisons = JsonComparisonRepo(settings.data_dir)
    comparison = ComparisonContext(
        runs=runs, comparisons=comparisons, timezone=settings.app_timezone, events=events
    )
    # Entrega todas as dependências conectadas no container imutável.
    return Container(
        settings=settings,
        profiles=profiles,
        tickets=tickets,
        prompts=registry,
        prompt_store=prompt_store,
        runs=runs,
        generation=generation,
        comparison=comparison,
        comparisons=comparisons,
    )
