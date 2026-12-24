"""Allowed table projections shared by model prompts, validation and dispatch."""

STANDARD = {"products", "categories", "supplier", "region", "regions", "customer"}


def filter_value(query, field):
    return getattr(query, field) if field in STANDARD else query.filters.get(field, ())


def set_filter(payload, field, values):
    if field in STANDARD:
        payload[field] = values
    else:
        payload["filters"][field] = values


def contracts(cap):
    inputs = {key: f"list[{column}]" for key, column in cap.inputs.items()}
    outputs = {key: f"list[{column}]" for key, column in cap.outputs.items()}
    return dict(inputs=inputs, outputs=outputs, required_inputs=cap.requires_inputs, ranking=cap.ranking.model_dump() if cap.ranking else None)
