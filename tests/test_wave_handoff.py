"""Archive relocation must reject tampering and unsafe destinations."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SPEC=importlib.util.spec_from_file_location('wave_portable',Path(__file__).resolve().parents[1]/'research/wave/portable.py')
wave=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(wave)

class WaveHandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        (self.root/'objects').mkdir();p=self.root/'data';p.write_bytes(b'original evidence')
        self.digest=wave.sha(p);p.rename(self.root/'objects'/self.digest)
        self.row=dict(logical_path='dev/reports/study/result.json',sha256=self.digest,bytes=17)
        self.save([self.row])
    def tearDown(self):self.temp.cleanup()
    def save(self,rows):wave.write(self.root/'manifest.json',dict(files=rows))
    def test_complete_object(self):self.assertEqual(len(wave.verify(self.root)['files']),1)
    def test_same_size_tampering(self):
        (self.root/'objects'/self.digest).write_bytes(b'modified evidence')
        with self.assertRaisesRegex(ValueError,'Checksum'):wave.verify(self.root)
    def test_missing_object(self):
        (self.root/'objects'/self.digest).unlink()
        with self.assertRaisesRegex(ValueError,'Missing'):wave.verify(self.root)
    def test_duplicate_destination(self):
        self.save([self.row,self.row])
        with self.assertRaisesRegex(ValueError,'Duplicate'):wave.verify(self.root)
    def test_traversal_and_windows_paths(self):
        for value in ('dev/../escape','C:/escape','/absolute','dev\\escape','unknown/file'):
            with self.subTest(value=value),self.assertRaises(ValueError):wave.safe_relative(value)
    def test_bad_digest(self):
        self.row['sha256']='../escape';self.save([self.row])
        with self.assertRaisesRegex(ValueError,'digest'):wave.verify(self.root)
    def test_deep_original_path_is_shortened(self):
        row=dict(logical_path='main/reports/'+('job-id/'*40)+'candidate.glb',sha256='a'*64)
        target=wave.working_path(Path('workspace'),row)
        self.assertEqual(target,Path('workspace/imports/main')/('a'*64+'.glb'))
    def test_dev_study_layout_is_preserved(self):
        self.assertEqual(wave.working_path(Path('workspace'),self.row),Path('workspace/reports/study/result.json'))

if __name__=='__main__':unittest.main()
