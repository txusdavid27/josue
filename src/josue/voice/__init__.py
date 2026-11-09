"""Optional voice interface for JOSUÉ (nickname TONY).

Only the pure-Python modules (clock, text, wake, persona, brain) are imported
by the unit tests. Audio and speech modules import their heavy dependencies
lazily, so the core package stays standard-library only.
"""
