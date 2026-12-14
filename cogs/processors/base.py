"""
Shared processor flow: build the request history, call Gemini, send the reply, update history.
"""
from utils.retry import send_response_with_retry
from utils.gemini import (
    respond_to_user_parts,
    update_message_history,
    get_message_history_contents,
    create_user_content,
    create_model_content,
    consume_pending_context,
    get_history_key,
)
from utils.config_manager import dynamic_config


def build_request_history(message, reply_chain_context=None):
    """History sent before the new user turn: stored history + reply chain + pending /context messages."""
    history_key = get_history_key(message)
    pending_ctx = consume_pending_context(history_key, message.author.name)
    stored = get_message_history_contents(message) if dynamic_config.max_history > 0 else []
    return history_key, stored + list(reply_chain_context or []) + pending_ctx


async def respond_and_send(message, user_parts, settings, reply_chain_context=None, tools=None):
    """Answer one user turn and send it, with retry/regenerate support.

    The user parts are built once, so a retry or regenerate never downloads attachments again.
    """
    history_key, history = build_request_history(message, reply_chain_context)
    user_display_name = message.author.display_name
    user_username = message.author.name

    async def generate():
        return await respond_to_user_parts(user_parts, settings, history, user_display_name, user_username, tools=tools)

    async def update_history(response_text):
        """Store this turn; returns the stored model entry so 🗑️/🔄 can find exactly this reply later."""
        if dynamic_config.max_history <= 0:
            return None
        model_content = create_model_content(response_text)
        update_message_history(message, create_user_content(user_parts))
        update_message_history(message, model_content)
        return model_content

    response_text = await generate()
    await send_response_with_retry(message, response_text, generate, update_history, history_key)
