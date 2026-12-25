"""All 49 turns through chat and the real read graph, with independent snapshot checks."""
import os
import unittest
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from math import ceil

from app.database.connection import get_database
from scripts.scenarios import CASES, replay


@unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires standard local snapshot")
class Scenarios(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        db = get_database()
        cls.products = {p["_id"]:p for p in db.products.find()}
        cls.suppliers = {s["_id"]:s for s in db.suppliers.find()}
        cls.stock = {r["product_id"]:r for r in db.inventory.find()}
        cls.incoming = list(db.purchase_orders.find({"status":{"$in":["Ordered","In Transit"]}}))
        people = {c["_id"]:c for c in db.customers.find()}
        cls.lines = []
        cls.customers = set()
        for o in db.orders.find({"status":"Delivered"}):
            buyer = people[o["customer_id"]]
            day = o["order_date"].date()
            if day.month == 10 and buyer["state"] == "Maharashtra":
                cls.customers.add(buyer["_id"])
            for item in o["items"]:
                pid, n = item["product_id"], item["quantity"]
                amount = item["unit_price"].to_decimal()*n
                cls.lines.append((day, buyer["region"], pid, n, amount, amount-item["unit_cost"].to_decimal()*n))

    def totals(self, metric=3, months=None, region=None, since=None):
        result = Counter()
        for line in self.lines:
            day, area, pid = line[:3]
            if (months and day.month not in months) or (region and region != area) or (since and day < since):
                continue
            result[pid] += line[metric]
        return result

    def check(self, key, result, reply):
        status = result["status"]
        if key in {"25.1","33.1","33.2"}:
            self.assertEqual(status,"clarify")
            self.assertTrue(reply.requires_clarification)
            return
        if key.startswith("35."):
            self.assertEqual(status,"waiting_for_approval")
            self.assertTrue(reply.requires_approval)
            self.assertEqual(reply.request.order_quantity,20 if key=="35.1" else 30)
            self.assertFalse(result["tables"])
            return
        self.assertEqual(status,"completed",result.get("errors"))
        self.assertFalse(result["errors"])
        tables = list(result["tables"].values())
        findings, = [t["findings"] for t in tables if "findings" in t]
        rows = [r for t in tables for r in t.get("rows",())]
        self.assertFalse(any(t.get("truncated") for t in tables))
        def ranked(entity):
            return [r for t in tables if t.get("ranking",{}).get("entity")==entity for r in t["rows"]]
        winners = ranked("product")
        ids = [r["product_id"] for r in winners]
        p, stock = self.products, self.stock
        def top(values, count, allowed=None, low=False):
            return sorted(values if allowed is None else allowed,
                          key=lambda pid: (values[pid] if low else -values[pid], pid))[:count]
        def grouped(values, field="category"):
            totals = Counter()
            for pid, n in values.items():
                totals[p[pid][field]] += n
            return totals
        def check_supplier():
            actual = {r["product_id"]:r["supplier"] for r in rows if "lead_days" in r}
            self.assertEqual(actual,{pid:self.suppliers[p[pid]["supplier_id"]]["name"] for pid in ids})
        def check_stock():
            self.assertEqual({r["product_id"]:r["stock"] for r in rows if "stock" in r},
                             {pid:stock[pid]["current_stock"] for pid in ids})
        selected = {f["product_id"] for f in findings if f.get("product_id")}
        msg = result["message"]
        if key == "01.1":
            self.assertEqual(ids,top({i:v["selling_price"].to_decimal() for i,v in p.items()},5))
        elif key == "02.1":
            self.assertEqual(rows[0]["lead_days"],max(s["lead_time_days"] for s in self.suppliers.values()))
        elif key == "03.1":
            self.assertEqual(selected,{i for i,v in p.items() if v["brand"]=="Samsung" and stock[i]["current_stock"]>0})
        elif key == "04.1":
            self.assertEqual({r["customer"].split()[0] for r in rows},self.customers)
        elif key in ("05.1","34.2","34.3"):
            self.assertEqual({r["order_id"] for r in rows},{o["_id"] for o in self.incoming})
            self.assertEqual({r["supplier"] for r in rows},{self.suppliers[o["supplier_id"]]["name"] for o in self.incoming})
        elif key == "06.1":
            self.assertIn(top(grouped(self.totals(5)),1)[0],msg)
            self.assertIn(top(grouped(self.totals()),1,low=True)[0],msg)
            self.assertIn("No group met",msg)
        elif key == "07.1":
            self.assertEqual(ids, top(self.totals(4,[9,10]),5))
        elif key == "08.1":
            by_region = {region:grouped(self.totals(4,region=region))["Smartphones"] for region in ["North","South","East","West"]}
            self.assertEqual(rows[0]["region"],top(by_region,1,low=True)[0])
        elif key == "10.1":
            totals = grouped(self.totals(4,[7,8,9]),"brand")
            self.assertEqual({r["brand"]:Decimal(r["revenue"]) for r in rows},{b:totals[b] for b in ["Sony","JBL"]})
        elif key in ("11.1","13.1"):
            self.assertEqual(ids,top(self.totals(5),3) if key=="11.1" else top(self.totals(),5))
            check_supplier()
        elif key in ("12.1","15.1"):
            low = key=="15.1"
            eligible = [pid for pid,s in stock.items() if (s["current_stock"] <= s["reorder_level"] if low else s["current_stock"]>s["max_stock_level"])]
            self.assertEqual(ids,top(self.totals(5,[10]) if low else self.totals(4),1,eligible,not low))
        elif key == "14.1":
            counts = self.totals(since=date(2026,11,30)-timedelta(days=59))
            self.assertEqual({f["product_id"]:f["evidence"]["units"] for f in findings if f["kind"]=="sales"},
                             {pid:counts[pid] for pid,s in stock.items() if s["current_stock"]<s["safety_stock"]})
        elif key in ("16.1","19.1","20.1"):
            expected = set()
            for region in ["North","East","South","West"]:
                cats = top(grouped(self.totals(3 if key=="20.1" else 5,region=region)),1 if key=="19.1" else 2,low=key=="19.1")
                self.assertEqual([r["category"] for r in ranked("category") if r["region"]==region],cats)
                values = self.totals(4 if key=="20.1" else 3,region=region)
                for cat in cats:
                    pool = [pid for pid,v in p.items() if v["category"]==cat]
                    if key=="16.1":
                        minimum = min(values[pid] for pid in pool)
                        expected.update((region,cat,pid) for pid in pool if values[pid]==minimum)
                    else:
                        expected.update((region,cat,pid) for pid in top(values,2 if key=="20.1" else 1,pool))
            self.assertEqual({(r["region"],r["category"],r["product_id"]) for r in winners},expected)
            if key!="16.1":
                check_stock()
        elif key == "17.1":
            cats = top(grouped(self.totals(region="North")),2,low=True)
            self.assertEqual(ids,top(self.totals(4,region="North"),1,[i for i,v in p.items() if v["category"] in cats]))
            check_stock()
        elif key == "18.1":
            profits = self.totals(5)
            for cat in grouped(profits):
                self.assertEqual([i for i in ids if p[i]["category"]==cat],top(profits,3,[i for i in p if p[i]["category"]==cat]))
            check_supplier()
        elif key in ("09.1","21.1","22.1","23.1","24.1","26.1","33.3","33.4"):
            revenue, profit = self.totals(4), self.totals(5)
            first = self.totals(3,[9] if key=="22.1" else [8],since=date(2026,8,3) if key=="26.1" else None)
            last = self.totals(3,[11])
            expected = set()
            for pid,s in stock.items():
                margin = profit[pid]*100/revenue[pid]
                n = s["current_stock"]
                excess = n>s["max_stock_level"]
                if {"09.1":margin<15,"21.1":margin>25 and n<15,
                    "22.1":last[pid]*10<7*first[pid] and excess,"23.1":last[pid]>50 and n<10,
                    "24.1":margin<10 and n>s["reorder_level"],"26.1":last[pid]<first[pid] and excess,
                    "33.3":last[pid]<first[pid],"33.4":last[pid]<first[pid] and excess}[key]:
                    expected.add(pid)
            self.assertEqual(selected,expected)
            if key=="26.1":
                self.assertEqual({r["product_id"] for t in tables for r in t.get("recommendations",[]) if r["action"]=="review_clearance"},expected)
        elif key in ("27.1","29.1"):
            self.assertEqual(selected,{"PRD002"} if key=="27.1" else {"PRD004"})
            self.assertIn("estimated lead time" if key=="27.1" else "already covers",msg)
        elif key.startswith("31."):
            self.assertEqual(ids,top(self.totals(4,region=None if key=="31.1" else "West"),3))
            if key in ("31.3","31.4"):
                check_stock()
        elif key.startswith("32."):
            month = [9] if key=="32.1" else [10]
            cat = top(grouped(self.totals(3,month)),1,low=True)[0]
            self.assertEqual(ranked("category")[0]["category"],cat)
            self.assertEqual(reply.request.start_date[5:7],str(month[0]).zfill(2))
            if key in ("32.3","32.4"):
                self.assertEqual(ids,top(self.totals(5,month),2,[i for i in p if p[i]["category"]==cat]))
            if key=="32.4":
                check_supplier()
        elif key in ("34.1","34.4"):
            self.assertEqual(ids,top(self.totals(),5,[i for i in p if p[i]["category"]=="Smartphones"]))
            if key=="34.4":
                check_stock()
        elif key not in ("28.1","30.1"):
            self.fail("Missing scenario assertion")
        if key in ("20.1","28.1","30.1","31.4"):
            receipts = defaultdict(list)
            end = date(2026,11,30)
            days = 45 if key=="28.1" else 365
            demand = self.totals(since=end-timedelta(days=days-1))
            for o in self.incoming:
                for line in o["items"]:
                    receipts[line["product_id"]].append(((o["expected_date"].date()-end).days,line["quantity"]))
            expected = {}
            for pid in set(ids or p):
                if key=="28.1" and p[pid]["category"]!="Smartphones":
                    continue
                lead = self.suppliers[p[pid]["supplier_id"]]["lead_time_days"]
                need = ceil(demand[pid]*lead/days)+stock[pid]["safety_stock"]
                gap = need-stock[pid]["current_stock"]-sum(q for d,q in receipts[pid] if 0<d<=lead)
                if gap>0:
                    expected[pid]=gap
            recs, = [t["recommendations"] for t in tables if "recommendations" in t]
            self.assertEqual({r["product_id"]:r["quantity"] for r in recs},expected)
            self.assertTrue(all(r["requires_approval"] for r in recs))
            self.assertEqual(len(recs),len(expected))

    async def run_case(self, number):
        cid = None
        for turn, message in enumerate(CASES[number-1].split("|"),1):
            key = f"{number:02}.{turn}"
            reply, result = await replay(key,message,cid)
            cid = reply.conversation_id
            with self.subTest(turn=turn):
                self.check(key,result,reply)


def scenario(number):
    async def test(self):
        await self.run_case(number)
    test.__doc__ = CASES[number-1]
    return test


for number in range(1,len(CASES)+1):
    setattr(Scenarios,f"test_scenario_{number:02}",scenario(number))
