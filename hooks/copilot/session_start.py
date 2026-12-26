#!/usr/bin/env python3
"""sessionStart: put the briefing into the chat. Copilot drops plain text, so the Claude hook cannot do this."""
import copilotlib


def main(event):
    import briefing
    return {"additionalContext": "\n".join(briefing.build())}


if __name__ == "__main__":
    copilotlib.run(main)
