"""Transport tests for the native Works proof; no fixture redistribution."""
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

spec = spec_from_file_location(
    "works_corpus", Path(__file__).resolve().parents[1] / "prepare-t34-works-corpus.py"
)
assert spec and spec.loader
prepare = module_from_spec(spec)
spec.loader.exec_module(prepare)


class PrepareWorksCorpusTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.directory = Path(workspace.name)
        self.raw = self.directory / "upstream.zip"
        self.out = self.directory / "selected.zip"
        self.source = b"test fixture bytes, not a real Works document".replace(
            b" ", b"-"
        )
        self.selected = "wps/known.wps"
        with ZipFile(self.raw, "w") as archive:
            archive.writestr(self.selected, self.source)
            archive.writestr("wps/unapproved.wps", b"Unapproved input is never selected")

    def prepare(self, expected=None):
        source_digest = hashlib.sha256(self.raw.read_bytes()).hexdigest()
        expected = expected or hashlib.sha256(self.source).hexdigest()
        with patch.object(prepare, "SOURCE_SHA", source_digest), patch.object(
            prepare, "ACCEPTED", ((self.selected, expected),)
        ), patch.object(prepare, "OUTPUT_SHA", self.output_digest()):
            prepare.prepare(self.raw, self.out)

    def output_digest(self):
        from io import BytesIO
        out = BytesIO()
        with ZipFile(out, "w") as archive:
            info = ZipInfo("works-original-01.wps")
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, self.source)
        return hashlib.sha256(out.getvalue()).hexdigest()

    def test_only_selected_content_is_repacked_reproducibly(self):
        self.prepare()
        with ZipFile(self.out) as archive:
            self.assertEqual(archive.namelist(), ["works-original-01.wps"])
            self.assertEqual(archive.read("works-original-01.wps"), self.source)

    def test_unknown_outer_archive_is_rejected_before_output(self):
        with self.assertRaisesRegex(ValueError, "upstream archive SHA-256"):
            prepare.prepare(self.raw, self.out)
        self.assertFalse(self.out.exists())

    def test_changed_member_is_rejected_before_output(self):
        with self.assertRaisesRegex(ValueError, "Approved Works member SHA-256"):
            self.prepare("0" * 64)
        self.assertFalse(self.out.exists())

    def test_symlink_is_rejected_before_output(self):
        link = ZipInfo(self.selected)
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        with ZipFile(self.raw, "w") as archive:
            archive.writestr(link, self.source)
        with self.assertRaisesRegex(ValueError, "Approved Works member metadata"):
            self.prepare()
        self.assertFalse(self.out.exists())
