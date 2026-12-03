"""Modelos e regras puras das versões de prompt: ``meta.json``, hash de conteúdo e nome da próxima versão (ADR 0006).

Uma versão é uma pasta imutável. O ``content_sha256`` do ``meta.json`` é a impressão digital dos arquivos de
prompt; um teste compara com o conteúdo real e falha se alguém editar um prompt sem criar versão nova. O
domínio só tem modelos e regras puras; a leitura pela porta ``PromptStore`` fica em ``services/prompts``.
"""

import hashlib
import re
from collections.abc import Iterable, Mapping

from pydantic import BaseModel, ConfigDict, Field

# Metadados, versão base protegida e formato do nome de versão (``v1``, ``v2``...), definidos uma vez.
META_FILE = "meta.json"
BASE_PROMPT_VERSION = "v1"
VERSION_PATTERN = r"v\d+"
PROMPT_FILENAME_PATTERN = r"[A-Za-z0-9][A-Za-z0-9._-]*"
PROMPT_DESCRIPTION_MAX_CHARS = 500
PROMPT_CHANGE_FIELD_MAX_CHARS = 500
PROMPT_FILE_MAX_CHARS = 50000


class PromptChange(BaseModel):
    """Uma mudança em relação à versão-base: o quê, por quê e o efeito esperado (testável na rubrica)."""

    model_config = ConfigDict(frozen=True)

    what: str = Field(min_length=1)
    why: str = Field(min_length=1)
    expected_effect: str = Field(min_length=1)


class PromptVersion(BaseModel):
    """Conteúdo do ``meta.json`` de uma versão de prompt."""

    model_config = ConfigDict(frozen=True)

    version: str = Field(pattern=f"^{VERSION_PATTERN}$")
    based_on: str | None = Field(description="Versão da qual esta deriva; ``None`` na linha de base.")
    description: str = Field(min_length=1)
    created: str = Field(description="Data de criação (AAAA-MM-DD).")
    changes: list[PromptChange]
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$", description="SHA-256 dos arquivos de prompt.")


class PromptDetail(PromptVersion):
    """Versão completa do prompt: metadados do ``meta.json`` e o mapa ``arquivo -> conteúdo``."""

    files: dict[str, str]


def is_valid_prompt_filename(filename: str) -> bool:
    """Confere se o nome do arquivo é seguro (sem barras nem ``meta.json``)."""
    return filename != META_FILE and bool(re.fullmatch(PROMPT_FILENAME_PATTERN, filename))


def compute_content_sha256(files: Mapping[str, str]) -> str:
    """SHA-256 determinístico de um conjunto de arquivos ``nome -> texto``.

    Percorre os nomes em ordem e inclui nome e conteúdo, separados por byte nulo. Assim, renomear, adicionar,
    remover ou alterar um único byte de qualquer arquivo muda o hash.
    """
    # Calcula o hash incluindo nome e conteúdo de cada arquivo em ordem alfabética.
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode("utf-8") + b"\0")
        digest.update(files[name].encode("utf-8") + b"\0")
    return digest.hexdigest()


def version_key(version: str) -> int:
    """Chave de ordenação numérica (``v2`` antes de ``v10``)."""
    return int(version[1:])


def next_version_name(existing_versions: Iterable[str]) -> str:
    """Próximo identificador ``vN`` disponível (maior número existente + 1)."""
    highest = max((version_key(v) for v in existing_versions), default=0)
    return f"v{highest + 1}"
