"""Assemble only the reviewed Windows files and verify their contents."""
from pathlib import Path
import ast, hashlib, json, sys, zipfile

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / 'xl_c4d_tool'
VERSION = '3.5.166'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def build(folder):
    files = json.loads((ROOT / 'scripts' / 'release_files.json').read_text(encoding='utf-8'))
    version = next(ast.literal_eval(stmt.value)['version']
                   for stmt in ast.parse((PKG / '__init__.py').read_bytes()).body
                   if isinstance(stmt, ast.Assign) and getattr(stmt.targets[0], 'id', '') == 'bl_info')
    if '.'.join(map(str, version)) != VERSION:
        raise ValueError('Package version mismatch')
    payload = {}
    for name, digest in files.items():
        src = (PKG / name).resolve()
        if (not src.is_relative_to(PKG) or name != src.relative_to(PKG).as_posix()
                or any(x in name.casefold() for x in ('claymate', 'cycles_nodes/', 'cycles_operators',
                                                      'userpref.blend', '__pycache__', '.blend1', '.pyc', 'non_gpl'))):
            raise ValueError(name)
        raw = src.read_bytes()
        if sha(raw) != digest:
            raise ValueError('Manifest mismatch for ' + name)
        if name.endswith('.py'):
            compile(raw, name, 'exec')
        payload[PKG.name + '/' + name] = raw
    folder.mkdir(exist_ok=True, parents=True)
    dest = folder / ('xl_c4d_tool-' + VERSION + '-public.zip')
    with zipfile.ZipFile(dest, 'w') as out:
        for name, data in sorted(payload.items()):
            info = zipfile.ZipInfo(name, (2026, 12, 30, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (0o100755 if name.endswith('.exe') else 0o100644) << 16
            out.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    with zipfile.ZipFile(dest) as result:
        assert set(result.namelist()) == set(payload)
        for name, raw in payload.items():
            if result.read(name) != raw:
                raise ValueError(name)
    print(len(payload), 'files', sha(dest.read_bytes()), dest)
    return dest


if __name__ == '__main__':
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'dist')
