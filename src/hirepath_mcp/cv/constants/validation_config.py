from hirepath_mcp.file_upload.model import ValidationConfig

CV_MAX_SIZE_MB = 5

CV_VALIDATION_CONFIG = ValidationConfig(
    required_extension="md",
    max_size_bytes=CV_MAX_SIZE_MB * 1024 * 1024,
)
"""A CV is a Markdown file of at most 5 MB."""
