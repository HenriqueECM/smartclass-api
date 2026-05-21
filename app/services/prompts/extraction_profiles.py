CLASS_PROFILE_MAP = {
    # elétricos / textuais / specs explícitas
    "MAT_RSOBR_001": "STRICT_TEXTUAL",
    "MAT_PCSME_001": "STRICT_TEXTUAL",
    "MAT_RRFES_001": "STRICT_TEXTUAL",
    "MAT_RAUXI_001": "STRICT_TEXTUAL",
    "MAT_JVEDA_001": "STRICT_TEXTUAL",
}


DEFAULT_PROFILE = "STRICT_TEXTUAL"


def get_profile_for_class(class_name: str) -> str:
    return CLASS_PROFILE_MAP.get(class_name, DEFAULT_PROFILE)