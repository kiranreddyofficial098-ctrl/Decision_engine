"""Bounded, read-only relational operations. References are one-based, zero is the base."""
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from app.schemas.ranking import explicit_groups


Dimension = Literal["region", "category", "brand", "supplier", "product"]


class OperationStep(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["filter", "rank", "aggregate"]
    source: int = Field(strict=True)
    index: int = Field(strict=True)
    groups: list[Dimension]


def infer_steps(req):
    """Compile typed intent to a bounded graph. Model output never supplies step IDs."""
    ranks = req.rankings
    entities = [r.entity for r in ranks]
    duplicate = len(entities) != len(set(entities))
    # For one ranked entity, jointly named partitions describe a single breakdown.
    # Nested selections keep the parent path supplied by the ranking contracts.
    partitions = []
    if len(ranks)==1 and not ranks[0].within:
        from app.agents.registry import registry
        owner = registry.rankers().get(ranks[0].entity)
        if owner:
            dimensions = owner[1].ranking.groups
            explicit = explicit_groups(req.objective, dimensions)
            if len(explicit)>1:
                partitions = [g for g in dimensions if g in explicit]
    if not partitions and not req.totals_by and not (ranks and (duplicate or req.conditions)):
        return []
    if len(set(ranks)) != len(ranks):
        raise ValueError("Identical rankings require distinct explicit operation sources")
    text = req.objective.casefold()
    if re.search(r"\b(?:or|either)\b", text) and req.conditions:
        req.clarification_question = "Should qualifying products meet all conditions, or would you like separate lists?"
        return []
    connector = re.search(r"\b(?:then|of those|of these|among them|from those|of them)\b",text)
    after = bool(re.search(r"\bamong the (?:top|bottom)\b", text) or
                 (connector and re.search(r"\b(?:rank\w*|top|bottom|highest|lowest|best|worst|most|least)\b",
                                          text[:connector.start()])))
    steps = []
    def append(kind, source, index, groups=()):
        steps.append(OperationStep(kind=kind,source=source,index=index,groups=list(groups)))
        return len(steps)
    after = after and bool(ranks)
    base = append("filter",0,0) if req.conditions and not after else 0
    remaining = list(enumerate(ranks,1))
    ids = {}
    while remaining:
        for i,rank in remaining:
            if rank.within and rank.within not in ids:
                continue
            if rank.within and entities.count(rank.within) > 1:
                req.clarification_question = f"Which {rank.within} ranking should feed the {rank.entity} ranking?"
                return []
            source = ids.get(rank.within,base)
            if duplicate and after and rank.entity in ids:
                source = ids[rank.entity]
            groups = partitions or ([rank.per] if rank.per else [])
            ids[rank.entity] = append("rank",source,i,groups)
            remaining.remove((i,rank))
            break
        else:
            raise ValueError("Missing or circular ranking dependencies")
    if req.conditions and after:
        for leaf in sorted(set(range(1,len(steps)+1)) - {s.source for s in steps}):
            append("filter",leaf,0)
    if req.totals_by:
        leaves = set(range(1,len(steps)+1)) - {s.source for s in steps}
        if len(leaves)>1:
            req.clarification_question = "Which selection should the grouped totals cover?"
            return []
        source = next(iter(leaves),0)
        for dimensions in req.totals_by:
            source = append("aggregate",source,0,dimensions)
    return steps


def validate_steps(req, rankers):
    """Only earlier steps may be referenced. No generated expressions or database paths."""
    if req.intent not in ("report","analysis","recommendation") or req.write_action or req.order_quantity is not None:
        raise ValueError("Operations require a read or advisory request")
    if len(req.operations)>12:
        raise ValueError("At most twelve operations are supported")
    used, filtered = set(), set()
    product_scope = [True]
    for pos,step in enumerate(req.operations,1):
        if not 0 <= step.source < pos:
            raise ValueError("Each operation must read base 0 or an earlier operation")
        if len(step.groups)!=len(set(step.groups)):
            raise ValueError("Duplicate grouping dimensions")
        has_product = "product" in step.groups
        if step.kind=="rank":
            if not 1 <= step.index <= len(req.rankings) or step.index in used:
                raise ValueError("Use each one-based ranking index exactly once")
            used.add(step.index)
            r=req.rankings[step.index-1]
            has_product |= r.entity == "product"
            if r.entity not in rankers:
                raise ValueError("Unknown ranking entity")
            contract=rankers[r.entity][1].ranking
            contract.validate_rank(r.model_copy(update={"within":None,"per":None}))
            if r.entity in step.groups or (r.per and r.per not in step.groups):
                raise ValueError("Rank within distinct groups compatible with the ranking scope")
            if r.within:
                parent=step.source
                while parent:
                    previous=req.operations[parent-1]
                    if previous.kind=="rank" and req.rankings[previous.index-1].entity==r.within:
                        break
                    parent=previous.source
                if not parent:
                    raise ValueError("A ranked parent must be an upstream operation")
        elif step.kind=="filter":
            if not req.conditions or not 0 <= step.index <= len(req.conditions):
                raise ValueError("Unknown condition index")
            has_product |= product_scope[step.source]
            conditions = req.conditions if not step.index else [req.conditions[step.index-1]]
            if not has_product and any(
                key in {"current_stock","reorder_level","safety_stock","max_stock_level"}
                for c in conditions for key in (c.metric,c.reference_metric)
            ):
                raise ValueError("Apply inventory comparisons at product level before grouping")
            filtered.update([step.index] if step.index else range(1,len(req.conditions)+1))
        elif step.index:
            raise ValueError("Aggregation requires index zero")
        product_scope.append(has_product)
    if len(used)!=len(req.rankings) or len(filtered)!=len(req.conditions):
        raise ValueError("Plan must apply every condition and ranking")
