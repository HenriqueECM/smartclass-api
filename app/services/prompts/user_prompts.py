import json


def get_user_prompt(
    description: str,
    fields: list,
    allowed_for_chunk: dict,
    profile: str,
) -> str:
    builders = {
        "STRICT_TEXTUAL": build_strict_user_prompt,
    }

    builder = builders.get(profile, build_strict_user_prompt)
    return builder(description, fields, allowed_for_chunk)


def build_strict_user_prompt(
    description: str,
    fields: list,
    allowed_for_chunk: dict,
) -> str:
    return (
        f"The material description is: {description}.\n"
        f"You must process only the following fields: {fields}.\n"
        f"The JSON values you see are placeholders. They are not correct and must not be reused.\n"
        f"Extract the correct values strictly from the PDF.\n\n"

        f"If a value is not present in the document:\n"
        f"- Check the allowed values for this field.\n"
        f"- If the field type is 'CHAR', select the most semantically appropriate value from the allowed list.\n"
        f"- If the field type is 'NUM', return 'NOT FOUND'. Never return '0' unless the PDF explicitly states zero.\n"
        f"- If one of the allowed values represents missing, not applicable, or no information, prefer that exact value.\n\n"

        f"Allowed values and field types:\n"
        f"{json.dumps(allowed_for_chunk, ensure_ascii=False, indent=2)}\n\n"

        f"The response schema already enforces the exact output keys.\n"
        f"Return one string value for each required field.\n"
    )