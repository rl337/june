"""File-backed June settings bound through a prototyped pyiv Config.

Loads ``config.yaml`` then overlays process env. Operator secrets and LAN
endpoints live in the gitignored ``.env/`` directory (source ``.env/env.sh``);
``.env`` is not a dotenv file. Promote a generic file→Config helper into
pyiv/pyiv-common only after this pattern stabilizes.

``JuneConfig`` registers pyiv ≥ 1.1 use-case injectables (``Environment``,
time, files, log, ``HttpClient``) so hosts/tests can override via
``register_instance`` / ``pyiv.override`` instead of monkeypatching OS edges.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Literal

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from pyiv import Config, get_injector
from pyiv.files import Filesystem, RealFilesystem
from pyiv.http import HttpClient, UrllibHttpClient
from pyiv.log import LoggerFactory, StdlibLoggerFactory
from pyiv.process import Environment, OsEnvironment
from pyiv.time import Clock, DateTimeService, PythonDateTimeService, RealClock

DEFAULT_CONFIG_NAMES = ("config.yaml", "june.yaml")

# June-owned OpenAI role vocabulary (assignments come from catalog evaluation).
ModelRole = Literal["casual", "reason", "advisory"]
InferenceBackend = Literal["junespark", "openai"]


class JunesparkSettings(BaseModel):
    base_url: str | None = None
    api_key: str = "junespark"
    model: str | None = None
    timeout: float = 120.0


class OpenAISettings(BaseModel):
    """Cloud OpenAI Chat Completions + evaluator seed / bootstrap fallbacks.

    Live role assignments (casual / reason / advisory) are produced by asking
    ``evaluator_model`` to rank the current OpenAI catalog and are persisted
    under June's data dir. Fallbacks apply only before the first successful
    evaluation or when the evaluator is unreachable.
    """

    api_key: str | None = None
    base_url: str = "https://api.openai.com/v1"
    timeout: float = 120.0
    evaluator_model: str = "gpt-6-astra"
    # Which generation's tier map is used at runtime. Cross-generation
    # promotion is benchmark-driven later — not chosen by the evaluator.
    active_generation: str = "gpt-6"
    fallback_casual: str = "gpt-6-luna"
    fallback_reason: str = "gpt-6-sol"
    fallback_advisory: str = "gpt-6-astra"
    # Optional pinned overrides (skip evaluator for that role when set).
    casual: str | None = None
    reason: str | None = None
    advisory: str | None = None

    @property
    def configured(self) -> bool:
        return bool((self.api_key or "").strip())

    def fallback_for(self, role: ModelRole) -> str:
        if role == "casual":
            return self.casual or self.fallback_casual
        if role == "reason":
            return self.reason or self.fallback_reason
        if role == "advisory":
            return self.advisory or self.fallback_advisory
        raise ValueError(f"unknown model role: {role!r}")

    # Back-compat aliases used by earlier luna/sol/astra wiring.
    @property
    def luna(self) -> str:
        return self.fallback_for("casual")

    @property
    def sol(self) -> str:
        return self.fallback_for("reason")

    @property
    def astra(self) -> str:
        return self.fallback_for("advisory")


class ComfySettings(BaseModel):
    """ComfyUI media backend (Flux / Qwen Image workflows)."""

    base_url: str | None = None
    timeout: float = 600.0
    poll_interval: float = 1.0


class ConsoleSettings(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8080


class ChatSettings(BaseModel):
    max_tool_turns: int = 4
    context_token_budget: int = 6000
    max_part_bytes: int = 5_000_000
    system_prompt: str = (
        "You are June, an application orchestrator assistant. Be concise and useful."
    )


class JuneSettings(BaseSettings):
    """Runtime settings for June (yaml + JUNE_/JUNESPARK_ env overlay).

    Do not point ``env_file`` at ``.env``: that path is a secrets *directory*
    (``env.sh``). Optional dotenv files may still be passed explicitly to
    ``load_settings(env_file=...)`` for tests.
    """

    model_config = SettingsConfigDict(
        env_prefix="JUNE_",
        env_nested_delimiter="__",
        extra="ignore",
    )

    data_dir: str | None = None
    inference_backend: InferenceBackend = "junespark"
    junespark: JunesparkSettings = Field(default_factory=JunesparkSettings)
    openai: OpenAISettings = Field(default_factory=OpenAISettings)
    comfy: ComfySettings = Field(default_factory=ComfySettings)
    console: ConsoleSettings = Field(default_factory=ConsoleSettings)
    chat: ChatSettings = Field(default_factory=ChatSettings)

    def model_for(self, role: ModelRole) -> str:
        """Resolve a June model role (fallback path; prefer role service)."""
        if self.inference_backend == "openai":
            return self.openai.fallback_for(role)
        if role == "advisory":
            return self.openai.fallback_for("advisory")
        return self.junespark.model or self.openai.fallback_for(role)

    def require_junespark_base_url(self) -> str:
        url = (self.junespark.base_url or "").strip()
        if not url:
            raise ValueError(
                "junespark.base_url is required (source .env/env.sh or set "
                "JUNESPARK_BASE_URL / JUNE_JUNESPARK__BASE_URL)"
            )
        return url.rstrip("/")

    def require_comfy_base_url(self) -> str:
        url = (self.comfy.base_url or "").strip()
        if not url:
            raise ValueError(
                "comfy.base_url is required (source .env/env.sh or set "
                "COMFY_BASE_URL / JUNE_COMFY__BASE_URL)"
            )
        return url.rstrip("/")


def _deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def _load_yaml(path: Path, *, filesystem: Filesystem | None = None) -> dict[str, Any]:
    fs = filesystem or RealFilesystem()
    if not fs.is_file(str(path)):
        return {}
    raw = yaml.safe_load(fs.read_text(str(path))) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"config file must be a mapping: {path}")
    return raw


def resolve_config_path(
    explicit: str | Path | None = None,
    *,
    env: Environment | None = None,
    filesystem: Filesystem | None = None,
) -> Path | None:
    fs = filesystem or RealFilesystem()
    environment = env or OsEnvironment()
    if explicit is not None:
        return Path(explicit)
    config_env = environment.get("JUNE_CONFIG")
    if config_env:
        return Path(config_env)
    for name in DEFAULT_CONFIG_NAMES:
        candidate = Path.cwd() / name
        if fs.is_file(str(candidate)):
            return candidate
    return None


def _alias_overlay_from_env(env: Environment) -> dict[str, Any]:
    """Allow JUNESPARK_* / COMFY_* / OPENAI_* aliases without nesting."""
    alias_overlay: dict[str, Any] = {}
    if env.get("JUNESPARK_BASE_URL"):
        alias_overlay.setdefault("junespark", {})["base_url"] = env.get("JUNESPARK_BASE_URL")
    if env.get("JUNESPARK_API_KEY"):
        alias_overlay.setdefault("junespark", {})["api_key"] = env.get("JUNESPARK_API_KEY")
    if env.get("JUNESPARK_MODEL"):
        alias_overlay.setdefault("junespark", {})["model"] = env.get("JUNESPARK_MODEL")
    if env.get("COMFY_BASE_URL"):
        alias_overlay.setdefault("comfy", {})["base_url"] = env.get("COMFY_BASE_URL")
    if env.get("OPENAI_API_KEY"):
        alias_overlay.setdefault("openai", {})["api_key"] = env.get("OPENAI_API_KEY")
    if env.get("OPENAI_BASE_URL"):
        alias_overlay.setdefault("openai", {})["base_url"] = env.get("OPENAI_BASE_URL")
    if env.get("OPENAI_EVALUATOR_MODEL"):
        alias_overlay.setdefault("openai", {})["evaluator_model"] = env.get(
            "OPENAI_EVALUATOR_MODEL"
        )
    if env.get("OPENAI_ACTIVE_GENERATION") or env.get("JUNE_OPENAI__ACTIVE_GENERATION"):
        alias_overlay.setdefault("openai", {})["active_generation"] = env.get(
            "OPENAI_ACTIVE_GENERATION"
        ) or env.get("JUNE_OPENAI__ACTIVE_GENERATION")
    # Bootstrap fallbacks / optional pins (live picks come from catalog eval).
    if env.get("OPENAI_CASUAL_MODEL") or env.get("OPENAI_LUNA_MODEL"):
        alias_overlay.setdefault("openai", {})["fallback_casual"] = env.get(
            "OPENAI_CASUAL_MODEL"
        ) or env.get("OPENAI_LUNA_MODEL")
    if env.get("OPENAI_REASON_MODEL") or env.get("OPENAI_SOL_MODEL"):
        alias_overlay.setdefault("openai", {})["fallback_reason"] = env.get(
            "OPENAI_REASON_MODEL"
        ) or env.get("OPENAI_SOL_MODEL")
    if env.get("OPENAI_ADVISORY_MODEL") or env.get("OPENAI_ASTRA_MODEL"):
        alias_overlay.setdefault("openai", {})["fallback_advisory"] = env.get(
            "OPENAI_ADVISORY_MODEL"
        ) or env.get("OPENAI_ASTRA_MODEL")
    backend = (env.get("JUNE_INFERENCE_BACKEND") or "").strip().lower()
    if backend in {"junespark", "openai"}:
        alias_overlay["inference_backend"] = backend
    return alias_overlay


def load_settings(
    config_path: str | Path | None = None,
    *,
    env_file: str | Path | None = None,
    env: Environment | None = None,
    filesystem: Filesystem | None = None,
) -> JuneSettings:
    """Merge yaml config with process env (env wins via pydantic-settings).

    Secrets and LAN URLs belong in ``.env/env.sh`` (source into the shell).
    ``env_file`` is an optional dotenv *file* for tests; never pass the
    ``.env`` directory.
    """
    environment = env or OsEnvironment()
    fs = filesystem or RealFilesystem()
    path = resolve_config_path(config_path, env=environment, filesystem=fs)
    yaml_data = _load_yaml(path, filesystem=fs) if path is not None else {}

    alias_overlay = _alias_overlay_from_env(environment)
    if alias_overlay:
        yaml_data = _deep_merge(yaml_data, alias_overlay)

    env_path = None if env_file is None else Path(env_file)
    if env_path is not None and not fs.is_file(str(env_path)):
        env_path = None
    if env_path is not None:
        return JuneSettings(_env_file=str(env_path), **yaml_data)
    return JuneSettings(**yaml_data)


class JuneConfig(Config):
    """pyiv Config that binds a pre-built application graph from settings."""

    def __init__(
        self,
        settings: JuneSettings | None = None,
        *,
        config_path: str | Path | None = None,
        build: Callable[[JuneSettings], dict[type, Any]] | None = None,
        env: Environment | None = None,
        filesystem: Filesystem | None = None,
    ) -> None:
        self._env = env
        self._filesystem = filesystem
        self._settings = settings or load_settings(
            config_path,
            env=env,
            filesystem=filesystem,
        )
        self._build = build
        self._instances: dict[type, Any] = {}
        super().__init__()  # type: ignore[no-untyped-call]

    @property
    def settings(self) -> JuneSettings:
        return self._settings

    def configure(self) -> None:
        from june.bootstrap import build_app

        # pyiv ≥ 1.1 use-case injectables (same leaf edges MechaHarness registers).
        self.register_instance(Environment, self._env or OsEnvironment())
        self.register(DateTimeService, PythonDateTimeService, singleton=True)
        self.register_instance(Filesystem, self._filesystem or RealFilesystem())
        self.register(Clock, RealClock, singleton=True)
        self.register(LoggerFactory, StdlibLoggerFactory, singleton=True)
        http = UrllibHttpClient(timeout=self._settings.junespark.timeout)
        self.register_instance(HttpClient, http)

        if self._build is not None:
            built = self._build(self._settings)
        else:
            built = build_app(self._settings, http_client=http)
        self._instances = built
        for abstract, instance in built.items():
            self.register_instance(abstract, instance)


def create_injector(
    settings: JuneSettings | None = None,
    *,
    config_path: str | Path | None = None,
) -> Any:
    """Build a pyiv injector for the June application graph."""
    return get_injector(JuneConfig(settings=settings, config_path=config_path))
