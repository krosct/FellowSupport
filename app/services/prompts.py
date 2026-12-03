"""Versões de prompt: registro (leitura e integridade), montagem das mensagens e CRUD (leitura detalhada, criação a
partir de versão-base e remoção).

Toda criação recalcula o ``content_sha256`` determinístico e grava os arquivos e a pasta da versão via
``EditablePromptStore``. Versões são imutáveis (ADR 0006): não há edição in-place. A versão base ``v1`` não pode ser
removida e toda versão criada exige uma versão-base (``based_on``) existente.
"""

import json
import threading
from collections.abc import Mapping, Sequence
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from app.domain.channel_rules import channel_format_instruction
from app.domain.errors import NotFound, ValidationFailed
from app.domain.models import PRODUCT_DESCRIPTION, PRODUCT_NAME, ContentType, CustomerProfile
from app.domain.prompting.engine import (
    ADAPTATION_DIMENSIONS,
    ADAPTATION_FILE,
    CONTEXT_FILE,
    MAX_REPAIR_ECHO_CHARS,
    REPAIR_FILE,
    SYSTEM_FILE,
    TYPE_VARIABLES,
    neutralize_delimiters,
    render_template,
    type_prompt_file,
    validate_adaptation_payload,
    validate_prompt_files,
)
from app.domain.prompting.registry import (
    BASE_PROMPT_VERSION,
    PROMPT_CHANGE_FIELD_MAX_CHARS,
    PROMPT_DESCRIPTION_MAX_CHARS,
    PromptChange,
    PromptDetail,
    PromptVersion,
    compute_content_sha256,
    next_version_name,
    version_key,
)
from app.ports.llm import ChatMessage
from app.ports.repositories import EditablePromptStore, PromptStore
from app.services.clock import Clock, system_clock

_CREATE_LOCK = threading.Lock()


class PromptVersionInfo(PromptVersion):
    """Versão de prompt (conteúdo do ``meta.json``) com a marca de versão padrão."""

    is_default: bool


class PromptRegistry:
    """Acesso às versões de prompt e à verificação de integridade."""

    def __init__(self, store: PromptStore) -> None:
        self._store = store

    def versions(self) -> list[PromptVersion]:
        """Todas as versões, da mais antiga para a mais nova."""
        names = sorted(self._store.list_versions(), key=version_key)
        return [self.get(name) for name in names]

    def latest(self) -> PromptVersion:
        """A versão mais nova, sempre a padrão (quem não pede versão recebe esta). ``NotFound`` se não houver."""
        versions = self.versions()
        if not versions:
            raise NotFound("nenhuma versão de prompt encontrada")
        return versions[-1]

    def get(self, version: str) -> PromptVersion:
        """Metadados da versão. ``NotFound`` se não existir; ``ValidationFailed`` se o ``meta.json`` for inválido."""
        # Lê e valida o meta.json confirmando que a versão declarada bate com a pasta.
        raw = self._store.read_meta(version)
        try:
            meta = PromptVersion.model_validate(raw)
        except ValidationError as exc:
            raise ValidationFailed(f"meta.json inválido em {version}: {exc}") from exc
        if meta.version != version:
            raise ValidationFailed(f"meta.json de {version} declara a versão {meta.version}")
        return meta

    def read(self, version: str, filename: str) -> str:
        """Texto de um arquivo de prompt da versão."""
        return self._store.read_text(version, filename)

    def detail(self, version: str) -> PromptDetail:
        """Metadados e todos os arquivos de conteúdo da versão."""
        meta = self.get(version)
        files = {name: self._store.read_text(version, name) for name in sorted(self._store.list_files(version))}
        return PromptDetail(**meta.model_dump(), files=files)

    def has_file(self, version: str, filename: str) -> bool:
        """Indica se a versão tem o arquivo (ex.: se já existe o prompt de um tipo de conteúdo)."""
        try:
            return filename in self._store.list_files(version)
        except NotFound:
            return False

    def snapshot(self, version: str) -> tuple[dict[str, str], str]:
        """Lê todos os arquivos da versão uma única vez e devolve ``(arquivos, sha256)`` consistentes."""
        files = dict(self._store.read_snapshot(version))
        return files, compute_content_sha256(files)

    def actual_sha256(self, version: str) -> str:
        """Hash calculado agora sobre os arquivos. É o que vai no registro da execução (``prompt_sha256``)."""
        _, digest = self.snapshot(version)
        return digest

    def verify(self, version: str) -> bool:
        """``True`` se o hash real bate com o ``content_sha256`` do ``meta.json`` (versão não foi editada)."""
        return self.actual_sha256(version) == self.get(version).content_sha256


class PromptBuilder:
    """Monta as mensagens de cada geração a partir de uma versão de prompt do registro."""

    def __init__(self, registry: PromptRegistry) -> None:
        self._registry = registry

    def _adaptation_from(self, version: str, raw_adaptation: str) -> dict[str, dict[str, str]]:
        """Decodifica e valida o texto de ``adaptation.json`` já carregado no snapshot."""
        try:
            data = json.loads(raw_adaptation)
        except json.JSONDecodeError as exc:
            raise ValidationFailed(f"JSON inválido em {version}/{ADAPTATION_FILE}: {exc}") from exc
        return validate_adaptation_payload(data, f"{version}/{ADAPTATION_FILE}")

    def _adaptation(self, version: str) -> dict[str, dict[str, str]]:
        """Lê ``adaptation.json`` e confere que cobre todos os valores de nível, estilo e canal."""
        return self._adaptation_from(version, self._registry.read(version, ADAPTATION_FILE))

    def build_with_hash(
        self, version: str, content_type: ContentType, profile: CustomerProfile, ticket_text: str
    ) -> tuple[list[ChatMessage], str]:
        """Monta ``([system, user], prompt_sha256)`` a partir de um único snapshot dos arquivos da versão."""
        files, prompt_sha256 = self._registry.snapshot(version)
        type_file = type_prompt_file(content_type)
        if type_file not in files:
            raise NotFound(f"A versão {version} não tem prompt para {content_type.value} ({type_file})")
        for required_file in (ADAPTATION_FILE, SYSTEM_FILE, CONTEXT_FILE):
            if required_file not in files:
                raise NotFound(f"Arquivo de prompt não encontrado: {version}/{required_file}")

        adaptation = self._adaptation_from(version, files[ADAPTATION_FILE])
        variables: dict[str, str] = {
            "product_name": PRODUCT_NAME,
            "product_description": PRODUCT_DESCRIPTION,
            "customer_name": profile.name,
            "ticket_text": neutralize_delimiters(ticket_text).strip(),
            "channel_format": channel_format_instruction(profile.channel),
            **TYPE_VARIABLES.get(content_type, {}),
        }
        for dimension in ADAPTATION_DIMENSIONS:
            variables[dimension] = adaptation[dimension][getattr(profile, dimension).value]

        system = render_template(SYSTEM_FILE, files[SYSTEM_FILE], variables)
        context = render_template(CONTEXT_FILE, files[CONTEXT_FILE], variables)
        task = render_template(type_file, files[type_file], variables)
        messages: list[ChatMessage] = [
            {"role": "system", "content": system.strip()},
            {"role": "user", "content": f"{context.strip()}\n\n{task.strip()}"},
        ]
        return messages, prompt_sha256

    def build(
        self, version: str, content_type: ContentType, profile: CustomerProfile, ticket_text: str
    ) -> list[ChatMessage]:
        """Mensagens ``[system, user]`` da geração de ``content_type`` na ``version`` de prompt.

        Variáveis disponíveis nos templates: ``product_name``, ``product_description``, ``customer_name``,
        ``tech_level``, ``comm_style``, ``channel`` (texto de ``adaptation.json`` para o valor do perfil),
        ``channel_format`` (restrição de formato do canal, de ``channel_rules``), ``ticket_text`` e as variáveis
        do tipo (ex.: ``min_hypotheses``, ``min_steps``, ``max_nodes``).
        """
        messages, _ = self.build_with_hash(version, content_type, profile, ticket_text)
        return messages

    def build_repair(
        self, version: str, messages: Sequence[ChatMessage], previous_output: str, error: str
    ) -> list[ChatMessage]:
        """Mensagens da tentativa de reparo (ADR 0004): o pedido original, a resposta inválida e o erro.

        A resposta anterior entra como mensagem do ``assistant`` (truncada) e o erro de validação, sem eco dos
        valores, vai no ``repair.md``.
        """
        # Ecoa a saída inválida truncada e envia a instrução de correção com o erro.
        echo = previous_output.strip()[:MAX_REPAIR_ECHO_CHARS] or "(resposta vazia)"
        instruction = render_template(REPAIR_FILE, self._registry.read(version, REPAIR_FILE), {"error": error})
        return [*messages, {"role": "assistant", "content": echo}, {"role": "user", "content": instruction.strip()}]


def list_prompt_versions(registry: PromptRegistry) -> list[PromptVersionInfo]:
    """Versões de prompt disponíveis, marcando a mais nova como padrão (ADR 0039)."""
    versions = registry.versions()
    default = versions[-1].version if versions else None
    return [PromptVersionInfo(**version.model_dump(), is_default=version.version == default) for version in versions]


class PromptVersionDetail(PromptDetail):
    """Versão de prompt completa: metadados (com ``is_default``) e mapa ``arquivo -> conteúdo``."""

    is_default: bool


def _required_text(value: str, label: str, max_chars: int) -> str:
    """Apara espaços e garante texto não vazio dentro do limite."""
    cleaned = value.strip()
    if not cleaned:
        raise ValidationFailed(f"Informe {label}.")
    if len(cleaned) > max_chars:
        raise ValidationFailed(f"{label[0].upper()}{label[1:]} passa do limite de {max_chars} caracteres.")
    return cleaned


def _normalize_changes(changes: Sequence[PromptChange]) -> list[PromptChange]:
    """Valida e apara os três campos de cada mudança registrada."""
    return [
        PromptChange(
            what=_required_text(item.what, "o que mudou", PROMPT_CHANGE_FIELD_MAX_CHARS),
            why=_required_text(item.why, "o porquê da mudança", PROMPT_CHANGE_FIELD_MAX_CHARS),
            expected_effect=_required_text(
                item.expected_effect, "o efeito esperado", PROMPT_CHANGE_FIELD_MAX_CHARS
            ),
        )
        for item in changes
    ]


def _to_detail(registry: PromptRegistry, detail: PromptDetail) -> PromptVersionDetail:
    """Acrescenta ``is_default`` ao detalhe da versão usando a regra única do registro."""
    latest_version = registry.latest().version
    return PromptVersionDetail(**detail.model_dump(), is_default=detail.version == latest_version)


def get_prompt(registry: PromptRegistry, version: str) -> PromptVersionDetail:
    """Metadados e arquivos de uma versão de prompt. Levanta ``NotFound`` se não existir."""
    return _to_detail(registry, registry.detail(version))


def create_prompt(
    store: EditablePromptStore,
    registry: PromptRegistry,
    *,
    based_on: str,
    description: str,
    changes: Sequence[PromptChange],
    files: Mapping[str, str],
    timezone: str,
    clock: Clock = system_clock,
) -> PromptVersionDetail:
    """Cria uma nova versão de prompt derivada de ``based_on``, calculando o hash e gravando os arquivos."""
    source = based_on.strip()
    if not source:
        raise ValidationFailed("Informe a versão base (source) para criar um prompt.")
    registry.get(source)

    clean_description = _required_text(description, "a descrição do prompt", PROMPT_DESCRIPTION_MAX_CHARS)
    clean_changes = _normalize_changes(changes)
    normalized_files = validate_prompt_files(files)
    content_hash = compute_content_sha256(normalized_files)
    created_date = clock(ZoneInfo(timezone)).date().isoformat()

    with _CREATE_LOCK:
        version = next_version_name(store.list_versions())
        meta = PromptVersion(
            version=version,
            based_on=source,
            description=clean_description,
            created=created_date,
            changes=clean_changes,
            content_sha256=content_hash,
        )
        store.create_version(version, meta.model_dump(mode="json"), normalized_files)

    return get_prompt(registry, version)


def delete_prompt(store: EditablePromptStore, registry: PromptRegistry, version: str) -> PromptVersionInfo:
    """Remove a pasta e os arquivos de uma versão derivada. A versão base ``v1`` não pode ser removida."""
    if version == BASE_PROMPT_VERSION:
        raise ValidationFailed(f"A versão base {BASE_PROMPT_VERSION} não pode ser removida.")
    versions = list_prompt_versions(registry)
    target = next((item for item in versions if item.version == version), None)
    if target is None:
        registry.get(version)  # levanta NotFound padronizado
        raise AssertionError("inacessível")
    store.delete_version(version)
    return target
