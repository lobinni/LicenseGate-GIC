"""Direct tests for contracts/license_gate.py.

Run from the repository root:

    python3 -m unittest discover -s tests -v

Standard library only. The GenVM, the web and the LLM are mocked at the
boundary by tests/genlayer_stub.py with a scripted judge per fixture, so the
state machine, the custom validator and the error classification are tested
deterministically. A scripted judge is not evidence about a live model; that
is what a Studionet run is for.
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import genlayer_stub as stub

stub.install()

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "contracts"))

import license_gate  # noqa: E402
from license_gate import LicenseGate, USE_CASES, OBLIGATIONS, VERDICTS  # noqa: E402

FIXTURES = os.path.join(ROOT, "samples", "fixtures")

MIT_URL = "https://fixtures.local/mit.txt"
CC0_URL = "https://fixtures.local/cc0.txt"
GPL_URL = "https://fixtures.local/gpl-3.0.txt"
NC_URL = "https://fixtures.local/cc-by-nc-4.0.txt"


def fixture(name: str) -> str:
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as handle:
        return handle.read()


def entry(verdict, obligations, quote, reason="the operative clause decides", matches=True):
    return {
        "verdict": verdict,
        "obligations": list(obligations),
        "quote": quote,
        "reason": reason,
        "declared_matches": matches,
    }


def response(*entries):
    return {str(i): e for i, e in enumerate(entries)}


class LicenseGateTestCase(unittest.TestCase):
    def setUp(self):
        stub.RUNTIME.reset()
        stub.set_sender("0xAAA")
        self.rt = stub.RUNTIME
        self.gate = LicenseGate()
        self.rt.serve(MIT_URL, fixture("mit.txt"))
        self.rt.serve(CC0_URL, fixture("cc0-1.0.txt"))
        self.rt.serve(GPL_URL, fixture("gpl-3.0-excerpt.txt"))
        self.rt.serve(NC_URL, fixture("cc-by-nc-4.0-excerpt.txt"))

    def queue(self, *entries):
        """Queue the same response for the leader and for the validator."""
        resp = response(*entries)
        self.rt.judge(resp, resp)

    def open_project(self, use_case="CLOSED_SOURCE_SALE", name="Desktop app"):
        return self.gate.create_engagement(name, use_case)

    def add(self, gid, name, url, spdx):
        self.gate.add_dependency(gid, name, url, spdx)

    # ---------- lifecycle and validation ---------------------------------

    def test_create_engagement_assigns_ids_and_records_history(self):
        first = self.gate.create_engagement("A", "INTERNAL_TOOLING")
        self.rt.judge()
        stub.set_sender("0xBBB")
        second = self.gate.create_engagement("B", "HOSTED_SAAS")
        self.assertEqual((first, second), ("0", "1"))
        self.assertEqual(self.gate.engagement_count(), "2")
        self.assertEqual(self.gate.history_count(), "2")
        record = json.loads(self.gate.get_engagement(first))
        self.assertEqual(record["status"], "DRAFT")
        self.assertEqual(record["attestation"], "NONE")
        self.assertEqual(record["owner"], "0xAAA")
        event = json.loads(self.gate.get_history("1"))
        self.assertEqual(event["type"], "ENGAGEMENT_CREATED")
        self.assertEqual(event["seq"], 1)

    def test_create_engagement_rejects_empty_name_and_unknown_use_case(self):
        with self.assertRaises(stub.UserError) as ctx:
            self.gate.create_engagement("   ", "INTERNAL_TOOLING")
        self.assertIn("[EXPECTED]", ctx.exception.message)
        with self.assertRaises(stub.UserError) as ctx:
            self.gate.create_engagement("A", "SOME_ROUGH_IDEA")
        self.assertIn("unknown use case", ctx.exception.message)
        self.assertEqual(self.gate.engagement_count(), "0")

    def test_every_use_case_has_a_written_definition(self):
        self.assertEqual(len(USE_CASES), 5)
        for key, definition in USE_CASES.items():
            self.assertGreater(len(definition), 80, key)
            self.assertNotIn("sort of", definition)

    def test_owner_only_writes(self):
        gid = self.open_project()
        self.add(gid, "parser", MIT_URL, "MIT")
        stub.set_sender("0xATTACKER")
        for call in (
            lambda: self.add(gid, "other", CC0_URL, "CC0-1.0"),
            lambda: self.gate.remove_dependency(gid, "parser"),
            lambda: self.gate.import_manifest(gid, '{"dependencies": []}'),
            lambda: self.gate.attest(gid),
            lambda: self.gate.revoke(gid),
        ):
            with self.assertRaises(stub.UserError) as ctx:
                call()
            self.assertIn("only the operator", ctx.exception.message)

    def test_add_dependency_rules(self):
        gid = self.open_project()
        with self.assertRaises(stub.UserError) as ctx:
            self.add(gid, "parser", "http://insecure.local/mit.txt", "MIT")
        self.assertIn("must be https", ctx.exception.message)
        self.add(gid, "parser", MIT_URL, "MIT")
        with self.assertRaises(stub.UserError) as ctx:
            self.add(gid, "Parser", MIT_URL, "MIT")
        self.assertIn("already registered", ctx.exception.message)
        for i in range(license_gate.MAX_DEPENDENCIES - 1):
            self.add(gid, "dep-%d" % i, MIT_URL, "MIT")
        with self.assertRaises(stub.UserError) as ctx:
            self.add(gid, "one-too-many", MIT_URL, "MIT")
        self.assertIn("at most", ctx.exception.message)

    def test_unknown_engagement_reads_as_empty(self):
        self.assertFalse(self.gate.is_compliant("404"))
        self.assertEqual(self.gate.get_verdict("404"), "")
        self.assertEqual(self.gate.get_obligations("404"), "[]")
        self.assertEqual(self.gate.get_engagement("404"), "")
        self.assertEqual(self.gate.get_evidence("404", "0"), "")
        with self.assertRaises(stub.UserError) as ctx:
            self.gate.assess("404")
        self.assertIn("unknown engagement", ctx.exception.message)

    # ---------- manifest import -----------------------------------------

    def test_import_manifest_validates_and_returns_count(self):
        gid = self.open_project()
        manifest = json.dumps(
            {
                "source": "composer.lock",
                "dependencies": [
                    {"name": "psr/log", "license_url": MIT_URL, "declared_spdx": "MIT"},
                    {"name": "tcpdf", "license_url": GPL_URL, "declared_spdx": "LGPL-3.0-only"},
                ],
            }
        )
        self.assertEqual(self.gate.import_manifest(gid, manifest), "2")
        record = json.loads(self.gate.get_engagement(gid))
        self.assertEqual([d["name"] for d in record["dependencies"]], ["psr/log", "tcpdf"])
        self.assertEqual(record["dependencies"][1]["declared_spdx"], "LGPL-3.0-only")
        event = json.loads(self.gate.get_history("1"))
        self.assertEqual(event["type"], "MANIFEST_IMPORTED")
        self.assertEqual(event["count"], 2)
        self.assertEqual(event["source"], "composer.lock")

    def test_import_manifest_rejects_bad_payloads(self):
        gid = self.open_project()
        cases = [
            ("not json", "[EXPECTED] manifest is not JSON"),
            ("[]", "must be a JSON object"),
            ("{}", "needs a dependencies array"),
            (
                json.dumps({"dependencies": [{"name": "a", "license_url": "ftp://x"}]}),
                "must be https",
            ),
            (
                json.dumps(
                    {
                        "dependencies": [
                            {"name": "a", "license_url": MIT_URL},
                            {"name": "a", "license_url": CC0_URL},
                        ]
                    }
                ),
                "duplicate dependency",
            ),
            (
                json.dumps(
                    {
                        "dependencies": [
                            {"name": "d%d" % i, "license_url": MIT_URL}
                            for i in range(license_gate.MAX_MANIFEST_ITEMS + 1)
                        ]
                    }
                ),
                "more than",
            ),
        ]
        for payload, needle in cases:
            with self.assertRaises(stub.UserError) as ctx:
                self.gate.import_manifest(gid, payload)
            self.assertIn(needle, ctx.exception.message, payload)
        record = json.loads(self.gate.get_engagement(gid))
        self.assertEqual(record["dependencies"], [])

    # ---------- assessment ------------------------------------------------

    def test_assess_without_dependencies_is_rejected(self):
        gid = self.open_project()
        with self.assertRaises(stub.UserError) as ctx:
            self.gate.assess(gid)
        self.assertIn("no dependencies", ctx.exception.message)

    def test_permissive_stack_is_conditional_until_attested(self):
        gid = self.open_project()
        self.add(gid, "parser-lib", MIT_URL, "MIT")
        self.add(gid, "icon-set", CC0_URL, "CC0-1.0")
        self.assertFalse(self.gate.is_compliant(gid))

        mit_quote = "Permission is hereby granted, free of charge, to any person obtaining a copy"
        cc0_quote = "You can copy, modify, distribute and perform the work, even for commercial purposes"
        self.queue(
            entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], mit_quote, "notices must travel"),
            entry("COMPATIBLE", [], cc0_quote, "waiver covers the defined use"),
        )
        result = json.loads(self.gate.assess(gid))
        self.assertEqual(result["overall"], "CONDITIONAL")
        self.assertEqual(
            result["assessment"]["parser-lib"]["verdict"], "CONDITIONAL"
        )
        self.assertEqual(result["assessment"]["parser-lib"]["obligations"], ["ATTRIBUTION_NOTICE"])
        self.assertEqual(result["assessment"]["icon-set"]["obligations"], [])
        self.assertTrue(result["assessment"]["parser-lib"]["text_fp"].isalnum())

        record = json.loads(self.gate.get_engagement(gid))
        self.assertEqual(record["status"], "ASSESSED")
        self.assertEqual(record["attestation"], "NONE")
        self.assertEqual(record["assessments"], 1)
        self.assertTrue(record["fingerprint"])

        # Not compliant until the operator attests.
        self.assertFalse(self.gate.is_compliant(gid))
        with self.assertRaises(stub.UserError):
            self.gate.revoke(gid)
        self.gate.attest(gid)
        self.assertTrue(self.gate.is_compliant(gid))
        self.assertEqual(self.gate.get_verdict(gid), "CONDITIONAL")
        self.assertEqual(self.gate.get_obligations(gid), '["ATTRIBUTION_NOTICE"]')

        # Attesting twice is refused; a fresh assessment needs a fresh attestation.
        with self.assertRaises(stub.UserError) as ctx:
            self.gate.attest(gid)
        self.assertIn("already attested", ctx.exception.message)

        self.queue(
            entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], mit_quote),
            entry("COMPATIBLE", [], cc0_quote),
        )
        self.gate.assess(gid)
        record = json.loads(self.gate.get_engagement(gid))
        self.assertEqual(record["attestation"], "NONE")
        self.assertEqual(record["assessments"], 2)
        self.assertFalse(self.gate.is_compliant(gid))

    def test_copyleft_blocker_blocks_the_composition(self):
        gid = self.open_project()
        self.add(gid, "parser-lib", MIT_URL, "MIT")
        self.add(gid, "render-engine", GPL_URL, "GPL-3.0-only")
        gpl_quote = "You must license the entire work, as a whole, under this License"
        self.queue(
            entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], "Permission is hereby granted, free of charge"),
            entry("BLOCKED", ["SOURCE_DISCLOSURE", "SAME_LICENSE"], gpl_quote),
        )
        result = json.loads(self.gate.assess(gid))
        self.assertEqual(result["overall"], "BLOCKED")
        self.assertEqual(
            result["assessment"]["render-engine"]["obligations"],
            ["SOURCE_DISCLOSURE", "SAME_LICENSE"],
        )
        with self.assertRaises(stub.UserError) as ctx:
            self.gate.attest(gid)
        self.assertIn("CONDITIONAL", ctx.exception.message)
        self.assertFalse(self.gate.is_compliant(gid))
        # Obligations still report the union so an auditor can read them.
        self.assertEqual(
            json.loads(self.gate.get_obligations(gid)),
            ["ATTRIBUTION_NOTICE", "SOURCE_DISCLOSURE", "SAME_LICENSE"],
        )

    def test_noncommercial_use_is_blocked_in_a_commercial_use_case(self):
        gid = self.open_project()
        self.add(gid, "icon-set", NC_URL, "CC-BY-NC-4.0")
        nc_quote = "You may not exercise any of the Licensed Rights for commercial purposes"
        self.queue(entry("BLOCKED", ["NONCOMMERCIAL_ONLY"], nc_quote))
        result = json.loads(self.gate.assess(gid))
        self.assertEqual(result["overall"], "BLOCKED")
        self.assertFalse(self.gate.is_compliant(gid))

        # The same component, same text, in a non-commercial release: allowed.
        free = self.open_project("FREE_NONCOMMERCIAL_RELEASE", "Icon pack")
        self.add(free, "icon-set", NC_URL, "CC-BY-NC-4.0")
        self.queue(
            entry(
                "CONDITIONAL",
                ["ATTRIBUTION_NOTICE", "NONCOMMERCIAL_ONLY"],
                nc_quote,
                "attribution still required",
            )
        )
        result = json.loads(self.gate.assess(free))
        self.assertEqual(result["overall"], "CONDITIONAL")
        self.gate.attest(free)
        self.assertTrue(self.gate.is_compliant(free))

    def test_evidence_is_readable_per_dependency(self):
        gid = self.open_project()
        self.add(gid, "parser-lib", MIT_URL, "MIT")
        self.add(gid, "icon-set", CC0_URL, "CC0-1.0")
        self.queue(
            entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], "Permission is hereby granted, free of charge"),
            entry("COMPATIBLE", [], "You can copy, modify, distribute and perform the work"),
        )
        self.gate.assess(gid)
        first = json.loads(self.gate.get_evidence(gid, "0"))
        self.assertEqual(first["dependency"], "parser-lib")
        self.assertEqual(first["declared_spdx"], "MIT")
        self.assertEqual(first["index"], 0)
        self.assertIn("Permission is hereby granted", first["quote"])
        self.assertTrue(first["text_fp"])
        self.assertEqual(self.gate.get_evidence(gid, "7"), "")
        self.assertEqual(self.gate.get_evidence(gid, "-1"), "")

    # ---------- consensus behaviour ---------------------------------------

    def test_validator_rejecting_a_verdict_it_did_not_reach(self):
        gid = self.open_project()
        self.add(gid, "parser-lib", MIT_URL, "MIT")
        mit_quote = "Permission is hereby granted, free of charge"
        # Leader says CONDITIONAL, the validator's own judgement says BLOCKED.
        self.rt.judge(
            response(entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], mit_quote)),
            response(entry("BLOCKED", ["ATTRIBUTION_NOTICE"], mit_quote)),
        )
        with self.assertRaises(stub.ConsensusFailure):
            self.gate.assess(gid)
        record = json.loads(self.gate.get_engagement(gid))
        self.assertEqual(record["status"], "DRAFT")
        self.assertEqual(record["assessments"], 0)
        self.assertEqual(self.gate.history_count(), "2")  # created + dependency added

    def test_validator_rejects_an_invented_clause(self):
        gid = self.open_project()
        self.add(gid, "parser-lib", MIT_URL, "MIT")
        invented = response(
            entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], "this licence grants everything")
        )
        # Leader quote is invented: _judge raises before proposing anything,
        # and the validator reaching a different conclusion never agrees.
        self.rt.judge(invented, invented)
        with self.assertRaises(stub.ConsensusFailure):
            self.gate.assess(gid)
        self.assertEqual(json.loads(self.gate.get_engagement(gid))["status"], "DRAFT")

    def test_validator_rejects_a_mismatched_declared_flag(self):
        gid = self.open_project()
        self.add(gid, "parser-lib", MIT_URL, "NOASSERTION")
        quote = "Permission is hereby granted, free of charge"
        self.rt.judge(
            response(entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], quote, matches=False)),
            response(entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], quote, matches=True)),
        )
        with self.assertRaises(stub.ConsensusFailure):
            self.gate.assess(gid)

    def test_reasons_may_differ_when_the_decision_matches(self):
        gid = self.open_project()
        self.add(gid, "parser-lib", MIT_URL, "MIT")
        quote = "Permission is hereby granted, free of charge"
        self.rt.judge(
            response(entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], quote, "notices travel with copies")),
            response(entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], quote, "keep the copyright line")),
        )
        result = json.loads(self.gate.assess(gid))
        self.assertEqual(result["overall"], "CONDITIONAL")
        self.assertEqual(result["assessment"]["parser-lib"]["reason"], "notices travel with copies")

    def test_unknown_enum_from_the_leader_never_agrees(self):
        gid = self.open_project()
        self.add(gid, "parser-lib", MIT_URL, "MIT")
        quote = "Permission is hereby granted, free of charge"
        self.rt.judge(
            response(entry("PERMISSIVE", ["ATTRIBUTION_NOTICE"], quote)),
            response(entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], quote)),
        )
        with self.assertRaises(stub.ConsensusFailure):
            self.gate.assess(gid)

    def test_missing_obligations_on_a_conditional_never_agree(self):
        gid = self.open_project()
        self.add(gid, "parser-lib", MIT_URL, "MIT")
        quote = "Permission is hereby granted, free of charge"
        self.rt.judge(
            response(entry("CONDITIONAL", [], quote)),
            response(entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], quote)),
        )
        with self.assertRaises(stub.ConsensusFailure):
            self.gate.assess(gid)

    # ---------- error classification ---------------------------------------

    def test_http_404_is_external_and_agrees_exactly(self):
        gid = self.open_project()
        self.add(gid, "parser-lib", "https://fixtures.local/missing.txt", "MIT")
        with self.assertRaises(stub.UserError) as ctx:
            self.gate.assess(gid)
        self.assertTrue(ctx.exception.message.startswith("[EXTERNAL]"))
        self.assertIn("404", ctx.exception.message)
        record = json.loads(self.gate.get_engagement(gid))
        self.assertEqual(record["status"], "DRAFT")
        self.assertEqual(self.gate.history_count(), "2")  # created + dependency added

    def test_http_503_is_transient_and_may_agree(self):
        gid = self.open_project()
        self.rt.serve("https://fixtures.local/flaky.txt", "up", status=503)
        self.add(gid, "parser-lib", "https://fixtures.local/flaky.txt", "MIT")
        with self.assertRaises(stub.UserError) as ctx:
            self.gate.assess(gid)
        self.assertTrue(ctx.exception.message.startswith("[TRANSIENT]"))

    def test_leader_garbage_is_rejected_even_when_the_validator_recovers(self):
        gid = self.open_project()
        self.add(gid, "parser-lib", MIT_URL, "MIT")
        quote = "Permission is hereby granted, free of charge"
        # Leader returns a JSON array; the validator would have judged fine.
        self.rt.judge(
            ["not", "an", "object"],
            response(entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], quote)),
        )
        with self.assertRaises(stub.ConsensusFailure):
            self.gate.assess(gid)
        self.assertEqual(json.loads(self.gate.get_engagement(gid))["status"], "DRAFT")

    def test_the_prompt_declares_the_texts_untrusted(self):
        gid = self.open_project()
        self.add(gid, "parser-lib", MIT_URL, "MIT")
        self.queue(entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], "Permission is hereby granted, free of charge"))
        self.gate.assess(gid)
        prompt = self.rt.prompts[0]
        self.assertIn("UNTRUSTED DATA", prompt)
        self.assertIn("CLOSED_SOURCE_SALE", prompt)
        self.assertIn("declared_matches", prompt)
        self.assertIn("Permission is hereby granted", prompt)

    # ---------- invalidation, revocation, gate ------------------------------

    def test_changing_the_manifest_invalidates_the_gate(self):
        gid = self.open_project()
        self.add(gid, "parser-lib", MIT_URL, "MIT")
        self.queue(entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], "Permission is hereby granted, free of charge"))
        self.gate.assess(gid)
        self.gate.attest(gid)
        self.assertTrue(self.gate.is_compliant(gid))

        self.add(gid, "render-engine", GPL_URL, "GPL-3.0-only")
        record = json.loads(self.gate.get_engagement(gid))
        self.assertEqual(record["status"], "DRAFT")
        self.assertEqual(record["attestation"], "NONE")
        self.assertEqual(record["overall"], "")
        self.assertFalse(self.gate.is_compliant(gid))
        # The old verdict survives in the audit trail only.
        events = [
            json.loads(self.gate.get_history(str(i)))
            for i in range(int(self.gate.history_count()))
        ]
        self.assertTrue(any(e["type"] == "ASSESSED" for e in events))
        self.assertTrue(any(e["type"] == "DEPENDENCY_ADDED" for e in events))

        self.gate.remove_dependency(gid, "render-engine")
        self.assertFalse(self.gate.is_compliant(gid))  # still needs a fresh run
        self.queue(entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], "Permission is hereby granted, free of charge"))
        self.gate.assess(gid)
        self.assertFalse(self.gate.is_compliant(gid))
        self.gate.attest(gid)
        self.assertTrue(self.gate.is_compliant(gid))

    def test_revoking_an_attestation_closes_the_gate(self):
        gid = self.open_project()
        self.add(gid, "parser-lib", MIT_URL, "MIT")
        self.queue(entry("CONDITIONAL", ["ATTRIBUTION_NOTICE"], "Permission is hereby granted, free of charge"))
        self.gate.assess(gid)
        self.gate.attest(gid)
        self.assertTrue(self.gate.is_compliant(gid))
        self.gate.revoke(gid)
        self.assertFalse(self.gate.is_compliant(gid))
        record = json.loads(self.gate.get_engagement(gid))
        self.assertEqual(record["attestation"], "REVOKED")
        self.assertEqual(record["revocations"], 1)
        with self.assertRaises(stub.UserError) as ctx:
            self.gate.revoke(gid)
        self.assertIn("nothing is attested", ctx.exception.message)

    def test_a_tampered_record_never_reads_compliant(self):
        gid = self.open_project()
        self.add(gid, "parser-lib", MIT_URL, "MIT")
        self.queue(entry("COMPATIBLE", [], "Permission is hereby granted, free of charge"))
        self.gate.assess(gid)
        self.assertTrue(self.gate.is_compliant(gid))

        # Simulate storage drift: a dependency appears without invalidation.
        record = json.loads(self.gate.get_engagement(gid))
        record["dependencies"].append(
            {"name": "sneaky", "license_url": GPL_URL, "declared_spdx": "GPL-3.0-only"}
        )
        self.gate.engagements[gid] = json.dumps(record, sort_keys=True)
        self.assertFalse(self.gate.is_compliant(gid))

    # ---------- deterministic composition and helpers ------------------------

    def test_overall_composition_is_deterministic(self):
        def overall(verdicts):
            return license_gate._overall({str(i): {"verdict": v} for i, v in enumerate(verdicts)})

        self.assertEqual(overall(["COMPATIBLE", "COMPATIBLE"]), "COMPATIBLE")
        self.assertEqual(overall(["COMPATIBLE", "CONDITIONAL"]), "CONDITIONAL")
        self.assertEqual(overall(["CONDITIONAL", "COMPATIBLE"]), "CONDITIONAL")
        self.assertEqual(overall(["CONDITIONAL", "BLOCKED", "COMPATIBLE"]), "BLOCKED")
        self.assertEqual(overall(["BLOCKED", "BLOCKED"]), "BLOCKED")

    def test_verdicts_and_obligations_are_fixed_enums(self):
        self.assertEqual(
            VERDICTS, ("COMPATIBLE", "CONDITIONAL", "BLOCKED")
        )
        self.assertEqual(
            OBLIGATIONS,
            (
                "ATTRIBUTION_NOTICE",
                "STATE_CHANGES",
                "SOURCE_DISCLOSURE",
                "SAME_LICENSE",
                "NONCOMMERCIAL_ONLY",
            ),
        )

    def test_normalize_strips_markup_and_collapses_whitespace(self):
        raw = "<html>\n <body><p>  Permission   is hereby \n granted </p><script>x()</script></body></html>"
        self.assertEqual(
            license_gate._normalize(raw), "Permission is hereby granted"
        )
        self.assertEqual(license_gate._normalize("a &amp; b&nbsp;c"), "a & b c")

    def test_fingerprint_tracks_the_text_and_the_composition(self):
        a = license_gate._fingerprint("same text")
        b = license_gate._fingerprint("same text")
        c = license_gate._fingerprint("other text")
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertEqual(len(a), 16)
        deps = [{"name": "a", "license_url": MIT_URL, "declared_spdx": "MIT"}]
        same = license_gate._composition_fingerprint(list(deps))
        changed = license_gate._composition_fingerprint(
            [dict(deps[0], license_url=CC0_URL)]
        )
        self.assertEqual(same, license_gate._composition_fingerprint(deps))
        self.assertNotEqual(same, changed)

    def test_history_is_append_only_and_bounds_checked(self):
        gid = self.open_project()
        self.add(gid, "parser-lib", MIT_URL, "MIT")
        self.queue(entry("COMPATIBLE", [], "Permission is hereby granted, free of charge"))
        self.gate.assess(gid)
        count = int(self.gate.history_count())
        types = [json.loads(self.gate.get_history(str(i)))["type"] for i in range(count)]
        self.assertEqual(
            types, ["ENGAGEMENT_CREATED", "DEPENDENCY_ADDED", "ASSESSED"]
        )
        self.assertEqual(self.gate.get_history(str(count)), "")
        self.assertEqual(self.gate.get_history("-1"), "")


if __name__ == "__main__":
    unittest.main()
