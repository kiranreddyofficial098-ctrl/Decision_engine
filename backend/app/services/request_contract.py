"""Provider-specific constraints and lossless normalization before validation."""
import calendar
from datetime import date, timedelta
import json
import re
from app.schemas.research import START, END
from pydantic import ValidationError
from app.agents.registry import registry
from app.agents.ranking import ground_filtered_rankings, ground_nested_selection, ground_rank_fields, resolve_rank_question
from app.agents.semantics import (ground_extremes, ground_ranked_advice, ground_ranked_subset,
                                  ground_supplier_lookup, ground_unranked_advice)
from app.services.thresholds import ground_thresholds
from app.services.request_repair import RequestRepair
from app.schemas.business_request import BusinessRequest
from app.services.diagnostics import InvalidChoice, validation_issues


def constrain(shape):
    props, defs = shape["properties"], shape["$defs"]
    # Provider output describes business selections. Only Python builds an executable plan.
    for key in ("operations", "requires_dependency_planning", "population", "workflow_hint"):
        props.pop(key, None)
    defs.pop("OperationStep", None)
    props["departments"]["items"]["enum"] = sorted(registry.departments)

    def restrict(field, names):
        options = sorted(set(names))
        if "anyOf" in field:
            field["anyOf"] = ([{"type": "string", "enum": options}] if options else []) + [{"type": "null"}]
        else:
            field["enum"] = options

    def section(name, definition, choices):
        if choices:
            return defs[definition]["properties"]
        del props[name], defs[definition]

    ranks = registry.rankers()
    rank = section("rankings", "Ranking", ranks)
    if rank:
        restrict(rank["entity"], ranks)
        restrict(rank["within"], ranks)
        metrics = {m for _, c in ranks.values() for m in c.ranking.metrics}
        # Provider validation runs before Python can canonicalize equivalent names.
        restrict(rank["metric"], metrics | {alias for alias, key in ALIASES.items() if key in metrics})
        restrict(rank["per"], (g for _, c in ranks.values() for g in c.ranking.groups))
    filters = registry.filters(registry.departments)
    extra = section("filters", "DepartmentFilter", filters)
    if extra:
        restrict(extra["name"], filters)
    measures = registry.measures()
    condition = section("conditions", "Condition", measures)
    if condition:
        for key in ("metric", "reference_metric"):
            restrict(condition[key], measures)


ALIASES = {"gross_profit": "profit", "sales_growth_pct": "sales_growth", "units_change_pct": "sales_growth",
           "gross_margin_pct": "gross_margin", "units": "units_sold",
           "revenue_inr": "revenue", "stock": "current_stock"}
SYMBOLS = {">": "gt", ">=": "gte", "<": "lt", "<=": "lte", "=": "eq", "==": "eq"}


def normalize(data):
    if not isinstance(data, dict):
        return data
    measures = registry.measures()
    ranks = registry.rankers()
    for key in ("departments", "metrics", "products", "categories", "filters", "rankings", "conditions"):
        items = data.get(key)
        if not isinstance(items, list):
            continue
        clean = {}
        for item in items:
            if isinstance(item, str):
                item = item.strip()
                if key == "departments" and item.lower() in registry.departments:
                    item = item.lower()
                if key == "metrics" and item not in measures:
                    item = ALIASES.get(item, item)
            if isinstance(item, dict) and key in ("conditions", "rankings"):
                owner = ranks.get(item["entity"]) if isinstance(item.get("entity"), str) else None
                allowed = owner[1].ranking.metrics if key == "rankings" and owner else measures
                for field in ("metric", "reference_metric"):
                    name = item.get(field)
                    if isinstance(name, str) and name not in allowed and ALIASES.get(name) in allowed:
                        item[field] = ALIASES.get(name, name)
                if key == "conditions" and isinstance(item.get("operator"), str):
                    item["operator"] = SYMBOLS.get(item["operator"], item["operator"])
                if key == "rankings" and isinstance(item.get("entity"), str):
                    if owner and item.get("metric") is None and owner[1].ranking.default_metric:
                        item["metric"] = owner[1].ranking.default_metric
            if data.get("operations") and key in ("conditions","rankings"):
                clean[len(clean)] = item
            else:
                clean[json.dumps(item, sort_keys=True)] = item
        data[key] = list(clean.values())
    return data


MONTHS = {name.lower(): n for n in range(1, 13)
          for name in (calendar.month_name[n], calendar.month_abbr[n])}
MONTH_NAME = re.compile(r"\b(" + "|".join(MONTHS) + r")\b", re.I)


def resolve_month_span(message, matches, data):
    """Map a full-month range or combined list to a single contiguous query."""
    if re.search(r"\b(?:compare|versus|vs|separately|each|monthly|weeks?|days?|before|after|since|early|late|mid|half|previous|next|last)\b", message, re.I):
        return
    prefix = message[:matches[0].start()]
    if re.search(r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?$", prefix, re.I):
        return
    combined = bool(re.search(r"\b(?:combined|together|total|overall|aggregate)\b", message, re.I))
    periods, joins = [], []
    for i, match in enumerate(matches):
        end = matches[i+1].start() if i+1 < len(matches) else len(message)
        rest = message[match.end():end]
        year = re.match(r"\s+((?:19|20)\d{2})\b", rest)
        if year:
            rest = rest[year.end():]
        if i+1 < len(matches):
            joins.append(rest.strip().lower())
        elif re.match(r"\s*(?:[-/0-9]|the\s+\d)", rest, re.I):
            return
        periods.append((MONTHS[match[0].lower()], int(year[1]) if year else None))
    interval = len(joins) == 1 and (joins[0] in {"to", "through", "until", "-", "\u2013"} or
                                   (joins[0] == "and" and re.search(r"\bbetween\s+$", prefix, re.I)))
    if not interval and (not combined or not set(joins) <= {"and", "&", ",", ", and"}):
        return
    if re.search(r"\b(?:19|20)\d{2}\b", prefix):
        return
    # A trailing year qualifies a list, but an unqualified range may span New Year.
    if not interval and periods[-1][1] and not any(y for _, y in periods[:-1]):
        periods = [(month, periods[-1][1]) for month, _ in periods]
    resolved = []
    for month, year in periods:
        candidates = [date(y, month, 1) for y in range(START.year, END.year+1)
                      if (year is None or year == y) and START <= date(y, month, 1)
                      and date(y, month, calendar.monthrange(y, month)[1]) <= END]
        if len(candidates) != 1:
            break
        resolved.append(candidates[0])
    if len(resolved) == len(periods):
        first, last = min(resolved), max(resolved)
        count = 12*(last.year-first.year) + last.month-first.month + 1
        if (interval and resolved[0] == first) or (not interval and len(set(resolved)) == count):
            data["start_date"] = first.isoformat()
            data["end_date"] = last.replace(day=calendar.monthrange(last.year,last.month)[1]).isoformat()
            if combined:
                data["monthly"] = False
            return
    data["start_date"] = data["end_date"] = None
    data["clarification_question"] = f"Which continuous month range within {START} to {END} should I use?"


def resolve_quarter(message, data):
    """Resolve one relative calendar quarter, leaving mixed periods alone."""
    period = r"\b(?:last|previous)(?: completed| full)? (?:calendar )?quarter\b"
    if len(re.findall(period, message, re.I)) != 1:
        return
    rest = re.sub(period, "", message, flags=re.I)
    if MONTH_NAME.search(rest) or re.search(
            r"\b(?:quarters?|q[1-4]|\d{4}|days?|weeks?|months?|years?|since|before|after|through|until|fiscal|starting|ending)\b", rest, re.I):
        return
    end = END.replace(month=1 + 3 * ((END.month - 1) // 3), day=1) - timedelta(days=1)
    start = end.replace(month=end.month - 2, day=1)
    data.update(start_date=start.isoformat(), end_date=end.isoformat())


def ground_delivery_report(message, data):
    """Only normalize unfiltered, standalone outstanding procurement listings."""
    if data.get("write_action") or data.get("order_quantity") is not None:
        return
    text = " ".join(message.casefold().strip(" .?!").split())
    status = r"(?:pending(?: delivery)?|outstanding|in transit|awaiting (?:delivery|receipt)|undelivered|not (?:yet )?(?:received|delivered))"
    orders = r"(?:purchase orders?|pos|supplier deliveries)"
    listing = r"(?:(?:please )?(?:show|list|find|display|which|what are)(?: me)? )?(?:all )?(?:the )?"
    if re.fullmatch(listing + rf"(?:{status} {orders}|{orders} (?:that |which )?(?:are |is )?(?:still )?{status})", text):
        data.update(intent="report", objective=message.strip(), departments=["inventory"],
                    metrics=["incoming_stock"], conditions=[], rankings=[], monthly=False,
                    population="independent", requires_dependency_planning=False,
                    workflow_hint=None, clarification_question=None, products=[], categories=[],
                    filters=[], supplier=None, region=None, customer=None, start_date=None, end_date=None)


def resolve_product_scope(message, data):
    """Recover an explicit full brand selection when the model asks for a model name."""
    question = data.get("clarification_question")
    if not isinstance(question, str) or not re.search(r"\b(?:products?|models?|items?|skus?)\b", question, re.I):
        return
    if (re.search(r"\b(?:category|categories|location|region|warehouse|date|threshold|quantity|supplier|vendor|when|where)\b", question, re.I)
            or any(data.get(k) for k in ("rankings","operations","filters","start_date","end_date","customer","region"))):
        return
    text = " ".join(message.split())
    selection = re.search(
        r"\ball\s+(?:(?:products|items|models|skus)\s+(?:manufactured by|made by|from|by)\s+"
        r"(?P<maker>[\w&.-]+(?: [\w&.-]+){0,3}?)|(?P<brand>[\w&.-]+(?: [\w&.-]+){0,3}?)"
        r"\s+(?:products|items|models|skus))\s+(?:(?:that|which) are |are )?(?:currently )?"
        r"(?:in|out[ -]of|not[ -]in)[ -]stock[.?!]*$", text, re.I)
    if not selection:
        return
    brand = selection["maker"] or selection["brand"]
    if re.search(r"\b(?:and|or|except|excluding)\b", brand, re.I):
        return
    if data.get("supplier") and str(data["supplier"]).casefold() != brand.casefold():
        return
    data.update(products=[brand], supplier=None, objective=text, clarification_question=None)


def ground_availability(message, data):
    """Translate present availability into a comparison on actual units on hand."""
    if (not isinstance(data, dict) or data.get("intent") not in ("analysis", "report")
            or data.get("write_action")):
        return
    resolve_product_scope(message, data)
    if data.get("clarification_question"):
        return
    supplier = data.get("supplier")
    if (isinstance(supplier, str) and supplier and isinstance(data.get("products"), list)
            and re.search(r"\b(?:manufactured by|made by|brand|manufacturer)\s+" + re.escape(supplier) + r"(?!\w)", message, re.I)
            and not re.search(r"\b(?:supplier|vendor|supplied by)\b", message, re.I)):
        if supplier not in data["products"]:
            data["products"].append(supplier)
        data["supplier"] = None
    text = " ".join(message.lower().split())
    if (data.get("operations") or data.get("rankings") or data.get("start_date")
            or re.search(r"\b(?:will|were|was|if|whether|remain|stay|back|days?|weeks?|months?|or|orders?|run(?:ning)? out|risk|likely|forecast)\b", text)
            or not re.search(r"\b(?:products?|items?|models?|skus?|list|show|find|which)\b", text)):
        return
    match = re.search(r"\b(out[ -]of|not[ -]in|in)[ -]stock\b", text)
    if not match or re.search(r"\b(?:units?|pieces?) in stock\b", text):
        return
    conditions = data.setdefault("conditions", [])
    if not isinstance(conditions, list) or not all(isinstance(c, dict) for c in conditions):
        return
    op = "gt" if match[1] == "in" else "eq"
    stock = [c for c in conditions if c.get("metric") == "current_stock"]
    if not stock:
        conditions.append(dict(metric="current_stock", operator=op, value=0))
    elif len(stock)==1 and stock[0].get("value")==0 and not re.search(r"\b0\b",text):
        stock[0].update(operator=op)
    if (len(conditions)==1 and not data.get("filters") and not data.get("customer")
            and not re.search(r"\b(?:sales|sold|revenue|profit|prices?|cost|compare|supplier|lead time)\b", text)
            and isinstance(data.get("departments"), list)
            and all(d in ("inventory","sales") for d in data["departments"])):
        data.update(departments=["inventory"], metrics=["current_stock"], workflow_hint=None)


def ground_brand_report(message, data):
    """Discard spurious conditions only for plain side-by-side brand reports."""
    products = data.get("products")
    if (data.get("departments") != ["sales"] or not isinstance(products, list)
            or len(products) < 2 or data.get("rankings") or data.get("clarification_question")
            or not isinstance(data.get("metrics"), list) or "brand_sales" not in data["metrics"]):
        return
    text = message.casefold()
    for product in products:
        if not isinstance(product, str) or not product.strip():
            return
        text, count = re.subn(r"(?<!\w)" + re.escape(product.casefold()) + r"(?!\w)", " ", text)
        if not count:
            return
    words = set(re.findall(r"\w+|[<>=%]", text))
    allowed = set("compare comparison versus vs between and the of sales performance for in during last previous full completed calendar quarter products brands revenue units sold profit gross by".split())
    if words <= allowed and words.intersection({"compare", "comparison", "versus", "vs"}):
        data.update(intent="report", conditions=[], objective=message.strip(),
                    requires_dependency_planning=False, population="independent")


def resolve_month(message, data):
    """Anchor a single full calendar month to the available snapshot before validation."""
    if not isinstance(data, dict) or data.get("intent") not in ("analysis", "report", "recommendation"):
        return
    matches = list(MONTH_NAME.finditer(message))
    if len(matches) > 1:
        return resolve_month_span(message, matches, data)
    if not matches:
        return resolve_quarter(message, data)
    match = matches[0]
    prefix, suffix = message[:match.start()], message[match.end():]
    # Only full-month expressions. Leave ranges, dates and partial months intact.
    if re.search(r"\b(?:weeks?|days?|quarters?|since|between|before|after|until|through|starting|ending|half|early|late|mid|yesterday|today)\b", message, re.I):
        return
    if re.search(r"\b(?:from|last|next|previous|\d{1,2}(?:st|nd|rd|th)?(?: of)?)\s+$", prefix, re.I):
        return
    if re.match(r"^\s*[-/0-9]", suffix) and not re.match(r"^\s+\d{4}\b", suffix):
        return
    if re.search(r"\b\d{4}[-/]\d", message) or re.match(r"^\s+(?:i|we|you|the \d+)\b", suffix, re.I):
        return
    if not (re.search(r"\b(?:in|for|during|of|use|to)\s+$", prefix, re.I)
            or not prefix.strip() or re.match(r"\s+(?:sales|orders|revenue|profit)\b", suffix, re.I)):
        return
    years = re.findall(r"\b(?:19|20)\d{2}\b", message)
    if years and (len(years) != 1 or not re.match(r"^\s+" + years[0] + r"\b",suffix)):
        return
    month = MONTHS[match[0].lower()]
    ranges = []
    for year in range(START.year, END.year+1):
        first, last = date(year,month,1), date(year,month,calendar.monthrange(year,month)[1])
        if START <= first and last <= END and (not years or int(years[0]) == year):
            ranges.append((first,last))
    if len(ranges) == 1:
        data["start_date"], data["end_date"] = (d.isoformat() for d in ranges[0])
    else:
        data["start_date"] = data["end_date"] = None
        data["clarification_question"] = f"Which month within {START} to {END} should I use?"


def ground_entity_report(message, data):
    """Product comparisons do not apply to standalone customer/order listings."""
    if not isinstance(data, dict) or data.get("intent") not in ("report", "analysis") or not data.get("conditions"):
        return
    if data.get("rankings") or data.get("products") or data.get("categories") or data.get("clarification_question"):
        return
    if data.get("departments") != ["sales"] or not re.search(r"\b(?:customers?|orders?)\b", message, re.I):
        return
    # Accept only a simple listing with optional location and month, never compound
    # questions, numerical thresholds, or customer-level performance comparisons.
    text = re.sub(r"^\s*\d+[.)]\s*", "", message.lower())
    region = data.get("region")
    if isinstance(region, str) and region.strip():
        text = re.sub(r"\b" + re.escape(region.lower()) + r"\b", "", text)
    text = MONTH_NAME.sub("", text)
    words = set(re.findall(r"\w+|[<>=%]", text))
    listing = set("which what who show list give find all the me of in for from during placed made bought customer customers order orders history purchases".split())
    if words and words <= listing and words.intersection({"show", "list", "find", "which", "what", "who", "give"}):
        data.update(conditions=[], monthly=False, intent="report", objective=message.strip(),
                    metrics=["customer_orders"], population="independent", requires_dependency_planning=False)


def ground_intent(message, data, *, has_history):
    """Apply scope, date and comparison rules once, before typed validation."""
    if not isinstance(data, dict) or data.get("intent") not in ("analysis", "report", "recommendation"):
        return
    if data.get("write_action") or data.get("order_quantity") is not None:
        return
    if not has_history:
        ground_rank_fields(message, data)
        resolve_rank_question(message, data)
    resolve_month(message, data)
    ground_availability(message, data)
    if not has_history and not data.get("operations") and data.get("intent") in ("report","analysis"):
        ground_brand_report(message, data)
        ground_delivery_report(message, data)
    ground_thresholds(message, data, registry.measures())
    ground_filtered_rankings(message, data)
    ground_nested_selection(message, data)
    if data.get("operations") or data.get("totals_by"):
        return
    ground_supplier_lookup(message, data)
    if not has_history:
        ground_unranked_advice(message, data)
        ground_ranked_advice(message, data)
    ground_ranked_subset(message, data)
    ground_extremes(message, data)
    if not has_history:
        ground_entity_report(message, data)


class RequestParser:
    """One instance per request. Merge one correction before repeating validation."""
    def __init__(self, message="", history=()):
        self.has_history = bool(history)
        self.message = message
        self.repair = None
        self.hint = ""
        self.minimum_sizes = {}

    def parse(self, content):
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            return BusinessRequest.model_validate_json(content)
        if self.repair is not None:
            data = self.repair.merge(data)
        data = normalize(data)
        try:
            ground_intent(self.message, data, has_history=self.has_history)
        except InvalidChoice as error:
            if isinstance(data,dict) and (error.repair_paths or error.missing_item):
                self.repair = RequestRepair(data, set(error.repair_paths), error.missing_item)
            raise
        try:
            result = BusinessRequest.model_validate(data)
        except ValidationError as error:
            if isinstance(data, dict):
                issues = validation_issues(error)
                if (data.get("intent") in ("analysis", "report", "recommendation") and issues
                        and all(i["code"] in {"invalid_group_scope", "unsupported_group"} for i in issues)):
                    # A structural limitation needs user input, not a rewritten ranking.
                    return BusinessRequest.model_validate(dict(data, rankings=[], clarification_question=(
                        "I cannot combine those grouping dimensions. Which single grouping should I use? "
                        + registry.ranking_help())))
                paths = [i["field"] for i in issues]
                fields = {p.split(".")[0] for path in paths for p in path.split(",")}
                self.repair = RequestRepair.capture(data, error)
                self.minimum_sizes = {k: len(data[k]) for k in ("conditions", "rankings", "filters")
                                      if k in fields and isinstance(data.get(k), list)}
                if self.repair and self.repair.paths:
                    paths = sorted(".".join(map(str,path)) for path in self.repair.paths)
                self.hint = "Correct only " + ", ".join(paths) + ". Preserve valid fields and list order."
                if "departments" in fields:
                    self.hint += f" Allowed departments: {registry.departments}."
                if "conditions" in fields:
                    self.hint += f" Metrics: {sorted(registry.measures())}. Operators: gt,gte,lt,lte,eq."
                if "rankings" in fields:
                    if any(path.endswith(".within") for path in paths):
                        self.hint += (
                            " The parent is missing or invalid. within must name a different entity"
                            " ranked in this same list. For a fixed filter set within=null and per=null."
                            " For separate winners per unranked group use within=null and per=the group."
                            " Do not invent a parent ranking.")
                    self.hint += " " + registry.ranking_help()
                if "filters" in fields:
                    self.hint += f" Allowed filters: {sorted(registry.filters(registry.departments))}."
            raise
        if any(
                len(getattr(result, k)) < size for k, size in self.minimum_sizes.items()):
            raise InvalidChoice("Correction changed the number of constraints")
        return result
