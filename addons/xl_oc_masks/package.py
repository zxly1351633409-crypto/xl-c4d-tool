"""Pack the two versioned add-on files without preferences or Python caches."""
from pathlib import Path
import zipfile, hashlib, sys

def pack(root, target):
    payload = [root / 'xl_oc_masks' / name for name in ('__init__.py', 'XL_OC_Assets.blend')]
    with zipfile.ZipFile(target, 'x') as archive:
        for file in payload:
            item = zipfile.ZipInfo('xl_oc_masks/' + file.name, (2026, 12, 21, 0, 0, 0))
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            archive.writestr(item, file.read_bytes(), compress_type=zipfile.ZIP_STORED)
    with zipfile.ZipFile(target) as archive:
        assert archive.testzip() is None
        for file in payload:
            assert archive.read('xl_oc_masks/' + file.name) == file.read_bytes()
    return hashlib.sha256(target.read_bytes()).hexdigest()

if __name__ == '__main__':
    output = Path(sys.argv[1] if len(sys.argv) > 1 else 'xl_oc_masks.zip')
    print(pack(Path(__file__).resolve().parent, output), output)
