"""Install two matte gray human examples from the Quaternius Standard Godot - UE folder."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from strep import ROOT, read, save, sha256

SOURCES = ROOT / 'assets/characters/quaternius-base'
INDEX = ROOT / 'reports/prompt-mannequins.json'
BODIES = ('male', 'female')


def available():
    """Only show installed examples, without requiring the source pack on each launch."""
    from studio_characters import asset_folder
    try:
        installed = read(INDEX)
    except (OSError, ValueError):
        return {}
    if not isinstance(installed, dict):
        return {}
    result = {}
    for body in BODIES:
        try:
            asset_id = installed[body]
            if (asset_folder(asset_id) / 'character.glb').is_file():
                result[body] = asset_id
        except (KeyError, ValueError):
            continue
    return result


def gray_material(document):
    """Replace appearances only. Retain the source mesh, skin and skeletal transforms."""
    for name in ('textures', 'images', 'samplers'):
        document.pop(name, None)
    document['materials'] = [dict(name='Matte gray', pbrMetallicRoughness=dict(
        baseColorFactor=[.38, .391, .41, 1.], metallicFactor=0., roughnessFactor=.78))]
    for mesh in document['meshes']:
        for primitive in mesh['primitives']:
            primitive['material'] = 0
            primitive['attributes'] = {k: v for k, v in primitive['attributes'].items()
                                       if not k.startswith(('COLOR_', 'TEXCOORD_'))}


def prepare(source, body, output):
    from gltf_tools import write_glb
    stem = f'Superhero_{body.title()}_FullBody'
    resources = read(SOURCES / (stem + '.packing.json'))['resources']
    scene, buffer = (source / (stem + ext) for ext in ('.gltf', '.bin'))
    for path in (scene, buffer):
        if sha256(path) != resources[path.name]:
            raise ValueError(f'Unexpected Quaternius Standard resource: {path.name}')
    document = read(scene)
    gray_material(document)
    document['asset']['copyright'] = 'Quaternius Universal Base Characters Standard (CC0 1.0)'
    write_glb(output, document, buffer.read_bytes())


def profile(body, asset_id):
    result = read(SOURCES / f'Superhero_{body.title()}_FullBody.profile-v2.json')
    result['character_sha256'] = asset_id
    return result


def install(source):
    from studio_characters import import_bytes, save_profile
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    ids = {}
    with TemporaryDirectory(dir=INDEX.parent) as temp:
        for body in BODIES:
            path = Path(temp) / f'Gray-{body.title()}.glb'
            prepare(source, body, path)
            character = import_bytes(path.read_bytes(), path.name)
            asset_id = character['id']
            if not character['profile_id']:
                save_profile(dict(asset_id=asset_id, profile=profile(body, asset_id)))
            ids[body] = asset_id
    save(INDEX, ids)
    return ids


def comparison_rigs():
    from studio_characters import asset_folder
    ids = available()
    if len(ids) != len(BODIES):
        raise ValueError('Install the gray human examples with scripts/prompt_mannequins.py first.')
    return {body: (asset_folder(digest) / 'character.glb', profile(body, digest))
            for body, digest in ids.items()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='Directory containing both FullBody .gltf and .bin pairs')
    for key, digest in install(parser.parse_args().source).items():
        print(key, digest)
