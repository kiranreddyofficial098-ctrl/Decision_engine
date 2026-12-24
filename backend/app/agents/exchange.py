"""Allowed table projections shared by model prompts, validation and dispatch."""
from app.schemas.research import Query

ROW_FIELDS = {("product_ids", "products"): "product_id", ("category_names", "categories"): "category",
              ("region_names", "regions"): "region"}


def contracts(cap):
    inputs, outputs = {}, {}
    for (source, target), column in ROW_FIELDS.items():
        kind = f"list[{column}]"
        if issubclass(cap.input_schema, Query) and (target == "products" or getattr(cap, f"accepts_{target}")):
            inputs[target] = kind
        if getattr(cap, "exports_product_ids" if column == "product_id" else f"exports_{target}"):
            outputs[source] = kind
    return dict(inputs=inputs, outputs=outputs, ranking=cap.ranking.model_dump() if cap.ranking else None)
