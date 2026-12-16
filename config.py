"""Default application configuration for the Resource Extractor."""

LOGGING_LEVEL = "INFO"
LOG_STDOUT = True

CELERY_INCLUDE = ["resourceextractor.tasks"]
CELERY_BROKER = ""

SQLALCHEMY_URL = ""
SQLALCHEMY_ECHO = False

CLASSIC_OUTPUT_PATH = ""

