"""Unit tests for draft bounded Web source-only publication."""
import importlib.util
from datetime import datetime, timezone
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / "pdfhub-web-publisher-guard.py"
spec = importlib.util.spec_from_file_location("publisher_guard", path)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
BASE, SOURCE = "1"*40, "2"*40
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


class PublisherTests(unittest.TestCase):
    def setUp(self):
        self.env = dict(PILOT_BASE=BASE, GITHUB_SHA=SOURCE,
            PILOT_ISSUED_AT="2026-12-08T00:00:00Z",
            PILOT_EXPIRES_AT="2026-12-09T00:00:00Z",
            GITHUB_EVENT_NAME="push", GITHUB_REF="refs/heads/main",
            GITHUB_ACTOR_ID="48784420", GITHUB_ACTOR="yiwssx",
            GITHUB_TRIGGERING_ACTOR="yiwssx", GITHUB_RUN_ATTEMPT="1")
        self.event = dict(before=BASE, after=SOURCE, ref="refs/heads/main",
            forced=False, deleted=False, repository={"id":1343419944},
            sender={"id":48784420})
        self.delta = b"M\0"+guard.PATH+b"\0"
        self.parents = f"{SOURCE} {BASE}\n".encode()
        self.mode = b"100644"

    def git(self, *args):
        if args == ("rev-parse", "HEAD"):
            return SOURCE.encode()+b"\n"
        if args[0] == "rev-list":
            return self.parents
        if args[0] == "diff":
            return self.delta
        if args[0] == "ls-tree":
            return self.mode+b" blob "+b"3"*40+b"\t"+guard.PATH+b"\n"
        if args[0] == "show":
            return (b"  --radius-lg: 22px;\n" if args[1].startswith(BASE) else b"  --radius-lg: 20px;\n")
        raise AssertionError(args)

    def test_ambiguous_radius_refused(self):
        extra=b"  --radius-lg: calc(2 * 10px);\n"
        with self.assertRaises(ValueError):
            guard.validate_delta(b"  --radius-lg: 22px;\n"+extra,b"  --radius-lg: 21px;\n"+extra)

    def check(self):
        return guard.validate(self.env, self.event, self.git, NOW)

    def test_refuses_other_css_and_out_of_range_token(self):
        old = b'  --radius-lg: 22px;\n'
        for new in (old, b'  --radius-lg: 99px;\n', b'  --radius-lg: 20px;\ncolor:red;\n'):
            with self.assertRaises(ValueError):
                guard.validate_delta(old, new)

    def test_reviewed_main_conflicting_or_expired(self):
        self.env.update(PILOT_BASE="reviewed-main:"+BASE, PILOT_PR_HEAD=SOURCE)
        with self.assertRaises(ValueError):
            self.check()
        self.env.update(PILOT_PR_HEAD="",PILOT_EXPIRES_AT="2026-12-08T12:00:00Z")
        with self.assertRaises(ValueError):
            self.check()

    def test_component_enrollment_is_distinct_from_legacy(self):
        from unittest.mock import patch
        self.env["PILOT_BASE"] = "reviewed-component:"+BASE
        with patch.object(guard,"reviewed_main") as review:
            self.assertEqual(self.check(),guard.COMPONENT_SCOPE)
            review.assert_called_once_with(BASE, BASE, SOURCE,
                guard.utc(self.env["PILOT_ISSUED_AT"]), NOW, self.git, None,
                product=False, component=True)
        self.env["PILOT_PR_TREE"] = SOURCE
        with self.assertRaises(ValueError):
            self.check()

    def test_exact_pilot(self):
        self.assertEqual(self.check(), "legacy-radius")

    def test_exact_mode_keeps_legacy_owner_and_window_gates(self):
        from unittest.mock import patch
        self.env["PILOT_EXACT_SOURCE"] = SOURCE
        with patch.object(guard, "exact_projection") as projection:
            self.assertEqual(self.check(), "exact-source")
            projection.assert_called_once_with(SOURCE, BASE, SOURCE, self.git)
            projection.reset_mock()
            self.env["GITHUB_ACTOR_ID"] = "1"
            with self.assertRaises(ValueError):
                self.check()
            projection.assert_not_called()

    def test_exact_mode_does_not_fall_back_to_radius(self):
        self.env["PILOT_EXACT_SOURCE"] = "3"*40
        with self.assertRaises(ValueError):
            self.check()

    def test_refuses_wrong_actor_retry_and_expired(self):
        for key, value in (("GITHUB_ACTOR_ID","1"),("GITHUB_RUN_ATTEMPT","2"),
                ("GITHUB_TRIGGERING_ACTOR","other"),
                ("PILOT_EXPIRES_AT","2026-12-08T11:00:00Z"),
                ("PILOT_EXPIRES_AT","2027-02-01T00:00:00Z")):
            with self.subTest(key=key):
                old = self.env[key]
                self.env[key] = value
                with self.assertRaises(ValueError):
                    self.check()
                self.env[key] = old

    def test_refuses_wrong_event_and_mixed_delta(self):
        self.event["forced"] = True
        with self.assertRaises(ValueError):
            self.check()
        self.event["forced"] = False
        self.delta += b"M\0apps/api/main.py\0"
        with self.assertRaises(ValueError):
            self.check()

    def test_refuses_non_direct_parent_and_symlink(self):
        original = self.parents
        self.parents = f"{SOURCE} {BASE} {'4'*40}\n".encode()
        with self.assertRaises(ValueError):
            self.check()
        self.parents = original
        self.mode = b"120000"
        with self.assertRaises(ValueError):
            self.check()



def exercise_merge(verify, *, number, repo, repo_id, source, head, tree, inputs):
    ref = {"id":repo_id, "full_name":repo, "private":False}
    row = dict(number=number, state="closed", merged=True, draft=False,
               merge_commit_sha=source, merged_by={"id":48784420}, merged_at=inputs,
               head={"sha":head,"repo":ref}, base={"ref":"main","repo":ref})
    records = {f"/pulls/{number}": row,
               "/git/commits/"+head: {"sha":head,"tree":{"sha":tree}},
               "/git/ref/heads/main": {"object":{"sha":source}}}
    verify(records.__getitem__)
    for changes in (dict(merged=False), dict(number=number+1), dict(merge_commit_sha=head),
                    dict(merged_by={"id":77}), dict(head=dict(row["head"],sha=source)),
                    dict(base=dict(row["base"],ref="staging"))):
        bad = dict(records, **{f"/pulls/{number}":dict(row, **changes)})
        try:
            verify(bad.__getitem__)
        except ValueError:
            continue
        raise AssertionError("mismatched reviewed PR was accepted")
    for path, payload in (("/git/ref/heads/main", {"object":{"sha":head}}),
                          ("/git/commits/"+head, {"sha":head,"tree":{"sha":head}})):
        try:
            verify(dict(records, **{path:payload}).__getitem__)
        except ValueError:
            continue
        raise AssertionError("mismatched reviewed source was accepted")


class SquashProofTests(unittest.TestCase):
    def test_fixed_pdf_web_product_pr_and_actual_merge(self):
        head, tree = "c"*40, "d"*40
        env = {"PILOT_PR_HEAD":head,"PILOT_PR_TREE":tree}
        git = lambda *args: tree.encode()
        start = guard.utc("2026-12-08T00:00:00Z")
        exercise_merge(lambda api:guard.reviewed_merge(env,SOURCE,start,NOW,git,api),
                       number=430, repo="yiwssx/rcat-pdf-hub", repo_id=1343419944,
                       source=SOURCE, head=head, tree=tree, inputs="2026-12-08T11:00:00Z")
        for change in (dict(PILOT_PR_HEAD=""), dict(PILOT_PR_TREE=""), dict(PILOT_EXACT_SOURCE=SOURCE)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                guard.reviewed_merge(dict(env,**change),SOURCE,start,NOW,git,None)

    def test_main_ci_requires_both_expected_workflows_and_exact_jobs(self):
        from unittest.mock import patch
        with patch.object(guard,"required_workflow_ci",return_value=True) as proof:
            self.assertTrue(guard.required_push_ci(SOURCE,None))
            self.assertEqual({x.args[2] for x in proof.call_args_list},{411221516,374310751})
            proof.side_effect=[True,False]
            self.assertFalse(guard.required_push_ci(SOURCE,None))


    def test_publisher_requires_one_completed_web_smoke_for_ci_recovery(self):
        repo = {"id": guard.REPOSITORY_ID}
        row = dict(head_sha=SOURCE, head_branch="main", event="push", workflow_id=411221516,
                   id=1, run_attempt=1, repository=repo, head_repository=repo,
                   status="completed", conclusion="success")
        job = dict(name="ci/required", run_id=1, head_sha=SOURCE, status="completed",
                   conclusion="success", steps=[])
        def api(path):
            if "/workflows/" in path:
                return {"total_count":1, "workflow_runs":[row]}
            return {"total_count":1, "jobs":[job]}
        def prove():
            return guard.required_workflow_ci(SOURCE, api, 411221516, {"ci/required"},
                                              require_web_smoke=True)
        for result in ("skipped", "failure", None):
            job["steps"] = [{"name":guard.WEB_SMOKE, "status":"completed", "conclusion":result}]
            with self.subTest(result=result), self.assertRaises(ValueError):
                prove()
        job["steps"][0]["conclusion"] = "success"
        self.assertTrue(prove())
        job["steps"] *= 2
        with self.assertRaises(ValueError):
            prove()


class GithubRateLimitTests(unittest.TestCase):
    def simulate(self, responses):
        from unittest.mock import MagicMock
        def open_request(req, timeout):
            self.urls.append(req.full_url)
            self.assertEqual(timeout, 12)
            response = responses.pop(0)
            if isinstance(response, Exception):
                raise response
            opened = MagicMock()
            opened.__enter__.return_value.read.return_value = response
            return opened
        self.urls, self.slept = [], []
        return guard.api_reader(open_request=open_request, sleep=self.slept.append,
                                wall=lambda: 1000, monotonic=lambda: 0)

    def restricted(self, code=403, **headers):
        from urllib.error import HTTPError
        return HTTPError("https://api.github.com", code, "rate limit exceeded", headers, None)

    def test_honors_both_headers_and_retries_the_identical_request_once(self):
        api = self.simulate([self.restricted(**{"Retry-After":"4", "X-RateLimit-Remaining":"0",
                                                "X-RateLimit-Reset":"1008"}), b'{"valid":true}'])
        self.assertEqual(api("/pulls/435"), {"valid":True})
        self.assertEqual(self.slept, [9])
        self.assertEqual(self.urls, ["https://api.github.com/repos/yiwssx/rcat-pdf-hub/pulls/435"] * 2)

    def test_secondary_limit_without_headers_waits_once(self):
        api = self.simulate([self.restricted(429), self.restricted(429)])
        with self.assertRaisesRegex(RuntimeError, "bounded same-run retry"):
            api("/pulls/435")
        self.assertEqual(self.slept, [60])

    def test_refuses_long_reset_invalid_header_and_non_rate_limit(self):
        from urllib.error import HTTPError
        for err in (
            self.restricted(**{"X-RateLimit-Remaining":"0", "X-RateLimit-Reset":"1181"}),
            self.restricted(**{"Retry-After":"not seconds"}),
            HTTPError("https://api.github.com",403,"Forbidden",{},None),
        ):
            with self.subTest(error=str(err)):
                api = self.simulate([err])
                with self.assertRaises((RuntimeError,HTTPError)):
                    api("/pulls/435")
                self.assertEqual(self.slept, [])
                self.assertEqual(len(self.urls), 1)



class ReviewedMainTests(unittest.TestCase):
    def test_two_releases_bind_history_and_owner_merge(self):
        from datetime import datetime, timezone
        start = datetime(2026, 12, 1, tzinfo=timezone.utc)
        now = datetime(2026, 12, 2, tzinfo=timezone.utc)
        anchor, prior, source, head, tree = (x*40 for x in "12345")
        history = f"{prior} {anchor}\n{source} {prior}\n".encode()
        rows = b":100644 100644 "+b"6"*40+b" "+b"7"*40+b" M\0"+guard.PATH+b"\0"
        repo = dict(id=guard.REPOSITORY_ID, full_name=guard.REPOSITORY, private=False)
        pr = dict(number=71, state="closed", merged=True, draft=False,
                  merged_at="2026-12-01T03:00:00Z", merged_by={"id":48784420},
                  head=dict(sha=head,repo=repo), base=dict(ref="main",repo=repo),
                  merge_commit_sha=source)
        earlier = dict(pr,number=70,merge_commit_sha=prior,head=dict(sha="8"*40,repo=repo))
        api = {"/commits/"+prior+"/pulls?per_page=100":[earlier], "/pulls/70":earlier,
               "/git/commits/"+"8"*40:dict(sha="8"*40,tree=dict(sha=tree)),
               "/commits/"+source+"/pulls?per_page=100":[pr], "/pulls/71":pr,
               "/git/commits/"+head:dict(sha=head,tree=dict(sha=tree)),
               "/git/ref/heads/main":dict(object=dict(sha=source))}
        def check(chain=history, change=rows, product=False):
            def git(*args):
                if args[0]=="rev-list":
                    return chain
                if args[0]=="rev-parse":
                    return tree.encode()
                if args[0]=="cat-file":
                    return b"  --radius-lg: 20px;\n" if args[-1]=="6"*40 else b"  --radius-lg: 21px;\n"
                return change
            return guard.reviewed_main(anchor,prior,source,start,now,git,api.__getitem__,product=product)
        self.assertEqual(check(),2)
        changed = rows.replace(guard.PATH, b"apps/web/app/(workspace)/[id]/page.tsx")
        added = b":000000 100644 " + b"0"*40 + b" " + b"c"*40 + b" A\0apps/web/components/banner.tsx\0"
        deleted = b":100644 000000 " + b"b"*40 + b" " + b"0"*40 + b" D\0apps/web/lib/unused.ts\0"
        self.assertEqual(check(change=changed+added+deleted, product=True),2)
        with self.assertRaises(ValueError):
            check(change=changed)
        for name in (b"apps/api/app/storage.py", b"apps/web/package.json",
                     b"apps/web/app/api/session/handler.ts", b"apps/web/app/route.ts",
                     b"apps/web/lib/proxy.ts", b"apps/web/app/.secret.ts",
                     b".github/workflows/ci.yml", b"apps/web/app/Dockerfile"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                check(change=changed+rows.replace(guard.PATH,name), product=True)
        for bad in (changed+changed, added.replace(b"100644",b"120000"),
                    changed.replace(b":100644 100644",b":100644 100755"),
                    changed[:-1], deleted.replace(b"0"*40,b"a"*40)):
            with self.subTest(delta=bad), self.assertRaises(ValueError):
                check(change=bad,product=True)

        for bad in (dict(chain=history.splitlines()[1]),dict(change=rows+rows),
                    dict(chain=history.replace(anchor.encode(),head.encode()))):
            with self.assertRaises(ValueError):
                check(**bad)
        earlier["merged_by"]={"id":1}
        with self.assertRaises(ValueError):
            check()
        earlier["merged_by"]=pr["merged_by"]
        pr["merged_by"]={"id":1}
        with self.assertRaises(ValueError):
            check()


class DependencyPublicationHistoryTests(unittest.TestCase):
    def test_renewed_anchor_authenticates_only_exact_440_then_normal_radius(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        base, tool, ce, fixed, radius, live, prhead, tree, web = (c*40 for c in "123456789")
        projection = SimpleNamespace(DEPS_437=base, TOOLING_438=tool,
            DEPENDENCY_PUBLICATION_BASE=ce, WEB_437=web,
            dependency_prefix=Mock(), check_dependency_publication=Mock())
        repo = dict(id=guard.REPOSITORY_ID, full_name=guard.REPOSITORY, private=False)
        pr = dict(number=440, state="closed", merged=True, draft=False,
                  merge_commit_sha=fixed, merged_by={"id": guard.OWNER_ID},
                  merged_at="2026-12-07T09:00:00Z", head={"sha": prhead, "repo": repo},
                  base={"ref": "main", "repo": repo})
        git = {
            ("rev-list","--reverse","--parents",base+".."+radius):
                f"{tool} {base}\n{ce} {tool}\n{fixed} {ce}\n{radius} {fixed}\n".encode(),
            ("rev-parse","--verify",ce+":apps/web"): web.encode(),
            ("rev-parse","--verify",fixed+":apps/web"): web.encode(),
            ("rev-parse",fixed+"^{tree}"): tree.encode(),
        }
        api = {"/pulls/440": pr, "/git/commits/"+prhead: {"sha": prhead, "tree": {"sha": tree}},
               "/git/ref/heads/main":{"object":{"sha":live}}}
        with patch.object(guard, "_projection", return_value=projection), patch.object(guard, "_radius_edge") as delta:
            def invoke():
                guard._reviewed_anchor(radius, lambda *a: git[a], api=api.__getitem__,
                                       current=live, now=NOW)
            invoke()
            projection.check_dependency_publication.assert_called_once_with(fixed, ce, tree, unittest.mock.ANY)
            delta.assert_called_once_with(fixed, radius, unittest.mock.ANY)
            for field, invalid in (("merged_by", {"id": 1}), ("merge_commit_sha", "a"*40),
                                   ("merged_at", "2026-12-09T09:00:00Z")):
                old = pr[field]
                with self.subTest(field=field), self.assertRaises(ValueError):
                    pr[field] = invalid
                    invoke()
                pr[field] = old
            api["/git/commits/"+prhead]["tree"]["sha"] = "a"*40
            with self.assertRaises(ValueError):
                invoke()


if __name__ == "__main__":
    unittest.main()

class Exact448ReviewTests(unittest.TestCase):
    def test_exact_projection_requires_pr_448(self):
        from unittest.mock import patch
        def git(*args): return b"3"*40
        for number in (447,449):
            with patch.object(guard,"reviewed_merge") as review,self.assertRaises(ValueError):
                guard.verify_reviewed_child(SOURCE,SOURCE,NOW,NOW,git,
                    lambda _: [{"number":number,"head":{"sha":"4"*40}}],expected_number=448)
            review.assert_not_called()
        with patch.object(guard,"reviewed_merge") as review:
            guard.verify_reviewed_child(SOURCE,SOURCE,NOW,NOW,git,
                lambda _: [{"number":448,"head":{"sha":"4"*40}}],expected_number=448)
            self.assertEqual(review.call_args.kwargs["number"],448)

    def test_exact_historical_edge_checks_prior_web_push_ci(self):
        from unittest.mock import patch, Mock
        intermediate="5"*40
        def git(*args):
            if args[0]=="rev-list":
                return f"{intermediate} {BASE}\n{SOURCE} {intermediate}\n".encode()
            return args[1][:40].encode()
        scope=Mock();scope.EXACT_448=frozenset({"exact-reviewed-web-pr-448"})
        scope.component_lineage_edge.side_effect=[scope.EXACT_448,frozenset({"ordinary"})]
        with patch.object(guard,"component_scope_module",return_value=scope), \
             patch.object(guard,"verify_reviewed_child") as review, \
             patch.object(guard,"verify_exact_448_anchor"), \
             patch.object(guard,"required_push_ci",return_value=False) as ci, self.assertRaises(ValueError):
            guard.reviewed_main(BASE,intermediate,SOURCE,NOW,NOW,git,None,component=True)
        self.assertEqual(review.call_args.kwargs["expected_number"],448)
        ci.assert_called_once_with(intermediate,None,require_web_smoke=True)

    def test_exact_448_requires_separately_enrolled_tooling_anchor(self):
        anchor="6"*40
        paths=sorted(guard.EXACT_448_TOOLING_PATHS)
        valid=b"".join(b":100644 100644 "+b"3"*40+b" "+b"4"*40+b" M\0"+path+b"\0" for path in paths)
        def git(*args):
            if args[0]=="rev-list":
                return (anchor+" "+guard.EXACT_448_PRE_TOOLING).encode()
            return valid
        guard.verify_exact_448_anchor(anchor,git)
        with self.assertRaises(ValueError):
            guard.verify_exact_448_anchor(guard.EXACT_448_PRE_TOOLING,git)
        for changed in (valid+b":100644 100644 "+b"3"*40+b" "+b"4"*40+b" M\0apps/web/package.json\0",
                        valid.replace(b"100644 100644",b"100644 100755",1),
                        valid.replace(paths[0],b"scripts/unreviewed.py",1)):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                guard.verify_exact_448_anchor(anchor,lambda *a: git(*a) if a[0]=="rev-list" else changed)
