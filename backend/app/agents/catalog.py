"""Explicit startup list. Only trusted Python modules can register handlers."""
from app.agents.inventory_agent import inventory_agent
from app.agents.sales_agent import sales_agent

DEPARTMENTS = (sales_agent, inventory_agent)
