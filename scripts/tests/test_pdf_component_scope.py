import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pdf_component_scope import category, verify_component_git_trees, component_lineage_edge


class ComponentScopeTests(unittest.TestCase):
    def test_ordinary_components(self):
        for lane,path,kind in (
            ("api","apps/api/app/services/pdf_rotate.py","runtime"),
            ("api","apps/api/tests/test_pdf_rotate.py","test"),
            ("web","apps/web/app/(workspace)/page.tsx","runtime"),
            ("web","apps/web/public/icons/logo.svg","runtime"),
            ("web","apps/web/app/fonts/thai.woff2","runtime"),
            ("web","apps/web/tests/e2e/merge.spec.ts","test"),
        ):
            with self.subTest(path=path):
                self.assertEqual(category(path,lane),kind)

    def test_sensitive_and_control_paths_refused(self):
        for lane,path in (
            ("api","apps/api/app/services/auth.py"),
            ("api","apps/api/app/services/permissions/check.py"),
            ("api","apps/api/app/routers/pdf.py"),
            ("api","apps/api/app/services/database.py"),
            ("api","apps/api/requirements.lock"),
            ("web","apps/web/app/api/pdf/page.tsx"),
            ("web","apps/web/app/admin/page.tsx"),
            ("web","apps/web/lib/auth.ts"),
            ("web","apps/web/app/route.ts"),
            ("web","apps/web/app/.hidden/page.tsx"),
            ("web","apps/web/package.json"),
            ("web","scripts/publisher.py"),
        ):
            with self.subTest(path=path),self.assertRaises(ValueError):
                category(path,lane)

    def test_exact_tree_added_modified_removed_and_mode_change(self):
        old,new,apps1,apps2,web1,web2,app1,app2 = (str(i)*40 for i in range(1,9))
        def tree(x): return (("040000","tree"),x)
        def blob(x,mode="100644"): return ((mode,"blob"),x*40)
        entries={
            old:{"apps":tree(apps1)},new:{"apps":tree(apps2)},
            apps1:{"web":tree(web1)},apps2:{"web":tree(web2)},
            web1:{"app":tree(app1)},web2:{"app":tree(app2)},
            app1:{"page.tsx":blob("a"),"old.css":blob("b")},
            app2:{"page.tsx":blob("c"),"new.css":blob("d")},
        }
        check=lambda:verify_component_git_trees(old,new,entries.__getitem__,"web")
        self.assertEqual(check(),{"apps/web/app/page.tsx","apps/web/app/old.css","apps/web/app/new.css"})
        self.assertEqual(component_lineage_edge(old,new,entries.__getitem__,"api",latest=False),check())
        with self.assertRaises(ValueError):
            component_lineage_edge(old,new,entries.__getitem__,"api",latest=True)
        entries[app2]["new.css"]=blob("d","100755")
        with self.assertRaises(ValueError): check()
        entries[app2]["new.css"]=blob("d")
        entries[apps2]["api"]=tree(app1)
        with self.assertRaises(ValueError): check()

    def test_exact_448_is_web_only_and_ordinary_scope_stays_closed(self):
        from unittest.mock import patch
        import pdf_component_scope as m
        a,b="1"*40,"2"*40
        def tree(s): return (("040000","tree"),s)
        old={"apps":tree(m._448_OLD_APPS),"docs":tree(m._448_OLD_DOCS),"scripts":tree("3"*40)}
        new={"apps":tree(m._448_NEW_APPS),"docs":tree(m._448_NEW_DOCS),"scripts":tree("3"*40)}
        rows={a:old,b:new}
        self.assertEqual(m.exact_448_projection(a,b,rows.__getitem__),m.EXACT_448)
        with patch.object(m,"verify_component_git_trees",side_effect=ValueError("ordinary refusal")):
            with self.assertRaises(ValueError):
                m.component_lineage_edge(a,b,rows.__getitem__,"web",latest=True)
            self.assertEqual(m.component_lineage_edge(a,b,rows.__getitem__,"web",latest=True,exact_revision=True),m.EXACT_448)
            self.assertEqual(m.component_lineage_edge(a,b,rows.__getitem__,"api",latest=False,exact_revision=True),m.EXACT_448)
            with self.assertRaises(ValueError):
                m.component_lineage_edge(a,b,rows.__getitem__,"api",latest=True,exact_revision=True)
            for name,value in (("apps",tree("4"*40)),("docs",tree("4"*40)),("scripts",tree("4"*40)),
                               ("extra",tree("4"*40)),("apps",(("100644","blob"),m._448_NEW_APPS))):
                with self.subTest(name=name,value=value):
                    rows[b]=new|{name:value}
                    with self.assertRaises(ValueError):
                        m.component_lineage_edge(a,b,rows.__getitem__,"web",latest=True,exact_revision=True)
