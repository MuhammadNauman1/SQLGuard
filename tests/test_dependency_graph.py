import json
import tempfile
import unittest
from pathlib import Path

from helpers import FIXTURES, ROOT, run_cli

import dependency_graph as dg

APP = FIXTURES / "app"
CHANGE = ROOT / "docs" / "demo" / "db" / "V2026_12_10__invoice_branch.sql"


def graph(*extra):
    code, out, err = run_cli(dg.main, "--repo", APP, "--format", "json", *extra)
    assert code == 0, err
    data = json.loads(out)
    nodes = {n["id"]: n for n in data["nodes"]}
    edges = {(e["source"], e["target"]): e for e in data["edges"]}
    return nodes, edges


class GraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nodes, cls.edges = graph()

    def test_services_from_project_files(self):
        services = sorted(n["label"] for n in self.nodes.values() if n["kind"] == "service")
        self.assertEqual(services, ["Billing.Api", "billing-jobs", "customer-portal", "invoice-sync"])
        self.assertEqual(self.nodes["file:node/src/invoices.ts"]["service"], "customer-portal")

    def test_sql_edges_from_definitions(self):
        self.assertEqual(self.edges[("db:usp_postinvoice", "db:invoiceposting")]["label"], "writes")
        self.assertEqual(self.edges[("db:usp_getinvoices", "db:customer")]["label"], "reads")
        self.assertEqual(self.edges[("db:usp_monthend", "db:usp_getinvoices")]["label"], "calls")
        self.assertEqual(self.edges[("db:invoiceposting", "db:invoice")]["label"], "fk")

    def test_app_edges_merged_per_pair(self):
        e = self.edges[("file:dotnet/Data/InvoiceRepository.cs", "db:usp_getinvoices")]
        self.assertEqual(e["labels"], ["string-constant", "procedure-call (named)", "raw-sql (named)"])
        self.assertEqual(e["evidence"], "confirmed")
        self.assertIn("dotnet/Data/InvoiceRepository.cs:15", e["locations"])

    def test_manifests_and_hyphenated_names_are_not_callers(self):
        self.assertNotIn("file:java/pom.xml", self.nodes)
        self.assertNotIn("file:node/package.json", self.nodes)

    def test_changed_sql_marks_only_breaking_or_risky_and_dependents(self):
        nodes, _ = graph("--changed-sql", CHANGE)
        changed = {n["label"] for n in nodes.values() if n["status"] == "changed"}
        self.assertEqual(changed, {"dbo.usp_GetInvoices"})  # adding a nullable column is safe: not highlighted
        impacted = {n["label"] for n in nodes.values() if n["status"] == "impacted"}
        self.assertTrue({"InvoiceRepository.cs", "invoices.ts", "InvoiceDao.java", "dbo.usp_MonthEnd", "Billing.Api"} <= impacted)
        self.assertNotIn("BillingContext.cs", impacted)

    def test_focus(self):
        nodes, _ = graph("--focus", "dbo.usp_PostInvoice", "--depth", "1")
        labels = {n["label"] for n in nodes.values()}
        self.assertIn("dbo.InvoicePosting", labels)
        self.assertNotIn("dbo.vw_OpenInvoices", labels)

    def test_config_services_override(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "sqlguard.json"
            cfg.write_text(json.dumps({"services": {"payments": ["dotnet/**"]}}), encoding="utf-8")
            nodes, _ = graph("--config", cfg)
            self.assertEqual(nodes["file:dotnet/Data/InvoiceRepository.cs"]["service"], "payments")


class RendererTests(unittest.TestCase):
    def test_mermaid(self):
        code, out, _ = run_cli(dg.main, "--repo", APP, "--format", "mermaid", "--changed-sql", CHANGE)
        self.assertTrue(out.startswith("flowchart LR"))
        self.assertIn('subgraph svc_customer_portal["customer-portal"]', out)
        self.assertIn('db_usp_postinvoice -->|"writes"| db_invoiceposting', out)
        self.assertIn("class db_usp_getinvoices changed", out)

    def test_dot(self):
        _, out, _ = run_cli(dg.main, "--repo", APP, "--format", "dot")
        self.assertTrue(out.startswith("digraph sqlguard {"))
        self.assertTrue(out.rstrip().endswith("}"))

    def test_html_is_self_contained(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "graph.html"
            code, _, _ = run_cli(dg.main, "--repo", APP, "--changed-sql", CHANGE, "-o", out)
            page = out.read_text(encoding="utf-8")
            self.assertEqual(code, 0)
            self.assertIn("<svg", page)
            self.assertIn('class="n changed"', page)
            self.assertNotIn("<script src", page)       # no external scripts
            self.assertNotIn("https://", page.split("<footer>")[0])


if __name__ == "__main__":
    unittest.main()
