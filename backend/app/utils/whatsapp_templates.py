TEMPLATES = {
    "payment_receipt": {
        "name": "payment_receipt",
        "language": "en_US",
        "body_vars": [
            "guardian_first", "amount", "student_name", "school_name",
            "method_label", "receipt_number", "balance_text",
        ],
        "url_suffix_var": "receipt_token",
    },
    "fee_reminder": {
        "name": "fee_reminder",
        "language": "en_US",
        "body_vars": ["guardian_first", "student_name", "balance", "term_name", "school_name"],
        "url_suffix_var": "payment_token",
    },
    "overdue_reminder": {
        "name": "overdue_reminder",
        "language": "en_US",
        "body_vars": ["guardian_first", "student_name", "school_name", "days_overdue", "balance"],
        "url_suffix_var": "payment_token",
    },
}


def build_components(template_key: str, values: dict) -> list[dict]:
    """Assemble the Graph API `components` array: body params in declared order,
    plus one dynamic URL button parameter."""
    spec = TEMPLATES[template_key]
    body_params = [{"type": "text", "text": str(values[v])} for v in spec["body_vars"]]
    components = [{"type": "body", "parameters": body_params}]
    if spec.get("url_suffix_var") and values.get(spec["url_suffix_var"]):
        components.append({
            "type": "button",
            "sub_type": "url",
            "index": "0",
            "parameters": [{"type": "text", "text": str(values[spec["url_suffix_var"]])}],
        })
    return components
