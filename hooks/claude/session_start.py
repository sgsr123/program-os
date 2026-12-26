#!/usr/bin/env python3
"""SessionStart: print the briefing. Claude Code adds it to the context."""
import hooklib


def main(event):
    import briefing
    print("\n".join(briefing.build()))


if __name__ == "__main__":
    hooklib.run(main)
