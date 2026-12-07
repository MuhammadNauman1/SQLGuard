"""The Contoso Retail end-to-end demo: builds the git repository with its release history and
the pull request, then checks every step's outcome. Also holds regression tests for issues the
demo exposed in the tools."""
import io
import json
import shutil
import tarfile
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import ROOT, run_cli

DEMO = ROOT / "examples" / "enterprise-demo"
sys.path.insert(0, str(DEMO))

import ci_gate  # noqa: E402
import contract_history  # noqa: E402
import dependency_graph  # noqa: E402
import find_dependencies  # noqa: E402
import migration_plan  # noqa: E402
import proc_compat  # noqa: E402
import run_demo  # noqa: E402


@unittest.skipUnless(shutil.which("git"), "git not available")
class EnterpriseDemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.repo = run_demo.build_repo(Path(cls.tmp.name))
        cls.cwd = Path.cwd()
        import os
        os.chdir(cls.repo)  # the tools are run from the repository root, like in CI

    @classmethod
    def tearDownClass(cls):
        import os
        os.chdir(cls.cwd)
        cls.tmp.cleanup()

    def test_history_rebuilds_main_exactly(self):
        out = run_demo.git(self.repo, "diff", "--stat", "v2.2", "main")
        self.assertEqual(out.strip(), "")
        tags = run_demo.git(self.repo, "tag").split()
        self.assertEqual(tags, ["v1.0", "v1.1", "v2.0", "v2.1", "v2.2"])
        self.assertEqual(run_demo.git(self.repo, "rev-parse", "--abbrev-ref", "HEAD").strip(), "feature/order-api-v3")

    def test_step2_callers_in_every_language(self):
        code, out, _ = run_cli(find_dependencies.main, "--repo", ".", "--format", "json", "sales.usp_GetOrderSummary",
                               "inventory.usp_ReserveStock", "--column", "LegacyRef")
        refs = json.loads(out)["references"]
        langs = {r["language"] for r in refs if r["kind"] != "definition"}
        self.assertTrue({"csharp", "node", "java", "python"} <= langs, langs)
        positional = {r["file"].split("/")[-1] for r in refs if r["binding"] == "positional"}
        self.assertEqual(positional, {"StockReservationDao.java", "invoicing.py"})

    def test_step3_graph_impact_is_column_aware(self):
        code, out, _ = run_cli(dependency_graph.main, "--repo", ".", "--base", "main", "--format", "json")
        nodes = json.loads(out)["nodes"]
        changed = {n["label"] for n in nodes if n["status"] == "changed"}
        self.assertEqual(changed, {"sales.usp_GetOrderSummary", "inventory.usp_ReserveStock", "billing.usp_CreateInvoice", "sales.Orders"})
        impacted_files = {n["label"] for n in nodes if n["status"] == "impacted" and n["kind"] == "file"}
        self.assertEqual(impacted_files, {"OrderRepository.cs", "InvoiceRepository.cs", "RetailDbContext.cs", "orders.ts",
                                          "StockReservationDao.java", "invoicing.py", "models.py", "reports.py"})
        # procedures reading sales.Orders without touching LegacyRef are not impacted by dropping it
        self.assertNotIn("sales.usp_SearchOrders", {n["label"] for n in nodes if n["status"]})
        services = sorted(n["label"] for n in nodes if n["kind"] == "service")
        self.assertEqual(services, ["Contoso.Orders.Api", "billing-worker", "fulfillment-service", "storefront"])

    def test_step4_compatibility(self):
        code, out, _ = run_cli(proc_compat.main, "--git-base", "main", "database/procedures/inventory/usp_ReserveStock.sql",
                               "--repo", ".", "--format", "json")
        issues = json.loads(out)["inventory.usp_ReserveStock"]
        shifted = sorted(i["location"].split("/")[-1].split(":")[0] for i in issues if i["rule"] == "call-site-positional-shift")
        self.assertEqual((code, shifted), (1, ["StockReservationDao.java", "invoicing.py"]))

    def test_step5_gate_blocks_on_confirmed_violations_only(self):
        code, out, _ = run_cli(ci_gate.main, "--base", "main", "--format", "json")
        vs = json.loads(out)["violations"]
        errors = {(v["rule"], v["file"].split("/")[-1]) for v in vs if v["action"] == "error"}
        self.assertEqual(code, 1)
        for expected in [("call-site-unknown-param", "OrderRepository.cs"), ("call-site-unknown-param", "orders.ts"),
                         ("call-site-positional-shift", "StockReservationDao.java"), ("call-site-positional-shift", "invoicing.py"),
                         ("reference-to-removed", "RetailDbContext.cs"), ("reference-to-removed", "models.py"),
                         ("reference-to-removed", "reports.py"), ("column-removed", "sales.sql"),
                         ("scan.missing-where-update", "V2026.12.15.1__order_api_v3.sql")]:
            self.assertIn(expected, errors)
        waived = [v for v in vs if v["action"] == "waived"]
        self.assertEqual([(v["rule"], v["subject"]) for v in waived], [("param-type-narrowed", "@Notes")])
        self.assertTrue(all(v["evidence"] == "confirmed" for v in vs if v["action"] == "error"))

    def test_step6_history_and_last_compatible_release(self):
        code, out, _ = run_cli(contract_history.main, "--repo", ".", "--format", "json")
        breaking = {(c["release"], c["object"], c["rule"], c["last_compatible"], c["introduced_by"]["author"])
                    for c in json.loads(out)["changes"] if c["level"] == "breaking"}
        self.assertIn(("v2.0", "sales.usp_CreateOrder", "param-inserted", "v1.1", "Omar Haddad"), breaking)
        self.assertIn(("v2.1", "billing.usp_GetOutstandingInvoices", "param-renamed", "v2.0", "Priya Raman"), breaking)  # via merge
        self.assertIn(("v2.2", "inventory.StockItems", "column-type-narrowed", "v2.1", "Sam Okafor"), breaking)
        self.assertIn(("feature/order-api-v3 (unreleased)", "sales.usp_GetOrderSummary", "param-removed", "v2.2", "Sara Ahmed"), breaking)

    def test_step7_plan_and_rollback(self):
        before = Path(self.tmp.name) / "before"
        archive = run_demo.subprocess.run(["git", "-C", str(self.repo), "archive", "--format=tar", "main", "database"],
                                          capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(before)
        b = before / "database"
        code, out, _ = run_cli(migration_plan.main, "plan", "database/migrations/V2026.12.15.1__order_api_v3.sql",
                               "database/procedures/sales/usp_GetOrderSummary.sql",
                               *[x for p in ("tables", "procedures") for x in ("--before", b / p)], "--format", "json")
        data = json.loads(out)
        steps = {s["summary"]: s for s in data["steps"]}
        self.assertEqual(steps["Update rows in sales.Orders"]["risk"], "HIGH")
        self.assertEqual(steps["Drop column sales.Orders.LegacyRef"]["reversible"], "no")
        proc = steps["Create or alter procedure sales.usp_GetOrderSummary"]
        self.assertEqual((proc["phase"], proc["file"]), ("contract", "usp_GetOrderSummary.sql"))
        self.assertIn("@CustomerId INT", proc["rollback_sql"])  # previous definition restored


class RegressionTests(unittest.TestCase):
    """Issues found by running the tools on the realistic demo code base."""

    def run_refs(self, files: dict, *names):
        with tempfile.TemporaryDirectory() as d:
            for rel, text in files.items():
                p = Path(d, rel)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text, encoding="utf-8")
            refs, _, _ = find_dependencies.find_references(Path(d), list(names))
            return refs

    def test_prose_and_url_strings_are_not_references(self):
        refs = self.run_refs({"a.ts": 'app.get("/api/orders/:id", h);\nconst s = "list all orders";\n',
                              "b.py": '"""Nightly job: invoice delivered orders."""\nNAME = "sales.Orders"\n'}, "sales.Orders")
        self.assertEqual([(Path(r.file).name, r.kind) for r in refs], [("b.py", "string-constant")])

    def test_dapper_parameters_built_before_the_call(self):
        cs = ('class R {\n  public async Task<int> Create(int a, string n) {\n'
              '    var p = new DynamicParameters(new { OrderId = a, Notes = n });\n'
              '    p.Add("@InvoiceId", dbType: DbType.Int32, direction: ParameterDirection.Output);\n'
              '    await db.ExecuteAsync("billing.usp_CreateInvoice", p, commandType: CommandType.StoredProcedure);\n'
              '    return p.Get<int>("@InvoiceId");\n  }\n}\n')
        r = self.run_refs({"R.cs": cs}, "billing.usp_CreateInvoice")[0]
        self.assertEqual((r.binding, r.named_args), ("named", ["@InvoiceId", "@Notes", "@OrderId"]))

    def test_pom_service_name_is_the_project_not_the_parent(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "pom.xml").write_text("<project><parent><artifactId>spring-boot-starter-parent</artifactId></parent>"
                                          "<artifactId>fulfillment-service</artifactId><dependencies><dependency>"
                                          "<artifactId>mssql-jdbc</artifactId></dependency></dependencies></project>")
            resolve = dependency_graph.service_resolver(Path(d), {})
            self.assertEqual(resolve("Dao.java"), "fulfillment-service")


if __name__ == "__main__":
    unittest.main()
