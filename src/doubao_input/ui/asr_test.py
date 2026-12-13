"""Shared recognition probe states for setup and preferences."""
from doubao_input.i18n import tr


def start_probe(provider, button, status, test, key, completed):
    provider.set_sensitive(False)
    button.set_sensitive(False)
    button.set_label(tr("Testing…", "正在测试…"))
    status.set_text(tr("Testing speech recognition…", "正在测试语音识别…"))
    try:
        test(key, completed)
    except (ValueError, OSError) as error:
        completed(None, str(error))


def finish_probe(provider, button, status, result, error):
    provider.set_sensitive(True)
    button.set_sensitive(True)
    button.set_label(tr("Test API key", "测试 API Key"))
    message = (tr("Test failed: ", "测试失败：") + error if error
               else result or tr("API key accepted.", "API Key 可用。"))
    status.set_text(message)
    return message
