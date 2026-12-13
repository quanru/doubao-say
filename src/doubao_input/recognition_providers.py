"""Recognition provider registry shared by settings, UI, and runtime wiring."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Protocol

from doubao_input.i18n import tr


class CredentialStore(Protocol):
    @classmethod
    def load(cls): ...

    @classmethod
    def clear(cls) -> None: ...

    @classmethod
    def save(cls, credentials) -> None: ...

    @classmethod
    def has_saved(cls) -> bool: ...


@dataclass(frozen=True)
class RecognitionProvider:
    id: str
    name_en: str
    name_zh: str
    client_factory: Callable[[], object]
    credential_store_factory: Callable[[], type[CredentialStore]]
    interactive_auth: bool
    clear_rejected_credentials: bool
    secret_credentials_factory: Callable[[str], object] | None
    setup_heading_en: str
    setup_heading_zh: str
    setup_body_en: str
    setup_body_zh: str
    credential_help_en: str
    credential_help_zh: str
    privacy_en: str
    privacy_zh: str

    @property
    def name(self) -> str:
        return tr(self.name_en, self.name_zh)

    def new_client(self):
        return self.client_factory()

    @property
    def credential_store(self) -> type[CredentialStore]:
        return self.credential_store_factory()

    @property
    def uses_api_key(self) -> bool:
        return self.secret_credentials_factory is not None

    @property
    def setup_heading(self) -> str:
        return tr(self.setup_heading_en, self.setup_heading_zh)

    @property
    def setup_body(self) -> str:
        return tr(self.setup_body_en, self.setup_body_zh)

    @property
    def credential_help(self) -> str:
        return tr(self.credential_help_en, self.credential_help_zh)

    @property
    def privacy(self) -> str:
        return tr(self.privacy_en, self.privacy_zh)

    def credentials_from_secret(self, secret: str):
        if self.secret_credentials_factory is None:
            raise ValueError("Recognition provider does not use an API key")
        return self.secret_credentials_factory(secret)


def _doubao_client():
    from doubao_input.doubao.asr_client import ASRClient
    return ASRClient()


def _doubao_store():
    from doubao_input.doubao.params_store import ParamsStore
    return ParamsStore


def _volcengine_client():
    from doubao_input.doubao.volcengine_asr_client import VolcengineASRClient
    return VolcengineASRClient()


def _volcengine_store():
    from doubao_input.doubao.volcengine_credentials import VolcengineCredentialsStore
    return VolcengineCredentialsStore


def _volcengine_credentials(secret):
    from doubao_input.doubao.volcengine_credentials import VolcengineCredentials
    return VolcengineCredentials(secret)


def _deepgram_client():
    from doubao_input.deepgram.asr_client import DeepgramASRClient
    return DeepgramASRClient()


def _deepgram_store():
    from doubao_input.deepgram.credentials import DeepgramCredentialsStore
    return DeepgramCredentialsStore


def _deepgram_credentials(secret):
    from doubao_input.deepgram.credentials import DeepgramCredentials
    return DeepgramCredentials(secret)


_PROVIDERS = (
    RecognitionProvider(
        id="doubao",
        name_en="Doubao account",
        name_zh="豆包账号",
        client_factory=_doubao_client,
        credential_store_factory=_doubao_store,
        interactive_auth=True,
        clear_rejected_credentials=True,
        secret_credentials_factory=None,
        setup_heading_en="Sign in to Doubao",
        setup_heading_zh="登录豆包",
        setup_body_en="Sign in on the Doubao website. This unofficial client stores sign-in data locally. Audio goes to Doubao during dictation and voice tests.",
        setup_body_zh="请在豆包网页登录。此非官方客户端将登录信息保存在本机，听写和试说音频发送至豆包。",
        credential_help_en="",
        credential_help_zh="",
        privacy_en="Doubao receives audio during dictation and voice tests. Sign-in stays on this device.",
        privacy_zh="听写和试说音频会发送至豆包，登录信息保存在本机。",
    ),
    RecognitionProvider(
        id="volcengine",
        name_en="Volcengine official API",
        name_zh="火山引擎官方 API",
        client_factory=_volcengine_client,
        credential_store_factory=_volcengine_store,
        interactive_auth=False,
        clear_rejected_credentials=False,
        secret_credentials_factory=_volcengine_credentials,
        setup_heading_en="Connect Volcengine",
        setup_heading_zh="连接火山引擎",
        setup_body_en="Enter your speech API key below. Volcengine receives the audio and bills your account.",
        setup_body_zh="在下方填写语音 API Key。音频发送至火山引擎，按账号套餐计费。",
        credential_help_en="Use the new Doubao Speech console key. Only you can read the local key file.",
        credential_help_zh="使用新版豆包语音控制台的 API Key。密钥仅当前用户可读。",
        privacy_en="Volcengine receives dictation and voice tests. Your plan’s rates and terms apply.",
        privacy_zh="听写和试说音频会发送至火山引擎，按账号套餐计费。",
    ),
    RecognitionProvider(
        id="deepgram",
        name_en="Deepgram Nova-3 (English)",
        name_zh="Deepgram Nova-3（英语）",
        client_factory=_deepgram_client,
        credential_store_factory=_deepgram_store,
        interactive_auth=False,
        clear_rejected_credentials=False,
        secret_credentials_factory=_deepgram_credentials,
        setup_heading_en="Connect Deepgram",
        setup_heading_zh="连接 Deepgram",
        setup_body_en="Enter your API key below. Deepgram receives the audio and bills your account.",
        setup_body_zh="在下方填写 API Key。音频发送至 Deepgram，按账号套餐计费。",
        credential_help_en="Nova-3 uses US English. Only you can read the local key file.",
        credential_help_zh="Nova-3 识别美式英语。密钥文件仅当前用户可读。",
        privacy_en="Deepgram receives dictation and voice tests. Your plan’s rates and terms apply.",
        privacy_zh="听写和试说音频会发送至 Deepgram，按账号套餐计费。",
    ),
)

RECOGNITION_PROVIDER_IDS = tuple(provider.id for provider in _PROVIDERS)
_PROVIDERS_BY_ID = {provider.id: provider for provider in _PROVIDERS}


def recognition_providers() -> tuple[RecognitionProvider, ...]:
    return _PROVIDERS


def recognition_provider(provider_id: str) -> RecognitionProvider:
    try:
        return _PROVIDERS_BY_ID[provider_id]
    except KeyError as error:
        raise ValueError(tr(
            "Unsupported recognition service",
            "不支持的语音识别服务",
        )) from error
