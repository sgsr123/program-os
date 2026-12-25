#!/usr/bin/env python3
"""SessionStart: print the briefing. Claude Code adds it to the context."""
import hooklib


def main(event):
    import briefing
    print("\n".join(briefing.build()))


hooklib.run(main)
