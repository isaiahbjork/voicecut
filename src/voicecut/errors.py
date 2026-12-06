"""Errors a person can act on. Each one says what was wrong and where."""


class VoicecutError(Exception):
    """Base class: the CLI prints these without a traceback."""


class ScriptError(VoicecutError):
    pass


class LibraryError(VoicecutError):
    pass


class VoiceError(VoicecutError):
    pass


class PlanError(VoicecutError):
    pass


class ApprovalError(VoicecutError):
    pass


class RenderError(VoicecutError):
    pass


class ToolMissing(VoicecutError):
    pass
