"""Exceptions. Every one of them means "stop", never "carry on with a guess"."""


class GreenCandleError(Exception):
    """Base class for all project errors."""


class ConfigError(GreenCandleError):
    """A configuration file is missing, malformed or contains an unknown setting."""


class PermissionBlocked(GreenCandleError):
    """The data-permission register does not allow this use of this source."""


class EndpointRejected(GreenCandleError):
    """A request is not a GET to an allowlisted host and path."""


class SourceUnavailable(GreenCandleError):
    """A source kept failing after the permitted retries."""


class RateLimited(SourceUnavailable):
    """A source kept answering HTTP 429 after the permitted retries."""


class InvalidRecord(GreenCandleError):
    """A record is missing a required field or holds an impossible value."""


class IntegrityError(GreenCandleError):
    """A stored file does not match its checksum, manifest or schema version."""


class LeakageError(GreenCandleError):
    """Information was about to be used before it was available."""
