"""Chat exports as a source of analysis units.

A chat export is one long stream with no document boundary in it, which is the
whole difficulty: [feature 13](../../../docs/features/13-chat-exports-as-a-source.md)
is a segmentation policy with a parser attached, not the other way round.

- ``messages`` holds the format-neutral record every parser produces.
- ``whatsapp`` and ``telegram`` turn one export into those records.
- ``segmentation`` decides where one analysis unit ends and the next begins.
"""

from email_to_disk.chat.messages import ChatMessage, Conversation

__all__ = ["ChatMessage", "Conversation"]
